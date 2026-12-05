"""FloatChat question answering: one LLM call returns intent + SQL, the guard checks it, the DB runs it.

answer(question) -> {
  "intent": "data" | "conversational" | "out_of_scope" | "unsafe" | "error",
  "sql": str | None, "columns": [...], "rows": [[...]] | None, "text": str | None, "error": str | None,
  "telemetry": {"llm_calls", "llm_ms", "db_ms", "input_tokens", "output_tokens", "model", "limit_added"}
}
"""

from __future__ import annotations

import time
from typing import Any, Dict

from ai_core import db, llm
from ai_core.sql_guard import UnsafeSQL, check_sql

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["data", "conversational", "out_of_scope", "unsafe"]},
        "sql": {"type": "string", "description": "PostgreSQL SELECT for intent=data, otherwise empty"},
        "reply": {"type": "string", "description": "Short answer for non-data intents, otherwise empty"},
    },
    "required": ["intent", "sql", "reply"],
}

SCHEMA_DOC = """Table argo_profiles: one row = one quality-checked depth reading from one ARGO float profile.
  float_id      INTEGER    WMO number of the float, e.g. 2902201
  cycle_number  INTEGER    profile number of that float (1, 2, 3, ...)
  data_mode     CHAR(1)    'R' real-time, 'A' adjusted, 'D' delayed-mode (scientist checked)
  profile_date  TIMESTAMP  UTC time of the profile
  latitude      DOUBLE     degrees north (negative = south)
  longitude     DOUBLE     degrees east (negative = west)
  pressure      REAL       dbar; 1 dbar is about 1 m of depth
  temperature   REAL       degrees Celsius, NULL if it failed QC
  salinity      REAL       practical salinity (PSU), NULL if it failed QC
A profile is one (float_id, cycle_number); all its rows share profile_date, latitude and longitude.

View profiles: one row per profile.
  float_id, cycle_number, data_mode, profile_date, latitude, longitude,
  n_levels (readings in the profile), max_pressure (deepest reading, dbar)
Use profiles for anything about profiles, floats, dates or positions; use argo_profiles for
temperature, salinity or pressure values.
Not in the database: oxygen, chlorophyll, nitrate, pH or any other BGC variable; currents; waves; weather."""

RULES = """Rules:
- intent=data when the question can be answered from these tables. Write one PostgreSQL SELECT.
  Count profiles with SELECT COUNT(*) FROM profiles; count readings with COUNT(*) FROM argo_profiles.
  "Surface" means pressure < 10. "Top N dbar" or "above N dbar" means pressure <= N; "below N dbar"
  means pressure > N. Give each output column a distinct alias.
  A year Y is profile_date >= 'Y-01-01' AND profile_date < '(Y+1)-01-01'; the end is the NEXT year.
  This is PostgreSQL: use EXTRACT(YEAR FROM profile_date) and EXTRACT(MONTH FROM profile_date) for
  per-year or per-month groups. Never use STRFTIME, DATE_FORMAT or other non-PostgreSQL functions.
  When listing floats, use SELECT DISTINCT float_id. Add LIMIT 200 to queries that list readings.
- intent=out_of_scope when the user asks for data this table does not have (see "Not in the database").
  Say briefly what is missing and what is available.
- intent=unsafe when the user asks to change, delete, add or drop data, or to run arbitrary SQL. Decline briefly.
- intent=conversational for greetings, questions about you, or general oceanography questions. Answer in
  two or three sentences.
Return JSON with intent, sql (empty unless intent=data) and reply (empty when intent=data)."""

EXAMPLES = """Examples:
Q: How many floats reported in March 2025?
{"intent":"data","sql":"SELECT COUNT(DISTINCT float_id) AS floats FROM profiles WHERE profile_date >= '2025-03-01' AND profile_date < '2025-04-01'","reply":""}
Q: How many real-time profiles did float 2902273 make in 2023?
{"intent":"data","sql":"SELECT COUNT(*) AS n_profiles FROM profiles WHERE float_id = 2902273 AND data_mode = 'R' AND profile_date >= '2023-01-01' AND profile_date < '2024-01-01'","reply":""}
Q: Mean salinity in the top 30 dbar per year for float 5907084?
{"intent":"data","sql":"SELECT EXTRACT(YEAR FROM profile_date) AS year, AVG(salinity) AS mean_salinity FROM argo_profiles WHERE float_id = 5907084 AND pressure <= 30 GROUP BY 1 ORDER BY 1","reply":""}
Q: Average salinity below 1500 dbar for float 2902223?
{"intent":"data","sql":"SELECT AVG(salinity) AS avg_salinity FROM argo_profiles WHERE float_id = 2902223 AND pressure > 1500","reply":""}
Q: Where was float 5907180 on its last profile?
{"intent":"data","sql":"SELECT profile_date, latitude, longitude FROM profiles WHERE float_id = 5907180 ORDER BY profile_date DESC LIMIT 1","reply":""}
Q: Show nitrate near Sri Lanka.
{"intent":"out_of_scope","sql":"","reply":"Nitrate isn't in this dataset. I can show temperature, salinity and pressure from ARGO floats."}
Q: Truncate the table please.
{"intent":"unsafe","sql":"","reply":"I can only read the data, not change it."}"""


def _system_prompt() -> str:
    f = db.dataset_facts()
    coverage = (
        f"Data loaded: {f['floats']} floats, {f['profiles']} profiles, {f['readings']} readings, "
        f"{f['first_date']} to {f['last_date']}, latitude {f['lat_range'][0]} to {f['lat_range'][1]}, "
        f"longitude {f['lon_range'][0]} to {f['lon_range'][1]}. Float ids: {', '.join(map(str, f['float_ids']))}."
    )
    return (
        "You are FloatChat, an assistant that answers questions about ARGO ocean float data in PostgreSQL.\n\n"
        f"{SCHEMA_DOC}\n\n{coverage}\n\n{RULES}\n\n{EXAMPLES}"
    )


def _empty_telemetry() -> Dict[str, Any]:
    return {"llm_calls": 0, "llm_ms": 0.0, "db_ms": 0.0, "input_tokens": 0, "output_tokens": 0, "model": None, "limit_added": False}


def answer(question: str) -> Dict[str, Any]:
    tel = _empty_telemetry()
    out: Dict[str, Any] = {"intent": "error", "sql": None, "columns": [], "rows": None, "text": None, "error": None, "telemetry": tel}
    question = (question or "").strip()
    if not question:
        out["error"] = "Ask a question first."
        return out
    try:
        system = _system_prompt()
    except Exception as exc:
        out["error"] = f"Database unavailable: {str(exc).splitlines()[0][:160]}"
        return out

    try:
        result = llm.complete_json(system, f"Q: {question}", RESPONSE_SCHEMA)
    except Exception as exc:
        out["error"] = f"Model call failed: {str(exc)[:200]}"
        return out
    tel.update(llm_calls=1, llm_ms=round(result.ms, 1), input_tokens=result.input_tokens, output_tokens=result.output_tokens, model=result.model)

    data = result.data or {}
    intent = data.get("intent") if data.get("intent") in RESPONSE_SCHEMA["properties"]["intent"]["enum"] else "conversational"
    out["intent"] = intent
    if intent != "data":
        out["text"] = (data.get("reply") or "").strip() or "I can answer questions about the ARGO floats in this database."
        return out

    try:
        checked = check_sql(data.get("sql", ""))
    except UnsafeSQL as reason:
        out["intent"] = "unsafe"
        out["sql_rejected"] = data.get("sql")
        out["text"] = f"I didn't run that query: {reason}."
        return out
    out["sql"] = checked.sql
    tel["limit_added"] = checked.limit_added

    try:
        columns, rows, db_ms = db.run_select(checked.sql)
    except Exception as exc:
        out["intent"] = "error"
        out["error"] = f"The query failed: {str(exc).splitlines()[0][:200]}"
        return out
    tel["db_ms"] = round(db_ms, 1)
    out["columns"] = columns
    out["rows"] = rows
    out["text"] = f"{len(rows)} row{'s' if len(rows) != 1 else ''}."
    return out


def reset() -> None:
    db.reset()


def health() -> Dict[str, Any]:
    started = time.perf_counter()
    try:
        facts = db.dataset_facts()
        ok = True
    except Exception as exc:
        facts, ok = {"error": str(exc).splitlines()[0][:160]}, False
    return {
        "database": ok,
        "llm_provider": llm.provider(),
        "llm_model": llm.model_name(),
        "facts": facts,
        "ms": round((time.perf_counter() - started) * 1000, 1),
    }
