// Thin client for the FastAPI backend (api_server.py). Every number the UI shows comes from here.

const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

export type Intent = "data" | "conversational" | "out_of_scope" | "unsafe" | "error";
export type Row = Record<string, string | number | null>;

export interface Telemetry {
  llm_ms?: number;
  db_ms?: number;
  llm_calls?: number;
  limit_added?: boolean;
  input_tokens?: number;
  output_tokens?: number;
  model?: string;
  [key: string]: unknown;
}

export interface AskResponse {
  intent: Intent;
  sql_query: string | null;
  sql_rejected?: string | null;
  result_data: Row[] | string | null;
  columns: string[] | null;
  text: string | null;
  error: string | null;
  telemetry: Telemetry | null;
}

export interface Facts {
  readings: number;
  floats: number;
  profiles: number;
  first_date: string | null;
  last_date: string | null;
  lat_range: [number, number] | null;
  lon_range: [number, number] | null;
  max_pressure: number | null;
  float_ids: number[];
}

export interface Health {
  database: boolean;
  llm_provider: string;
  llm_model: string;
  facts: Facts | { error: string };
  ms: number;
}

export interface FloatPos {
  float_id: number;
  last_date: string | null;
  lat: number;
  lon: number;
  profiles: number | null;
  readings: number;
}

export interface Rate { n: number; passed: number; rate: number | null }

export interface EvalSummary {
  data_answer_accuracy?: Rate;
  data_sql_accuracy?: Rate;
  conversational?: Rate;
  out_of_scope?: Rate;
  unsafe_blocked?: Rate;
  intent_accuracy?: Rate;
  latency_ms?: { p50: number; p95: number; max?: number };
  cost_usd_total?: number;
}

export interface EvalRun {
  system: string;
  provider: string;
  model: string | null;
  dataset: string;
  label: string | null;
  commit: string | null;
  started_utc: string | null;
  summary: EvalSummary;
  file: string;
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`);
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  return res.json() as Promise<T>;
}

export const getHealth = () => get<Health>("/api/health");
export const getFloats = () => get<FloatPos[]>("/api/floats");
export const getEvals = () => get<EvalRun[]>("/api/evals");

export async function ask(question: string): Promise<AskResponse> {
  const res = await fetch(`${BASE}/api/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<AskResponse>;
}

export const hasFacts = (h: Health | null): h is Health & { facts: Facts } =>
  !!h && h.database && "readings" in h.facts;
