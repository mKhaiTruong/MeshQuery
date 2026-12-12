"""Trace a UC03 KPI through the approved plan, raw results, and source refs."""

import re
from datetime import date
from pathlib import Path

import yaml

from src.agents.query_registry import Domain
from src.agents.template_selector import TemplateSelector
from src.models.schemas import PlanParams
from src.services.reconciled_report_builder import ReconciledReportBuilder
from tests.test_services.test_report_builder import _mkt, _plan, _sales

ROOT = Path(__file__).resolve().parents[2]


def test_catalog_manifest_and_sql_share_the_same_source_contract():
    catalog = yaml.safe_load((ROOT / "catalog/data_products.yaml").read_text(encoding="utf-8"))
    manifest = TemplateSelector().manifest
    assert catalog["shared_dimensions"]["grain"] == list(manifest.grain)
    assert catalog["shared_dimensions"]["as_of_date"] == manifest.parameters["as_of_date"]["default"]

    expected = {
        "marketing": ({"ad_spend", "attributed_revenue"}, {"grain", "period_start", "period_end", "channels", "exclude_channels"}),
        "sales": ({"reconciled_revenue"}, {"grain", "period_start", "period_end", "as_of_date"}),
    }
    for template in manifest.templates:
        product = catalog["data_products"][template.domain]
        metrics, parameters = expected[template.domain]
        assert set(template.tables) == set(product["tables"])
        assert metrics <= set(product["metrics"])
        assert {"period", "campaign_id", *metrics} <= template.output
        sql = (ROOT / template.sql_file).read_text(encoding="utf-8")
        assert set(re.findall(r":([a-z_]+)", sql)) == parameters
        assert all(re.search(rf"\b(?:FROM|JOIN)\s+{table}\b", sql, re.I) for table in template.tables)



def test_marketing_bind_carries_exclude_channels_and_sales_does_not():
    # "bỏ qua facebook" phải đi tới SQL dưới dạng :exclude_channels, không đổi thành channels=[facebook].
    params = PlanParams(
        period_start=date(2026, 10, 1), period_end=date(2026, 11, 1),
        exclude_channels=["facebook"], attribution="linear", currency="VND",
    )
    selector = TemplateSelector()
    marketing = selector.bind(Domain.MARKETING, params, params.period_start, params.period_end)
    sales = selector.bind(Domain.SALES, params, params.period_start, params.period_end)
    assert marketing["channels"] is None
    assert marketing["exclude_channels"] == ["facebook"]
    assert "exclude_channels" not in sales


def test_uc03_lineage_keeps_query_period_and_source_values():
    plan = _plan(revision=2)
    templates = {
        "marketing": "mkt_spend_by_campaign",
        "sales": "sales_net_sales_by_campaign_linear",
    }
    for query in plan.queries:
        query.template_id = templates[query.domain]

    results = [_mkt(), _sales()]
    builder = ReconciledReportBuilder(lambda: "rp_lineage")
    draft = builder.build(plan, results)
    sources = {source.domain: source for source in builder.sources(plan)}
    query_by_id = {query.query_id: query for query in plan.queries}

    assert draft.evidence.plan_revision == plan.revision
    assert draft.evidence.domain_results == results
    for result in draft.evidence.domain_results:
        query = query_by_id[result.query_id]
        source = sources[result.domain]
        assert query.domain == result.domain == source.domain
        assert query.template_id == source.template_id
        assert all(row[result.columns.index("period")] == query.period for row in result.rows)

    assert sources["marketing"].tables == ["campaigns", "ad_spend"]
    assert sources["sales"].tables == ["orders", "refunds", "order_attribution"]
    row = next(row for row in draft.evidence.rows if row.campaign_id == "cmp_0")
    assert row.period == "2026-10"
    assert (row.ad_spend, row.attributed_revenue, row.reconciled_revenue) == (100, 500, 260)
    assert (row.reported_roas, row.reconciled_roas) == (5, 2.6)
