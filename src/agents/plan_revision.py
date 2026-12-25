"""Apply a Data Analyst's requested changes before Gate 1 approval."""

import json
import logging
import re
from datetime import timedelta
from unicodedata import normalize

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable

from src.agents.bare_periods import MONTH, WEEK
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.guardrails import guardrails
from src.agents.plan_builder import PlanBuildError, PlanBuildResult, QueryValidator, build_query_plan
from src.agents.plan_revision_apply import _apply_changes as _apply_changes  # re-export: plan_revision.py is the facade
from src.agents.plan_revision_apply import _baseline_analysis as _baseline_analysis
from src.agents.plan_revision_apply import _clarification
from src.agents.plan_revision_fast_paths import (  # re-export: plan_revision.py is the facade
    _exclusion_fast_path as _exclusion_fast_path,
)
from src.agents.plan_revision_fast_paths import _low_ratio_fast_path as _low_ratio_fast_path
from src.agents.plan_revision_fast_paths import _period_fast_path as _period_fast_path
from src.agents.plan_revision_fast_paths import _ranking_fast_path as _ranking_fast_path
from src.agents.plan_revision_fast_paths import _threshold_fast_path as _threshold_fast_path
from src.agents.plan_revision_models import _RevisionResponse
from src.agents.planner import (
    PlannerAnalysis,
    PlannerError,
    PlannerTicket,
    channel_wording_issue,
    period_coverage_issue,
    run_classifier,
)
from src.agents.prompts import load_prompt
from src.agents.query_registry import (
    METRIC_REGISTRY,
)
from src.agents.question_aliases import normalize_question, spell_periods
from src.agents.template_selector import TemplateSelector
from src.models.schemas import OperationType, PlannerStatus, QueryKind, QueryPlan

logger = logging.getLogger("ai20k.plan_revision")


_REVISION_SCHEMA = json.dumps(_RevisionResponse.model_json_schema())


_FAST_PATHS = (
    ("period", _period_fast_path),
    ("exclude_channels", _exclusion_fast_path),
    ("low_ratio", _low_ratio_fast_path),
    ("ranking", _ranking_fast_path),
    ("threshold", _threshold_fast_path),
)


_FEEDBACK_LABEL = re.compile(r"^\s*(?:góp ý|gop y|feedback)(?!\w)\s*[:\-–,.]?\s*", re.IGNORECASE)


def _plan_unit(plan: QueryPlan) -> str:
    """Return "tuần" when the plan covers exactly one ISO week, else "tháng"."""
    start, end = plan.params.period_start, plan.params.period_end
    return WEEK if start.weekday() == 0 and end - start == timedelta(days=7) else MONTH


async def _llm_revision(
    ticket: PlannerTicket, feedback: str, baseline: PlannerAnalysis, llm: Runnable | None, *, comparing: bool
) -> PlannerAnalysis:
    """Ask the LLM for the requested changes and apply them on top of ``baseline``."""
    prompt = (
        load_prompt("plan_revision.md")
        .replace("{{metrics}}", ", ".join(METRIC_REGISTRY))
        .replace("{{schema}}", _REVISION_SCHEMA)
    )
    messages = [
        SystemMessage(content=prompt),
        HumanMessage(
            content=json.dumps(
                {
                    "original_ticket": ticket.model_dump(mode="json"),
                    # Ẩn tham số capability: LLM thấy field nào thường trả lại field đó → extra_forbidden.
                    # Các field này vẫn được giữ qua baseline.model_copy trong _merge_revision.
                    "current_analysis": baseline.model_dump(
                        mode="json", exclude={"ranking", "threshold", "metric_scope", "trend_periods"}
                    ),
                    "analyst_feedback": feedback,
                },
                ensure_ascii=False,
            )
        ),
    ]
    try:
        analysis, _, _ = await run_classifier(
            messages, llm, lambda content: _apply_changes(content, feedback, baseline, comparing=comparing)
        )
    except PlannerError as exc:
        # Output sai sau retry (ungrounded_revision_value, extra_forbidden...) là lỗi nghiệp vụ:
        # hỏi lại kèm chip mẫu (422) thay vì 502. Lỗi provider_* vẫn raise như cũ.
        if str(exc) != "invalid_planner_output":
            raise
        logger.warning(
            "plan_revision_invalid_output attempts=%d validation_errors=%s",
            exc.attempts,
            ",".join(exc.validation_errors),
        )
        return _clarification()
    return analysis


async def revise_query_plan(
    ticket: PlannerTicket,
    current_plan: QueryPlan,
    feedback: str,
    *,
    revision: int,
    validator: QueryValidator,
    max_rows_scanned: int,
    selector: TemplateSelector | None = None,
    llm: Runnable | None = None,
) -> PlanBuildResult:
    """Build the workflow's next revision with fresh SQL validation and bound cost estimates.

    Business outcomes use PlanBuildResult. LLM output that is still invalid after the
    retry also becomes ``needs_clarification``. Invalid workflow revision, provider
    failures, and guard or template failures propagate as in the initial planning path.
    """
    if type(revision) is not int or revision != current_plan.revision + 1:
        raise PlanBuildError("invalid_revision")
    # Nhãn "Góp ý:" gõ kèm không phải nội dung; kỳ viết tắt ("t11.26", "11/2026") viết đủ. Chữ khác giữ nguyên vì AI trích lại lời Analyst.
    # "đổi sang 11/2026" theo loại kỳ của plan đang mở, không hỏi lại: Analyst thấy ngay kỳ mới trên plan trước khi duyệt.
    feedback = spell_periods(_FEEDBACK_LABEL.sub("", normalize("NFC", feedback)), fallback=_plan_unit(current_plan))
    operations = {op.op: op for op in current_plan.operations}
    intents = [intent for intent, definition in CAPABILITY_REGISTRY.items() if definition.operation in operations]
    if (
        len(intents) != 1
        or current_plan.params.currency != "VND"
        or any(query.kind != QueryKind.TEMPLATE for query in current_plan.queries)
    ):
        analysis = PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
    elif not feedback.strip():
        analysis = _clarification()
    else:
        intent = intents[0]
        capability = CAPABILITY_REGISTRY[intent]
        comparing = capability.periods == 2
        guardrails.log_injection_markers(feedback, source="plan_revision")  # chỉ log, không chặn
        baseline = _baseline_analysis(
            intent, operations[OperationType(capability.operation)].args, current_plan
        )
        # Cùng luật với Planner: kênh chưa có dữ liệu ("Chỉ lấy Zalo") → unsupported kèm lý do,
        # "tt" đứng riêng → hỏi lại. Kiểm trước fast path / LLM để không map Zalo / tt sang kênh khác.
        wording_issue = channel_wording_issue(feedback)
        # Đường tắt: góp ý chỉ làm đúng 1 việc (đổi kỳ / loại kênh / đổi ngưỡng) → xử lý bằng code.
        # Không khớp loại nào, hoặc khớp nhiều loại cùng lúc → gọi LLM như cũ.
        # Dấu câu cuối ("Ngưỡng 80%.") không phải chữ thừa: bỏ trước khi kiểm chữ đệm.
        # Code tự làm thì đọc viết tắt như câu hỏi của Manager ("k tính gg", "ngưỡng 300tr").
        plain = normalize_question(feedback).strip().rstrip(" .?!")
        matches = (
            [(kind, result) for kind, path in _FAST_PATHS if (result := path(plain, baseline)) is not None]
            if wording_issue is None else []
        )
        if wording_issue is not None:
            analysis = wording_issue
        elif len(matches) == 1:
            kind, analysis = matches[0]
            logger.info(
                "plan_revision_fast_path intent=%s status=%s kind=%s", intent.value, analysis.status.value, kind
            )
        else:
            analysis = await _llm_revision(ticket, feedback, baseline, llm, comparing=comparing)
    # Giới hạn #12 ở Gate 1 revise: kỳ mới (chính lẫn đối chiếu, mọi intent, fast path lẫn LLM) có tháng ngoài
    # dữ liệu seed → hỏi lại như Planner, không dựng plan chạy ra bảng rỗng.
    if analysis.status == PlannerStatus.READY and analysis.filters is not None:
        filters = analysis.filters
        windows = [
            (start, end)
            for start, end in ((filters.period_start, filters.period_end), (filters.compare_start, filters.compare_end))
            if start is not None and end is not None
        ]
        if coverage_issue := period_coverage_issue(analysis.domains, windows):
            analysis = coverage_issue
    return build_query_plan(
        analysis, validator=validator, max_rows_scanned=max_rows_scanned, revision=revision, selector=selector
    )
