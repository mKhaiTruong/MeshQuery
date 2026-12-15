"""Every number an insight writes must come from the verified claim catalog ("không bịa số").

``unverified_numbers(text, catalog)`` pulls each numeric token out of Vietnamese prose (``62%``, ``1,5 triệu``,
``850.000 đ``, ``ROAS 3,4x``, ``gấp 3 lần``), converts its unit, and looks for a catalog value it could be a
rounding of. Allowed values: every fact value (measure / numerator / denominator) and claim ``expected`` value,
plus, inside one claim, the ratio / difference / relative change between its operands (so "tăng 67%" or
"gấp 2,7 lần" can be checked). Tokens that are not metrics are dropped first: periods (``10/2026``,
``tháng 9``, ``Q4``), years, ranks (``top 3``, ``thứ 2``), counts (``3 chiến dịch``), digits inside identifiers.

Tolerance follows what was displayed: ``62%`` covers [61.5, 62.5); approximate words right before the number
widen it to 10% relative. Neutral words (``khoảng``, ``gần``, ``tầm``...) go both ways; directional words must
also point the right way: ``trên`` / ``hơn`` X needs the true value in [X, X + 10%], ``dưới`` / ``chưa tới`` X
needs it in [X − 10%, X] ("trên 60%" when the truth is 56,6% is a made-up claim, Khuê 2026-12-15).

Numbers are bound to campaigns, sentence by sentence: a value derived from campaign facts only counts when every
campaign it is about is named in the same sentence (or the sentence names none and no aggregate word such as
``toàn bộ`` / ``tổng``). So a fake number that happens to equal another campaign's value, or a ratio between
unrelated facts, is still caught ("ROAS Sales của alpha chỉ 0,4" when 0,39 is beta's ratio). Decimal separators are ambiguous in Vietnamese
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
_UP_WORDS = {"hơn", "trên"}
_DOWN_WORDS = {"dưới", "chưa tới", "chưa đến"}
# Sentence talks about the whole population → only population values (not one campaign's) may back its numbers.
_AGGREGATE = re.compile(r"toàn bộ|\btổng\b|tất cả|trung vị", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.!?;](?=\s|$)|\n")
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


def _bound_values(catalog: VerifiedClaimCatalog) -> list[tuple[Decimal, frozenset[str]]]:
    """Like ``allowed_values`` but each value carries the campaigns it is about (population subjects carry none)."""
    facts = {fact.fact_id: fact for fact in catalog.facts}

    def names(*fs) -> frozenset[str]:
        return frozenset(f.subject for f in fs if f.subject_kind == "campaign")

    out: list[tuple[Decimal, frozenset[str]]] = []
    for fact in catalog.facts:
        for part in (fact.measure, fact.numerator, fact.denominator):
            if part is not None and part.value is not None:
                out.append((abs(part.value), names(fact)))
    for claim in catalog.claims:
        members = [facts[ref] for ref in claim.fact_ids if ref in facts]
        if claim.expected is not None and claim.expected.value is not None:
            out.append((abs(claim.expected.value), names(*members)))
        operands = [f for f in members if f.measure is not None and f.measure.value is not None]
        for fa, fb in permutations(operands, 2):
            a, b = fa.measure.value, fb.measure.value
            pair = names(fa, fb)
            out.append((abs(a - b), pair))
            if b:
                out.append((abs(a / b), pair))
                out.append((abs((a - b) / b), pair))
    return out


def _sentence_at(text: str, pos: int) -> str:
    start = 0
    for end in _SENTENCE_END.finditer(text):
        if end.start() >= pos:
            return text[start:end.start()]
        start = end.end()
    return text[start:]


def _allowed_for(sentence: str, bound: list[tuple[Decimal, frozenset[str]]], campaigns: set[str]) -> set[Decimal]:
    mentioned = {n for n in campaigns if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", sentence, re.IGNORECASE)}
    if not mentioned and not _AGGREGATE.search(sentence):
        return {value for value, _ in bound}  # câu không nêu chiến dịch nào (vd "Nó tăng 600 nghìn"): không ràng buộc
    return {value for value, who in bound if who <= mentioned}


def _supported(candidates: list[tuple[Decimal, Decimal]], approx: str | None, allowed: set[Decimal]) -> bool:
    """``approx`` = the approximate word before the number (lower-case) or None."""
    for shown, tolerance in candidates:
        shown = abs(shown)
        for value in allowed:
            slack = tolerance + value * Decimal("0.000001")  # +1e-6 relative: catalog ratios are rounded to six places.
            if approx in _UP_WORDS:
                ok = shown - slack <= value <= shown * (1 + _APPROX_TOLERANCE) + slack
            elif approx in _DOWN_WORDS:
                ok = shown * (1 - _APPROX_TOLERANCE) - slack <= value <= shown + slack
            elif approx:
                ok = abs(value - shown) <= max(tolerance, value * _APPROX_TOLERANCE) + value * Decimal("0.000001")
            else:
                ok = abs(value - shown) <= slack
            if ok:
                return True
    return False


def unverified_numbers(text: str | None, catalog: VerifiedClaimCatalog) -> list[str]:
    """Numeric tokens in ``text`` that match no catalog value, e.g. ``["80%"]``; ``[]`` when all check out."""
    if not text:
        return []
    clean = text
    bound = _bound_values(catalog)
    campaigns = {f.subject for f in catalog.facts if f.subject_kind == "campaign"}
    for name in {operand.subject for claim in catalog.claims for operand in claim.operands}:
        clean = re.sub(re.escape(name), lambda m: " " * len(m.group()), clean, flags=re.IGNORECASE)
    clean = _NOT_METRIC.sub(lambda m: " " * len(m.group()), clean)
    bad = []
    for match in _NUMBER.finditer(clean):
        raw, unit = match.group(1), (match.group(2) or "").lower()
        word = _APPROX.search(clean[: match.start()])
        approx = word.group(1).lower() if word else None
        allowed = _allowed_for(_sentence_at(text, match.start()), bound, campaigns)
        scale = Decimal("0.01") if unit == "%" else _SCALE.get(unit, Decimal(1))
        candidates = [(value * scale, _half_unit(value) * scale) for value in _readings(raw)]
        if candidates and not _supported(candidates, approx, allowed):
            bad.append(match.group(0).strip())
    return bad
