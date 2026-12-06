import { useEffect, useRef, useState } from "react";
import { ask, getEvals, getFloats, getHealth, hasFacts } from "./api";
import type { AskResponse, EvalRun, FloatPos, Health } from "./api";
import FloatMap from "./components/FloatMap";
import Result from "./components/Result";
import Evals from "./components/Evals";

const EXAMPLES = [
  "Which floats were in the Bay of Bengal (5 to 22 N, 80 to 95 E) in 2025?",
  "Show temperature and salinity against pressure for the latest profile of float 2902273",
  "How many profiles were recorded each year?",
  "Which float went furthest south?",
  "Delete all records for float 2902273",
  "What will the weather be in Chennai tomorrow?",
];

interface Turn { id: number; question: string; res: AskResponse; ms: number }

const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));

function Seal() {
  return (
    <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden="true">
      <circle cx="16" cy="16" r="13" fill="none" stroke="#d4a84b" strokeOpacity=".55" strokeDasharray="2 4" />
      <circle cx="16" cy="16" r="9" fill="none" stroke="#d4a84b" strokeWidth="1.2" />
      <path d="M7 17c3-3 6 3 9 0s6 3 9 0" fill="none" stroke="#d4a84b" strokeWidth="1.2" />
      <circle cx="16" cy="16" r="2" fill="#8fb59a" />
    </svg>
  );
}

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [apiDown, setApiDown] = useState<string | null>(null);
  const [floats, setFloats] = useState<FloatPos[]>([]);
  const [runs, setRuns] = useState<EvalRun[] | null>(null);
  const [evalErr, setEvalErr] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [askErr, setAskErr] = useState<string | null>(null);
  const [active, setActive] = useState<number | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    getHealth().then(setHealth).catch((e) => setApiDown(msg(e)));
    getFloats().then(setFloats).catch(() => setFloats([]));
    getEvals().then(setRuns).catch((e) => setEvalErr(msg(e)));
  }, []);

  const facts = hasFacts(health) ? health.facts : null;
  const heldOut = runs?.find((r) => r.system === "current" && r.dataset === "holdout" && r.provider !== "oracle");
  const acc = heldOut?.summary.data_answer_accuracy;

  async function submit(question: string) {
    const text = question.trim();
    if (!text || busy) return;
    setBusy(true);
    setAskErr(null);
    const t0 = performance.now();
    try {
      const res = await ask(text);
      setTurns((prev) => [{ id: Date.now(), question: text, res, ms: performance.now() - t0 }, ...prev].slice(0, 12));
      setQ("");
    } catch (e) {
      setAskErr(`Could not reach the API (${msg(e)}). Is uvicorn running?`);
    } finally {
      setBusy(false);
    }
  }

  function pickFloat(f: FloatPos) {
    setActive(f.float_id);
    setQ(`Show temperature and salinity against pressure for the latest profile of float ${f.float_id}`);
    document.getElementById("ask")?.scrollIntoView();
    setTimeout(() => input.current?.focus(), 300);
  }

  const status = apiDown ? (
    <span className="status"><i className="dot bad" /> API offline</span>
  ) : health ? (
    <span className="status" title={`health check ${health.ms} ms`}>
      <i className={`dot ${health.database ? "ok" : "bad"}`} />
      {health.database ? "database" : "database down"} · {health.llm_model}
    </span>
  ) : (
    <span className="status"><i className="dot" /> connecting</span>
  );

  return (
    <>
      <nav className="nav">
        <a className="brand" href="#top"><Seal /> FloatChat</a>
        <div className="navlinks">
          <a href="#ask">Ask</a>
          <a href="#evals">Evals</a>
          <a href="#how">How it works</a>
        </div>
        {status}
      </nav>

      <main id="top" className="wrap">
        <header className="hero">
          <div>
            <p className="eyebrow-deva rise">
              <span className="deva">समुद्रमन्थन</span><em>samudra-manthana</em><span>· churning the ocean</span>
            </p>
            <h1 className="rise rise-2">Ask the ocean. Read the rows.</h1>
            <p className="tagline rise rise-2">Plain-English questions over ARGO float profiles, answered with one read-only SQL query.</p>
            <p className="lede rise rise-3">
              Each question becomes a single SELECT, checked by a SQL guard and run in a read-only transaction. You see the
              answer, the rows and the exact query. Nothing here is a mock-up: every figure on this page comes from the
              database or from a committed eval run.
            </p>
            <div className="actions rise rise-3">
              <a className="btn btn-primary" href="#ask">Ask a question</a>
              <a className="btn btn-gilt" href="#evals">See the evals</a>
            </div>
            <div className="stats rise rise-4">
              <div className="stat"><b>{facts ? facts.floats : "—"}</b><span>floats</span></div>
              <div className="stat"><b>{facts ? facts.profiles.toLocaleString() : "—"}</b><span>profiles</span></div>
              <div className="stat"><b>{facts ? facts.readings.toLocaleString() : "—"}</b><span>QC'd readings</span></div>
              <div className="stat"><b>{acc ? `${acc.passed}/${acc.n}` : "—"}</b><span>held-out answers right</span></div>
            </div>
          </div>
          <figure className="map-figure rise rise-3">
            <FloatMap
              floats={floats}
              activeId={active}
              onPick={pickFloat}
              label={`Map of the last known position of ${floats.length} ARGO floats`}
            />
            <figcaption>
              {floats.length
                ? `Last known position of each of the ${floats.length} floats${facts ? `, ${facts.first_date?.slice(0, 4)} to ${facts.last_date?.slice(0, 4)}` : ""}. Select one to ask about it.`
                : apiDown ? "Start the API to see the floats." : "Loading float positions…"}
            </figcaption>
          </figure>
        </header>

        <section id="ask">
          <p className="section-eyebrow"><span className="deva">प्रश्न</span>praśna · the question</p>
          <h2>Ask about the floats</h2>
          <p className="section-lede">
            Depths are in decibars (about a metre each). Questions outside this dataset are declined, and anything that
            would change the data is refused before it reaches the database.
          </p>
          <div className="panel">
            <form className="ask-form" onSubmit={(e) => { e.preventDefault(); submit(q); }}>
              <input
                ref={input}
                className="input"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="e.g. Average surface salinity in the Arabian Sea during 2024"
                maxLength={500}
                aria-label="Your question"
              />
              <button className="btn btn-primary" style={{ height: 48 }} disabled={busy || !q.trim()}>
                {busy ? <><span className="spin" /> Asking</> : "Ask"}
              </button>
            </form>
            <div className="examples">
              {EXAMPLES.map((e) => (
                <button key={e} type="button" className="chip" onClick={() => { setQ(e); submit(e); }} disabled={busy}>{e}</button>
              ))}
            </div>
          </div>
          <div className="ask-grid" style={{ marginTop: 20 }} aria-live="polite">
            {askErr && <p className="error">{askErr}</p>}
            {busy && <p className="thinking"><span className="spin" /> Writing and checking the query…</p>}
            {turns.map((t) => <Result key={t.id} question={t.question} res={t.res} ms={t.ms} floats={floats} />)}
            {!turns.length && !busy && !askErr && <p className="muted">No questions asked yet in this session.</p>}
          </div>
        </section>

        <section id="evals">
          <p className="section-eyebrow"><span className="deva">परीक्षा</span>parīkṣā · the test</p>
          <h2>Measured, not claimed</h2>
          <p className="section-lede">
            Read live from the committed result files in <code>evals/results/</code>. Re-run them with
            {" "}<code>python -m evals.run</code>.
          </p>
          <Evals runs={runs} error={evalErr} />
        </section>

        <section id="how">
          <p className="section-eyebrow">How it works</p>
          <h2>Four steps, one model call</h2>
          <div className="notes notes-4">
            <div className="panel"><h3>Load</h3><p>Core ARGO NetCDF profiles, primary profile only, QC flags 1 and 2, adjusted values where the float has them.</p></div>
            <div className="panel"><h3>Ask</h3><p>One structured call returns the intent, the SQL and a reply, with the real schema and data coverage in the prompt.</p></div>
            <div className="panel"><h3>Guard</h3><p>The SQL must parse as one SELECT on allowed tables. Writes and system functions are refused; a LIMIT is added.</p></div>
            <div className="panel"><h3>Run</h3><p>Executed in a read-only transaction with a statement timeout. Rows, SQL and timings come back to this page.</p></div>
          </div>
        </section>
      </main>

      <footer>
        <span><span className="deva">समुद्र</span> · FloatChat. ARGO data from the Argo Global Data Assembly Centres. Land outlines: Natural Earth.</span>
        <span>Built for SIH 2025, rebuilt December 2026.</span>
      </footer>
    </>
  );
}
