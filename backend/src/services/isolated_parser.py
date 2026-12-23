"""Reads uploaded files in a separate process with a memory and a time limit.

A PDF of one kilobyte can ask for gigabytes of memory, and a small DOCX can
unpack into hours of work. Inside the API process that takes the whole server
down and cannot be interrupted; a child process is simply killed.
"""

import json
import logging
import os
import sys

import anyio

from src.config import BACKEND_DIR, settings
from src.services.document_processor import PreviewBlock, PreviewPage, TextChunk

logger = logging.getLogger(__name__)

_limiter: anyio.CapacityLimiter | None = None


def _get_limiter() -> anyio.CapacityLimiter:
    global _limiter
    if _limiter is None:
        _limiter = anyio.CapacityLimiter(settings.PARSE_CONCURRENCY)
    return _limiter


class IsolatedParser:
    async def extract(self, file_path: str, filename: str) -> tuple[int, list[TextChunk]]:
        """Page count and text chunks of the file."""
        result = await self._run("extract", file_path, filename)
        return result["page_count"], [TextChunk(**chunk) for chunk in result["chunks"]]

    async def preview(self, file_path: str, filename: str) -> list[PreviewPage]:
        result = await self._run("preview", file_path, filename)
        return [
            PreviewPage(**{**page, "blocks": [PreviewBlock(**block) for block in page["blocks"]]})
            for page in result["pages"]
        ]

    async def _run(self, task: str, file_path: str, filename: str) -> dict:
        command = [
            sys.executable, "-m", "src.services.parse_worker",
            task, os.path.abspath(file_path), filename,
        ]
        # The parser does not need the API key, so it does not get it.
        env = {k: v for k, v in os.environ.items() if k != "OPENROUTER_API_KEY"}
        async with _get_limiter():
            try:
                with anyio.fail_after(settings.PARSE_TIMEOUT_SECONDS):
                    process = await anyio.run_process(
                        command, cwd=BACKEND_DIR, env=env, check=False
                    )
            except TimeoutError:
                raise ValueError(
                    "it takes too long to read. Split it into smaller files or upload "
                    "a PDF with selectable text"
                ) from None

        if process.returncode != 0:
            stderr = process.stderr.decode("utf-8", "replace")[-2000:]
            raise RuntimeError(f"Parser exited with code {process.returncode}: {stderr}")
        result = json.loads(process.stdout)
        if "error" in result:
            raise ValueError(result["error"])
        return result
