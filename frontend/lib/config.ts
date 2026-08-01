export interface ModelOption {
  id: string;
  label: string;
}

export const AVAILABLE_MODELS: ModelOption[] = [
  { id: "google/gemini-3-flash-preview", label: "Gemini 3 Flash" },
  { id: "anthropic/claude-sonnet-4-5", label: "Claude Sonnet 4.5" },
  { id: "openai/gpt-4.1-mini", label: "GPT-4.1 Mini" },
];

export const MODEL_STORAGE_KEY = "chat_model";

export const MAX_FILES_PER_SESSION = 15;

export function isSupportedModel(model: string | null | undefined): model is string {
  return Boolean(model && AVAILABLE_MODELS.some((option) => option.id === model));
}

export function normalizeModel(model: string | null | undefined): string {
  return isSupportedModel(model) ? model : AVAILABLE_MODELS[0].id;
}

export const DEFAULT_MODEL = normalizeModel(process.env.NEXT_PUBLIC_CHAT_MODEL);

export const BACKEND_URL =
  process.env.NEXT_PUBLIC_BACKEND_URL ?? "http://localhost:8000";
