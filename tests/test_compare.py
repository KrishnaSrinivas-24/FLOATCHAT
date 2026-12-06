from datetime import date, datetime
from decimal import Decimal

from evals.compare import first_row_only, results_match


def test_numbers_within_tolerance_and_types():
    assert results_match([(Decimal("28.1234"),)], [(28.1236,)])
    assert not results_match([(28.2,)], [(28.1,)])
    assert results_match([(5,)], [(5.0,)])


def test_extra_columns_allowed_missing_not():
    assert results_match([(2902201, 12, "x")], [(2902201, 12)])
    assert not results_match([(2902201,)], [(2902201, 12)])


def test_row_order_ignored_but_counts_matter():
    assert results_match([(1,), (2,)], [(2,), (1,)])
    assert not results_match([(1,), (1,)], [(1,)])


def test_dates():
    assert results_match([(date(2025, 1, 2),)], [(datetime(2025, 1, 2, 3, 4, 5),)])
    assert results_match([(datetime(2025, 1, 2, 3, 4, 5, 999),)], [(datetime(2025, 1, 2, 3, 4, 5),)])


def test_first_row_only():
    assert first_row_only("SELECT float_id FROM t ORDER BY profile_date LIMIT 1")
    assert not first_row_only("SELECT COUNT(*) FROM t")
    assert results_match([(7,), (8,)], [(7,)], first_row_only=True)


def test_flatten_gemini3_content_parts():
    pytest = __import__("pytest")
    pytest.importorskip("langchain_core")  # legacy-only dependency (requirements-dev.txt)
    from langchain_core.messages import AIMessage

    from evals.systems import flatten_content

    m = AIMessage(content=[{"type": "text", "text": "data_query"}, {"type": "text", "text": "\n"}],
                  usage_metadata={"input_tokens": 3, "output_tokens": 1, "total_tokens": 4})
    out = flatten_content(m)
    assert out.content == "data_query\n" and out.usage_metadata["input_tokens"] == 3
    assert flatten_content(AIMessage(content="x")).content == "x"
