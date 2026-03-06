export interface Document {
  id: string;
  filename: string;
  file_size: number;
  page_count: number;
  chunk_count: number;
  created_at: string;
}

export interface Source {
  file: string;
  page: number;
  text: string;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
  isStreaming?: boolean;
}


