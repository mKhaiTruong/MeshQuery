"""Questions about a shop's own files: what is checked before and after the Planner, so the Planner itself stays as it is.

The Planner knows the sample company: four channels, every metric. A shop may have other channels, and files that cannot
answer every metric. Without this layer "ROAS đối soát" of a shop whose orders name no campaign would be a wrong number, and
"chi phí facebook" of a shop that never used Facebook would be a zero.
"""

from __future__ import annotations

import re
from dataclasses import replace

from src.agents.plan_builder import PlanBuildResult
from src.agents.planner_channels import _UNAVAILABLE_NAMES
from src.agents.planner_metrics import _sales_only, named_metrics
from src.agents.planner_models import PlannerAnalysis, PlannerTicket
from src.agents.planner_patterns import _CHANNEL_MENTION, _strip_accents
from src.agents.query_registry import EXCLUSION_CHANNELS, METRIC_REGISTRY, DataScope, Domain, canonical_channel
from src.agents.question_aliases import CHANNEL_DISPLAY

NO_WHOLE_MONTH = "File của shop chưa có tháng nào trọn từ ngày đầu đến ngày cuối, nên chưa hỏi đáp được. Xem mục Shop."
NO_SALES = {
    "campaign": "File đơn không ghi đơn nào đến từ chiến dịch nào, nên chưa tính được doanh thu và ROAS đối soát. Hỏi chi phí, doanh thu quy gán hoặc ROAS báo cáo.",
    "range": "File đơn thiếu cột nên doanh thu đối soát chỉ là một khoảng, không phải 1 con số. Xem mục Shop, hoặc hỏi chi phí, doanh thu quy gán, ROAS báo cáo.",
}
_TAKEN_OUT = re.compile(r"(?<!\w)(?:tru|ngoai|loai|bo|khong|ko|tung|moi|so\s+voi|va|hay|hoac)(?!\w)")
_BEFORE_NAME = r"(?:(?:của|trên|ở|bên|từ|cho|theo|tren|cua|ben|tu)\s+)?(?:(?:kênh|sàn|kenh|san)\s+)?"


def _shown(channel: str) -> str:
    return CHANNEL_DISPLAY.get(channel, channel[:1].upper() + channel[1:])


def _named(text: str) -> dict[str, str]:
    """Return the channels ``text`` names: catalog name → the words used."""
    found = sorted([*_CHANNEL_MENTION.finditer(text), *_UNAVAILABLE_NAMES.finditer(text)], key=lambda match: match.start())
    return {canonical_channel(match[0]): match[0] for match in reversed(found)}


def channel_issue(text: str, scope: DataScope) -> PlannerAnalysis | None:
    """Refuse a channel this shop does not have, or has but the app cannot single out yet. Also read before an Analyst's revision."""
    named = _named(text)
    if missing := [words for channel, words in named.items() if channel not in scope.channels]:
        return PlannerAnalysis.unsupported(f"Chưa có dữ liệu kênh {', '.join(reversed(missing))}. Dữ liệu hiện có: {', '.join(_shown(channel) for channel in sorted(scope.channels))}.")
    if closed := [words for channel, words in named.items() if channel not in EXCLUSION_CHANNELS]:
        return PlannerAnalysis.unsupported(f"Chưa lọc riêng được kênh {', '.join(reversed(closed))}. Bỏ tên kênh để hỏi cả shop.")
    return None


def _without_only_channel(question: str, scope: DataScope) -> str:
    """Drop the name of the shop's only channel: "chi phí shopee tháng 10" asks for everything there is."""
    if len(scope.channels) != 1 or set(_named(question)) != scope.channels or _TAKEN_OUT.search(_strip_accents(question).lower()):
        return question
    names = "|".join(re.escape(words) for words in _named(question).values())
    return re.sub(r"[ \t]{2,}", " ", re.sub(rf"{_BEFORE_NAME}(?<!\w)(?:{names})(?!\w)", " ", question, flags=re.IGNORECASE)).strip()


def before_planner(ticket: PlannerTicket, scope: DataScope) -> PlannerTicket | PlannerAnalysis:
    """Return the ticket to plan, or the refusal when the shop's files cannot answer it whatever the Planner says ($0)."""
    if not scope.coverage:
        return PlannerAnalysis.unsupported(NO_WHOLE_MONTH)
    question = _without_only_channel(ticket.question, scope)
    if issue := channel_issue(question, scope):
        return issue
    if scope.no_sales and any(Domain.SALES in METRIC_REGISTRY[metric].domains for metric in named_metrics(question)):
        return PlannerAnalysis.unsupported(NO_SALES[scope.no_sales])
    return ticket.model_copy(update={"question": question})


def after_planner(built: PlanBuildResult, scope: DataScope) -> PlanBuildResult | PlannerAnalysis:
    """Return the result without buttons that lead nowhere, or the refusal when its plan reads what the shop does not have."""
    if scope.no_sales and built.plan is not None and any(query.domain == Domain.SALES for query in built.plan.queries):
        return PlannerAnalysis.unsupported(NO_SALES[scope.no_sales])
    if built.error is None or not built.error.suggestions:
        return built
    kept = [chip for chip in built.error.suggestions if set(_named(chip)) <= scope.channels and not (scope.no_sales and _needs_sales(chip))]
    return replace(built, error=built.error.model_copy(update={"suggestions": kept})) if kept else built


def _needs_sales(chip: str) -> bool:
    named = named_metrics(chip)
    return _sales_only(named) or any(Domain.SALES in METRIC_REGISTRY[metric].domains for metric in named)
