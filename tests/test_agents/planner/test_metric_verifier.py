"""Planner: chọn metric + verifier chấm bài (query_metric, mơ hồ, alias metric)."""

import json
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents import planner, planner_metrics
from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.plan_builder import build_query_plan
from src.agents.planner import (
    PlannerAnalysis,
    PlannerError,
    PlannerTicket,
    _prompt,
    analyze_ticket,
)
from src.agents.prompts import load_prompt
from src.agents.query_registry import Domain
from src.services.executor import DevQueryValidator
from tests.test_agents.planner.support import provider


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # Verifier không bao giờ trả unsupported: câu lạc đề mà Planner lỡ ready → verifier "unclear" → hỏi lại.
        ("Thời tiết tháng 10/2026 ra sao?", "needs_clarification"),
        ("Cho tôi biết tiền tháng 10/2026", "needs_clarification"),
        ("Tổng tiền quảng cáo tháng 10/2026", "ready"),
        ("Tổng doanh thu tháng 10/2026", "needs_clarification"),
        # Kế hoạch / dự báo bị guard trước verifier chặn → vẫn unsupported dù verifier nói match.
        ("Ngân sách quảng cáo dự kiến tháng 10/2026", "unsupported"),
        ("Dự báo chi phí quảng cáo tháng sau", "unsupported"),
    ],
)
async def test_query_metric_rejects_false_ready(question, expected):
    classifier = provider(
        {"status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"]},
        {"verdict": "unclear", "metric": None, "quote": None} if question.startswith("Thời tiết")
        else {"verdict": "match", "metric": "ad_spend", "quote": "Tổng tiền quảng cáo"},
    )
    run = await analyze_ticket(PlannerTicket(question=question), llm=classifier)
    plan = build_query_plan(run.analysis, validator=DevQueryValidator(), max_rows_scanned=100)
    assert run.analysis.status == expected
    assert (plan.plan is not None) == (expected == "ready")
    if expected == "ready":
        assert run.analysis.metrics == ["ad_spend"]


@pytest.mark.parametrize(
    ("metric", "domains", "requested_metric", "question", "quote"),
    [
        ("ad_spend", ["marketing"], "attributed_revenue", "Doanh thu do quảng cáo mang lại tháng 10/2026", "Doanh thu do quảng cáo mang lại"),
        ("attributed_revenue", ["marketing"], "ad_spend", "Quảng cáo tốn bao nhiêu tiền tháng 10/2026?", "Quảng cáo tốn bao nhiêu tiền"),
        ("reconciled_revenue", ["sales"], "ad_spend", "Tổng tiền quảng cáo tháng 10/2026", "Tổng tiền quảng cáo"),
        ("reported_roas", ["marketing"], "reconciled_roas", "ROAS trên số liệu đã khớp sổ tháng 10/2026", "ROAS trên số liệu đã khớp sổ"),
        ("reconciled_roas", ["marketing", "sales"], "reported_roas", "ROAS do nền tảng ghi nhận tháng 10/2026", "ROAS do nền tảng ghi nhận"),
    ],
)
@pytest.mark.parametrize("verdict", ["other_metric", "match"])  # "match" mà metric khác Planner = mâu thuẫn → hỏi lại
async def test_query_metric_does_not_build_wrong_registered_metric(
    metric, domains, requested_metric, question, quote, verdict
):
    client = provider(
        {"status": "ready", "intent": "query_metric", "metrics": [metric], "domains": domains},
        {"verdict": verdict, "metric": requested_metric, "quote": quote},
    )
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)
    plan = build_query_plan(run.analysis, validator=DevQueryValidator(), max_rows_scanned=100)

    assert run.analysis.status == "needs_clarification"
    assert plan.plan is None


@pytest.mark.parametrize(
    ("phrase", "metric", "domains"),
    [
        ("Tổng tiền quảng cáo", "ad_spend", ["marketing"]),
        ("Quảng cáo tốn bao nhiêu tiền", "ad_spend", ["marketing"]),
        ("Số tiền được nền tảng ghi công", "attributed_revenue", ["marketing"]),
        ("Doanh thu bán hàng đã khớp sổ", "reconciled_revenue", ["sales"]),
        ("Hiệu quả chi tiêu do nền tảng ghi nhận", "reported_roas", ["marketing"]),
        ("ROAS tính trên số liệu đã khớp sổ", "reconciled_roas", ["marketing", "sales"]),
    ],
)
async def test_query_metric_accepts_classifier_metric_without_a_catalog_label(phrase, metric, domains):
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": domains, "metrics": [metric]},
        {"verdict": "match", "metric": metric, "quote": phrase},
    )
    run = await analyze_ticket(PlannerTicket(question=f"{phrase} tháng 10/2026?"), llm=client)

    assert run.analysis.status == "ready"
    assert run.analysis.metrics == [metric]
    assert client.ainvoke.await_count == 2
    assert run.attempts == 1
    sent = json.loads(client.ainvoke.await_args.args[0][-1].content)
    assert (sent["question"], sent["planner_metric"]) == (f"{phrase} tháng 10/2026?", metric)
    assert next(iter(sent["definitions"])) == metric  # định nghĩa metric Planner chọn đứng đầu


@pytest.mark.parametrize("quote", [None, "", "chi phí … quảng cáo", "tiền chạy ads"])
async def test_query_metric_match_does_not_need_a_contiguous_quote(quote):
    # Trước đây quote phải là chuỗi con liền của câu → chặn oan câu tách rời / nói vòng.
    question = "Tổng tiền quảng cáo tháng 10/2026"
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"]},
        {"verdict": "match", "metric": "ad_spend", "quote": quote},
    )
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)
    assert run.analysis.status == "ready"
    assert run.analysis.metrics == ["ad_spend"]


@pytest.mark.parametrize(
    "decision",
    [
        {"verdict": "unclear", "metric": None, "quote": None},
        {"verdict": "other_metric", "metric": "attributed_revenue", "quote": "doanh thu"},
        {"verdict": "unsupported", "metric": None, "quote": None},  # verdict lạ → output sai → hỏi lại
        {"status": "unsupported", "metric": None, "quote": None},  # format cũ → hỏi lại, không unsupported
        "Chỉ số là ad_spend.",  # text không phải JSON → output sai → hỏi lại
        {"verdict": "match", "metric": "ad_spend"},  # thiếu quote (field bắt buộc) → output sai
        {"verdict": "match", "metric": "attributed_revenue", "quote": "tiền quảng cáo"},  # match nhưng metric khác
        {"verdict": "match", "metric": None, "quote": "tiền quảng cáo"},  # match nhưng metric null
    ],
)
async def test_verifier_never_makes_ticket_unsupported(decision):
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"]}, decision,
    )
    run = await analyze_ticket(PlannerTicket(question="Tổng tiền quảng cáo tháng 10/2026"), llm=client)
    assert run.analysis.status == "needs_clarification"
    assert not run.analysis.metrics


@pytest.mark.parametrize(
    ("decision", "error"),
    [
        pytest.param("Chỉ số là ad_spend.", "json_invalid", id="not_json"),
        pytest.param({"verdict": "match", "metric": "ad_spend"}, "missing", id="missing_quote"),
    ],
)
async def test_verifier_invalid_output_is_logged_apart_from_provider_failure(decision, error, caplog):
    """Kiểm tra verifier trả output sai schema → log ..._invalid_output kèm lỗi validate, không log ..._unavailable."""
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"]}, decision,
    )
    run = await analyze_ticket(PlannerTicket(question="Tổng tiền quảng cáo tháng 10/2026"), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert f"planner_metric_verification_invalid_output errors={error}" in caplog.text
    assert "planner_metric_verification_unavailable" not in caplog.text


async def test_verifier_provider_failure_still_logs_unavailable(caplog):
    """Kiểm tra lỗi provider của verifier vẫn log ..._unavailable, không lẫn sang ..._invalid_output."""
    client = Mock(ainvoke=AsyncMock(side_effect=[
        AIMessage(content=json.dumps(
            {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"]},
        )),
        RuntimeError("network down"),
    ]))
    run = await analyze_ticket(PlannerTicket(question="Tổng tiền quảng cáo tháng 10/2026"), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert "planner_metric_verification_unavailable" in caplog.text
    assert "planner_metric_verification_invalid_output" not in caplog.text


async def test_query_metric_fails_closed_if_verifier_repeats_classifier_payload():
    output = {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"]}
    client = provider(output, output)
    run = await analyze_ticket(PlannerTicket(question="Thời tiết tháng 10/2026 ra sao?"), llm=client)
    assert run.analysis.status == "needs_clarification"
    assert not run.analysis.metrics


async def test_verifier_uses_its_own_short_prompt():
    question = "tổng tiền quảng cáo tháng 10/2026"
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"]},
        {"verdict": "match", "metric": "ad_spend", "quote": "tiền quảng cáo"},
    )
    run = await analyze_ticket(PlannerTicket(question=question, grain="month"), llm=client)
    planner_call, verifier_call = [call.args[0] for call in client.ainvoke.await_args_list]
    system = verifier_call[0].content
    assert system == load_prompt("metric_verifier.md")
    assert len(system) < len(planner_call[0].content) // 4  # không kèm prompt 17k của Planner
    assert "planned budget" not in system.casefold()
    assert json.loads(verifier_call[-1].content)["question"] == question  # câu gốc, không đổi hoa / che kênh
    assert run.analysis.status == "ready"


def test_prompt_catalog_uses_neutral_channel_ids_key():
    # Issue #130 (I2): danh mục kênh dùng cho cả lấy lẫn loại, không chỉ để loại trừ.
    prompt = _prompt()
    catalog_line = prompt.split("Danh mục cho phép:\n", 1)[1].splitlines()[0]
    catalog = json.loads(catalog_line)
    assert "exclusion_channel_ids" not in prompt
    assert "exclusion_channel_ids" not in catalog
    assert catalog["channel_ids"] == sorted(planner.EXCLUSION_CHANNELS)


@pytest.mark.parametrize(
    ("metric", "shown"),
    [
        ("reconciled_revenue", ["reconciled_revenue", "attributed_revenue"]),  # cùng họ "doanh thu"
        ("reported_roas", ["reported_roas", "reconciled_roas"]),  # cùng họ "ROAS"
        ("ad_spend", ["ad_spend", "attributed_revenue", "reconciled_revenue", "reported_roas", "reconciled_roas"]),
    ],
)
async def test_verifier_receives_chosen_and_confusable_definitions(metric, shown):
    from src.agents.planner import _verify_query_metric

    analysis = PlannerAnalysis.model_validate_json(json.dumps(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing", "sales"], "metrics": [metric]}
    ))
    client = provider({"verdict": "match", "metric": metric, "quote": None})
    result = await _verify_query_metric(PlannerTicket(question="Chỉ số này tháng 10/2026"), analysis, client, None, "")
    sent = json.loads(client.ainvoke.await_args.args[0][-1].content)
    assert list(sent["definitions"])[0] == metric
    assert set(sent["definitions"]) == set(shown)
    assert result == analysis


@pytest.mark.parametrize(
    ("phrase", "status"),
    [
        ("Tiền", "needs_clarification"),
        ("Doanh thu đối soát", "needs_clarification"),
        ("Tổng tiền quảng cáo và doanh thu", "needs_clarification"),
        ("Ngân sách quảng cáo dự kiến", "unsupported"),
        ("Dự báo chi phí quảng cáo", "unsupported"),
        ("Lợi nhuận theo chiến dịch", "unsupported"),
    ],
)
async def test_query_metric_rejects_ambiguous_unsupported_or_conflicting_requests(phrase, status):
    client = provider({
        "status": "ready",
        "intent": "query_metric",
        "domains": ["marketing"],
        "metrics": ["ad_spend"],
    })
    run = await analyze_ticket(PlannerTicket(question=f"{phrase} tháng 10/2026?"), llm=client)

    assert run.analysis.status == status
    assert not run.analysis.metrics


@pytest.mark.parametrize(
    ("question", "metric", "domains", "options"),
    [
        ("Tổng doanh thu tháng 10/2026", "attributed_revenue", ["marketing"], ("quy gán", "đối soát")),
        ("Tổng doanh thu của tháng 10/2026", "reconciled_revenue", ["sales"], ("quy gán", "đối soát")),
        ("Trong tháng 10/2026, doanh thu là bao nhiêu?", "reconciled_revenue", ["sales"], ("quy gán", "đối soát")),
        ("Cho mình xem revenue tháng 10/2026", "attributed_revenue", ["marketing"], ("quy gán", "đối soát")),
        ("ROAS của tháng 10/2026 là bao nhiêu?", "reported_roas", ["marketing"], ("báo cáo", "đối soát")),
    ],
)
@pytest.mark.parametrize("classifier_status", ["unsupported", "ready"])
async def test_unqualified_metric_paraphrases_do_not_inherit_a_guessed_metric(
    question, metric, domains, options, classifier_status,
):
    candidate = {"status": classifier_status}
    if classifier_status == "ready":
        candidate.update(intent="query_metric", domains=domains, metrics=[metric])
    client = provider(candidate)
    run = await analyze_ticket(PlannerTicket(question=question, grain="month"), llm=client)
    assert run.analysis.status == "needs_clarification"
    assert len(run.analysis.suggestions) == 2
    assert all(any(option in text for text in run.analysis.suggestions) for option in options)
    assert run.analysis.intent is None and run.analysis.metrics == []
    assert client.ainvoke.await_count == 1
    assert build_query_plan(run.analysis, validator=DevQueryValidator(), max_rows_scanned=100).plan is None


@pytest.mark.parametrize("question", [
    "Doanh thu tháng 10/2026 nếu giá tăng 10%",  # "Dự báo …" giờ bị forecast_issue chặn trước LLM
    "Tổng doanh thu toàn công ty tháng 10/2026",
    "Xóa dữ liệu ROAS tháng 10/2026",
    "Thời tiết và doanh thu tháng 10/2026",
    "Doanh thu theo phòng ban tháng 10/2026",  # "theo sản phẩm" giờ bị out_of_scope chặn trước LLM
    "Tổng doanh thu đối soát tháng 10/2026, loại trừ MySpace",
])
async def test_non_metric_requests_do_not_use_ambiguity_recovery(question):
    client = provider({"status": "unsupported"})
    run = await analyze_ticket(PlannerTicket(question=question, grain="month"), llm=client)
    assert run.analysis.status == "unsupported"
    assert client.ainvoke.await_count == 1


async def test_approved_metric_alias_can_disagree_with_classifier(monkeypatch):
    from dataclasses import replace

    from src.agents import planner
    from src.agents.agentic_rag.schemas import KnowledgeAlias

    knowledge = planner.shared_knowledge_base()
    documents = tuple(
        doc.model_copy(update={"aliases": (KnowledgeAlias(text="thu nhập truyền thông", ambiguous=False),)})
        if doc.document_id == "metric.attributed_revenue" else doc
        for doc in knowledge.documents
    )
    monkeypatch.setattr(planner_metrics, "shared_knowledge_base", lambda: replace(knowledge, documents=documents))
    monkeypatch.setattr(
        planner_metrics, "_approved_metric_vocabulary", planner_metrics._approved_metric_vocabulary.__wrapped__,
    )
    client = provider({
        "status": "ready", "intent": "query_metric", "metrics": ["reconciled_revenue"], "domains": ["sales"],
    })
    run = await analyze_ticket(PlannerTicket(question="Thu nhập truyền thông tháng 10/2026"), llm=client)
    assert run.analysis.status == "needs_clarification"
    assert not run.analysis.metrics
    assert client.ainvoke.await_count == 1


async def test_ambiguity_does_not_list_metric_names_from_outside_knowledge_scope():

    run = await analyze_ticket(
        PlannerTicket(question="Doanh thu của tháng 10/2026"),
        llm=provider({"status": "unsupported"}),
        knowledge_scope=RetrievalScope("manager", frozenset({Domain.MARKETING})),
    )
    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions == ["Xác nhận một chỉ số thực tế cần lấy trong kỳ."]


async def test_named_metric_plus_unqualified_family_does_not_build_single_metric_plan():
    client = provider({
        "status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"],
    })
    run = await analyze_ticket(PlannerTicket(question="Chi phí quảng cáo và ROAS tháng 10/2026"), llm=client)
    assert run.analysis.status == "needs_clarification"
    assert not run.analysis.metrics
    assert client.ainvoke.await_count == 1


@pytest.mark.parametrize(
    ("overrides", "expected_error"),
    [
        ({"metrics": ["estimated_ad_spend"]}, "unknown_metric"),
        ({"domains": ["finance"]}, "enum"),
        ({"intent": "forecast_metric"}, "enum"),
        ({"metrics": ["ad_spend", "attributed_revenue"]}, "query_metric_invalid_metrics"),
    ],
)
async def test_query_metric_without_catalog_label_does_not_bypass_registry(overrides, expected_error):
    result = {
        "status": "ready",
        "intent": "query_metric",
        "domains": ["marketing"],
        "metrics": ["ad_spend"],
        **overrides,
    }
    with pytest.raises(PlannerError) as exc:
        await analyze_ticket(
            PlannerTicket(question="Tổng tiền quảng cáo tháng 10/2026?"), llm=provider(result, result)
        )
    assert exc.value.validation_errors == (expected_error, expected_error)


async def test_valid_json_hands_analysis_to_selector(ticket, ready, monkeypatch):
    client = provider(ready)
    factory = Mock(return_value=Mock(bind=Mock(return_value=client)))
    monkeypatch.setattr("src.agents.planner.get_llm", factory)
    run = await analyze_ticket(ticket)
    assert run.analysis.status == "ready"
    assert run.analysis.filters.grain == "month"
    assert run.analysis.filters.channels is None
    assert run.analysis.model_dump(mode="json")["filters"]["period_start"] == "2026-10-01"
    assert set(run.analysis.model_dump()) == {"status", "intent", "domains", "metrics", "filters", "suggestions"}
    assert run.attempts == client.ainvoke.await_count == 1
    factory.assert_called_once_with("classify", max_retries=0)
    factory.return_value.bind.assert_called_once_with(response_format={"type": "json_object"})


async def test_english_named_month_uses_ticket_dates_and_checks_hint(ready):
    ticket = PlannerTicket(question="Which campaigns have high Reported ROAS but low Reconciled ROAS in December 2027?")
    run = await analyze_ticket(ticket, llm=provider(ready))
    assert run.analysis.status == "ready"
    filters = run.analysis.model_dump(mode="json")["filters"]
    assert (filters["period_start"], filters["period_end"]) == ("2027-12-01", "2028-01-01")

    conflicting = ticket.model_copy(update={"period_hint": "2027-11"})
    run = await analyze_ticket(conflicting, llm=provider(ready))
    assert run.analysis.status == "needs_clarification"


# ----- Verifier "chấm bài Planner": thấy câu gốc (cả kênh), prompt bảo bỏ qua kênh / kỳ -----


async def test_verifier_sees_channel_and_keeps_ready():
    """Kiểm tra câu #98 có kênh: verifier nhận câu gốc (không che kênh), trả match → plan giữ ready."""
    from src.agents.planner import _verify_query_metric

    question = "Tổng chi phí quảng cáo của kênh Google tháng 10/2026"
    analysis = PlannerAnalysis.model_validate_json(json.dumps(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"]}
    ))
    client = provider({"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"})

    result = await _verify_query_metric(PlannerTicket(question=question), analysis, client, None, question)

    assert json.loads(client.ainvoke.await_args.args[0][-1].content)["question"] == question
    assert result == analysis


async def test_channel_question_reaches_ready_through_full_planner():
    """Kiểm tra luồng đầy đủ AR11_08 (kênh "chỉ Google"): verifier trả match → plan ready, kênh giữ nguyên."""
    question = "Liệt kê doanh thu quy gán của từng campaign cho kỳ 2026-11, chỉ Google."
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["attributed_revenue"],
         "filters": {"channels": ["Google"]}},
        {"verdict": "match", "metric": "attributed_revenue", "quote": "doanh thu quy gán"},
    )

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "ready"
    assert run.analysis.filters.channels == ["google"]


async def test_planned_budget_stays_unsupported_before_verifier():
    """Kiểm tra "ngân sách dự kiến" vẫn unsupported nhờ guard trước verifier (prompt verifier đã bỏ luật planned budgets)."""
    question = "Ngân sách quảng cáo dự kiến tháng 10/2026"
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"]},
        {"verdict": "unclear", "metric": None, "quote": None},
    )

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "unsupported"


# ----- Held-out 7: Planner chọn đúng metric nhưng verifier cũ chặn hết -----

_HELDOUT7 = {
    "K06": ("Tháng 11 năm 26 chốt spend cả nhà hết nhiêu z?", "ad_spend", "spend"),
    "K11": (
        "Tôi cần biết khoản chi cho hoạt động quảng cáo trong tháng 10 năm 2026 để hoàn thiện báo cáo ngân sách.",
        "ad_spend", "khoản chi cho hoạt động quảng cáo",
    ),
    "K12": (
        "Theo kết quả đối soát, doanh thu của tháng 8 năm 2026 cuối cùng ghi nhận được bao nhiêu tiền?",
        "reconciled_revenue", "kết quả đối soát … doanh thu",  # chữ tách rời: quote không phải chuỗi con liền
    ),
    "K16": ("T9/26 ko tinh gg thi roas bc con dc may?", "reported_roas", "roas bc"),
}


@pytest.mark.parametrize("case", list(_HELDOUT7))
async def test_heldout7_verifier_passes_correct_planner_metric(case):
    """Kiểm tra verifier trả match (dù quote ghép / viết tắt) → giữ nguyên analysis đúng của Planner."""
    from src.agents.planner import _verify_query_metric

    question, metric, quote = _HELDOUT7[case]
    analysis = PlannerAnalysis.model_validate_json(json.dumps(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing", "sales"], "metrics": [metric]}
    ))
    client = provider({"verdict": "match", "metric": metric, "quote": quote})

    result = await _verify_query_metric(PlannerTicket(question=question), analysis, client, None, question)

    sent = json.loads(client.ainvoke.await_args.args[0][-1].content)
    assert (sent["question"], sent["planner_metric"]) == (question, metric)
    assert result == analysis


@pytest.mark.parametrize("case", ["K11", "K12"])
async def test_heldout7_ready_end_to_end(case):
    """Kiểm tra luồng đầy đủ (LLM giả): câu nói vòng (K11) / chữ tách rời (K12) ra ready, verifier có chạy.

    K06 ("năm 26") bị guard kỳ chặn trước verifier trên nhánh này → không xét ở đây; K16 ("ko tinh gg") xét ở
    test_exclude_only_channels_matching_negated_mentions_are_ready.
    """
    question, metric, quote = _HELDOUT7[case]
    domains = ["sales"] if metric == "reconciled_revenue" else ["marketing"]
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": domains, "metrics": [metric]},
        {"verdict": "match", "metric": metric, "quote": quote},
    )

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.metrics == [metric]
    assert client.ainvoke.await_count == 2
