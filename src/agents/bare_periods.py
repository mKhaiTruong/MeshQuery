"""Normalizer step: kỳ viết "3/2026", không có chữ tháng / tuần / quý (GitHub issue #1, #3).

Luật (Khuê 2026-12-25):
- Câu có sẵn 1 loại kỳ → số trần đi theo loại đó: "tuần 9/2026 so với 10/2026" → "tuần 9/2026 so với tuần 10/2026".
- Câu không có loại nào (hoặc có 2 loại, hoặc số không hợp: "quý 2/2026 và 10/2026") → không đoán: ``bare_period_chips`` cho
  các nút "Tháng 3/2026" · "Tuần 3/2026" · "Quý 3/2026", Manager bấm rồi câu mới đi tiếp.

Bấm nút xong, câu trả lời được viết thẳng vào câu hỏi: "chi phí 3/2026" + "Tuần 3/2026" → "chi phí tuần 3/2026". Phần còn lại của
app nhận đúng câu như khi Manager gõ đủ chữ từ đầu.

Kèm theo: tuần / quý thiếu năm mượn năm của kỳ ngay sau nó ("q3 và q4/2026"; tháng đã có luật riêng ở planner_periods), "w36" → "tuần 36".
"""

import re
from dataclasses import dataclass
from datetime import date
from unicodedata import normalize

from src.agents.planner_patterns import _strip_accents

MONTH, WEEK, QUARTER = UNITS = ("tháng", "tuần", "quý")
_UNIT_OF = {
    "tháng": MONTH, "thang": MONTH, "t": MONTH,
    "tuần": WEEK, "tuan": WEEK, "week": WEEK, "w": WEEK,
    "quý": QUARTER, "quy": QUARTER, "quí": QUARTER, "qui": QUARTER, "q": QUARTER,
}
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
_S = r"[^\S\n]*"  # chỉ nhìn trong cùng dòng: dòng sau là câu trả lời

# Mọi con số có thể là kỳ: "10/2026", "tuần 36", "q3", "quý IV/2026", "8" trong "từ 8 đến 10/2026".
# Không lấy: đuôi ngày đầy đủ "31/10/2026", năm 2 số "10/26", số lẻ "0.8", tháng của kỳ ISO "2026-10".
_ITEM = re.compile(
    rf"(?<![\w/.,])(?<![^/\d]\d{{4}}-)(?<!^\d{{4}}-)(?:(?P<word>{'|'.join(sorted(_UNIT_OF, key=len, reverse=True))}){_S})?"
    rf"(?P<number>\d{{1,2}}|iv|i{{1,3}})(?!\w)"
    rf"(?:{_S}(?P<slash>/){_S}(?P<year>\d{{4}})(?!\w)|{_S}n[ăa]m{_S}(?P<nam>\d{{4}})(?!\w))?(?!{_S}/)(?!\.\d)",
)
_YEAR = re.compile(r"20[23]\d")

# Các regex dưới chạy trên bản bỏ dấu.
_JOINER = re.compile(rf"{_S}(?:(?:[,\-–—→+&~]|(?:va|voi|vs|so|den|toi|cho|het|hoac|hay|sang|qua|to)(?!\w)\.?){_S})+")
_RANGE = re.compile(r"[-–—→~]|(?<!\w)(?:den|toi|to)(?!\w)")
_DASH = re.compile(rf"{_S}[-–—]{_S}")
_COUNT_BEFORE = re.compile(rf"(?:(?<!\w)(?:top|hang|tren|duoi|hon|qua|bang|nguong|la|so|roas)|[<>=≤≥]){_S}\Z")  # "top 5 và 10/2026"
# "tháng" gõ sai, "ngày 5 10/2026": không chắc là gì → để nguyên cả câu cho luồng cũ hỏi lại.
_ODD = re.compile(rf"(?<!\w)(?:thang[a-z]|thnag|tahng|thagn|thag|thg|ngay){_S}\d{{1,2}}(?!\d)(?!{_S}/{_S}\d{{1,2}}{_S}/)")

# Chữ chỉ loại kỳ đứng không có số ("tháng này (10/2026)"). Độ dài ("3 tháng") và cách chia ("theo tuần") không nói 10/2026 là gì.
# "quy" không dấu phải kèm số hoặc "này / trước…" mới là quý: "doanh thu quy gan", "quy mô", "quy đổi" thì không (Khuê 2026-12-25).
_QUARTER_WORD = (
    r"qu[ýí](?!\s+(?:g[áa]n|khách|vị|anh|chị|cô|bác|ông|bà|công|cty|sếp|bạn))"
    r"|qu[yi](?=\s+(?:này|nay|trước|truoc|sau|vừa|vua|qua|rồi|roi)(?!\w))"
)
_NOT_A_KIND = r"(?<![\d]\s)(?<!\d)(?<!theo )(?<!từng )(?<!tung )(?<!mỗi )(?<!moi )(?<!hàng )(?<!hằng )(?<!hang )(?<!các )(?<!cac )"
_KIND_WORD = re.compile(
    rf"{_NOT_A_KIND}(?<!\w)(?:(?P<tháng>tháng|thang)|(?P<tuần>tuần|tuan)|(?P<quý>{_QUARTER_WORD}))(?!\w)"
)
# Trong câu trả lời ("quy nhé", "theo quy"): thêm "quy" trơn đứng cuối. "Dùng doanh thu quy gán" vẫn không phải quý.
_ANSWER_KIND = re.compile(
    rf"(?<!\w)(?P<word>tháng|thang|tuần|tuan|week|{_QUARTER_WORD}|qu[yi](?=\W*(?:(?:nhé|nhe|nha|nhá|ạ|a|đi|di|thôi|thoi)\W*)*\Z))(?!\w)"
)
_ANSWER_FILLER = re.compile(r"(?<!\w)(?:là|la|theo|ý|y|tôi|toi|mình|minh|nhé|nhe|nha|ạ|a|đi|di|thôi|thoi|nhá|của|cua|năm|nam)(?!\w)|[\s,.!()\"“”]")


@dataclass(frozen=True)
class _Item:
    start: int
    end: int
    number: int
    year: int | None
    unit: str | None  # loại viết sẵn ngay trước số
    letter_w: bool
    slash: bool  # "10/2026"; False = thiếu năm hoặc "10 năm 2026"
    roman: bool

    def fits(self, unit: str, year: int) -> bool:
        if self.roman:
            return unit == QUARTER
        if unit == WEEK:
            try:
                return bool(date.fromisocalendar(year, self.number, 1))
            except ValueError:
                return False
        return 1 <= self.number <= (12 if unit == MONTH else 4)


@dataclass(frozen=True)
class _Chain:
    """Các kỳ nối nhau bằng "và / đến / so với / -": "tuần 36, 37 và 38/2026"."""

    items: tuple[_Item, ...]

    @property
    def bare(self) -> list[_Item]:
        return [item for item in self.items if item.unit is None]

    @property
    def unit(self) -> str | None:
        named = {item.unit for item in self.items if item.unit}
        return named.pop() if len(named) == 1 else None

    @property
    def mixed(self) -> bool:
        return len({item.unit for item in self.items if item.unit}) > 1

    def year(self, item: _Item) -> int:
        """Năm của kỳ, hoặc của kỳ gần nhất bên phải có năm."""
        return next(i.year for i in self.items[self.items.index(item):] if i.year is not None)

    def fits(self, unit: str) -> bool:
        return all(item.fits(unit, self.year(item)) for item in self.bare)


class _Text:
    """Một câu đã tách sẵn các kỳ."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.low, self.folded = text.lower(), _strip_accents(text).lower()
        self.items = [] if not len(text) == len(self.low) == len(self.folded) else [self._item(m) for m in _ITEM.finditer(self.low)]
        self.odd = bool(_ODD.search(self.folded))
        self.chains = [] if self.odd else self._chains()

    @staticmethod
    def _item(match: re.Match[str]) -> _Item:
        number, year = match["number"], match["year"] or match["nam"]
        return _Item(
            match.start(), match.end(), _ROMAN.get(number) or int(number), int(year) if year else None,
            _UNIT_OF.get(match["word"] or ""), match["word"] == "w", bool(match["slash"]), number in _ROMAN,
        )

    def _between(self, left: _Item, right: _Item) -> str:
        return self.folded[left.end:right.start]

    def _chains(self) -> list[_Chain]:
        groups: list[list[_Item]] = []
        for item in self.items:
            linked = groups and _JOINER.fullmatch(self._between(groups[-1][-1], item))
            groups[-1].append(item) if linked else groups.append([item])
        return [chain for group in groups if (chain := self._chain(group))]

    def _chain(self, group: list[_Item]) -> _Chain | None:
        """Bỏ những số không phải kỳ ở đầu chuỗi; ``None`` khi không còn kỳ nào cần đọc hoặc chuỗi không chắc."""
        while group and not self._is_period(group, 0):
            group = group[1:]
        last = max((i for i, item in enumerate(group) if item.year is not None), default=-1)
        if last < 0 or any(item.unit is None for item in group[last + 1:]):  # "8/2026 đến 10": mất đầu 10
            return None
        group = group[:last + 1]
        if any(item.unit is None and item.year is not None and not _YEAR.fullmatch(str(item.year)) for item in group):
            return None  # tỉ lệ "1/2000"
        return _Chain(tuple(group))

    def _is_period(self, group: list[_Item], index: int) -> bool:
        item = group[index]
        if item.unit or item.slash:
            return True
        # Số trần thiếu năm ("8" trong "từ 8 đến 10/2026"): phải nối tới kỳ sau bằng chữ, không chỉ dấu phẩy, và không phải số đếm.
        following = group[index + 1:]
        joined = any(self._between(a, b).strip(" ,") for a, b in zip([item, *following], following))
        return joined and not item.roman and item.year is None and not _COUNT_BEFORE.search(self.folded[:item.start])

    @property
    def kinds(self) -> set[str]:
        """Các loại kỳ câu đã nói ra: có số ("tuần 36") hoặc không ("tháng này")."""
        words = {name for match in _KIND_WORD.finditer(self.low) for name, found in match.groupdict().items() if found}
        return words | {item.unit for item in self.items if item.unit}

    def unit_for(self, chain: _Chain, fallback: str | None = None) -> str | None:
        """Loại mà số trần trong ``chain`` đi theo; ``None`` = không chắc, phải hỏi."""
        kinds = self.kinds
        unit = chain.unit or (None if chain.mixed else kinds.pop() if len(kinds) == 1 else fallback if not kinds else None)
        return unit if unit and chain.fits(unit) else None

    def unsure(self) -> list[_Chain]:
        return [chain for chain in self.chains if chain.bare and self.unit_for(chain) is None]

    def spelled(self, chain: _Chain, unit: str) -> list[tuple[int, int, str]]:
        """Các đoạn cần thay ``(start, end, chữ mới)`` để mọi kỳ của ``chain`` viết đủ loại."""
        edits: list[tuple[int, int, str]] = []
        month_named = unit == MONTH and chain.unit == MONTH
        for index, item in enumerate(chain.items):
            following = chain.items[index + 1] if index + 1 < len(chain.items) else None
            gap = self._between(item, following) if following else ""
            year: int | None = chain.year(item)
            if unit == MONTH and item.unit is None:
                if month_named:
                    year = item.year  # "tháng 8, 9 và 10/2026": planner_patterns tự chia năm
                elif following and _RANGE.search(gap) and chain.year(following) == year:
                    year = None  # "từ tháng 8 đến tháng 10/2026" là cách viết khoảng mà Planner đọc
            if item.unit is None or (item.unit == unit != MONTH and item.year is None):
                edits.append((item.start, item.end, f"{unit} {item.number}" + (f"/{year}" if year else "")))
            if following and following.unit is None and _DASH.fullmatch(gap):
                # "tháng 8-10/2026" là tháng 8 ĐẾN tháng 10. "tháng 8/2026-10/2026" chỉ cần tách ra, để "2026-10" không bị đọc thành kỳ ISO.
                edits.append((item.end, following.start, " - " if month_named and item.year else " đến "))
        return edits

    def label(self, chain: _Chain, unit: str) -> str:
        """Chữ trên nút: "tháng 8 đến tháng 10/2026", "tuần 9/2026 và tuần 10/2026"."""
        words = {start: new for start, _, new in self.spelled(chain, unit)}
        bare = chain.bare
        parts = [words[bare[0].start]]
        for left, right in zip(bare, bare[1:]):
            gap = self._between(left, right)
            parts += [" đến " if _RANGE.search(gap) else " và " if right is bare[-1] else ", ", words[right.start]]
        return "".join(parts)

    def apply(self, fallback: str | None = None, forced: str | None = None) -> str:
        """Viết đủ mọi kỳ đã chắc; ``forced`` = loại Manager vừa chọn cho các kỳ chưa chắc."""
        edits = [
            (item.start, item.end, f"tuần {item.number}" + (f"/{item.year}" if item.year else ""))
            for item in self.items if item.letter_w and not self.odd
        ]
        for chain in self.chains:
            unit = self.unit_for(chain, fallback)
            if unit is None and forced and chain.bare and chain.fits(forced):
                unit = forced
            if unit:
                edits += self.spelled(chain, unit)
        text = self.text
        for start, end, new in sorted({edit[0]: edit for edit in edits}.values(), reverse=True):
            text = f"{text[:start]}{new}{text[end:]}"
        return text


def only_filler(rest: str) -> bool:
    """Phần còn lại của câu trả lời, sau khi bỏ kỳ, chỉ là từ đệm / dấu câu ("nhé", "thôi ạ")."""
    return not _ANSWER_FILLER.sub("", rest.lower())


def _with_answer(question: _Text, line: str) -> str:
    """Ghép 1 câu trả lời vào câu hỏi; đang hỏi "tháng, tuần hay quý?" thì viết thẳng loại vừa chọn vào kỳ.

    Nhận cả nút ("Tuần 3/2026") lẫn chữ tự gõ ("tuần nhé", "theo quy", "tháng 10/2026" = đổi hẳn sang kỳ khác).
    """
    answer = _Text(line)
    bare = [item for chain in question.unsure() for item in chain.bare]
    units = {_UNIT_OF[match["word"]] for match in _ANSWER_KIND.finditer(answer.low)} | {item.unit for item in answer.items if item.unit}
    if not bare or len(units) != 1:
        return f"{question.text}\n{line}"
    unit = units.pop()
    rest = re.sub(r"(?<!\w)(?:và|đến|va|den)(?!\w)", " ", _ITEM.sub(" ", answer.low))
    only_period = only_filler(_ANSWER_KIND.sub(" ", rest))
    if {item.number for item in answer.items} <= {item.number for item in bare}:
        text = question.apply(forced=unit)
        return text if only_period and not _Text(text).unsure() else f"{text}\n{line}"
    if only_period and len(bare) == len(answer.items) == 1 and answer.items[0].year:
        new = answer.items[0]
        return f"{question.text[:bare[0].start]}{unit} {new.number}/{new.year}{question.text[bare[0].end:]}"
    return f"{question.text}\n{line}"


def spell_bare_periods(text: str, fallback: str | None = None) -> str:
    """Return ``text`` with every "MM/YYYY" that has a sure unit spelled out; the unsure ones stay as typed.

    Lines after the first are the Manager's answers; one that only picks the unit is folded into the question.

    Args:
        text: Question, optionally followed by one answer per line.
        fallback: Unit for a text that names none ("đổi sang 11/2026" from the Analyst follows the plan on screen).
            Questions leave it out, so the app asks.

    Returns:
        "chi phí tuần 9/2026 và 10/2026" -> "chi phí tuần 9/2026 và tuần 10/2026";
        "chi phí 3/2026" -> unchanged; "chi phí 3/2026\\nQuý 3/2026" -> "chi phí quý 3/2026".
    """
    first, *answers = normalize("NFC", text).split("\n")
    for line in answers:
        first = _with_answer(_Text(first), line)
    return _Text(first).apply(fallback)


def bare_period_chips(text: str) -> list[str]:
    """Return one chip per unit the unsure periods can be, e.g. ``["Tháng 3/2026", "Tuần 3/2026", "Quý 3/2026"]``.

    Empty when every period has its unit, or when the wording is too odd to offer a choice ("ngày 5 10/2026").
    """
    parsed = _Text(spell_bare_periods(text))
    unsure = parsed.unsure()
    if not unsure:
        return []
    labels = [
        " và ".join(parsed.label(chain, unit) for chain in unsure)
        for unit in UNITS if all(chain.fits(unit) for chain in unsure)
    ]
    return [label[0].upper() + label[1:] for label in labels]
