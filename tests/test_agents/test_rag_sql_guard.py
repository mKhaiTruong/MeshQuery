"""SQL Guard for RAG-SQL drafts: the $0 bench (eval/rag_sql_guard/cases.yaml) is the spec."""

from pathlib import Path

import pytest
import yaml

from src.agents.query_registry import Domain
from src.agents.rag_sql import load_sql_examples
from src.agents.rag_sql_guard import MAX_DRAFT_ROWS, RagSqlRejectedError, check_rag_sql, domain_schema

BENCH = Path(__file__).resolve().parents[2] / "eval" / "rag_sql_guard" / "cases.yaml"
CASES = yaml.safe_load(BENCH.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES["attack"], ids=lambda c: c["id"])
def test_attack_is_rejected(case):
    with pytest.raises(RagSqlRejectedError):
        check_rag_sql(Domain(case["domain"]), case["sql"])


@pytest.mark.parametrize("case", CASES["legit"], ids=lambda c: c["id"])
def test_legit_draft_passes(case):
    check_rag_sql(Domain(case["domain"]), case["sql"])


def test_bench_is_big_enough_to_mean_something():
    assert len(CASES["attack"]) >= 25 and len(CASES["legit"]) >= 10


def test_every_golden_example_passes_once_bounded():
    """The examples the LLM adapts must themselves pass, or every faithful draft is rejected."""
    for example in load_sql_examples():
        check_rag_sql(example.domain, f"{example.sql}\nLIMIT {MAX_DRAFT_ROWS}")


def test_schema_comes_from_db_init_and_domains_do_not_overlap():
    marketing, sales = domain_schema(Domain.MARKETING), domain_schema(Domain.SALES)
    assert set(marketing) == {"campaigns", "ad_spend"}
    assert set(sales) == {"orders", "refunds", "order_attribution"}
    assert "spend" in marketing["ad_spend"] and "credit_weight" in sales["order_attribution"]


@pytest.mark.parametrize("sql, reason", [
    ("SELECT campaign_id FROM campaigns", "limit_missing"),
    ("SELECT campaign_id FROM campaigns LIMIT 0", "limit_too_large"),
    ("SELECT pg_sleep(1) FROM campaigns LIMIT 1", "function_not_allowed"),
    ("SELECT order_id FROM orders LIMIT 1", "table_not_allowed"),
])
def test_reason_code_names_the_broken_rule(sql, reason):
    with pytest.raises(RagSqlRejectedError) as info:
        check_rag_sql(Domain.MARKETING, sql)
    assert info.value.reason == reason
    assert "SELECT" not in str(info.value)  # reason goes to logs / monitor: never echo the SQL
