import yaml

from scripts.run_golden_sql import ROOT, _joined
from src.services.db_connectors import SUPPORTED_DOMAINS


def test_left_join_excludes_sales_only_and_zero_fills_marketing_only():
    joined, unmatched = _joined({
        "marketing": [{"period": "2026-10", "campaign_id": "paid", "ad_spend": 10}],
        "sales": [{"period": "2026-10", "campaign_id": "organic", "reconciled_revenue": 20}],
    })
    assert joined == [{"period": "2026-10", "campaign_id": "paid", "ad_spend": 10, "reconciled_revenue": 0}]
    assert unmatched == [{"period": "2026-10", "campaign_id": "organic", "reconciled_revenue": 20}]


def test_manifest_handoff_matches_connectors_and_golden_sql():
    manifest = yaml.safe_load((ROOT / "catalog/template_manifest.yaml").read_text(encoding="utf-8"))
    cases = yaml.safe_load((ROOT / "golden/uc03_cases.yaml").read_text(encoding="utf-8"))
    templates = {item["domain"]: item for item in manifest["templates"]}
    assert set(templates) == set(SUPPORTED_DOMAINS) == set(cases["cases"][0]["queries"])
    assert {item["demo_query_id"] for item in templates.values()} == {"q_mkt_1", "q_sales_1"}
    for domain, template in templates.items():
        sql = (ROOT / template["sql_file"]).read_text(encoding="utf-8")
        assert template["sql_file"] == cases["cases"][0]["queries"][domain]
        assert all(f":{param}" in sql for param in ("grain", "period_start", "period_end"))
    assert ":channels" in (ROOT / templates["marketing"]["sql_file"]).read_text(encoding="utf-8")
    assert ":exclude_channels" in (ROOT / templates["marketing"]["sql_file"]).read_text(encoding="utf-8")
    assert ":as_of_date" in (ROOT / templates["sales"]["sql_file"]).read_text(encoding="utf-8")
