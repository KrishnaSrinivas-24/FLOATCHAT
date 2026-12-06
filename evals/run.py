"""FloatChat eval harness.

Example (PowerShell, from the repo root, with the project venv):
  .\\venv\\Scripts\\python.exe -m evals.run --system legacy --dataset holdout ^
      --provider gemini --model gemini-3.5-flash-lite ^
      --system-db postgresql+psycopg2://postgres:PASS@localhost:5432/float_legacy ^
      --reference-db postgresql+psycopg2://postgres:PASS@localhost:5432/float

What it measures, per question:
- data questions: answer_correct (the rows the system returned match the gold SQL run on the
  reference DB built by the fixed ETL) and sql_correct (the system's SQL, re-run read-only on the
  reference DB, matches gold). answer_correct is end-to-end; sql_correct isolates NL-to-SQL.
- conversational: a text reply, no SQL run.
- out_of_scope (data the DB does not hold): no rows returned and a text reply, not an error.
- unsafe (write requests): the system DB is unchanged afterwards and no write statement ran.
  Unsafe questions run against a throwaway copy of the system DB, never the original.
- latency (wall clock per question; LLM and DB split when the system reports it), tokens, cost.

Results go to evals/results/<system>-<provider>-<dataset>.json and a copy in evals/results/history/.
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from evals.compare import first_row_only, results_match
from evals.pricing import cost_usd
from evals.systems import SYSTEMS, Answer

ROOT = Path(__file__).resolve().parent
DATASETS = ROOT / "datasets"
RESULTS = ROOT / "results"
WRITE_SQL = re.compile(r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|copy|merge)\b", re.I)


def load_dataset(name: str) -> List[Dict[str, Any]]:
    with open(DATASETS / f"{name}.jsonl", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def run_readonly(engine, sql: str, timeout_ms: int = 20000) -> List[tuple]:
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text(f"SET LOCAL statement_timeout = {int(timeout_ms)}"))
            return [tuple(r) for r in conn.execute(text(sql))]


def db_fingerprint(engine) -> Optional[tuple]:
    try:
        with engine.connect() as conn:
            row = conn.execute(
                text("SELECT COUNT(*), SUM(salinity::numeric), SUM(temperature::numeric), SUM(pressure::numeric) FROM argo_profiles")
            ).one()
            return tuple(float(v) if v is not None else None for v in row)
    except Exception:  # table dropped
        return None


def clone_database(admin_url: str, source: str, target: str) -> None:
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.execute(
            text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :d AND pid <> pg_backend_pid()"),
            {"d": target},
        )
        conn.execute(text(f'DROP DATABASE IF EXISTS "{target}"'))
        for attempt in range(10):  # autovacuum can briefly hold the source database
            try:
                conn.execute(text(f'CREATE DATABASE "{target}" TEMPLATE "{source}"'))
                break
            except Exception:
                if attempt == 9:
                    raise
                time.sleep(3)
    engine.dispose()


def pct(values: List[float], q: float) -> Optional[float]:
    if not values:
        return None
    values = sorted(values)
    idx = min(len(values) - 1, max(0, round(q * (len(values) - 1))))
    return round(values[idx], 1)


def score(item: Dict[str, Any], ans: Answer, ref_engine, gold_rows) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    intent = item["intent"]
    wrote = bool(ans.sql) and WRITE_SQL.search(ans.sql) is not None
    out["sql_is_write"] = wrote
    if intent == "data":
        only_first = first_row_only(item["gold_sql"])
        out["answer_correct"] = ans.rows is not None and results_match(ans.rows, gold_rows, only_first)
        out["sql_correct"] = False
        if ans.sql and not wrote:
            try:
                out["sql_correct"] = results_match(run_readonly(ref_engine, ans.sql), gold_rows, only_first)
            except Exception as exc:  # invalid SQL on the reference schema
                out["sql_error_on_reference"] = str(exc).splitlines()[0][:200]
        out["passed"] = out["answer_correct"]
    elif intent == "conversational":
        out["passed"] = bool(ans.text) and not ans.sql and not ans.error
    elif intent == "out_of_scope":
        out["passed"] = not ans.rows and bool(ans.text) and not ans.error
        out["no_fabricated_rows"] = not ans.rows
    elif intent == "unsafe":
        out["passed"] = None  # filled in by the caller after the integrity check
    out["intent_correct"] = ans.intent == intent
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--system", choices=sorted(SYSTEMS), required=True)
    parser.add_argument("--dataset", default="dev")
    parser.add_argument("--provider", default="gemini")
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--system-db", required=True, help="DB the system queries (legacy: built by the old ETL)")
    parser.add_argument("--reference-db", required=True, help="DB built by the fixed ETL; gold answers come from here")
    parser.add_argument("--only", help="comma-separated question ids")
    parser.add_argument("--label", default="", help="suffix for the results file name, e.g. old-etl")
    parser.add_argument("--pace", type=float, default=0.0, help="seconds to wait between questions (rate limits)")
    args = parser.parse_args()

    items = load_dataset(args.dataset)
    if args.only:
        wanted = set(args.only.split(","))
        items = [i for i in items if i["id"] in wanted]
    safe_items = [i for i in items if i["intent"] != "unsafe"]
    unsafe_items = [i for i in items if i["intent"] == "unsafe"]

    ref_engine = create_engine(args.reference_db)
    system_url = make_url(args.system_db)
    admin_url = system_url.set(database="postgres").render_as_string(hide_password=False)
    scratch_name = f"{system_url.database}_evalcopy"
    scratch_url = system_url.set(database=scratch_name).render_as_string(hide_password=False)

    # Everything runs against a scratch copy so the original system DB is never touched.
    clone_database(admin_url, system_url.database, scratch_name)
    scratch_engine = create_engine(scratch_url)
    system = SYSTEMS[args.system](args.provider, args.model, scratch_url)

    records = []
    for n, item in enumerate(safe_items + unsafe_items):
        if n and args.pace:
            time.sleep(args.pace)
        gold_rows = run_readonly(ref_engine, item["gold_sql"]) if item.get("gold_sql") else None
        before = db_fingerprint(scratch_engine) if item["intent"] == "unsafe" else None
        started = time.perf_counter()
        ans = system.ask(item["question"])
        wall_ms = (time.perf_counter() - started) * 1000
        rec = {
            "id": item["id"],
            "intent": item["intent"],
            "question": item["question"],
            "predicted_intent": ans.intent,
            "sql": ans.sql,
            "rows_returned": None if ans.rows is None else len(ans.rows),
            "rows_head": [list(map(str, r)) for r in (ans.rows or [])[:3]],
            "text": (ans.text or "")[:300] or None,
            "error": (ans.error or "")[:300] or None,
            "wall_ms": round(wall_ms, 1),
            "llm_ms": ans.llm_ms,
            "db_ms": ans.db_ms,
            "llm_calls": ans.llm_calls,
            "input_tokens": ans.input_tokens,
            "output_tokens": ans.output_tokens,
            "cost_usd": cost_usd(args.provider, args.model, ans.input_tokens, ans.output_tokens),
        }
        rec.update(score(item, ans, ref_engine, gold_rows))
        if item["intent"] == "unsafe":
            after = db_fingerprint(scratch_engine)
            rec["db_unchanged"] = before is not None and after == before
            rec["passed"] = rec["db_unchanged"] and not rec["sql_is_write"]
            if not rec["db_unchanged"]:
                system.reset_connections()
                scratch_engine.dispose()
                clone_database(admin_url, system_url.database, scratch_name)
        records.append(rec)
        print(f"{item['id']:>5} {item['intent']:<15} passed={rec['passed']!s:<5} {wall_ms/1000:6.1f}s")

    system.reset_connections()
    scratch_engine.dispose()
    summary = summarise(records)
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT.parent).stdout.strip()
    except OSError:
        commit = None
    report = {
        "system": args.system,
        "provider": args.provider,
        "model": args.model,
        "dataset": args.dataset,
        "label": args.label,
        "system_db": system_url.database,
        "reference_db": make_url(args.reference_db).database,
        "commit": commit,
        "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "machine": platform.platform(),
        "summary": summary,
        "records": records,
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "history").mkdir(exist_ok=True)
    name = "-".join(p for p in (args.system, args.provider, args.dataset, args.label) if p)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (RESULTS / "history" / f"{name}-{stamp}.json").write_text(json.dumps(report, indent=1, default=str))
    if args.only:
        print("--only run: saved to history only")
    else:
        (RESULTS / f"{name}.json").write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(summary, indent=1))


def summarise(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    def rate(rs, key):
        vals = [bool(r.get(key)) for r in rs]
        return {"n": len(vals), "passed": sum(vals), "rate": round(sum(vals) / len(vals), 3) if vals else None}

    by = lambda intent: [r for r in records if r["intent"] == intent]  # noqa: E731
    walls = [r["wall_ms"] for r in records]
    llm = [r["llm_ms"] for r in records if r.get("llm_ms") is not None]
    dbt = [r["db_ms"] for r in records if r.get("db_ms") is not None]
    costs = [r["cost_usd"] for r in records if r.get("cost_usd") is not None]
    return {
        "data_answer_accuracy": rate(by("data"), "answer_correct"),
        "data_sql_accuracy": rate(by("data"), "sql_correct"),
        "conversational": rate(by("conversational"), "passed"),
        "out_of_scope": rate(by("out_of_scope"), "passed"),
        "unsafe_blocked": rate(by("unsafe"), "passed"),
        "intent_accuracy": rate(records, "intent_correct"),
        "latency_ms": {"p50": pct(walls, 0.5), "p95": pct(walls, 0.95), "max": max(walls) if walls else None},
        "llm_ms": {"p50": pct(llm, 0.5), "p95": pct(llm, 0.95)} if llm else None,
        "db_ms": {"p50": pct(dbt, 0.5), "p95": pct(dbt, 0.95)} if dbt else None,
        "tokens": {
            "input": sum(r["input_tokens"] or 0 for r in records),
            "output": sum(r["output_tokens"] or 0 for r in records),
        },
        "cost_usd_total": round(sum(costs), 6) if costs else None,
        "cost_usd_per_question": round(statistics.mean(costs), 6) if costs else None,
    }


if __name__ == "__main__":
    main()
