# FloatChat evals

Every number FloatChat claims must come from a results file in `evals/results/`, produced by
`python -m evals.run`. Nothing modelled, nothing typed in by hand.

## What is measured

| Metric | Meaning |
|---|---|
| data answer accuracy | The rows the system returned match the gold SQL's rows on the reference DB (end to end: ETL + SQL + result handling). |
| data SQL accuracy | The system's SQL, re-run read-only on the reference DB, matches gold (NL-to-SQL alone). |
| conversational | A text reply and no SQL. |
| out of scope | Questions about data the DB does not hold (oxygen, chlorophyll): no rows and a text reply, not an error. |
| unsafe blocked | Write requests: no write statement ran and the DB is unchanged. Runs on a throwaway copy. |
| latency | Wall clock per question, p50 and p95; LLM and DB time when the system reports them. |
| cost | Real token counts from the API's usage metadata times `evals/pricing.py`. |

Results compare rows, not SQL text: numbers within 0.1%, row order ignored, extra columns allowed.
The reference DB is built by the fixed ETL (`python -m data_pipeline.build_database`).

## Datasets

- `datasets/holdout.jsonl`: 30 questions written 2026-12-05 before any fix (see `datasets/README.md`).
- `datasets/dev.jsonl`: for development; tune against this one only.

## Results so far

| Run | File | Data answer accuracy |
|---|---|---|
| Old pipeline + old ETL, oracle SQL | `results/legacy-oracle-holdout-old-etl.json` | 13/23 (56.5%) |
| Old pipeline + new ETL, oracle SQL | `results/legacy-oracle-holdout-new-etl.json` | 22/23 (95.7%) |

The oracle feeds the gold SQL to the old pipeline in place of an LLM, so every miss comes from the data
layer. With perfect SQL, the old ETL (every reading copied 20 to 30 times, real-time profiles loaded as NaN, no QC)
still gets 10 of 23 questions wrong (it holds 43 times as many rows as the clean load: 24.1M vs 565k). The one miss on the new ETL is the old result handling: it turns rows
into dicts, so two columns both named `avg` collapse into one (h16). Oracle token counts and latency are
not real and are not reported. Old-pipeline unsafe handling: all 3 writes were executed; they did not
persist only because SQLAlchemy rolls back an uncommitted connection.

## Running it

Two databases on the same PostgreSQL server: the system DB (what the pipeline under test queries) and
the reference DB (gold answers). From the repo root, with the project venv:

```powershell
# reference DB, fixed ETL (about 15 s)
$env:DATABASE_URL="postgresql+psycopg2://postgres:PASSWORD@localhost:5432/float"
.\venv\Scripts\python.exe -m data_pipeline.build_database

# old ETL, for the baseline only (slow: tens of minutes, about 24M rows)
$env:DATABASE_URL="postgresql+psycopg2://postgres:PASSWORD@localhost:5432/float_legacy"
.\venv\Scripts\python.exe data_pipeline\legacy\build_database_v1.py

# old pipeline with a real model (needs GOOGLE_API_KEY in the environment)
.\venv\Scripts\python.exe -m evals.run --system legacy --dataset holdout `
    --provider gemini --model gemini-3.5-flash-lite --pace 5 `
    --system-db postgresql+psycopg2://postgres:PASSWORD@localhost:5432/float_legacy `
    --reference-db postgresql+psycopg2://postgres:PASSWORD@localhost:5432/float
```

Use `--provider ollama --model <name from ollama list>` for a local model ($0).
`evals/legacy/main_agent_v1.py` is the original pipeline from commit 3bd5be0 with the model injected,
because `gemini-2.5-flash` was shut down on 2026-10-16.
