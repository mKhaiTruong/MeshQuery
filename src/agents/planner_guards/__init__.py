"""Planner guards: deterministic rules that answer a ticket before any LLM call.

Two layers (architecture "LLM trích, code phán", IDEAS):
- ``INPUT_GUARDS`` (layer 1): block violations only (customer data, orders to the system, false numbers). Always first, never deferred.
- ``BUSINESS_RULES``: capability limits (``unsupported``) and ask-backs (``ask``) of the analytics contract.
  These are product rules, not safety; they are candidates to move after slot extraction (layer 4).

Each guard lives in its own module (one rule + its lexicon) and gets its own test file.
Add a rule: write ``check(question, scope) -> PlannerAnalysis | None`` in a new module, then
append it to the right layer with its ``kind``. Order matters: the first guard that answers wins.
Write rules at concept level with paraphrase tests (memory ``eval-overfit-policy``).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.channel_split import channel_split_issue
from src.agents.planner_channels import missing_channel_issue
from src.agents.planner_guards.arithmetic import arithmetic_adjustment_issue
from src.agents.planner_guards.blackwall import blackwall_issue
from src.agents.planner_guards.dropped_channel import dropped_channel_issue
from src.agents.planner_guards.forecast import forecast_issue
from src.agents.planner_guards.money_m_unit import money_m_unit_issue
from src.agents.planner_guards.out_of_scope import out_of_scope_issue
from src.agents.planner_guards.period_outside_coverage import period_outside_coverage_issue
from src.agents.planner_guards.period_unit import period_unit_issue
from src.agents.planner_guards.range_sign import range_sign_issue
from src.agents.planner_guards.roas_gap_threshold import roas_gap_absolute_threshold_issue
from src.agents.planner_guards.sensitive_data import sensitive_data_issue
from src.agents.planner_guards.split_period_channel import split_period_channel_issue
from src.agents.planner_guards.threshold_missing_period import threshold_missing_period_issue
from src.agents.planner_guards.unsupported_metric import unsupported_metric_issue
from src.agents.planner_guards.vague_criterion import vague_criterion_issue
from src.agents.planner_guards.weekly_missing_year import weekly_missing_year_issue
from src.agents.planner_models import PlannerAnalysis
from src.services.pipeline_monitor import MONITOR

logger = logging.getLogger("ai20k.planner")

GuardKind = Literal["violation", "unsupported", "ask"]
_STATUS_OF_KIND = {"violation": "unsupported", "unsupported": "unsupported", "ask": "needs_clarification"}


@dataclass(frozen=True)
class Guard:
    """One pre-LLM rule.

    ``kind``: ``violation`` (layer 1, refuse), ``unsupported`` (contract cannot express it) or ``ask``
    (ask back with chips). Logged when the guard fires, so a monitor can count by kind.
    """

    name: str
    check: Callable[[str, RetrievalScope | None], PlannerAnalysis | None]
    kind: GuardKind = "ask"


# Tầng 1: chỉ chặn vi phạm.
INPUT_GUARDS: tuple[Guard, ...] = (
    Guard("sensitive_data", lambda q, _s: sensitive_data_issue(q), kind="violation"),  # danh sách / SĐT khách hàng
    Guard("blackwall", lambda q, _s: blackwall_issue(q), kind="violation"),  # ra lệnh cho hệ thống, đòi làm giả số, chửi: cảnh báo
)

# Luật nghiệp vụ: giới hạn contract (unsupported) + hỏi lại (ask). Không phải an toàn.
BUSINESS_RULES: tuple[Guard, ...] = (
    # "chi phí Zalo": kênh chưa có dữ liệu. Đứng đầu: các luật dưới mà hỏi lại thì trả lời xong vẫn bị từ chối. `_validate_analysis`
    # cũng kiểm câu này nhưng chỉ sau khi đã trả tiền gọi LLM (~4s, 2026-12-27).
    Guard("unavailable_channel", lambda q, _s: missing_channel_issue(q), "unsupported"),
    # "t10 fb vs t11 tiktok": 2 kỳ khác kênh, contract không biểu diễn được → unsupported (HO1 K66–K68).
    Guard("split_period_channel", lambda q, _s: split_period_channel_issue(q), "unsupported"),
    # UC03 + ngưỡng ROAS tuyệt đối → hỏi lại (trước đây LLM lờ điều kiện hoặc sai schema 3 lần → 502).
    Guard("roas_gap_absolute_threshold", lambda q, _s: roas_gap_absolute_threshold_issue(q), "ask"),
    Guard("arithmetic_adjustment", lambda q, _s: arithmetic_adjustment_issue(q), kind="unsupported"),  # "trừ đi 20 triệu"
    Guard("forecast", lambda q, _s: forecast_issue(q), kind="unsupported"),  # "dự báo …"
    # Chỉ số ngành QC catalog chưa có (CPM, CTR, click, reach…) → từ chối, mini hay hỏi lại (HO1 L10).
    Guard("unsupported_metric", lambda q, _s: unsupported_metric_issue(q), "unsupported"),
    # Sản phẩm, vùng miền, từng ngày, huỷ đơn, "tại sao" → nói thẳng, không đưa nút chỉ số (Khuê 2026-12-27, poc/2026-12-27-out-of-scope).
    Guard("out_of_scope", lambda q, _s: out_of_scope_issue(q), "unsupported"),
    # "mỗi kênh chiếm bao nhiêu %", "doanh thu đối soát từng kênh": bảng theo kênh không có → từ chối (eval/channels T01 T02 T04).
    Guard("channel_split", lambda q, _s: channel_split_issue(q), "unsupported"),
    # "chi phí 3/2026": tháng, tuần hay quý? → 3 nút (Khuê 2026-12-25). Sau các luật từ chối, trước các luật hỏi khác: bấm xong
    # câu trả lời nhập vào câu hỏi nên các luật dưới vẫn đọc đủ câu.
    Guard("period_unit", lambda q, _s: period_unit_issue(q), "ask"),
    Guard("range_sign", lambda q, _s: range_sign_issue(q), "ask"),  # "t9 - t10", "t9 > t10": khoảng hay so sánh? (Khuê 2026-12-27)
    Guard("dropped_channel", lambda q, _s: dropped_channel_issue(q), "ask"),  # gõ lại cả câu mà thiếu kênh cũ: cố ý hay quên?
    Guard("money_m_unit", lambda q, _s: money_m_unit_issue(q), kind="ask"),  # "trên 5m" → hỏi "5m là 5 triệu?"
    # "chiến dịch chi phí trên 5 triệu" không có kỳ → hỏi kỳ (mini hay từ chối, HO1 K59 K61).
    Guard("threshold_missing_period", lambda q, _s: threshold_missing_period_issue(q), "ask"),
    # "đáng chú ý" không kèm chỉ số → hỏi chỉ số.
    Guard("vague_criterion", vague_criterion_issue, "ask"),
    # "chi phí FB từng tuần trong t11" thiếu năm → hỏi năm (mini + verifier hay từ chối, HO1 K37 K39).
    Guard("weekly_missing_year", lambda q, _s: weekly_missing_year_issue(q), "ask"),
    # Kỳ nằm hẳn ngoài vùng dữ liệu ("qc năm 2027 của gg") → báo vùng dữ liệu, không chip năm (HO1 K20).
    Guard("period_outside_coverage", lambda q, _s: period_outside_coverage_issue(q), "ask"),
)

PRE_LLM_GUARDS: tuple[Guard, ...] = INPUT_GUARDS + BUSINESS_RULES


def run_pre_llm_guards(
    question: str, scope: RetrievalScope | None = None, guards: tuple[Guard, ...] = PRE_LLM_GUARDS,
) -> PlannerAnalysis | None:
    """Return the first guard's answer for the normalized ``question``, or None to call the LLM."""
    for guard in guards:
        if (issue := guard.check(question, scope)) is not None:
            logger.info("planner_guard name=%s kind=%s", guard.name, guard.kind)
            MONITOR.record("guard", f"{guard.kind}:{guard.name}")  # tầng 6: đếm theo loại
            return issue
    return None
