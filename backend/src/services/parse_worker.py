"""Child process that reads one uploaded file. Started by isolated_parser.py.

    python -m src.services.parse_worker extract|preview <file path> <file name>

Prints one JSON object: the result, or {"error": "..."} with a message that is
safe to show to the user.
"""

import json
import os
import resource
import sys
from dataclasses import asdict

from src.config import settings


def _limit_resources() -> None:
    memory = settings.PARSE_MEMORY_MB * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _run(task: str, file_path: str, filename: str) -> dict:
    # Imported after the limits are set, so they cover the parsers as well.
    from src.services.document_processor import DocumentProcessor

    processor = DocumentProcessor()
    if task == "preview":
        return {"pages": [asdict(page) for page in processor.build_preview(file_path, filename)]}

    chunks = processor.chunk(processor.parse(file_path, filename))
    if len(chunks) > settings.MAX_CHUNKS_PER_FILE:
        raise ValueError(
            f"the file has too much text ({len(chunks)} fragments, "
            f"the limit is {settings.MAX_CHUNKS_PER_FILE}). Split it into smaller files"
        )
    return {
        "page_count": processor.count_pages(file_path, filename),
        "chunks": [asdict(chunk) for chunk in chunks],
    }


def main() -> None:
    # Native parsers may print warnings to stdout. Keep the real stdout for the
    # result and send everything else to stderr.
    result_fd = os.dup(1)
    os.dup2(2, 1)
    _limit_resources()
    try:
        result = _run(*sys.argv[1:4])
    except ValueError as exc:
        result = {"error": str(exc)}
    with os.fdopen(result_fd, "w", encoding="utf-8") as out:
        json.dump(result, out)


if __name__ == "__main__":
    main()
