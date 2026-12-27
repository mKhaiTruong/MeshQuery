"""Regenerate a Gate 2 draft from the evidence already attached to it."""

import json
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel, ConfigDict

from src.agents.guardrails import guardrails
from src.agents.prompts import load_prompt
from src.models.schemas import DraftReport, EvidenceBundle, QueryPlan
from src.services.llm import LLMBudgetExceededError, get_llm, llm_budget
from src.services.llm_transport import BUSY, region_refused
from src.services.metric_report import shown_roas
from src.services.report_generator import (
    InvalidEvidenceError,
    _campaign_line,
    _left_out_line,
    _threshold_line,
    _widest_line,
)
from src.services.report_grounding import validate_report_grounding

ReportRegenerationStatus = Literal["ready", "requires_replan", "needs_clarification"]
_EMPTY_SUMMARY = "Bằng chứng hiện tại chưa có dòng chiến dịch đã đối soát. Xem kết quả nguồn trong phần bằng chứng."


class ReportRegenerationError(RuntimeError):
    """The feedback classifier failed to produce a usable decision."""


@dataclass(frozen=True)
class ReportRegenerationResult:
    status: ReportRegenerationStatus
    draft: DraftReport | None = None
    revision: int | None = None
    message: str | None = None


class _Presentation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    detail: Literal["concise", "standard", "explain"]
    language: Literal["technical", "plain"]
    layout: Literal["bullets", "paragraph", "table"]


class _Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: ReportRegenerationStatus
    presentation: _Presentation | None = None


async def _interpret_feedback(draft: DraftReport, feedback: str, llm: Runnable | None) -> _Decision:
    guardrails.log_injection_markers(feedback, source="report_regeneration")  # chỉ log, không chặn
    rule = load_prompt("report_regeneration.md").replace("{{schema}}", json.dumps(_Decision.model_json_schema()))
    messages = [
        SystemMessage(content=rule),
        HumanMessage(
            content=json.dumps(
                {"current_summary": draft.summary_text, "analyst_feedback": feedback}, ensure_ascii=False
            )
        ),
    ]
    # Chỉ LLM thật (tự tạo qua get_llm) mới tốn quota; stub / llm inject không đếm.
    metered = llm is None
    if metered:
        llm_budget.consume()  # LLM10: hết lượt ngày → LLMBudgetExceededError (429), không gọi LLM
    try:
        if llm is None:
            llm = get_llm("classify", max_retries=0).bind(response_format={"type": "json_object"})
        for attempt in range(2):
            if metered and attempt > 0:
                # Retry cũng tốn 1 lượt; hết lượt → re-raise bên dưới để vẫn ra 429.
                llm_budget.consume()
            response = await llm.ainvoke(messages)
            try:
                decision = _Decision.model_validate_json(response.content)
                if (decision.status == "ready") != (decision.presentation is not None):
                    raise ValueError("presentation_required_only_for_ready")
                return decision
            except ValueError:
                if attempt == 0:
                    messages.append(SystemMessage(content="Trả lại JSON đúng schema và trạng thái."))
    except LLMBudgetExceededError:
        raise
    except Exception as exc:
        raise ReportRegenerationError(BUSY if region_refused(exc) else "feedback_classifier_failed") from None
    raise ReportRegenerationError("invalid_regeneration_output")


def _evidence_periods(evidence: EvidenceBundle) -> list[str]:
    periods = {row.period for row in evidence.rows} | set(evidence.thresholds or {})
    for result in evidence.domain_results:
        if "period" in result.columns:
            index = result.columns.index("period")
            periods.update(row[index] for row in result.rows if isinstance(row[index], str))
    return sorted(periods)


def _render_regenerated_summary(evidence: EvidenceBundle, presentation: _Presentation, plan: QueryPlan | None = None) -> str:
    """Render the evidence in the asked style; the revenue left out of the ROAS is only told when the ``plan`` is known."""
    if not evidence.rows and not evidence.thresholds:
        return _EMPTY_SUMMARY

    plain = presentation.language == "plain"
    sections = []
    for period in _evidence_periods(evidence):
        flagged = sorted(
            (row for row in evidence.rows if row.period == period and row.flagged is True),
            key=lambda row: row.campaign_id,
        )
        threshold = (evidence.thresholds or {}).get(period)
        lines = [f"Kỳ {period}:"]
        if threshold and threshold.campaigns_with_spend and presentation.detail != "concise":
            if plain:
                lines.append(
                    f"Mốc so sánh của ROAS nền tảng là {shown_roas(threshold.reported_roas_median)} (trung vị). "
                    "Chiến dịch được đánh dấu khi đạt mốc này và ROAS sau đối soát "
                    f"thấp hơn {threshold.low_ratio} lần ROAS nền tảng."
                )
            else:
                lines.append(_threshold_line(threshold))
        if flagged and presentation.layout == "table":
            reported = "ROAS nền tảng" if plain else "Reported ROAS"
            reconciled = "ROAS sau đối soát" if plain else "Reconciled ROAS"
            lines.extend(["", f"| Chiến dịch | {reported} | {reconciled} |", "| --- | --- | --- |"])
            for row in flagged:
                name = f"{row.campaign_name} ({row.campaign_id})".replace("|", r"\|")
                lines.append(f"| {name} | {shown_roas(row.reported_roas)} | {shown_roas(row.reconciled_roas)} |")
        else:
            campaigns = [_campaign_line(row, plain=plain) for row in flagged]
            if presentation.layout == "paragraph":
                campaigns = [" ".join(line.removeprefix("- ") for line in campaigns)] if campaigns else []
            lines.extend(campaigns or ["Không có chiến dịch được đánh dấu trong bằng chứng."])
            if presentation.layout != "paragraph":
                lines.extend(_widest_line(evidence, period, plain=plain))
        note = _left_out_line(evidence, period, plan)
        if note:
            lines.extend(["", *note] if presentation.layout == "table" else note)
        if threshold and presentation.detail == "explain":
            lines.extend(
                ["", f"Bằng chứng dùng {threshold.campaigns_with_spend} chiến dịch có chi tiêu để xác định trung vị."]
            )
        sections.append("\n".join(lines))
    return "\n\n".join(sections)


async def regenerate_report(
    current_draft: DraftReport,
    evidence: EvidenceBundle,
    feedback: str,
    *,
    revision: int,
    current_revision: int = 1,
    plan: QueryPlan | None = None,
    llm: Runnable | None = None,
) -> ReportRegenerationResult:
    """Return a draft for Gate 2 and its workflow revision, separate from plan_revision.

    Pass the approved plan, or the new text loses the sentence about revenue its ROAS does not count.
    The workflow supplies current_revision for drafts that have already been regenerated.
    Nothing is persisted here. Invalid revision/evidence and provider errors raise.
    """
    if (
        type(current_revision) is not int
        or current_revision < 1
        or (type(revision) is not int or revision != current_revision + 1)
    ):
        raise ValueError("invalid_report_revision")
    if evidence != current_draft.evidence:
        raise InvalidEvidenceError("Evidence does not match the current draft")
    if evidence.checks.grain != "pass" or evidence.checks.number == "fail":
        raise InvalidEvidenceError("Report regeneration requires usable evidence")
    if not feedback.strip():
        return ReportRegenerationResult(
            status="needs_clarification", message="Nêu rõ cách trình bày hoặc nội dung diễn giải cần chỉnh."
        )
    snapshot = evidence.model_copy(deep=True)
    decision = await _interpret_feedback(current_draft, feedback, llm)
    if decision.status == "requires_replan":
        return ReportRegenerationResult(
            status="requires_replan", message="Yêu cầu thay đổi dữ liệu cần quay lại bước lập kế hoạch."
        )
    if decision.presentation is None:
        return ReportRegenerationResult(
            status="needs_clarification", message="Nêu rõ cách trình bày hoặc nội dung diễn giải cần chỉnh."
        )
    draft = DraftReport(
        report_id=f"rp_{uuid4().hex[:12]}",
        summary_text=_render_regenerated_summary(snapshot, decision.presentation, plan),
        evidence=snapshot,
    )
    grounding = validate_report_grounding(draft, snapshot, plan=plan)
    if not grounding.passed:
        raise InvalidEvidenceError(f"{grounding.code}: {grounding.detail}")
    return ReportRegenerationResult(status="ready", draft=draft, revision=revision)
