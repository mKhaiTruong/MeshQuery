"""Turn an ads report and an order list (CSV as exported) into the rows of the app's five tables. $0, no LLM.

Three rules:
- A column is read only when its header is in ``ADS`` / ``ORDERS``. Everything else (customer name, phone, address) is
  never touched, only its header is listed as unused.
- Anything that can be read in two ways raises ``Ask``: one question, with the choices. Nothing is guessed in silence.
- A file that lacks something gives two versions of the orders, the lowest and the highest revenue it allows.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from itertools import islice
from statistics import correlation

NO_SOURCE = "(không rõ nguồn)"
VIETNAM = timezone(timedelta(hours=7))
CREDIT = Decimal("0.000001")

# field: header names without accents, best one first.
ADS = {
    "day": ["day", "ngay", "date", "by day", "ngay bao cao", "bat dau bao cao", "reporting starts", "thoi gian"],
    "last_day": ["reporting ends", "ket thuc bao cao"],
    "campaign_id": ["campaign id", "ma chien dich", "id chien dich"],
    "campaign_name": ["campaign name", "ten chien dich", "campaign", "chien dich"],
    "channel": ["kenh", "kenh quang cao", "channel", "platform", "nen tang"],
    "spend": ["amount spent", "so tien da chi tieu", "cost", "chi phi", "chi tieu", "spend"],
    "claimed": ["purchases conversion value", "conv value", "conversion value", "gia tri chuyen doi", "gia tri chuyen doi tu luot mua", "doanh thu quy gan", "attributed revenue", "doanh thu"],
}
ORDERS = {
    "order_id": ["ma don hang", "ma don", "order id", "order number", "ma hoa don", "name"],
    "day": ["ngay dat hang", "ngay dat", "ngay tao don", "ngay tao", "order date", "created at", "thoi gian dat hang"],
    "status": ["trang thai don hang", "trang thai don", "trang thai", "order status", "status", "financial status"],
    "gross": ["tong tien hang", "gia tri don truoc giam", "gross sales", "gross"],
    "paid": ["thanh tien", "khach phai tra", "tong tien sau giam", "subtotal"],
    "amount": ["tong tien", "tong cong", "total"],  # before or after the discount? the name does not say
    "discount": ["giam gia", "so tien giam", "chiet khau", "discount amount", "discount"],
    "refund": ["tien hoan", "so tien hoan", "so tien hoan tra", "refunded amount"],
    "refund_day": ["ngay hoan", "ngay hoan tien", "refunded at"],
    "campaign": ["chien dich", "ma chien dich", "ten chien dich", "utm campaign", "campaign"],
    "channel": ["kenh quang cao", "nguon don", "utm source"],
    "price": ["gia uu dai", "deal price"],  # with the quantity: tells whether the total already has the discount taken off
    "quantity": ["so luong", "quantity"],
}
PER_ITEM = {"price", "quantity"}  # may differ between the lines of one order
STATUS = {
    "completed": ["hoan thanh", "da giao", "da giao hang", "giao thanh cong", "da thanh toan", "completed", "paid", "delivered", "fulfilled"],
    "cancelled": ["da huy", "huy", "cancelled", "canceled", "voided"],
    "returned": ["da hoan", "da hoan tien", "hoan mot phan", "tra hang", "tra hang hoan tien", "refunded", "partially refunded", "returned"],
    "open": ["dang giao", "cho lay hang", "cho giao hang", "cho xac nhan", "dang xu ly", "to ship", "shipping", "shipped", "processing"],
}
STATUS_OF = {word: kind for kind, words in STATUS.items() for word in words}

# What a file lacks: code -> the sentence the page shows.
MISSING = {
    "campaign": "File đơn không có cột chiến dịch: chỉ xem được theo kênh.",
    "campaign_and_channel": "File đơn không có cột chiến dịch lẫn kênh: chỉ xem được tổng cả shop.",
    "refund_day": "Có tiền hoàn nhưng không có ngày hoàn: không biết khoản nào quá 30 ngày, nên số là một khoảng.",
    "refund": "Đơn ghi đã hoàn nhưng không ghi hoàn bao nhiêu: số là một khoảng, từ hoàn hết đến không hoàn.",
    "open": "Có đơn chưa giao xong: thấp nhất là không đơn nào thành, cao nhất là đơn nào cũng thành.",
    "any_refund": "File không có thông tin hoàn tiền: số thật chỉ có thể thấp hơn.",
    "discount": "File không có cột giảm giá: số thật chỉ có thể thấp hơn.",
}


# What a choice is called on the screen. Choices that are column names of the file show as they are.
LABELS = {
    "vietnam": "Giờ Việt Nam", "utc": "Giờ quốc tế (UTC)",
    "facebook": "Facebook", "google": "Google", "tiktok": "TikTok", "shopee": "Shopee", "lazada": "Lazada",
    "dmy": "Ngày trước, tháng sau", "mdy": "Tháng trước, ngày sau",
    "id": "Mã chiến dịch", "name": "Tên chiến dịch",
    "gross": "Trước khi trừ giảm giá", "paid": "Sau khi trừ giảm giá",
    "completed": "Có, đơn đã xong", "open": "Chưa chắc, đơn chưa giao xong", "cancelled": "Không, đơn đã hủy", "returned": "Khách đã trả hàng",
}


class Ask(Exception):  # noqa: N818 — a question, not an error
    """One thing only the shop owner knows. Call ``load`` again with ``answers[key]``."""

    def __init__(self, key: str, text: str, options: list[str] | None = None) -> None:
        super().__init__(f"{key}: {text}")
        self.key, self.text, self.options = key, text, options or []


@dataclass
class Order:
    order_id: str
    day: date
    status: str
    gross: Decimal
    discount: Decimal
    refunds: list[tuple[date | None, Decimal]]
    refund_unknown: bool
    sources: list[str]
    open: bool = False  # not delivered yet: may still be cancelled


@dataclass
class Loaded:
    """Rows for the app's tables, and what the files could not tell."""

    campaigns: list[tuple]
    spend: list[tuple]
    orders: list[Order]
    level: str  # campaign / channel / total
    missing: list[str]
    notes: list[str] = field(default_factory=list)
    ads: dict[str, list[tuple]] = field(default_factory=dict)  # every campaign as the platform reports it, even when the orders know none
    ads_days: set[date] = field(default_factory=set)

    @property
    def last_day(self) -> date:
        """Return the newest day in the files: a refund is counted up to here."""
        return max(self.ads_days | {order.day for order in self.orders} | {day for order in self.orders for day, _ in order.refunds if day})

    @property
    def open_below(self) -> bool:
        """Whether the real revenue may be lower than the lowest version."""
        return bool({"any_refund", "discount"} & set(self.missing))

    def tables(self, lowest: bool = False) -> dict[str, list[tuple]]:
        """Return the rows to insert; ``lowest`` takes every refund the file leaves open as counted in full."""
        orders, refunds, credit = [], [], []
        for order in self.orders:
            orders.append((order.order_id, order.day, "cancelled" if lowest and order.open else order.status, order.gross, order.discount))
            known = [(day, amount) for day, amount in order.refunds if day is not None]
            if lowest:
                known += [(order.day, amount) for day, amount in order.refunds if day is None]
                if order.refund_unknown:
                    known.append((order.day, order.gross - order.discount))
            refunds += [(f"{order.order_id}#{number}", order.order_id, day, amount) for number, (day, amount) in enumerate(known, 1)]
            share = (1 / Decimal(len(order.sources))).quantize(CREDIT)
            shares = [share] * (len(order.sources) - 1)
            merged: dict[str, Decimal] = {}
            for source, weight in zip(order.sources, [*shares, 1 - sum(shares)], strict=True):
                merged[source] = merged.get(source, Decimal(0)) + weight
            credit += [(order.order_id, source, weight) for source, weight in merged.items()]
        return {"marketing.campaigns": self.campaigns, "marketing.ad_spend": self.spend, "sales.orders": orders, "sales.refunds": refunds, "sales.order_attribution": credit}


# ---------------------------------------------------------------- one file


def plain(text: str) -> str:
    """"Số tiền đã chi tiêu (VND)" → "so tien da chi tieu"."""
    text = re.sub(r"\([^)]*\)", " ", text.casefold().replace("đ", "d"))
    text = "".join(char for char in unicodedata.normalize("NFD", text) if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return unicodedata.normalize("NFC", raw.decode("cp1258", errors="replace"))


@lru_cache(maxsize=8)
def _cells(raw: bytes, known: frozenset[str]) -> tuple[int, list[list[str]]]:
    """Return how many column names were recognised, and the lines from the header on. Kept: each question reads the file again."""
    text, best = decode(raw), (0, ",", 0)
    for mark in ",;\t|":  # the right separator and header line are the ones that give the most known columns
        for number, cells in enumerate(islice(csv.reader(io.StringIO(text, newline=""), delimiter=mark), 12)):
            best = max(best, (len({word for cell in cells if (word := plain(cell)) in known}), mark, -number))
    rows = list(islice(csv.reader(io.StringIO(text, newline=""), delimiter=best[1]), -best[2], None))
    width = len(rows[0]) if rows else 0
    return best[0], rows[:1] + [row if len(row) >= width else row + [""] * (width - len(row)) for row in rows[1:] if any(map(str.strip, row))]


def forget() -> None:
    """Drop the file contents kept between two questions. They hold every column, the customers' too."""
    _cells.cache_clear()


class Table:
    """The mapped columns of one file."""

    def __init__(self, name: str, raw: bytes, names: dict[str, list[str]], answers: dict[str, str]) -> None:
        self.name, self.answers = name, answers
        known, rows = _cells(raw, frozenset(word for words in names.values() for word in words))
        if known < 3:
            raise Ask(f"{name}.file", "Không nhận ra dòng tên cột trong file này. File có được lưu dạng CSV UTF-8 không?")
        header, self.rows = rows[0], rows[1:]
        self.at: dict[str, int] = {}
        for key, words in names.items():
            asked = answers.get(f"{name}.{key}.column")
            found = [header.index(asked)] if asked else sorted((words.index(plain(cell)), spot) for spot, cell in enumerate(header) if plain(cell) in words)
            if len(found) > 1 and key in {"spend", "claimed", "gross", "paid", "amount", "discount", "refund"}:
                raise Ask(f"{name}.{key}.column", "Có 2 cột cùng nghĩa, dùng cột nào?", [header[spot] for _, spot in found])
            if found:
                self.at[key] = found[0] if asked else found[0][1]
        self.header, self.unused = header, [cell for spot, cell in enumerate(header) if spot not in self.at.values()]

    def need(self, key: str, text: str) -> None:
        if key not in self.at:
            raise Ask(f"{self.name}.{key}.column", text, self.unused)

    def column(self, key: str) -> list[str]:
        """Return the cells of one mapped column, trimmed; blanks when the file has no such column."""
        spot = self.at.get(key)
        return [""] * len(self.rows) if spot is None else [row[spot].replace("\u00a0", " ").strip() for row in self.rows]

    def currency(self, key: str) -> None:
        spot = self.at.get(key)
        if spot is not None and re.search(r"usd|eur|\$|€", self.header[spot] + " ".join(row[spot] for row in self.rows[:200]), re.I):
            raise Ask(f"{self.name}.currency", f'Cột "{self.header[spot]}" không phải VND. App chỉ tính VND, hãy xuất lại file bằng VND.')


VIET_NUMBER = re.compile(r"-?(?:[1-9]\d{0,2}(?:\.\d{3})+|\d+)(?:,\d+)?")
US_NUMBER = re.compile(r"-?(?:[1-9]\d{0,2}(?:,\d{3})+|\d+)(?:\.\d+)?")


def numbers(table: Table, key: str, cells: list[str]) -> list[Decimal]:
    """Read a money column with one style for the whole column; a blank is 0. "1.234" is 1234: money never has three decimals."""
    table.currency(key)
    clean = {cell: re.sub(r"(?i)\s|vnd|vnđ|₫|đ", "", cell) or "0" for cell in set(cells)}
    bare = list(dict.fromkeys(clean[cell] for cell in cells))  # each different cell once, in the order of the file
    viet = all(VIET_NUMBER.fullmatch(cell) for cell in bare)
    us = all(US_NUMBER.fullmatch(cell) for cell in bare)
    if viet and us:  # plain digits, or one separator before three digits, which is a thousands mark in both styles
        viet = not any("," in cell and re.fullmatch(r"-?[1-9]\d{0,2}(,\d{3})", cell) for cell in bare)
    elif not viet and not us:
        odd = next((cell for cell in bare if not VIET_NUMBER.fullmatch(cell) and not US_NUMBER.fullmatch(cell)), None)
        raise Ask(f"{table.name}.{key}.number", f'Không đọc được số trong cột "{table.header[table.at[key]]}"' + (f": {odd[:20]!r}." if odd else ": hai kiểu viết số lẫn nhau."))
    value = {cell: Decimal(cell.replace(".", "").replace(",", ".") if viet else cell.replace(",", "")) for cell in bare}
    return [value[clean[cell]] for cell in cells]


def _one_day(cell: str, order: str, clock: str | None = None) -> date | None:
    """Return the day in Vietnam; ``clock`` "utc" is for a file whose hours are UTC without saying so."""
    if found := re.match(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?)?$", cell):
        year, month, day, hour, minute, _, zone = found.groups()
    elif found := re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?:[ ,]+(\d{1,2}):(\d{2})(?::\d{2})?)?$", cell):
        first, second, year, hour, minute = found.groups()
        day, month = (first, second) if order == "dmy" else (second, first)
        zone = None
    else:
        return None
    try:
        when = date(int(year), int(month), int(day))
    except ValueError:
        return None
    if not zone and hour and clock == "utc":
        zone = "Z"
    if not zone:
        return when
    shift = 0 if zone == "Z" else (1 if zone[0] == "+" else -1) * (int(zone[1:3]) * 60 + int(zone[-2:]))
    return datetime(when.year, when.month, when.day, int(hour), int(minute), tzinfo=timezone(timedelta(minutes=shift))).astimezone(VIETNAM).date()


def days(table: Table, key: str, cells: list[str]) -> list[date]:
    """Read a date column. 03/04 fits two readings: other days of the column decide, else the owner does."""
    if not cells:
        return []
    clock, unique = table.answers.get(f"{table.name}.clock"), set(cells)
    read = {order: {cell: _one_day(cell, order, clock) for cell in unique} for order in ("dmy", "mdy")}
    fits = {order: [seen[cell] for cell in cells] for order, seen in read.items() if None not in seen.values()}
    if not fits:
        odd = next((cell for cell in cells if not _one_day(cell, "dmy")), cells[0])
        raise Ask(f"{table.name}.{key}.date", f'Không đọc được ngày trong cột "{table.header[table.at[key]]}": {odd[:25]!r}.')
    if len(fits) == 2 and fits["dmy"] != fits["mdy"]:
        chosen = table.answers.get(f"{table.name}.date_order")
        if chosen not in fits:
            odd = next(cell for cell, one, two in zip(cells, fits["dmy"], fits["mdy"], strict=True) if one != two)
            raise Ask(f"{table.name}.date_order", f"{odd[:10]} là ngày/tháng hay tháng/ngày?", ["dmy", "mdy"])
        return fits[chosen]
    return next(iter(fits.values()))


# ---------------------------------------------------------------- the two files


def _hours(cells: list[str]) -> list[int] | None:
    """Return the hour of each cell when any of them has a time of day without a zone, else None."""
    found = {cell: re.search(r"[ T,](\d{1,2}):\d{2}(?::\d{2}(?:\.\d+)?)?$", cell) for cell in set(cells)}
    hour = {cell: int(match[1]) if match else 0 for cell, match in found.items()}
    return [hour[cell] for cell in cells] if any(hour.values()) else None


def _ask_clock(name: str, hours: list[int], claimed: list[Decimal], bought: list[int]) -> Ask:
    """Return the question about the clock of an hourly ads report, the likelier answer first.

    Platforms export UTC without saying so. The hours at which people buy are the same in both files, so the reading
    that lines them up is the likely one; the owner still decides.
    """
    text, options = "Giờ trong báo cáo quảng cáo là giờ Việt Nam hay giờ quốc tế (UTC, chậm hơn 7 tiếng)?", ["vietnam", "utc"]
    sold = [0.0] * 24
    for hour, value in zip(hours, claimed, strict=True):
        sold[hour] += float(value)
    if len(set(sold)) > 1 and len(set(bought)) > 1:
        fit = {"vietnam": correlation(sold, bought), "utc": correlation(sold[-7:] + sold[:-7], bought)}
        options.sort(key=lambda option: -fit[option])
        text += f" Giờ khách mua trong 2 file khớp nhau nhất nếu là {'giờ Việt Nam' if options[0] == 'vietnam' else 'UTC'}."
    return Ask(f"{name}.clock", text, options)


def _ads(name: str, raw: bytes, answers: dict[str, str], notes: list[str], bought: list[int]) -> list[tuple[date, str, str, str, Decimal, Decimal]]:
    """Return (day, id, name, channel, spend, claimed) per line of one ads report."""
    table = Table(name, raw, ADS, answers)
    table.need("day", "Cột nào là ngày? Báo cáo cần chia theo từng ngày.")
    table.need("spend", "Cột nào là tiền đã chi?")
    table.need("claimed", "Cột nào là doanh thu nền tảng báo?")
    if "campaign_id" not in table.at:
        table.need("campaign_name", "Cột nào là chiến dịch?")
    spend, claimed = (numbers(table, key, table.column(key)) for key in ("spend", "claimed"))
    ids, names, when = table.column("campaign_id"), table.column("campaign_name"), table.column("day")
    kept = [spot for spot in range(len(table.rows)) if when[spot] and (ids[spot] or names[spot]) and not re.match(r"(?i)total\b|tổng\b", when[spot])]
    whole = (sum((spend[spot] for spot in kept), Decimal(0)), sum((claimed[spot] for spot in kept), Decimal(0)))
    for spot in sorted(set(range(len(table.rows))) - set(kept)):
        if (spend[spot], claimed[spot]) != whole:
            raise Ask(f"{name}.total", f"Dòng {spot + 2} không có ngày hoặc chiến dịch, và không khớp tổng các dòng khác. Dòng này là gì?")
        notes.append(f"{name}: bỏ dòng tổng.")
    hours = _hours([when[spot] for spot in kept])
    if hours and answers.get(f"{name}.clock") not in {"vietnam", "utc"}:
        raise _ask_clock(name, hours, [claimed[spot] for spot in kept], bought)
    when = days(table, "day", [when[spot] for spot in kept])
    if "last_day" in table.at and days(table, "last_day", [table.column("last_day")[spot] for spot in kept]) != when:
        raise Ask(f"{name}.day.column", "Báo cáo gộp nhiều ngày vào một dòng. Hãy xuất lại, chia theo ngày.")
    channels = table.column("channel")
    if not all(channels[spot] for spot in kept):
        if not answers.get(f"{name}.channel"):
            raise Ask(f"{name}.channel", "Báo cáo này của kênh nào?", ["facebook", "google", "tiktok", "shopee", "lazada"])
        channels = [channel or answers[f"{name}.channel"] for channel in channels]
    if any(spend[spot] < 0 or claimed[spot] < 0 for spot in kept):
        raise Ask(f"{name}.negative", "Báo cáo quảng cáo có số âm. Dòng đó nghĩa là gì?")
    lines = [
        (day, ids[spot] or names[spot], names[spot] or ids[spot], channels[spot].casefold(), spend[spot], claimed[spot])
        for spot, day in zip(kept, when, strict=True)
    ]
    if not hours:
        return lines
    daily: dict[tuple, list[Decimal]] = {}  # one line per hour: the app counts by day
    for *what, cost, value in lines:
        total = daily.setdefault(tuple(what), [Decimal(0), Decimal(0)])
        total[0] += cost
        total[1] += value
    return [(*what, *total) for what, total in daily.items()]


def _split(cell: str) -> list[str]:
    return [part.strip() for part in cell.split(";") if part.strip()]


def _sources(cell: str, known: dict[str, str]) -> list[str]:
    """Return the campaigns of one order. A name may contain ";", so the longest run of parts that is a known name wins."""
    parts, found = _split(cell), []
    while parts:
        size = next((size for size in range(len(parts), 1, -1) if "; ".join(parts[:size]).casefold() in known), 1)
        name = "; ".join(parts[:size])
        found.append(known.get(name.casefold(), name))
        parts = parts[size:]
    return found or [NO_SOURCE]


def _campaigns_known(lines: list[tuple], orders: bytes, answers: dict[str, str]) -> dict[str, str]:
    """Return what the order file calls each campaign: its id or its name, one of the two for the whole column.

    Mixing them is not safe: the id of a campaign without ads can be the name of another campaign.
    """
    ids, owners = {cid.casefold(): cid for _, cid, *_ in lines}, {}
    for _, cid, name, *_ in lines:
        owners.setdefault(name.casefold(), set()).add(cid)
    table = Table("orders", orders, ORDERS, answers)
    cells = set(table.column("campaign"))
    by_name = {name: next(iter(cids)) for name, cids in owners.items()}
    as_id, as_name = ([[known.get(part.casefold(), "") for part in _sources(cell, known)] for cell in cells] for known in (ids, by_name))
    kind = answers.get("orders.campaign.kind")
    if kind is None and as_id != as_name and any(map(any, as_id)) and any(map(any, as_name)):
        raise Ask("orders.campaign.kind", "Cột chiến dịch trong file đơn ghi mã hay ghi tên?", ["id", "name"])
    if kind == "id" or (kind is None and any(map(any, as_id))):
        return ids
    used = {part.casefold() for cell in cells for part in _sources(cell, {name: name for name in owners})}
    if any(len(owners.get(name, ())) > 1 for name in used):
        raise Ask("orders.campaign.column", "Hai chiến dịch trùng tên. File đơn cần có mã chiến dịch.")
    return by_name


def _orders(raw: bytes, answers: dict[str, str], known: dict[str, str], channels: set[str], notes: list[str]) -> tuple[list[Order], str, list[str]]:
    table = Table("orders", raw, ORDERS, answers)
    if "order_id" in table.at and plain(table.header[table.at["order_id"]]) == "name" and not all(re.search(r"\d", cell) for cell in table.column("order_id") if cell):
        del table.at["order_id"]  # Shopify calls the order number "Name" (#1001); anywhere else that is a person
    table.need("order_id", "Cột nào là mã đơn?")
    table.need("day", "Cột nào là ngày đặt?")
    table.need("status", "Cột nào là trạng thái đơn?")
    if "amount" in table.at and not {"gross", "paid"} & set(table.at):
        kind = answers.get("orders.amount")
        if kind not in {"gross", "paid"} and "discount" in table.at:
            raise Ask("orders.amount", f'"{table.header[table.at["amount"]]}" là trước hay sau khi trừ giảm giá?', ["gross", "paid"])
        table.at[kind or "gross"] = table.at.pop("amount")
    if "paid" not in table.at:
        table.need("gross", "Cột nào là tiền đơn hàng?")

    # One order may take several lines, one per product. Blank cells there mean "same as the first line".
    ids, cells = table.column("order_id"), {key: table.column(key) for key in table.at}
    first: dict[str, int] = {}
    for spot, order_id in enumerate(ids):
        if not order_id:
            raise Ask("orders.order_id.blank", f"Dòng {spot + 2} không có mã đơn. Dòng này là gì?")
        start = first.setdefault(order_id, spot)
        if start != spot and any(cells[key][spot] not in ("", cells[key][start]) for key in cells if key not in PER_ITEM):
            raise Ask("orders.lines", f"Đơn {order_id} có nhiều dòng với số khác nhau: mỗi dòng là một món hàng hay một đơn riêng?")
    if len(first) < len(ids):
        notes.append(f"{len(ids) - len(first)} dòng lặp lại mã đơn đã có (món thứ hai, hoặc dòng bị trùng): tiền đơn tính một lần.")
    lines = list(first.values())
    cells = {key: [column[spot] for spot in lines] for key, column in cells.items()}

    when = days(table, "day", cells["day"])
    words = [STATUS_OF.get(plain(cell)) or answers.get(f"orders.status.{plain(cell)}") for cell in cells["status"]]
    if None in words:
        odd = cells["status"][words.index(None)]
        raise Ask(f"orders.status.{plain(odd)}", f'Đơn "{odd}" có tính là doanh thu không?', ["completed", "cancelled", "returned", "open"])
    discount = [abs(value) for value in numbers(table, "discount", cells["discount"])] if "discount" in cells else [Decimal(0)] * len(lines)
    if "paid" in cells:
        paid = numbers(table, "paid", cells["paid"])
        gross = [value + less for value, less in zip(paid, discount, strict=True)]
        if "gross" in cells and gross != (before := numbers(table, "gross", cells["gross"])):
            both = [table.header[table.at[key]] for key in ("gross", "paid")]
            if answers.get("orders.amounts") not in both:
                raise Ask("orders.amounts", "Tiền hàng trừ giảm giá không bằng số khách trả. Dùng cột nào?", both)
            if answers["orders.amounts"] == both[0]:
                gross = before
    else:
        gross = numbers(table, "gross", cells["gross"])
    missing = [] if "discount" in table.at or "paid" in table.at else ["discount"]
    if missing and PER_ITEM <= set(table.at):
        price, count = (numbers(table, key, cells[key]) for key in ("price", "quantity"))
        if all(one * many == whole for one, many, whole in zip(price, count, gross, strict=True)):
            missing = []
            notes.append("Tổng tiền là giá ưu đãi nhân số lượng ở mọi đơn: giảm giá đã trừ sẵn. Mã giảm giá riêng của shop, nếu có, không nằm trong file.")
    if any(value < 0 or value < less for value, less in zip(gross, discount, strict=True)):
        raise Ask("orders.negative", "Có đơn âm tiền, hoặc giảm giá nhiều hơn tiền hàng. Đơn đó nghĩa là gì?")

    parts = [_split(cell) for cell in cells.get("refund", [""] * len(lines))]
    amounts = iter(abs(value) for value in numbers(table, "refund", [part for cell in parts for part in cell])) if "refund" in cells else iter(())
    refunds = [[next(amounts) for _ in cell] for cell in parts]
    stamps = [_split(cell) for cell in cells.get("refund_day", [""] * len(lines))]
    read = iter(days(table, "refund_day", [part for cell in stamps for part in cell]))
    dated: list[list[tuple[date | None, Decimal]]] = []
    for order_id, money, cell in zip(first, refunds, stamps, strict=True):
        when_back = [next(read) for _ in cell]
        money = money if any(money) else []
        if when_back and money and len(when_back) != len(money):
            raise Ask("orders.refund_pairs", f"Đơn {order_id} có {len(money)} khoản hoàn nhưng {len(when_back)} ngày hoàn.")
        dated.append(list(zip(when_back or [None] * len(money), money, strict=True)) if money else [])
    unknown = [word == "returned" and not money for word, money in zip(words, dated, strict=True)]
    if any(day is None for money in dated for day, _ in money):
        missing.append("refund_day")
    if any(unknown):
        missing.append("refund")
    elif "refund" not in table.at:
        missing.append("any_refund")
    if "open" in words:
        missing.append("open")
        for order_id, word, total, less, money in zip(first, words, gross, discount, dated, strict=True):
            if word == "open" and sum(amount for _, amount in money) > total - less:  # then "not sold" would be more revenue than "sold"
                raise Ask("orders.open_refund", f"Đơn {order_id} chưa giao xong mà đã hoàn nhiều hơn tiền khách trả. Đơn này nghĩa là gì?")

    labels = {cell.casefold() for cell in cells.get("channel", []) for cell in _split(cell)}
    if "campaign" in cells and any(cells["campaign"]):
        level, sources = "campaign", [_sources(cell, known) for cell in cells["campaign"]]
        if all(len(source) == 1 for source in sources):
            notes.append("Mỗi đơn trong file chỉ thuộc một chiến dịch: khách xem nhiều quảng cáo thì cả đơn tính cho một cái.")
    elif labels & channels:  # a "channel" column that names no ads channel is a sales channel (web, POS), not this
        level, sources = "channel", [[part.casefold() for part in _split(cell)] or [NO_SOURCE] for cell in cells["channel"]]
        missing.insert(0, "campaign")
    else:
        level, sources = "total", [["shop"]] * len(lines)
        missing.insert(0, "campaign_and_channel")
    notes.append("Cột không dùng, không lưu: " + ", ".join(table.unused) + "." if table.unused else "Mọi cột đều dùng.")
    orders = [
        Order(order_id, day, "cancelled" if word == "cancelled" else "completed", total, less, money, back, source, word == "open")
        for order_id, day, word, total, less, money, back, source in zip(first, when, words, gross, discount, dated, unknown, sources, strict=True)
    ]
    return orders, level, missing


def _marketing(lines: list[tuple]) -> dict[str, list[tuple]]:
    campaigns = {cid: (cid, name, channel) for _, cid, name, channel, _, _ in lines}
    spend = [(f"s{number:06d}", day, cid, cost, claimed) for number, (day, cid, _, _, cost, claimed) in enumerate(lines)]
    return {"marketing.campaigns": list(campaigns.values()), "marketing.ad_spend": spend}


def load(ads: list[bytes], orders: bytes, answers: dict[str, str] | None = None) -> Loaded:
    """Read one order list and one ads report per platform.

    Raises:
        Ask: something has two readings; call again with ``answers[ask.key]``.
    """
    answers, notes = answers or {}, []
    bought = Counter(_hours([cell for cell in Table("orders", orders, ORDERS, answers).column("day") if cell]) or [])
    lines = [line for number, raw in enumerate(ads) for line in _ads(f"ads{number}", raw, answers, notes, [bought[hour] for hour in range(24)])]
    platform = _marketing(lines)
    known = _campaigns_known(lines, orders, answers)
    found, level, missing = _orders(orders, answers, known, {line[3] for line in lines}, notes)
    if level == "campaign":
        running = {cid for _, cid, *_ in lines}
        strangers = Counter(source for order in found for source in order.sources if source not in running and source != NO_SOURCE)
        if strangers:
            notes.append("Không có trong báo cáo quảng cáo, coi là nguồn không chạy quảng cáo: " + ", ".join(name for name, _ in strangers.most_common(8)) + ".")
    else:  # the orders do not know campaigns, so spend is only comparable per channel, or for the whole shop
        lines = [(day, *((channel, channel, channel) if level == "channel" else ("shop", "Cả shop", "shop")), spend, claimed) for day, _, _, channel, spend, claimed in lines]
    own = _marketing(lines)
    return Loaded(own["marketing.campaigns"], own["marketing.ad_spend"], found, level, missing, notes, platform, {line[0] for line in lines})
