from types import SimpleNamespace

import pytest

from eval.backend_e2e_insights import claim_fields, score_insight, verify_claim


@pytest.mark.parametrize("defect", ["amount", "period", "direction", "unit", "subject"])
def test_independent_oracle_rejects_bad_claim(defect):
    facts = {
        ("metric_value", "ad_spend", "fb_a", ("2026-08",)): (10, "VND"),
        ("metric_value", "ad_spend", "fb_a", ("2026-09",)): (20, "VND"),
    }
    operands = [dict(kind=k, metric=m, subject=s, periods=p, measure={"value": value}, unit=unit)
                for (k, m, s, p), (value, unit) in facts.items()]
    claim = {"operation": "endpoint_change", "relation": "difference", "expected": {"value": "10"}, "operands": operands}
    assert verify_claim(claim, facts, {"endpoint_change"})
    text = " | ".join(claim_fields(claim))
    item = SimpleNamespace(claim_refs=["a"], text=text, next_analysis=None)
    assert score_insight(item, {"a": claim}, facts, {"endpoint_change"}) == "supported"
    item.text = text + " do đó chiến dịch gây ra lợi nhuận"
    assert score_insight(item, {"a": claim}, facts, {"endpoint_change"}) == "unsupported_causal_attribution"
    item.text = text.replace("= 20", "= 99")
    assert score_insight(item, {"a": claim}, facts, {"endpoint_change"}) == "human_review_required"

    if defect == "amount":
        operands[1]["measure"]["value"] = "200"
    elif defect == "period":
        operands[1]["periods"] = ("2026-10",)
    elif defect == "unit":
        operands[1]["unit"] = "ratio"
    elif defect == "subject":
        operands[1]["subject"] = "fb_b"
    else:
        operands.reverse()
    assert not verify_claim(claim, facts, {"endpoint_change"})
