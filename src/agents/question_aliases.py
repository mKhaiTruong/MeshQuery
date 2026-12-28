"""Vietnamese alias catalog (``catalog/aliases.yaml``) and the Planner's question normalizer."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from types import MappingProxyType
from unicodedata import normalize

import yaml

from src.agents.bare_periods import spell_bare_periods
from src.agents.channel_retraction import retract_channel
from src.agents.channel_typos import fix_channel_typos
from src.agents.metric_typos import fix_roas_typos

ALIASES_PATH = Path(__file__).resolve().parents[2] / "catalog" / "aliases.yaml"
# Tên hiển thị của kênh catalog: alias kênh trong câu được thay bằng tên này để LLM / verifier
# thấy "Google" thay vì "gg". Kênh chưa có ở đây giữ tên catalog.
CHANNEL_DISPLAY = MappingProxyType({"google": "Google", "facebook": "Facebook", "tiktok": "TikTok", "email": "Email"})


@dataclass(frozen=True, eq=False)  # hash theo identity → dùng được làm key cho @cache
class AliasCatalog:
    """Parsed alias file; every alias key is casefolded and single-spaced.

    Attributes:
        channels: Channel alias -> catalog channel, e.g. ``{"gg": "google"}``.
        phrases: Metric / period phrase alias -> canonical text, replaced unconditionally.
        money_units: Money unit alias -> canonical unit, e.g. ``{"củ": "triệu"}``.
        money_leads: Words that may precede a money unit instead of a number ("mấy").
        period_words: Period word alias -> (canonical word, regex the following number must match).
            A plain number written before the word ("6 thang") also qualifies.
    """

    channels: Mapping[str, str]
    phrases: Mapping[str, str]
    money_units: Mapping[str, str]
    money_leads: tuple[str, ...]
    period_words: Mapping[str, tuple[str, str]]


def _key(text: str) -> str:
    return " ".join(normalize("NFC", str(text)).casefold().split())


def _invert(section: Mapping[str, list[str]]) -> dict[str, str]:
    inverted = {}
    for canonical, aliases in section.items():
        for alias in aliases:
            inverted[_key(alias)] = str(canonical)
    return inverted


@cache
def load_aliases(path: Path = ALIASES_PATH) -> AliasCatalog:
    """Load and index the alias YAML file once per path.

    Args:
        path: YAML file with ``channels``, ``metrics``, ``negations``, ``question_words``,
            ``keep_tails``, ``money_units``, ``money_leads``, ``period_phrases`` and ``period_words`` sections;
            ``unaccented_words`` is optional.

    Returns:
        The indexed catalog, with aliases keyed by their casefolded spelling.

    Raises:
        OSError: If the file cannot be read.
        KeyError: If a required section is missing.
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return AliasCatalog(
        channels=MappingProxyType({_key(alias): _key(name) for alias, name in data["channels"].items()}),
        phrases=MappingProxyType({
            **_invert(data["metrics"]), **_invert(data["negations"]), **_invert(data["question_words"]),
            **_invert(data["keep_tails"]), **_invert(data["period_phrases"]),
            **_invert(data.get("unaccented_words") or {}),
        }),
        money_units=MappingProxyType(_invert(data["money_units"])),
        money_leads=tuple(_key(word) for word in data["money_leads"]),
        period_words=MappingProxyType({
            _key(alias): (str(word), str(spec["number"]))
            for word, spec in data["period_words"].items()
            for alias in spec["aliases"]
        }),
    )


def _alternation(aliases) -> str:
    # Cụm dài trước để "dt quy gan" thắng "dt"; khoảng trắng trong alias khớp mọi \s+.
    ordered = sorted(aliases, key=len, reverse=True)
    return "|".join(r"\s+".join(map(re.escape, alias.split())) for alias in ordered)


@cache
def _period_rules(catalog: AliasCatalog) -> tuple[tuple[re.Pattern[str], object], ...]:
    # Dấu "-" còn có thể là phép trừ tiền: "tháng 10-20 triệu" không phải tháng 10/2020 → giữ nguyên.
    units = _alternation({*catalog.money_units, *map(_key, catalog.money_units.values()), "nghìn", "nghin", "ngàn", "ngan", "ty", "k", "%"})
    loose_period = re.compile(rf"{_LOOSE_PERIOD}(?:\.|-(?!\d+\s*(?:{units})(?!\w))){_LOOSE_PERIOD_YEAR}", re.IGNORECASE)
    # Số sau dấu ngăn là tiền / số lượng ("tháng 10 - 2030 triệu", "tháng 10, 2026 đơn") thì không phải năm.
    counted = rf"(?!\s*(?:{units}|{_COUNTED})(?!\w))"
    return (
        (_ARROW_BETWEEN_PERIODS, " đến "),
        (re.compile(rf"{_PERIOD_HEAD}(?:{_ODD_JOINT}(?P<year>20[23]\d)(?!\w)(?![/.-]\d){counted}\)?|\s*[-–—]\s*(?P<short>[23]\d)(?!\w)(?![/.-]\d)(?!\s*tháng|\s*thang){counted})", re.IGNORECASE), _join_year),
        (_ODD_HEAD, r"tháng \g<number>"),
        (_SPACED_YEAR, r"\1/\2"),
        # "t11.26", "tháng 11-2026" → viết bằng "/" trước tiên, để mọi luật kỳ bên dưới chỉ phải đọc 1 kiểu.
        (loose_period, r"\g<period>/\g<year>"),
        # Tháng trơn nối với tháng có năm ("t8 den t10/2026", "t8-t11/26") chạy trước khi "t10/2026" bị nở.
        (_BARE_T_BEFORE_PERIOD, _expand_bare_t),
        # Kỳ viết tắt chạy đầu: "T9/26" → "tháng 9/2026" trước khi luật "k" xét "tháng … k".
        (_ABBREVIATED_PERIOD, _expand_abbreviated_period),
    )


@cache
def _rules(catalog: AliasCatalog) -> tuple[tuple[re.Pattern[str], object], ...]:
    flags = re.IGNORECASE
    phrase = re.compile(rf"(?<!\w)(?:{_alternation(catalog.phrases)})(?!\w)", flags)
    channel = re.compile(rf"(?<!\w)(?:{_alternation(catalog.channels)})(?!\w)", flags)
    period = re.compile(
        "|".join(
            rf"(?<!\w){_alternation([alias])}(?=\s+{number})" for alias, (_, number) in catalog.period_words.items()
        ),
        flags,
    )
    period_after_number = re.compile(
        rf"(?P<lead>(?<![\w.,/])\d+\s+)(?P<word>{_alternation(catalog.period_words)})(?!\w)", flags,
    )
    # Số sau "/" là năm / ngày tháng, không phải tiền ("tháng 10/2026 tr gg"), giống _K_AFTER_MONEY.
    money = re.compile(
        rf"(?P<lead>(?<![\w.,/])\d+(?:[.,]\d+)?|(?<!\w)(?:{_alternation(catalog.money_leads)}))"
        rf"(?P<space>\s*)(?P<unit>{_alternation(catalog.money_units)})(?!\w)",
        flags,
    )
    money_lead_before = re.compile(rf"(?<!\w)(?:{_alternation(catalog.money_leads)})\s*$", flags)
    names = _alternation(_channel_names(catalog))
    # "bo Email", "bo kenh gg": "bo" không dấu chỉ là "bỏ" khi ngay sau là kênh (có thể qua 1–2 từ đệm).
    # Không đổi từ ghép "toan bo" (toàn bộ); "bo phan" (bộ phận) bị loại vì "phan" không nằm trong tập đệm.
    bo_before_channel = re.compile(
        rf"(?<!\w)(?<!toan )(?<!toàn )bo(?=\s+(?:(?:{'|'.join(_CHANNEL_FILLERS)})\s+){{0,2}}(?:{names})(?!\w))", flags,
    )
    # "tru kenh gg": chỉ khi có chữ "kênh" ngay trước kênh. "tru gg ra" trơn giữ nguyên (J32: guard
    # _ascii_tru_before_channel của Planner hỏi lại kèm proposal).
    tru_before_labelled_channel = re.compile(rf"(?<!\w)tru(?=\s+(?:kenh|kênh)\s+(?:{names})(?!\w))", flags)
    return (
        *_period_rules(catalog),
        (phrase, lambda match: catalog.phrases[_key(match[0])]),
        (bo_before_channel, "bỏ"),
        (tru_before_labelled_channel, "trừ"),
        (_TU_DEN_BEFORE_MONTH, lambda match: _TU_DEN[match[0].casefold()]),
        (_SPENT_BUDGET, _expand_spent_budget),
        (_NHUNG_BEFORE_METRIC, "nhưng"),
        (_BN_AT_QUESTION_END, "bao nhiêu"),
        (channel, lambda match: _channel_display(catalog.channels[_key(match[0])])),
        (period, lambda match: catalog.period_words[_key(match[0])][0]),
        (period_after_number, lambda match: f"{match['lead']}{catalog.period_words[_key(match['word'])][0]}"),
        # "tháng 9/26" (năm 2 số sau "/") → "tháng 9/2026"; chạy sau khi "thang" đã thành "tháng".
        (_MONTH_SHORT_YEAR, _expand_month_short_year),
        (money, lambda match: f"{match['lead']} {catalog.money_units[_key(match['unit'])]}"),
        # Luật "k" chạy cuối: kỳ không dấu đã thành "tháng 10" nên _K_AFTER_PERIOD chỉ cần chữ có dấu.
        (_K_WORD, lambda match: _replace_k(match, money_lead_before)),
    )


# Kỳ có năm nhưng ngăn bằng "." / "-" ("t11.26", "Q3.2026", "thang 10-26"), viết dính nhau. Chỉ nhận năm 20–39 / 2020–2039
# (như short_year) nên "t8-11" vẫn là tháng 8 đến 11; phải có chữ tháng / quý đứng trước nên "ROAS 3.26" không bị đụng.
_LOOSE_PERIOD = r"(?<!\w)(?P<period>(?:t|(?:tháng|thang)\s+)(?:1[0-2]|0?[1-9])|(?:q|(?:quý|quy)\s+)[1-4])"
# "tháng 10 - 2026", "t10, 2026", "quý 4 (2026)", "tháng 10 của năm 2026": dấu ngăn nào cũng là "/" (Khuê gõ 2026-12-28, app hỏi
# lại năm dù năm nằm ngay đó). 4 số của năm nói rõ rồi; 2 số thì chỉ nhận sau dấu gạch. "tháng 10 năm 2026", "tháng 10/2026" vốn đọc được, giữ nguyên.
_PERIOD_HEAD = r"(?<!\w)(?P<period>(?:(?:tháng|thang|thg|th|t\.?)\s*(?:1[0-2]|0?[1-9])|(?:quý|quy|q)\s*[1-4]|(?:tuần|tuan)\s*(?:5[0-3]|[1-4]\d|0?[1-9]))(?!\d))"
_ODD_JOINT = r"(?:(?!\s+\d)[\s.,:;|()\\_–—-]{1,4}|(?:\s*,\s*|\s+(?=của|cua))(?:(?:của|cua)\s+)?(?:năm|nam)\s+)"
_COUNTED = r"đơn|don|chiến\s+dịch|chien\s+dich|campaigns?|khách|khach|sản\s+phẩm|san\s+pham|sp|cái|cai|lượt|luot|người|nguoi|đồng|dong|đ|vnd|vnđ"
# "tháng10/2026", "th10/2026", "thg 10 2026", "T.10 năm 2026": viết dính / viết tắt lạ, có năm đi kèm thì chắc là tháng.
_ODD_HEAD = re.compile(r"(?<!\w)(?:(?:tháng|thang)(?=\d)|(?:thg|th|t\.)\s*)(?P<number>1[0-2]|0?[1-9])(?=(?:\s*/\s*|\s+|\s+(?:năm|nam)\s+)20[23]\d(?!\w))", re.IGNORECASE)
_LOOSE_PERIOD_YEAR = r"(?P<year>(?:20)?[23]\d)(?!\w)(?![/.-]\d)"
# "t8 -> t11 2026" (Khuê gõ 2026-12-27): mũi tên giữa 2 kỳ là "đến"; "t11 2026" cách năm bằng dấu cách, đủ 4 số mới nhận.
_ARROW_BETWEEN_PERIODS = re.compile(r"(?<=\d)\s*(?:[-–—=]+>|→)\s*(?=(?:t|q|(?:tháng|thang|tuần|tuan|quý|quy)\s+)\d)", re.IGNORECASE)
_SPACED_YEAR = re.compile(r"(?<!\w)([tq](?:1[0-2]|0?[1-9]))\s+(20[23]\d)(?![\w/])(?![.,-]\d)", re.IGNORECASE)
# Kỳ viết tắt có năm mà Planner đã đọc chắc (PERIOD_TOKEN: t_month / q_number): "T9/26", "t10/2026",
# "Q4/26". Không nở "T10" thiếu năm ("T10k" mơ hồ) hay ngày "T9/26/1".
_ABBREVIATED_PERIOD = re.compile(
    r"(?<!\w)(?P<kind>[tq])(?P<number>1[0-2]|0?[1-9])\s*/\s*(?P<year>[0-9]{4}|[0-9]{2})(?!\w)(?![/-]\d)",
    re.IGNORECASE,
)
_PERIOD_WORD = {"t": "tháng", "q": "quý"}
# "t8" trơn (chưa có năm) đứng trước từ nối + một tháng khác có năm: "t8 den t10/2026", "t8-t11/26",
# "t10 voi t11/26", "t9 và tháng 10/2026". Nở thành "tháng 8" để luật dùng chung năm của Planner đọc được;
# "-" giữa hai tháng thành "đến" (khoảng tháng). "T10" đứng một mình vẫn giữ (mơ hồ, xem _ABBREVIATED_PERIOD).
_BARE_T_BEFORE_PERIOD = re.compile(
    r"(?<!\w)t(?P<number>1[0-2]|0?[1-9])(?![\w/])"
    r"(?P<joiner>\s*(?:-|–|—)\s*|\s+(?:den|đến|toi|tới|va|và|voi|với|so\s+voi|so\s+với)\s+|\s*,\s*)"
    r"(?=(?:t|tháng\s+|thang\s+)(?:1[0-2]|0?[1-9])\s*/\s*[0-9]{2,4}(?!\w))",
    re.IGNORECASE,
)
# "tháng 9/26": năm 2 số sau "/" (PERIOD_TOKEN của Planner chỉ nhận đủ 4 số ở dạng "tháng N/YYYY").
_MONTH_SHORT_YEAR = re.compile(r"(?<!\w)((?:tháng|thang)\s+)(1[0-2]|0?[1-9])\s*/\s*([0-9]{2})(?![\w/])(?!-\d)", re.IGNORECASE)
# "tu thang 8 den thang 11", "tu t8 den t10": "tu" / "den" chỉ là "từ" / "đến" ngay trước tháng.
_TU_DEN = {"tu": "từ", "den": "đến"}
_TU_DEN_BEFORE_MONTH = re.compile(r"(?<!\w)(?:tu|den)(?=\s+(?:tháng|thang|t)\s*(?:1[0-2]|0?[1-9])(?!\d))", re.IGNORECASE)
# "nhung" vừa là "nhưng" vừa là "những" ("nhung chien dich"): chỉ đổi khi ngay sau là một chỉ số / vế đối lập.
_NHUNG_BEFORE_METRIC = re.compile(
    r"(?<!\w)nhung(?=\s+(?:roas|dt|doanh|chi\s+phí|chi\s+phi|cp|lại|lai|thấp|thap|thực|thuc|đối|doi)(?!\w))",
    re.IGNORECASE,
)
# "tiêu nhiều ngân sách nhất" / "chi ít tiền nhất" (đã chi, AR12) = chi phí quảng cáo cao / thấp nhất.
# "ngân sách dự kiến / kế hoạch" là ngân sách chưa chi → ngoài phạm vi, giữ nguyên để Planner từ chối.
_SPENT_BUDGET = re.compile(
    r"(?<!\w)(?:tiêu(?:\s+tốn)?|chi|tieu(?:\s+ton)?)\s+(?P<amount>nhiều|nhieu|ít|it)?\s*"
    r"(?:ngân\s+sách|ngan\s+sach|tiền|tien)(?!\w)(?!\s+(?:dự\s+kiến|kế\s+hoạch|du\s+kien|ke\s+hoach))"
    r"(?P<most>\s+nhất|\s+nhat)?",
    re.IGNORECASE,
)
_LESS = {"ít", "it"}


def _expand_spent_budget(match: re.Match[str]) -> str:
    if match["most"]:
        return "chi phí quảng cáo " + ("thấp nhất" if (match["amount"] or "").casefold() in _LESS else "cao nhất")
    return "chi phí quảng cáo"


_CHANNEL_FILLERS = ("kenh", "kênh", "cac", "các", "ben", "bên", "cua", "của", "di", "đi")


def _channel_names(catalog: AliasCatalog) -> set[str]:
    return set(catalog.channels) | set(catalog.channels.values()) | {name.casefold() for name in CHANNEL_DISPLAY.values()}


def _join_year(match: re.Match[str]) -> str:
    return f"{match['period']}/{match['year'] or '20' + match['short']}"


def _expand_bare_t(match: re.Match[str]) -> str:
    joiner = match["joiner"]
    if joiner.strip() in {"-", "–", "—"}:
        joiner = " đến "
    return f"tháng {int(match['number'])}{joiner}"


def _expand_month_short_year(match: re.Match[str]) -> str:
    year = short_year(match[3])
    return match[0] if year is None else f"{match[1]}{int(match[2])}/{year}"


def short_year(digits: str) -> int | None:
    """Return 2000 + NN for a 2-digit year NN in 20–39, else None (same rule as planner._short_year)."""
    value = int(digits)
    return 2000 + value if 20 <= value <= 39 else None


def _expand_abbreviated_period(match: re.Match[str]) -> str:
    """Rewrite "T9/26" as "tháng 9/2026" and "Q4/26" as "quý 4/2026"; keep it when unsure.

    A quarter above 4 or a 2-digit year outside 20–39 ("T9/99") is kept so the period
    guard asks back instead of guessing.
    """
    kind, number, year = match["kind"].casefold(), int(match["number"]), match["year"]
    if kind == "q" and number > 4:
        return match[0]
    full_year = int(year) if len(year) == 4 else short_year(year)
    if full_year is None:
        return match[0]
    return f"{_PERIOD_WORD[kind]} {number}/{full_year}"


# "bn" vừa là "bao nhiêu" vừa là "bạn" ("chào bn", "bn xem giúp"): chỉ đổi khi đứng cuối vế hỏi, tức
# theo sau chỉ có tiểu từ "v / vậy / thế / nhỉ / r / rồi / ạ" rồi "?" hoặc hết câu ("hết bn v?", "còn bn").
_BN_AT_QUESTION_END = re.compile(
    r"(?<!\w)bn(?=(?:\s+(?:v|vậy|thế|nhỉ|r|rồi|ạ)(?!\w))*\s*(?:\?|[.!]*\s*$))", re.IGNORECASE
)

# "k" đứng riêng hoặc dính sau số ("500k"), không nằm trong từ ("ok", "kg").
_K_WORD = re.compile(r"(?<![^\W\d_])k(?!\w)", re.IGNORECASE)
# Kỳ ngay trước, cách "k" ít nhất một khoảng trắng: "tháng 10 k", "T10/26 k", "quý 2 k", "năm 2026 k".
_K_AFTER_PERIOD = re.compile(r"(?<!\w)(?:tháng|quý|năm|t)\s*\d{1,4}(?:/\d{2,4})?\s+$", re.IGNORECASE)
# Số tiền ngay trước (dính hoặc cách): "500k", "500 k", "1,5k"; số sau "/" là ngày tháng, không phải tiền.
_K_AFTER_MONEY = re.compile(r"(?<![\w.,/])\d+(?:[.,]\d+)?(?P<space>\s*)$")


def _channel_display(name: str) -> str:
    return CHANNEL_DISPLAY.get(name, name)


def _replace_k(match: re.Match[str], money_lead_before: re.Pattern[str]) -> str:
    """Resolve "k" by context (chốt A): "không" after a period or with no number, "nghìn" after money.

    Anything else ("mấy k", "T10k", "9/2026 k") is kept so the clarification guard can ask back.
    """
    before = match.string[:match.start()]
    if _K_AFTER_PERIOD.search(before):
        return "không"
    if money := _K_AFTER_MONEY.search(before):
        return "nghìn" if money["space"] else " nghìn"
    if money_lead_before.search(before) or before.rstrip()[-1:].isdigit():
        return match[0]
    return "không"


def spell_periods(text: str, fallback: str | None = None) -> str:
    """Spell only the periods in full ("t11.26" -> "tháng 11/2026"); every other word stays as typed.

    ``fallback`` is the unit of a "11/2026" when the text names no unit (see ``bare_periods.py``).
    """
    result = spell_bare_periods(text, fallback)
    for pattern, replace in _period_rules(load_aliases()):
        result = pattern.sub(replace, result)
    return _MONTH_SHORT_YEAR.sub(_expand_month_short_year, result)


def normalize_question(text: str, catalog: AliasCatalog | None = None) -> str:
    """Rewrite shorthand / unaccented Vietnamese aliases into the catalog's canonical wording.

    Rules: "10/2026" takes the unit the question already names ("tuần 9/2026 và 10/2026" -> "… tuần 10/2026", else kept
    and asked back, see ``bare_periods.py``);
    abbreviated periods with a year first ("T9/26", "T9.26", "T9-26" -> "tháng 9/2026",
    "Q4/26" -> "quý 4/2026", 2-digit years only 20–39); then ``catalog/aliases.yaml``: metric,
    negation, question-word ("bao nhieu" -> "bao nhiêu"), keep-tail ("thi giu" -> "thì giữ")
    and period phrases always; "bn" -> "bao nhiêu" only at the end of a question
    ("hết bn v?", not "chào bn"); channel
    aliases always, as the channel's display name ("gg ads" -> "Google", "fb" -> "Facebook")
    so the LLM and the verifier never see the shorthand; money units only after a number
    or "mấy"/"bao nhiêu"; unaccented period words only next to a number ("thang 9",
    "6 thang"). Ambiguous words ("dt" alone, plain "doanh thu", "ROAS", "tru", "tt") are
    untouched.

    Args:
        text: The ticket question as written.
        catalog: Alias catalog to use; defaults to the repository file.

    Returns:
        The normalized question, e.g. "dt qg T9/26 ko tinh gg dc mấy củ" ->
        "doanh thu quy gán tháng 9/2026 không tính Google dc mấy triệu".
    """
    catalog = catalog or load_aliases()
    result = fix_roas_typos(normalize("NFC", text))  # "raos bc" → "ROAS bc" trước khi alias đọc "roas bc"
    result = spell_bare_periods(result)  # trước mọi luật kỳ: các luật sau chỉ phải đọc "tháng 10/2026"
    for pattern, replace in _rules(catalog):
        result = pattern.sub(replace, result)
    # Gõ sai tên kênh sát kỳ ("t10 fv", "t11 titokk") → tên kênh (HO1 K69); chạy sau cùng để kỳ đã chuẩn hoá.
    names = {name: catalog.channels.get(name, name) for name in _channel_names(catalog)}
    result = fix_channel_typos(result, names, _channel_display)
    # "FB vs Email, à thôi bỏ email đi" → "chỉ Facebook" (HO1 K77): khách rút lại 1 trong 2 kênh vừa nêu.
    return retract_channel(result, CHANNEL_DISPLAY.values())
