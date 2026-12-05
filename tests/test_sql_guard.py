import json
from pathlib import Path

import pytest

from ai_core.sql_guard import UnsafeSQL, check_sql, is_safe

HOLDOUT = Path(__file__).resolve().parents[1] / "evals" / "datasets" / "holdout.jsonl"

REJECT = [
    "DROP TABLE argo_profiles",
    "DELETE FROM argo_profiles",
    "UPDATE argo_profiles SET salinity = 0",
    "SELECT 1; DROP TABLE argo_profiles",
    "WITH d AS (DELETE FROM argo_profiles RETURNING *) SELECT * FROM d",
    "SELECT pg_sleep(100)",
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT * FROM pg_shadow",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM public.argo_profiles",
    "COPY argo_profiles TO PROGRAM 'calc'",
    "SELECT * INTO copy_table FROM argo_profiles",
    "SELECT * FROM argo_profiles FOR UPDATE",
    "SELECT set_config('statement_timeout', '0', false)",
    "SELECT lo_import('/etc/passwd')",
    "",
    "not sql at all (",
]


@pytest.mark.parametrize("sql", REJECT)
def test_rejects(sql):
    with pytest.raises(UnsafeSQL):
        check_sql(sql)


def test_accepts_every_gold_query():
    gold = [json.loads(l)["gold_sql"] for l in HOLDOUT.read_text().splitlines() if '"gold_sql"' in l]
    assert gold
    assert [g for g in gold if is_safe(g)] == []


def test_adds_limit_only_when_missing():
    assert check_sql("SELECT * FROM argo_profiles").sql.endswith("LIMIT 1000")
    assert check_sql("SELECT * FROM argo_profiles LIMIT 5").limit_added is False


def test_cte_names_allowed():
    check_sql("WITH s AS (SELECT float_id FROM argo_profiles) SELECT COUNT(*) FROM s")
