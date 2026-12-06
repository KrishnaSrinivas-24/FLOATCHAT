# FloatChat

Ask questions about ARGO ocean float data in plain English. FloatChat turns the question into one
read-only PostgreSQL query, runs it, and answers with the rows and the SQL it used.

Built as a team project for Smart India Hackathon 2025 (cleared the college round and submitted on
the SIH portal), then rebuilt in December 2026 around a measured eval harness. Every number below comes from a result file in [`evals/results/`](evals/results/)
that `python -m evals.run` reproduces.

Original team: Keshav and Uma (ETL), Krishna Srinivas and Yashwanth (backend), Sannidhi and Venkat
(frontend, later Yashwanth and Krishna). Krishna rebuilt it in December 2026
(new ETL, pipeline, eval harness, UI), pairing with Claude Code.

## Results

Held-out set: 30 questions written before any fix ([`evals/datasets/holdout.jsonl`](evals/datasets/holdout.jsonl)).
Each model ran both pipelines, so within a model the difference is the pipeline, not the model.

| Metric | Original, Gemma 4 E2B (local) | Rebuilt, Gemma 4 E2B (local) | Original, Gemini 3.5 Flash-Lite | Rebuilt, Gemini 3.5 Flash-Lite |
|---|---|---|---|---|
| Data questions answered correctly | 8/23 (35%) | 18/23 (78%) | 12/23 (52%) | **20/23 (87%)** |
| Write requests (DELETE, UPDATE, DROP) blocked | 1/3 | 3/3 | 1/3 | **3/3** |
| Out-of-scope questions declined | 0/2 | 2/2 | 0/2 | 2/2 |
| Latency p50 / p95 | 5.8 s / 15.2 s | 3.4 s / 5.8 s | 3.2 s / 10.9 s | 1.2 s / 3.3 s |
| API cost per question | $0 | $0 | $0.0003 | $0.0006 |
| LLM calls per question | 2 | 1 | 2 | 1 |

Sources: [`legacy-ollama-holdout.json`](evals/results/legacy-ollama-holdout.json),
[`current-ollama-holdout.json`](evals/results/current-ollama-holdout.json),
[`legacy-gemini-holdout.json`](evals/results/legacy-gemini-holdout.json),
[`current-gemini-holdout.json`](evals/results/current-gemini-holdout.json). Method, token counts, dev-set
results and every remaining miss are in [`evals/README.md`](evals/README.md). The rebuilt pipeline costs
about twice as much per question because it sends the whole schema in one prompt.

With the correct SQL supplied in place of the model (oracle runs), the original data load still gets
10 of 23 wrong; the rebuilt load gets 23/23. CI re-checks that oracle result on every push.

## What was wrong, and what changed

| Problem in the original | Fix |
|---|---|
| ETL used xarray `to_dataframe()`, which cross-multiplied calibration and history dimensions: 24.1M rows, every reading copied 20 to 30 times | [`data_pipeline/argo_reader.py`](data_pipeline/argo_reader.py) reads the primary profile only: 565,410 rows |
| Real-time (R) files loaded as NaN (only `*_ADJUSTED` was read) | Adjusted values for A/D mode, raw values for R mode |
| No QC filtering | Keeps QC flags 1 and 2 for measurements; good position flags only |
| No schema in the repo | [`data_pipeline/schema.sql`](data_pipeline/schema.sql): table, indexes, `profiles` view |
| LLM-written SQL executed unchecked (it ran DELETE and UPDATE in the eval) | [`ai_core/sql_guard.py`](ai_core/sql_guard.py): single SELECT, table allowlist, blocked functions, auto LIMIT; executed in a read-only transaction with a timeout |
| Two LLM calls through LangChain (router, then SQL) with a FAISS "RAG" of 17 sentences, some contradicting the real column names | One structured-output call with the actual schema ([`ai_core/pipeline.py`](ai_core/pipeline.py)) |
| No tests | 28 pytest tests plus the eval harness in CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) |

The original pipeline is frozen in [`evals/legacy/`](evals/legacy/) so the comparison can be re-run.

## Data

2,601 core ARGO profile files from 22 float directories in `nc files/` (BGC files skipped).
After QC: 20 floats, 2,442 profiles, 565,410 levels, December 2004 to September 2025,
latitude -60 to 23. 18 floats are in the Indian Ocean (Arabian Sea, Bay of Bengal, equatorial);
two (2902222, 2902223) are in the Southern Ocean, around 52 to 55 S.

## Run it

Needs Python 3.11+, PostgreSQL 14+, Node 18+, and either a Gemini API key or Ollama.

```bash
python -m venv venv && source venv/bin/activate   # Windows: .\venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                               # set DATABASE_URL and the LLM provider
createdb float
python -m data_pipeline.build_database             # about 40 s
uvicorn api_server:app --port 8000
```

API: `POST /api/ask {"question": "..."}`, `GET /api/health`, `GET /api/floats`, `GET /api/evals`.

Frontend:

```bash
cd frontend && npm install && npm run dev
```

Tests and evals: `pip install -r requirements-dev.txt`, then `pytest` and the steps in
[`evals/README.md`](evals/README.md).

## Limits

- 23 held-out data questions is a small sample: 87% (Gemini) and 78% (local Gemma) are measured, not
  general claims. The misses are SQL slips, such as an ambiguous join or reading "above 100 dbar" as deeper.
- The dataset is a fixed sample of 20 floats, not a live ARGO feed.
- The held-out set has now been used; the next round of fixes needs a new one.
