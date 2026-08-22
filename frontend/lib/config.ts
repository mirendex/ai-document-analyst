export interface ModelOption {
  id: string;
  label: string;
}

export interface ClientConfig {
  availableModels: ModelOption[];
  defaultModel: string;
  maxFilesPerSession: number;
  maxFileSizeMb: number;
}

export const MODEL_STORAGE_KEY = "chat_model";

export const BACKEND_URL =
  process.env.NEXT_PUBLIC_BACKEND_URL ?? "http://localhost:8000";

/**
 * Derived from the id rather than looked up in a table: a table of model names
 * would need updating every time a provider ships or retires one.
 */
export function modelLabel(id: string): string {
  const name = id.includes("/") ? id.slice(id.indexOf("/") + 1) : id;
  return name
    .split(/[-_]/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

/**
 * Placeholder used before the server answers, and if it never does. It carries
 * no model list on purpose: the server owns that, and guessing here would
 * recreate the duplicate source of truth this endpoint exists to remove.
 */
export const EMPTY_CONFIG: ClientConfig = {
  availableModels: [],
  defaultModel: "",
  maxFilesPerSession: 0,
  maxFileSizeMb: 0,
};

interface RawConfig {
  available_models?: unknown;
  default_model?: unknown;
  max_files_per_session?: unknown;
  max_file_size_mb?: unknown;
}

function toNumber(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

export function parseClientConfig(raw: RawConfig): ClientConfig {
  const ids = Array.isArray(raw.available_models)
    ? raw.available_models.filter((id): id is string => typeof id === "string")
    : [];

  return {
    availableModels: ids.map((id) => ({ id, label: modelLabel(id) })),
    defaultModel:
      typeof raw.default_model === "string" && raw.default_model
        ? raw.default_model
        : (ids[0] ?? ""),
    maxFilesPerSession: toNumber(raw.max_files_per_session, 0),
    maxFileSizeMb: toNumber(raw.max_file_size_mb, 0),
  };
}

export async function fetchClientConfig(signal?: AbortSignal): Promise<ClientConfig> {
  const response = await fetch(`${BACKEND_URL}/config`, { signal });
  if (!response.ok) throw new Error(`Config request failed: ${response.status}`);
  return parseClientConfig((await response.json()) as RawConfig);
}
