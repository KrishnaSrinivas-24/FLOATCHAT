"""FloatChat API: natural-language questions over ARGO float data in PostgreSQL."""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

load_dotenv()

from ai_core import db, pipeline  # noqa: E402  (needs .env loaded first)

app = FastAPI(title="FloatChat API", version="2.0.0")

origins = [o.strip() for o in os.getenv("BACKEND_CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

RESULTS_DIR = Path(__file__).resolve().parent / "evals" / "results"


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


@app.post("/api/ask")
def ask(request: QueryRequest) -> Dict[str, Any]:
    r = pipeline.answer(request.question)
    rows: Any = None
    if r["rows"] is not None:
        rows = [{c: _json_value(v) for c, v in zip(r["columns"], row)} for row in r["rows"]]
    return {
        "intent": r["intent"],
        "sql_query": r["sql"],
        "sql_rejected": r.get("sql_rejected"),
        "result_data": rows if rows is not None else r["text"],
        "columns": r["columns"],
        "text": r["text"],
        "error": r["error"],
        "telemetry": r["telemetry"],
    }


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return pipeline.health()


@app.get("/api/floats")
def floats() -> List[Dict[str, Any]]:
    """Latest position and profile count of every float in the database."""
    _, rows, _ = db.run_select(
        "SELECT DISTINCT ON (float_id) float_id, profile_date, latitude, longitude, "
        "COUNT(*) OVER (PARTITION BY float_id) AS readings FROM argo_profiles ORDER BY float_id, profile_date DESC"
    )
    _, counts, _ = db.run_select(
        "SELECT float_id, COUNT(DISTINCT cycle_number) FROM argo_profiles GROUP BY float_id"
    )
    profiles = dict(counts)
    return [
        {"float_id": f, "last_date": _json_value(d), "lat": lat, "lon": lon, "profiles": profiles.get(f), "readings": n}
        for f, d, lat, lon, n in rows
    ]


@app.get("/api/evals")
def evals() -> List[Dict[str, Any]]:
    """Summaries of the committed eval results (the only numbers the UI may show)."""
    out = []
    for path in sorted(RESULTS_DIR.glob("*.json")):
        report = json.loads(path.read_text())
        out.append({k: report.get(k) for k in ("system", "provider", "model", "dataset", "label", "commit", "started_utc", "summary")} | {"file": f"evals/results/{path.name}"})
    return out


if __name__ == "__main__":
    uvicorn.run(app, host=os.getenv("API_HOST", "127.0.0.1"), port=int(os.getenv("API_PORT", "8000")))
