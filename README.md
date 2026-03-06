# AI Document Analyst

Chat with your documents using AI. Upload PDFs, DOCX, and TXT files, ask questions in natural language, and get answers with highlighted citations pointing to the exact source location.

## Features

- Upload up to 5 documents (PDF, DOCX, TXT, max 50 MB each)
- Streaming AI answers powered by OpenRouter
- Answers cite exact page numbers from the source documents
- Click a citation to jump to and highlight the excerpt in the PDF preview
- Switch between Gemini 2.5 Flash, Claude Sonnet, and GPT-4.1 Mini in the header
- Session-isolated — no login required

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, ChromaDB, SQLAlchemy + aiosqlite |
| AI | OpenRouter (chat + embeddings via single API key) |
| Frontend | Next.js 15, TypeScript, Tailwind CSS, Zustand, react-pdf |
| Infra | Docker Compose, nginx |

## Quick Start

### Prerequisites

- Docker & Docker Compose
- OpenRouter API key — [openrouter.ai/keys](https://openrouter.ai/keys)

### Run with Docker

```bash
cp .env.example .env
# Edit .env and set OPENROUTER_API_KEY
docker compose up --build
```

Open [http://localhost](http://localhost).

### Local Development

**Backend**

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -r requirements.txt
cp ../.env.example ../.env  # set OPENROUTER_API_KEY
uvicorn main:app --reload
```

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
| `OPENROUTER_API_KEY` | — | Required. Single key for chat and embeddings |
| `CHAT_MODEL` | `google/gemini-2.5-flash` | Default chat model |
| `EMBEDDING_MODEL` | `qwen/qwen3-embedding-8b` | Embedding model |
| `MAX_FILE_SIZE_MB` | `50` | Max upload size per file |
| `MAX_FILES_PER_SESSION` | `5` | Max documents per session |
| `MIN_RELEVANCE_SCORE` | `0.7` | Cosine similarity threshold |

## API

| Method | URL | Description |
|---|---|---|
| POST | `/upload` | Upload one or more files |
| GET | `/documents` | List documents in session |
| DELETE | `/documents/{id}` | Delete a document |
| POST | `/chat` | SSE streaming chat |
| DELETE | `/session` | Clear all session data |
| GET | `/health` | Health check |

All endpoints require the `X-Session-ID` header.

## RAG Pipeline

1. **Parse** — extract text with page numbers (pypdf / python-docx)
2. **Chunk** — split into 1000-char overlapping chunks (LangChain splitter)
3. **Embed** — vectorize via OpenRouter embedding model
4. **Store** — vectors in ChromaDB, metadata in SQLite
5. **Query** — cosine similarity search → top-5 chunks → GPT prompt → SSE stream
