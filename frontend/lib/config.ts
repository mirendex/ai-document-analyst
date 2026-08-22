export interface ModelOption {
  id: string;
  label: string;
}

const FALLBACK_MODEL = "google/gemini-3-flash-preview";

function readNumber(value: string | undefined, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

function toLabel(id: string): string {
  const name = id.includes("/") ? id.slice(id.indexOf("/") + 1) : id;
  return name
    .split(/[-_]/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

/**
 * The chat model is configuration, not a user choice. It comes from
 * NEXT_PUBLIC_CHAT_MODEL, which is inlined at build time, and the backend
 * independently validates it against its own AVAILABLE_MODELS. Nothing here
 * can widen what the backend will accept.
 */
export const CHAT_MODEL =
  process.env.NEXT_PUBLIC_CHAT_MODEL?.trim() || FALLBACK_MODEL;

export const AVAILABLE_MODELS: ModelOption[] = [
  { id: CHAT_MODEL, label: toLabel(CHAT_MODEL) },
];

export const MODEL_STORAGE_KEY = "chat_model";

export const MAX_FILES_PER_SESSION = readNumber(
  process.env.NEXT_PUBLIC_MAX_FILES_PER_SESSION,
  2,
);

export const MAX_FILE_SIZE_MB = readNumber(
  process.env.NEXT_PUBLIC_MAX_FILE_SIZE_MB,
  5,
);

export function isSupportedModel(model: string | null | undefined): model is string {
  return Boolean(model && AVAILABLE_MODELS.some((option) => option.id === model));
}

export function normalizeModel(model: string | null | undefined): string {
  return isSupportedModel(model) ? model : AVAILABLE_MODELS[0].id;
}

export const DEFAULT_MODEL = normalizeModel(CHAT_MODEL);

export const BACKEND_URL =
  process.env.NEXT_PUBLIC_BACKEND_URL ?? "http://localhost:8000";
