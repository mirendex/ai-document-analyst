# AI Document Analyst

Chat with your documents using AI. Upload PDFs (scanned ones too), DOCX, and TXT files, ask questions in natural language, and check the source passages, highlighted in a searchable preview pane.

## Screenshots

| | |
|---|---|
| ![Empty state, ready to upload](docs/screenshots/01-empty-state.png) | ![Upload a document](docs/screenshots/02-document-uploaded.png) |
| Empty state, ready to upload | An uploaded document with its page and chunk count, and the preview |
| ![Ask a question, get a cited answer](docs/screenshots/03-chat-answer.png) | ![Click a source card to jump to the source](docs/screenshots/04-citation-highlight.png) |
| Ask a question and get a streamed answer with page citations | Click a source card to open its page and highlight the passage |

## Features

- Upload up to 15 documents (PDF, DOCX, TXT, max 50 MB each), configurable via `MAX_FILES_PER_SESSION` and `MAX_FILE_SIZE_MB`
- Load a bundled sample document (chapters 1-2 of the NASA Systems Engineering Handbook)
  in one click when you have no file to hand
- Scanned PDFs work too: pages with no text layer go through OCR (Tesseract)
- An empty file or a document with no readable text is rejected with a clear message
  instead of being indexed as nothing
- Restore uploaded documents for the current browser session
- A progress note with the elapsed time while a file is parsed, chunked, and embedded
- Hybrid retrieval: vector search first, BM25 keyword search fills the slots it leaves empty, so a short definition in a long glossary page is not lost
- Streaming AI answers powered by OpenRouter
- Answers name the file and page they rely on. Page numbers are real for PDFs; DOCX and TXT files count as one page
- Source cards under each answer show the passages the model was given. Click one to open its page and highlight the passage
- Preview PDF, DOCX, and TXT files in the right-side pane
- Search inside the preview pane and jump through matches
- Resize the desktop preview pane by dragging its left edge
- Model picker in the header, listing whatever `AVAILABLE_MODELS` allows; with a
  single model configured the picker hides itself
- Responsive layout with mobile tabs for Files, Chat, and Document
- Session-isolated with one-click session reset

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, ChromaDB, SQLAlchemy + aiosqlite |
| AI | OpenRouter (chat + embeddings via single API key) |
| Frontend | Next.js 16, TypeScript, Tailwind CSS, Zustand, react-pdf |
| Infra | Docker Compose, nginx, ChromaDB service |

## Quick Start

### Prerequisites

- Docker & Docker Compose
- OpenRouter API key from [openrouter.ai/keys](https://openrouter.ai/keys)

### Run with Docker

```bash
cp .env.example .env
# Edit .env and set OPENROUTER_API_KEY
docker compose up --build
```

Open [http://localhost:8080](http://localhost:8080) (set `HTTP_PORT` to change it).

### Demo flow

1. Upload a PDF, DOCX, or TXT file.
2. Wait until it is parsed, chunked, and embedded.
3. Ask a question about the uploaded content.
4. Expand the source list below the answer.
5. Click a source card to open its page and highlight the passage.
6. Use preview search to find keywords or cycle through matches.

### Local Development

**Backend**

```bash
cd backend
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp ../.env.example ../.env  # set OPENROUTER_API_KEY
uvicorn main:app --reload
```

OCR of scanned PDFs needs Tesseract on the machine (`apt install tesseract-ocr` or
`brew install tesseract`). Without it everything else works and scans are reported as
having no text. The Docker image installs it.

**Frontend**

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

## Configuration

All settings via `.env` (see `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `OPENROUTER_API_KEY` | none | Required. Single key for chat and embeddings |
| `CHAT_MODEL` | none | Required. Chat model id, see [openrouter.ai/models](https://openrouter.ai/models) |
| `EMBEDDING_MODEL` | none | Required. Embedding model id |
| `AVAILABLE_MODELS` | `CHAT_MODEL` | Comma-separated ids a client may request |
| `CHROMA_HOST` | empty | Optional remote ChromaDB host |
| `CHROMA_PORT` | `8000` | Remote ChromaDB port |
| `MAX_FILE_SIZE_MB` | `50` | Max upload size per file |
| `MAX_FILES_PER_SESSION` | `15` | Max documents per session |
| `MIN_RELEVANCE_SCORE` | `0.7` | Cosine similarity threshold |
| `SEARCH_CANDIDATES` | `20` | Candidates from each of vector and keyword search |
| `KEYWORD_MIN_COVERAGE` | `0.6` | Share of the question's rare words a keyword-only hit must contain to reach the model |
| `OCR_ENABLED` | `true` | Recognize text on scanned PDF pages |
| `OCR_LANGUAGES` | `eng` | Tesseract languages, e.g. `eng+rus` (install `tesseract-ocr-rus` in the image) |
| `OCR_DPI` | `200` | Resolution pages are rendered at for OCR |
| `OCR_MAX_PAGES` | `50` | Max scanned pages per file; a longer full scan is rejected with a message |
| `PARSE_TIMEOUT_SECONDS` | `240` | Time limit for reading one uploaded file |
| `PARSE_MEMORY_MB` | `1024` | Memory limit for reading one uploaded file |
| `DAILY_QUESTION_LIMIT` | `1000` | Questions per day sent to the model, all visitors together (`0` turns a limit off) |
| `DAILY_CHUNK_LIMIT` | `20000` | Text chunks per day sent for embedding, all visitors together |
| `MAX_STORAGE_MB` | `5000` | Total size of stored uploads |
| `SESSION_TTL_HOURS` | `24` | A session and its files are deleted this long after the last upload |

## API

| Method | URL | Description |
|---|---|---|
| POST | `/upload` | Upload one or more files |
| GET | `/documents` | List documents in session |
| GET | `/documents/{id}/content` | Get parsed preview content for DOCX/TXT/PDF |
| GET | `/documents/{id}/file` | Get the original file for PDF preview/download |
| DELETE | `/documents/{id}` | Delete a document |
| POST | `/chat` | SSE streaming chat |
| DELETE | `/session` | Clear all session data |
| GET | `/health` | Health check |

All endpoints require the `X-Session-ID` header (3-100 alphanumeric/dash/underscore characters; the frontend generates a UUID per browser session).

## RAG Pipeline

1. **Parse**: extract text with page numbers (PyMuPDF, with pypdf as a fallback; python-docx for DOCX). Pages that hold only an image (a scan or a photo) go through Tesseract OCR. Parsing runs in a separate process, so a large upload does not block other requests.
2. **Chunk**: split into 1000-character chunks with 100 characters of overlap (LangChain splitter).
3. **Embed**: vectorize with the OpenRouter embedding model. The server does not start without an API key. Tests and the free retrieval eval use a local hashing embedding instead, so they need no key and no network.
4. **Store**: vectors in ChromaDB (one collection per session), metadata in SQLite.
5. **Retrieve**: cosine search over all chunks of the session. The top `MAX_CHUNKS_FOR_CONTEXT` chunks are reordered by keyword overlap and kept if their score passes `MIN_RELEVANCE_SCORE`; an adaptive fallback keeps a vague question from getting nothing. If that leaves free slots, BM25 (index built in memory, rebuilt when documents change) fills them with top keyword hits that contain most of the question's rare words. Keyword hits never push out a vector hit. With local hash embeddings, which carry little meaning, the two rankings are fused by reciprocal rank instead.
6. **Answer**: the top 5 chunks go to the chat model with page references, and the answer streams back over SSE.
7. **Preview**: render PDF pages or structured DOCX/TXT content with search and highlighting of the opened source.

Errors stay on the server: the client gets a short message, the full exception goes to the log. If the embedding API is down after retries or rejects the key, the upload fails with 503 instead of mixing local and remote vectors in one collection.

## Evals

Both evals run on the full NASA Systems Engineering Handbook (`frontend/public/samples/sample.pdf`, 356 pages) through the same processor, vector store and chat service as the API.

**Retrieval** (`evals/retrieval_eval.py`): recall@k and MRR for 8 questions whose answer pages are known (`evals/retrieval_cases.json`).

**Answers** (`evals/answer_eval.py`): 16 questions, half answered in the handbook and half not (`evals/answer_cases.json`). The unanswerable ones are mostly close to the topic (Apollo 11 cost, Artemis II launch date, NASA headcount), so the model is tempted to answer from its own knowledge. The prompt tells it to reply "I couldn't find this information in the provided documents." The eval counts how often it does that when it should, how often it still answers when the handbook has the answer, and how often it cites the expected page.

Results from December 2026, embeddings `qwen/qwen3-embedding-8b`, chat model `anthropic/claude-haiku-5.5`:

| Eval | Result |
|---|---|
| Retrieval recall@5 | 1.00 (8 of 8) |
| Retrieval MRR | 0.88 |
| Refused when the handbook has no answer | 8/8 |
| Answered when it does | 8/8 |
| Cited the expected page | 8/8 |

Vector search alone found 7 of 8: for "How are changes to a baseline controlled?" it returned pages that mention baselines but not the glossary entry on page 221. Keyword search adds that page. A first version that weighted both searches equally did worse (recall@5 0.75): common words like "waiver" pulled in dozens of loosely related pages and pushed out the right one. The current version keeps the vector results and their order, and a test checks this against the vector-only search.

```bash
cd backend
python -m evals.retrieval_eval              # local embeddings, free (runs in CI)
python -m evals.retrieval_eval --remote     # your EMBEDDING_MODEL, paid API calls
python -m evals.answer_eval                 # CHAT_MODEL + EMBEDDING_MODEL, a few cents
```

## Testing

```bash
# Backend (pytest + ruff)
cd backend
pytest tests/ -v
ruff check main.py src tests evals

# Frontend (Vitest + Testing Library, ESLint, production build)
cd frontend
npm run test
npm run lint
npm run build
```

## Known limitations

This project is scoped as a session-based demo, not a multi-tenant production service:

- **No user authentication.** A session is just a random ID generated in the browser and sent as `X-Session-ID`; anyone who obtains a valid-looking ID could address that session's documents. There's no login, no per-user accounts.
- **Per-session upload limit isn't atomic.** Two concurrent upload requests for the same session could both pass the `MAX_FILES_PER_SESSION` check before either is committed, allowing a session to briefly exceed the limit.
- **Citations in the answer text are written by the model.** The app does not check them against the passages; only the answer eval does. The source cards come from the index, so their pages are right, but they list what was retrieved, even under an answer that says nothing was found.
- **Each question stands alone.** The model does not see earlier questions and answers.
- **Scanned pages** open from a source card, but the passage is not highlighted and preview search does not find it: the recognized text is used for answers only.
- **Tables in DOCX files are not read.**
- **Local dev storage.** SQLite and local ChromaDB are fine for a demo; a real deployment would want a managed database and vector store.

## Deployment notes

- `docker-compose.yml` starts `backend`, `frontend`, `nginx`, and a dedicated `chromadb` service.
- Uploaded files are read in a separate process with a time and a memory limit, so a malformed file cannot take the API down.
- The frontend build is standalone and ready for container deployment.
- CI runs backend linting and tests plus frontend linting, tests, and production build.
- Desktop users can resize the preview pane; mobile users switch panes with the bottom navigation.

## License

[MIT](LICENSE)
