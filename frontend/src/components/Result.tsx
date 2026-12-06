import type { AskResponse, FloatPos, Row } from "../api";
import { Bars, DepthProfile } from "./Charts";
import FloatMap from "./FloatMap";

const INTENT_LABEL: Record<string, string> = {
  data: "data query",
  conversational: "conversation",
  out_of_scope: "out of scope",
  unsafe: "blocked",
  error: "error",
};

// Identifiers and years must not get thousands separators (2902273, not 2,902,273).
const RAW_INT = /(^|_)(id|year|yr|cycle|cycle_number)$/i;

function cell(v: unknown, column: string): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") {
    if (!Number.isInteger(v)) return v.toFixed(3);
    return RAW_INT.test(column) ? String(v) : v.toLocaleString();
  }
  const s = String(v);
  return /^\d{4}-\d\d-\d\dT00:00:00$/.test(s) ? s.slice(0, 10) : s.replace("T", " ");
}

function Visual({ rows, columns, floats }: { rows: Row[]; columns: string[]; floats: FloatPos[] }) {
  const has = (c: string) => columns.includes(c);
  if (has("pressure") && (has("temperature") || has("salinity"))) {
    return (
      <div className="chart" style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
        {has("temperature") && <DepthProfile rows={rows} variable="temperature" color="#d4a84b" unit="°C" />}
        {has("salinity") && <DepthProfile rows={rows} variable="salinity" color="#8fb59a" unit="PSU" />}
      </div>
    );
  }
  if (has("latitude") && has("longitude")) {
    const points = rows
      .filter((r) => typeof r.latitude === "number" && typeof r.longitude === "number")
      .map((r) => ({ lat: r.latitude as number, lon: r.longitude as number }));
    if (points.length) {
      const ids = new Set(rows.map((r) => r.float_id));
      return (
        <div className="map-figure">
          <FloatMap floats={floats.filter((f) => ids.has(f.float_id))} points={points} label={`${points.length} positions from this answer`} />
        </div>
      );
    }
  }
  if (rows.length >= 2 && rows.length <= 40 && columns.length === 2) {
    const [a, b] = columns;
    if (typeof rows[0][b] === "number") return <div className="chart"><Bars rows={rows} label={a} value={b} /></div>;
  }
  return null;
}

interface Props { question: string; res: AskResponse; ms: number; floats: FloatPos[] }

export default function Result({ question, res, ms, floats }: Props) {
  const rows = Array.isArray(res.result_data) ? res.result_data : null;
  const columns = res.columns ?? (rows && rows[0] ? Object.keys(rows[0]) : []);
  const t = res.telemetry ?? {};
  const blocked = res.intent === "unsafe";
  const sql = res.sql_query ?? res.sql_rejected ?? null;
  const text = res.text ?? (typeof res.result_data === "string" ? res.result_data : null);
  return (
    <div className="panel rise">
      <p className="panel-label">Answer</p>
      <p className="meta" style={{ margin: "0 0 10px" }}>“{question}”</p>
      {text && res.intent !== "data" && <p className="answer">{text}</p>}
      {res.error && <p className={blocked ? "answer" : "answer error"}>{res.error}</p>}
      {rows && rows.length === 0 && <p className="answer muted">The query ran and returned no rows.</p>}
      <div className="row">
        <span className={blocked ? "chip chip-risk" : res.intent === "data" ? "chip chip-sage" : "chip chip-gold"}>
          {INTENT_LABEL[res.intent] ?? res.intent}
        </span>
        {rows && <span className="chip chip-gold">{rows.length.toLocaleString()} rows</span>}
        <span className="chip chip-gold">{(ms / 1000).toFixed(2)} s total</span>
        {typeof t.llm_ms === "number" && <span className="chip chip-gold">LLM {(t.llm_ms / 1000).toFixed(2)} s</span>}
        {typeof t.db_ms === "number" && res.sql_query && <span className="chip chip-gold">DB {t.db_ms.toFixed(1)} ms</span>}
        {typeof t.input_tokens === "number" && t.input_tokens > 0 && (
          <span className="chip chip-gold">{t.input_tokens.toLocaleString()} → {(t.output_tokens ?? 0).toLocaleString()} tokens</span>
        )}
        {t.limit_added && <span className="chip chip-gold">LIMIT 1000 added</span>}
      </div>
      {(sql || (rows && rows.length > 0)) && (
        <div className="result-cols">
          <div>
            {rows && rows.length > 0 && (
              <div className="table-wrap">
                <table>
                  <thead><tr>{columns.map((c, i) => <th key={c + i}>{c}</th>)}</tr></thead>
                  <tbody>
                    {rows.slice(0, 200).map((r, i) => (
                      <tr key={i}>{columns.map((c, j) => <td key={j}>{cell(r[c], c)}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {rows && rows.length > 200 && <p className="meta">Showing 200 of {rows.length.toLocaleString()} rows.</p>}
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            {sql && (
              <div>
                <p className="panel-label">{blocked ? "SQL it refused to run" : "SQL that ran (read-only)"}</p>
                <pre className="sql">{sql}</pre>
              </div>
            )}
            {rows && rows.length > 0 && <Visual rows={rows} columns={columns} floats={floats} />}
          </div>
        </div>
      )}
    </div>
  );
}
