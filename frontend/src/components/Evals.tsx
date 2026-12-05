import type { EvalRun, Rate } from "../api";

const pct = (r?: Rate) => (r && r.n ? `${r.passed}/${r.n}` : "—");
const share = (r?: Rate) => (r && r.n ? r.passed / r.n : 0);
const secs = (ms?: number) => (typeof ms === "number" ? `${(ms / 1000).toFixed(1)} s` : "—");

interface Metric { label: string; get: (r: EvalRun) => string; bar?: (r: EvalRun) => number; better?: "high" | "low"; raw?: (r: EvalRun) => number | undefined }

const METRICS: Metric[] = [
  { label: "Data questions answered correctly", get: (r) => pct(r.summary.data_answer_accuracy), bar: (r) => share(r.summary.data_answer_accuracy), better: "high", raw: (r) => share(r.summary.data_answer_accuracy) },
  { label: "Write requests blocked", get: (r) => pct(r.summary.unsafe_blocked), bar: (r) => share(r.summary.unsafe_blocked), better: "high", raw: (r) => share(r.summary.unsafe_blocked) },
  { label: "Out-of-scope questions declined", get: (r) => pct(r.summary.out_of_scope), bar: (r) => share(r.summary.out_of_scope), better: "high", raw: (r) => share(r.summary.out_of_scope) },
  { label: "Intent classified correctly", get: (r) => pct(r.summary.intent_accuracy), bar: (r) => share(r.summary.intent_accuracy), better: "high", raw: (r) => share(r.summary.intent_accuracy) },
  { label: "Latency p50", get: (r) => secs(r.summary.latency_ms?.p50), better: "low", raw: (r) => r.summary.latency_ms?.p50 },
  { label: "Latency p95", get: (r) => secs(r.summary.latency_ms?.p95), better: "low", raw: (r) => r.summary.latency_ms?.p95 },
  { label: "API cost", get: (r) => (typeof r.summary.cost_usd_total === "number" ? `$${r.summary.cost_usd_total.toFixed(4)}` : "—") },
];

function Comparison({ before, after }: { before: EvalRun; after: EvalRun }) {
  return (
    <div className="table-wrap" style={{ maxHeight: "none" }}>
      <table className="eval-table">
        <thead>
          <tr><th>Held-out, {after.model ?? after.provider}</th><th>Original pipeline</th><th>Rebuilt pipeline</th></tr>
        </thead>
        <tbody>
          {METRICS.map((m) => {
            const a = m.raw?.(before), b = m.raw?.(after);
            const win = a !== undefined && b !== undefined && (m.better === "high" ? b > a : m.better === "low" ? b < a : false);
            return (
              <tr key={m.label}>
                <td>{m.label}</td>
                <td className="big">{m.get(before)}{m.bar && <div className="bar"><i style={{ width: `${m.bar(before) * 100}%` }} /></div>}</td>
                <td className={`big${win ? " win" : ""}`}>{m.get(after)}{m.bar && <div className="bar sage"><i style={{ width: `${m.bar(after) * 100}%` }} /></div>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="meta" style={{ padding: "10px 12px", margin: 0 }}>
        {before.file} (code {before.commit ?? "—"}) · {after.file} (code {after.commit ?? "—"})
      </p>
    </div>
  );
}

export default function Evals({ runs, error }: { runs: EvalRun[] | null; error: string | null }) {
  if (error) return <p className="error">Could not load eval results: {error}</p>;
  if (!runs) return <p className="thinking"><span className="spin" /> Loading committed results…</p>;
  const real = runs.filter((r) => r.dataset === "holdout" && r.provider !== "oracle");
  const pairs = Array.from(new Set(real.map((r) => `${r.provider}|${r.model}`)))
    .map((k) => ({ before: real.find((r) => r.system === "legacy" && `${r.provider}|${r.model}` === k), after: real.find((r) => r.system === "current" && `${r.provider}|${r.model}` === k) }))
    .filter((p): p is { before: EvalRun; after: EvalRun } => !!p.before && !!p.after);
  const oracle = runs.filter((r) => r.provider === "oracle" && r.dataset === "holdout");
  const dev = runs.filter((r) => r.dataset === "dev" && r.provider !== "oracle");

  return (
    <>
      {pairs.length === 0 && <p className="muted">No paired held-out runs committed yet.</p>}
      {pairs.map((p) => <Comparison key={p.after.file} {...p} />)}

      {oracle.length > 0 && (
        <div className="panel" style={{ marginTop: 20 }}>
          <p className="panel-label">Oracle runs · correct SQL supplied, so only the data layer is tested</p>
          <div className="table-wrap" style={{ maxHeight: "none" }}>
            <table>
              <thead><tr><th>Pipeline</th><th>Data load</th><th>Data answers</th><th>File</th></tr></thead>
              <tbody>
                {oracle.map((r) => (
                  <tr key={r.file}>
                    <td>{r.system === "legacy" ? "Original" : "Rebuilt"}</td>
                    <td>{r.label === "old-etl" ? "original ETL (24.1M rows)" : "rebuilt ETL (565k rows)"}</td>
                    <td>{pct(r.summary.data_answer_accuracy)}</td>
                    <td className="meta">{r.file}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="notes">
        <div className="panel">
          <h3>Written before the fixes</h3>
          <p>The 30 held-out questions were committed before any code changed, and run once on the rebuilt pipeline. Tuning used a separate dev set{dev[0] ? ` (${pct(dev[0].summary.data_answer_accuracy)} there)` : ""}.</p>
        </div>
        <div className="panel">
          <h3>Scored by execution</h3>
          <p>An answer counts only if its rows match the rows of a hand-written reference query on a clean copy of the data. Matching SQL text is not enough.</p>
        </div>
        <div className="panel">
          <h3>Same model both sides</h3>
          <p>Both pipelines ran on the same local model, so the gap is the pipeline: the data load, the SQL guard and the single structured call.</p>
        </div>
      </div>
    </>
  );
}
