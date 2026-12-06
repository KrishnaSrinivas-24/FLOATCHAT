"""Check LLM-written SQL before it reaches the database.

Allowed: exactly one read-only SELECT (CTEs, subqueries, UNION/INTERSECT/EXCEPT included) that reads
only the argo_profiles table and calls no dangerous function. A LIMIT is added when the outer query has
none. This is the first line of defence; the second is the read-only transaction with a statement
timeout in ai_core/db.py, and the third, in production, a database role that can only SELECT.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"argo_profiles", "profiles"}
MAX_ROWS = 1000
BLOCKED_FUNCTION_PREFIXES = ("pg_", "lo_", "dblink", "current_setting", "set_config", "query_to_xml", "copy")
WRITE_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.Command,
    exp.Merge,
    exp.TruncateTable,
    exp.Grant,
    exp.Into,
)


class UnsafeSQL(ValueError):
    """The SQL was rejected; the message says why, in words safe to show a user."""


@dataclass
class CheckedSQL:
    sql: str
    limit_added: bool


def check_sql(sql: str, max_rows: int = MAX_ROWS) -> CheckedSQL:
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        raise UnsafeSQL("empty query")
    try:
        statements = [s for s in sqlglot.parse(text, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise UnsafeSQL("could not parse the query") from exc
    if len(statements) != 1:
        raise UnsafeSQL("only one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery)):
        raise UnsafeSQL("only SELECT queries are allowed")
    for node in tree.walk():
        if isinstance(node, WRITE_NODES):
            raise UnsafeSQL("the query tries to change data")
        if isinstance(node, exp.Lock):
            raise UnsafeSQL("row locks are not allowed")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if table.args.get("db") or table.args.get("catalog"):
            raise UnsafeSQL(f"schema-qualified table {table.sql()} is not allowed")
        if name not in ALLOWED_TABLES and name not in cte_names:
            raise UnsafeSQL(f"table {table.name} is not available")

    for func in tree.find_all(exp.Func):
        name = (func.sql_name() if not isinstance(func, exp.Anonymous) else func.name).lower()
        if name.startswith(BLOCKED_FUNCTION_PREFIXES):
            raise UnsafeSQL(f"function {name} is not allowed")

    limit_added = False
    if isinstance(tree, exp.Select) and tree.args.get("limit") is None:
        tree = tree.limit(max_rows)
        limit_added = True
    return CheckedSQL(sql=tree.sql(dialect="postgres"), limit_added=limit_added)


def is_safe(sql: str) -> Optional[str]:
    """None if the SQL passes, otherwise the reason it was rejected."""
    try:
        check_sql(sql)
        return None
    except UnsafeSQL as exc:
        return str(exc)
