"""Every number an insight writes must come from the verified claim catalog ("không bịa số").

``unverified_numbers(text, catalog)`` pulls each numeric token out of Vietnamese prose (``62%``, ``1,5 triệu``,
``850.000 đ``, ``ROAS 3,4x``, ``gấp 3 lần``), converts its unit, and looks for a catalog value it could be a
rounding of. Allowed values: every fact value (measure / numerator / denominator) and claim ``expected`` value,
plus, inside one claim, the ratio / difference / relative change between its operands (so "tăng 67%" or
"gấp 2,7 lần" can be checked). Tokens that are not metrics are dropped first: periods (``10/2026``,
``tháng 9``, ``Q4``), years, ranks (``top 3``, ``thứ 2``), counts (``3 chiến dịch``), digits inside identifiers.

Tolerance follows what was displayed: ``62%`` covers [61.5, 62.5); approximate words (``khoảng``, ``gần``,
``hơn``...) right before the number widen it to 10% relative. Decimal separators are ambiguous in Vietnamese
(``1.500`` = 1500, ``1.5`` = 1.5), so both readings are tried.
"""

import re
from decimal import Decimal, InvalidOperation
from itertools import permutations

from src.services.verified_claim_catalog import VerifiedClaimCatalog

_SCALE = {
    "tỷ": Decimal(10) ** 9, "tỉ": Decimal(10) ** 9,
    "triệu": Decimal(10) ** 6, "tr": Decimal(10) ** 6,
    "nghìn": Decimal(10) ** 3, "ngàn": Decimal(10) ** 3, "k": Decimal(10) ** 3,
}
_UNIT = r"%|tỷ|tỉ|triệu|tr\b|nghìn|ngàn|k\b|đồng|đ\b|vnd\b|lần|x\b"
_NUMBER = re.compile(
    rf"(?<![\w.,])(-?\d+(?:[.,]\d+)*)\s*({_UNIT})?",
    re.IGNORECASE,
)
_APPROX = re.compile(r"(khoảng|gần|xấp xỉ|hơn|trên|dưới|chưa tới|chưa đến|tầm|cỡ|~)\s*$", re.IGNORECASE)
# Non-metric numbers, removed before extraction (replaced by spaces so offsets of the rest are unchanged).
_NOT_METRIC = re.compile(
    r"\b\d{1,2}/\d{4}\b|\b\d{4}-\d{2}(?:-\d{2})?\b|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"
    r"|\b(?:tháng|quý|tuần|năm|ngày|kỳ|top|thứ|hạng|vị trí|nhóm|bước|giai đoạn|q|t)\s*\d+\b"
    r"|\b(?:19|20)\d{2}\b(?!\s*(?:tỷ|tỉ|triệu|nghìn|ngàn|đồng|%))"
    r"|\b\d+\s*(?:chiến dịch|kênh|kỳ|tháng|quý|tuần|ngày|năm|campaign|nguồn|chỉ số|lần liên tiếp)\b"
    # digit-led identifiers (``2nd``, ``3ad``), but never a number glued to its unit (``5triệu``, ``2tỷ``, ``3lần``)
    r"|[a-z_]\w*\d\w*|\b\d+(?!(?:k|x|tr|đ|vnd)\b|tỷ|tỉ|triệu|nghìn|ngàn|lần)[a-z_]\w*",
    re.IGNORECASE,
)
_APPROX_TOLERANCE = Decimal("0.10")


def _readings(raw: str) -> set[Decimal]:
    """Both plausible readings of a Vietnamese / English formatted number."""
    out = set()
    digits = raw.lstrip("-")
    sign = -1 if raw.startswith("-") else 1
    for thousands, decimal in ((".", ","), (",", ".")):
        parts = digits.split(decimal)
        if len(parts) > 2:
            continue
        whole = parts[0].split(thousands)
        if len(whole) > 1 and any(len(group) != 3 for group in whole[1:]):
            continue
        try:
            out.add(sign * Decimal("".join(whole) + ("." + parts[1] if len(parts) == 2 else "")))
        except InvalidOperation:
            continue
    return out


def _half_unit(value: Decimal) -> Decimal:
    """Half of the last displayed digit of a parsed reading: 62 → 0.5, 1.5 → 0.05, 1500000 → 0.5."""
    return Decimal("0.5").scaleb(min(value.as_tuple().exponent, 0))


def allowed_values(catalog: VerifiedClaimCatalog) -> set[Decimal]:
    """Absolute values a correct insight may display (raw facts + per-claim ratios / differences / changes)."""
    facts = {fact.fact_id: fact for fact in catalog.facts}
    values: set[Decimal] = set()
    for fact in catalog.facts:
        for part in (fact.measure, fact.numerator, fact.denominator):
            if part is not None and part.value is not None:
                values.add(abs(part.value))
    for claim in catalog.claims:
        if claim.expected is not None and claim.expected.value is not None:
            values.add(abs(claim.expected.value))
        operands = [facts[ref].measure.value for ref in claim.fact_ids
                    if ref in facts and facts[ref].measure is not None and facts[ref].measure.value is not None]
        for a, b in permutations(operands, 2):
            values.add(abs(a - b))
            if b:
                values.add(abs(a / b))
                values.add(abs((a - b) / b))
    return values


def _supported(candidates: list[tuple[Decimal, Decimal]], approx: bool, allowed: set[Decimal]) -> bool:
    for shown, tolerance in candidates:
        shown = abs(shown)
        for value in allowed:
            limit = max(tolerance, value * _APPROX_TOLERANCE) if approx else tolerance
            # +1e-6 relative: catalog ratios are rounded to six places.
            if abs(value - shown) <= limit + value * Decimal("0.000001"):
                return True
    return False


def unverified_numbers(text: str | None, catalog: VerifiedClaimCatalog) -> list[str]:
    """Numeric tokens in ``text`` that match no catalog value, e.g. ``["80%"]``; ``[]`` when all check out."""
    if not text:
        return []
    clean = text
    allowed = allowed_values(catalog)
    for name in {operand.subject for claim in catalog.claims for operand in claim.operands}:
        clean = re.sub(re.escape(name), lambda m: " " * len(m.group()), clean, flags=re.IGNORECASE)
    clean = _NOT_METRIC.sub(lambda m: " " * len(m.group()), clean)
    bad = []
    for match in _NUMBER.finditer(clean):
        raw, unit = match.group(1), (match.group(2) or "").lower()
        approx = bool(_APPROX.search(clean[: match.start()]))
        scale = Decimal("0.01") if unit == "%" else _SCALE.get(unit, Decimal(1))
        candidates = [(value * scale, _half_unit(value) * scale) for value in _readings(raw)]
        if candidates and not _supported(candidates, approx, allowed):
            bad.append(match.group(0).strip())
    return bad
