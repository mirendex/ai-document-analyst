# AI Document Analyst: frontend

Next.js 16 client for the document chat. See the [main README](../README.md) for the whole project.

## Run

```bash
npm install
npm run dev        # http://localhost:3000
```

The client talks to the FastAPI backend at `NEXT_PUBLIC_BACKEND_URL` (default `http://localhost:8000`). The Docker image sets it to `/api`, and nginx routes `/api/` to the backend.

## Structure

| Path | What it holds |
|---|---|
| `app/` | Page layout and global styles |
| `components/FilePanel` | Upload, processing status, sample document, session reset |
| `components/ChatPanel` | Streamed answers, model picker, source cards |
| `components/PreviewPanel` | PDF, DOCX and TXT preview with search and citation highlighting |
| `lib/api.ts` | Backend calls and SSE parsing |
| `store/useStore.ts` | Zustand store for documents, messages, the selected model and the active citation |

## Checks

```bash
npm run test       # Vitest + Testing Library
npm run lint       # ESLint
npm run build      # production build (standalone output)
```
