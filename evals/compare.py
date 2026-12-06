"""Compare SQL result sets for execution accuracy.

Rows are compared as tuples of normalised values, ignoring column names. Numbers match within a
relative tolerance of 1e-3 (absolute 1e-3 near zero), timestamps match to the second, and a date
matches a timestamp on the same day only when one side is a plain date. With compare="set", row
order is ignored (multiset compare); otherwise order is ignored too unless the gold has ORDER BY
with LIMIT, in which case only the first row must match.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable, List, Sequence, Tuple

REL_TOL = 1e-3
ABS_TOL = 1e-3


def _norm(value: Any) -> Any:
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return float(value)
    if isinstance(value, float):
        return None if math.isnan(value) else value
    if isinstance(value, datetime):
        return value.replace(microsecond=0, tzinfo=None)
    if isinstance(value, str):
        return value.strip()
    return value


def _value_eq(a: Any, b: Any) -> bool:
    a, b = _norm(a), _norm(b)
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL)
    if isinstance(a, datetime) and isinstance(b, date) and not isinstance(b, datetime):
        return a.date() == b
    if isinstance(b, datetime) and isinstance(a, date) and not isinstance(a, datetime):
        return b.date() == a
    if isinstance(a, datetime) and isinstance(b, datetime):
        return a == b
    if isinstance(a, float) and isinstance(b, str) or isinstance(a, str) and isinstance(b, float):
        try:
            return math.isclose(float(a), float(b), rel_tol=REL_TOL, abs_tol=ABS_TOL)
        except ValueError:
            return False
    return a == b


def _row_contains(candidate: Sequence[Any], gold: Sequence[Any]) -> bool:
    """True if every gold value is matched by a distinct candidate value (extra columns allowed)."""
    used = [False] * len(candidate)
    for g in gold:
        for i, c in enumerate(candidate):
            if not used[i] and _value_eq(c, g):
                used[i] = True
                break
        else:
            return False
    return True


def results_match(candidate: List[Tuple], gold: List[Tuple], first_row_only: bool = False) -> bool:
    """Candidate rows match gold rows. Candidate may carry extra columns, not extra or missing rows."""
    if first_row_only:
        return bool(candidate) and bool(gold) and _row_contains(candidate[0], gold[0])
    if len(candidate) != len(gold):
        return False
    remaining = list(candidate)
    for g in gold:
        for i, c in enumerate(remaining):
            if _row_contains(c, g):
                del remaining[i]
                break
        else:
            return False
    return True


def first_row_only(gold_sql: str) -> bool:
    s = " ".join(gold_sql.upper().split())
    return "ORDER BY" in s and s.rstrip().endswith("LIMIT 1")
