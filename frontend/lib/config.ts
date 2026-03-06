export interface ModelOption {
  id: string;
  label: string;
}

export const AVAILABLE_MODELS: ModelOption[] = [
  { id: "google/gemini-2.5-flash", label: "Gemini 2.5 Flash" },
  { id: "anthropic/claude-sonnet-4-5", label: "Claude Sonnet" },
  { id: "openai/gpt-4.1-mini", label: "GPT-4.1 Mini" },
];

export const DEFAULT_MODEL =
  process.env.NEXT_PUBLIC_CHAT_MODEL ?? AVAILABLE_MODELS[0].id;

export const BACKEND_URL =
  process.env.NEXT_PUBLIC_BACKEND_URL ?? "http://localhost:8000";
