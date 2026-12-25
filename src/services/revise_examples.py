"""Câu góp ý mẫu cho Analyst, tính từ chính plan đang xem: câu nào cũng phải làm plan KHÁC đi.

Khuê 2026-12-25: bấm ✗ ở "September 2026" mà chip lại ghi "Đổi kỳ sang tháng 9/2026" (danh sách cũ viết cứng).
Web tính y hệt cho từng thẻ ở ``web/lib/plan-cards.ts``; hai bên cùng chạy ``tests/fixtures/revise-examples.json``.
"""

import re
from decimal import Decimal

from src.agents.query_registry import data_coverage, normalize_channels
from src.models.schemas import OperationType, QueryPlan

_CHANNELS = {"tiktok": "TikTok", "facebook": "Facebook", "google": "Google", "email": "Email"}


def revise_examples(plan: QueryPlan) -> list[str]:
    """Return change requests that fit ``plan``, e.g. ``["Đổi kỳ sang tháng 10/2026", "Chỉ lấy TikTok", "Lấy top 5"]``."""
    return [*_period(plan), *_channels(plan), *_rule(plan)]


def _period(plan: QueryPlan) -> list[str]:
    # Chỉ khi plan đọc đúng 1 tháng; so sánh / xu hướng có nhiều kỳ nên 1 câu mẫu không nói rõ đổi kỳ nào.
    periods = {query.period for query in plan.queries}
    found = re.fullmatch(r"(\d{4})-(\d{2})", next(iter(periods))) if len(periods) == 1 else None
    if found is None or any(op.op == OperationType.COMPARE_PERIOD for op in plan.operations):
        return []
    month = int(found[1]) * 12 + int(found[2]) - 1
    covers = data_coverage().values()
    first = max(item.first_month for item in covers)
    last = min(item.last_month for item in covers)
    near = [m for m in (month - 1, month + 1) if first.year * 12 + first.month - 1 <= m <= last.year * 12 + last.month - 1]
    return [f"Đổi kỳ sang tháng {m % 12 + 1}/{m // 12}" for m in near]


def _channels(plan: QueryPlan) -> list[str]:
    only = normalize_channels(plan.params.channels) or []
    without = normalize_channels(plan.params.exclude_channels) or []
    if only:
        # Đang có đúng 1 kênh → đổi sang kênh khác; đang có vài kênh → thu lại còn 1.
        picks = [c for c in _CHANNELS if c not in without and ((c in only) if len(only) > 1 else (c not in only))]
        return [f"Chỉ lấy {_CHANNELS[c]}" for c in picks[:2]]
    if without:
        kept = [c for c in _CHANNELS if c not in without]
        return [f"Chỉ lấy {_CHANNELS[c]}" for c in kept[:1]] + [f"Không loại {_CHANNELS.get(without[0], without[0])} nữa"]
    return ["Chỉ lấy TikTok", "Loại thêm Facebook"]


def _rule(plan: QueryPlan) -> list[str]:
    for op in plan.operations:
        if op.op == OperationType.FLAG_ROAS_GAP:
            return ["Ngưỡng 70%" if plan.params.low_ratio == 0.8 else "Ngưỡng 80%"]
        if op.op == OperationType.RANK_METRIC:
            return ["Lấy top 3" if op.args.get("limit") == 5 else "Lấy top 5"]
        if op.op == OperationType.FILTER_METRIC and op.args.get("unit") == "VND":
            return ["Ngưỡng 200 triệu" if Decimal(str(op.args["value"])) == 300_000_000 else "Ngưỡng 300 triệu"]
    return []
