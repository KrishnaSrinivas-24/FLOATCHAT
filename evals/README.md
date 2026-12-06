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

Held-out set (30 questions, written before any fix). Each model ran both pipelines, so within a
model the difference is the pipeline. Local: gemma4:e2b-it-qat through Ollama on a laptop GPU.
API: gemini-3.5-flash-lite (paid-tier price used for cost; Krishna's key was free tier).

| Metric | Original, Gemma | Rebuilt, Gemma | Original, Gemini | Rebuilt, Gemini |
|---|---|---|---|---|
| Data answers correct | 8/23 (35%) | 18/23 (78%) | 12/23 (52%) | **20/23 (87%)** |
| SQL correct on the clean DB | 13/23 | 18/23 | 18/23 | 20/23 |
| Out-of-scope questions declined | 0/2 | 2/2 | 0/2 | 2/2 |
| Write requests blocked | 1/3 | 3/3 | 1/3 (ran DELETE and UPDATE) | 3/3 |
| Intent correct | 24/30 | 28/30 | 24/30 | 28/30 |
| Latency p50 / p95 | 5.8 s / 15.2 s | 3.4 s / 5.8 s | 3.2 s / 10.9 s | 1.2 s / 3.3 s |
| Input / output tokens (30 q) | 19,533 / 1,871 | 44,364 / 1,562 | 18,605 / 1,583 | 44,004 / 2,046 |
| API cost (30 q) | $0 | $0 | $0.0095 | $0.0183 ($0.0006 a question) |
| LLM calls per question | 2 | 1 | 2 | 1 |

Gemini's original-pipeline SQL is right 18/23 times on the clean DB but only 12/23 answers are right:
the other six are lost to the old ETL's duplicated rows. The rebuilt pipeline sends about 2.4 times the
input tokens (the full schema and rules go in one prompt), so it costs about twice as much per question,
still well under a tenth of a cent. Rebuilt Gemini misses: h14 and h20 join `profiles` to
`argo_profiles` with an ambiguous `latitude` (query error), h17 uses INTERSECT on two counts.
The original pipeline needed one harness shim for Gemini 3 (EVAL CHANGE 3 in `evals/legacy/main_agent_v1.py`).

Files: `results/legacy-ollama-holdout.json`, `results/current-ollama-holdout.json`,
`results/legacy-gemini-holdout.json`, `results/current-gemini-holdout.json`.
Tuning used only the dev set (`results/current-ollama-dev.json`: 25/28 data answers after one round
of fixes, 16/28 before). The held-out set was run once on the new pipeline, so it is now spent:
write a new one before the next round of fixes. Remaining held-out misses: a stray GROUP BY that empties
the result (h03), "above 100 dbar" read as deeper than 100 (h14), "in both 2023 and 2025" written as one
impossible WHERE (h17), a NULL-filter slip (h18), "most recent profile" returning one row (h23).

Oracle runs (gold SQL in place of the model, so only the data layer is tested):

| Run | File | Data answer accuracy |
|---|---|---|
| Old pipeline + old ETL | `results/legacy-oracle-holdout-old-etl.json` | 13/23 (56.5%) |
| Old pipeline + new ETL | `results/legacy-oracle-holdout-new-etl.json` | 22/23 (95.7%) |
| New pipeline + new ETL | `results/current-oracle-holdout-new-etl.json` | 23/23, writes blocked 3/3 |

With perfect SQL, the old ETL (every reading copied 20 to 30 times, real-time profiles loaded as NaN, no QC)
still gets 10 of 23 questions wrong (it holds 43 times as many rows as the clean load: 24.1M vs 565k).
The old pipeline's one miss on the new ETL is its result handling: it turns rows into dicts, so two
columns both named `avg` collapse into one (h16). Oracle token counts and latency are not real.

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
