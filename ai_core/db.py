"""Read-only query execution and live dataset facts."""

from __future__ import annotations

import os
import time
from functools import lru_cache
from typing import Any, Dict, List, Tuple

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from data_pipeline.db_config import database_url

_engine: Engine | None = None


def engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_engine(database_url(), pool_pre_ping=True)
    return _engine


def reset() -> None:
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None
    dataset_facts.cache_clear()


def run_select(sql: str) -> Tuple[List[str], List[tuple], float]:
    """Run one already-checked SELECT in a READ ONLY transaction with a statement timeout."""
    timeout_ms = int(os.getenv("SQL_TIMEOUT_MS", "8000"))
    started = time.perf_counter()
    with engine().connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text(f"SET LOCAL statement_timeout = {timeout_ms}"))
            result = conn.execute(text(sql))
            columns = list(result.keys())
            rows = [tuple(r) for r in result]
    return columns, rows, (time.perf_counter() - started) * 1000


@lru_cache(maxsize=1)
def dataset_facts() -> Dict[str, Any]:
    """Real coverage of the loaded data, used in the prompt and shown in the UI."""
    _, rows, _ = run_select(
        "SELECT COUNT(*), COUNT(DISTINCT float_id), COUNT(DISTINCT (float_id, cycle_number)), "
        "MIN(profile_date), MAX(profile_date), MIN(latitude), MAX(latitude), MIN(longitude), MAX(longitude), "
        "MAX(pressure) FROM argo_profiles"
    )
    n, floats, profiles, d0, d1, lat0, lat1, lon0, lon1, pmax = rows[0]
    _, ids, _ = run_select("SELECT DISTINCT float_id FROM argo_profiles ORDER BY 1")
    return {
        "readings": n,
        "floats": floats,
        "profiles": profiles,
        "first_date": d0.date().isoformat() if d0 else None,
        "last_date": d1.date().isoformat() if d1 else None,
        "lat_range": [round(lat0, 2), round(lat1, 2)] if lat0 is not None else None,
        "lon_range": [round(lon0, 2), round(lon1, 2)] if lon0 is not None else None,
        "max_pressure": round(float(pmax), 1) if pmax is not None else None,
        "float_ids": [r[0] for r in ids],
    }
