"""Write the five tables as the two flat files a shop would have. Shares no code with ``loader.py`` on purpose."""

from __future__ import annotations

import csv
import io
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from zlib import crc32

PEOPLE = ("Nguyễn Thị Hồng Bí Mật", "0909123456", "12 Đường Kín, Quận 3", "bimat@khach.vn")  # must never leave the file


def digits(value: Decimal) -> str:
    return f"{value.normalize():f}" if value else "0"


def viet(value: Decimal) -> str:
    return f"{value:,.2f}".replace(",", "x").replace(".", ",").replace("x", ".").removesuffix(",00")


def us(value: Decimal) -> str:
    return f"{value:,.2f}".removesuffix(".00")


@dataclass
class Style:
    """How one export looks."""

    hourly: bool = False  # the ads report has one line per hour, in UTC, and does not say so
    number: Callable[[Decimal], str] = digits
    day: str = "%Y-%m-%d"
    mark: str = ","
    encoding: str = "utf-8"
    ids: bool = True  # campaign ids next to the names; without them the order file carries names
    shuffle: bool = False
    totals: str = ""  # "" / "top" / "bottom": where the ads report puts its sum line
    title: bool = False  # two lines of text above the header
    channel: bool = True  # ads report names the channel; otherwise one file per channel
    lines: str = "one"  # "one" line per order / "repeat" the amounts on every product line / "blank" after the first
    paid: bool = False  # amount after the discount instead of before it
    ads: dict[str, str] = field(default_factory=lambda: {"day": "Ngày", "id": "Mã chiến dịch", "name": "Tên chiến dịch", "channel": "Kênh", "spend": "Chi phí", "claimed": "Doanh thu quy gán"})
    orders: dict[str, str] = field(default_factory=lambda: {
        "id": "Mã đơn hàng", "day": "Ngày đặt hàng", "status": "Trạng thái", "gross": "Tổng tiền hàng", "paid": "Khách phải trả", "discount": "Giảm giá",
        "refund": "Tiền hoàn", "refund_day": "Ngày hoàn", "campaign": "Chiến dịch", "channel": "Kênh quảng cáo",
    })
    done: str = "Hoàn thành"
    cancelled: str = "Đã hủy"
    returned: str = "Đã hoàn"


def _file(style: Style, header: list[str], rows: list[list[str]], rng: random.Random, above: list[list[str]] | None = None, top=None, bottom=None) -> bytes:
    if style.shuffle:
        rng.shuffle(rows)
        order = rng.sample(range(len(header)), len(header))
        header, top, bottom = ([line[spot] for spot in order] if line else line for line in (header, top, bottom))
        rows = [[row[spot] for spot in order] for row in rows]
    out = io.StringIO(newline="")
    csv.writer(out, delimiter=style.mark).writerows([*(above or []), header, *([top] if top else []), *rows, *([bottom] if bottom else [])])
    return out.getvalue().encode(style.encoding)


def ads_files(data, style: Style, rng: random.Random) -> tuple[list[bytes], dict[str, str]]:
    """Return the report files and the answers their owner would give."""
    of = {cid: (name, channel) for cid, name, channel in data.campaigns}
    groups = {"": data.spend} if style.channel else {channel: [row for row in data.spend if of[row[2]][1] == channel] for channel in sorted({of[row[2]][1] for row in data.spend})}
    files, answers = [], {}
    for number, (channel, spend) in enumerate(groups.items()):
        columns = ["day", *(["id"] if style.ids else []), "name", *(["channel"] if style.channel else []), "spend", "claimed"]
        rows = []
        for _, day, cid, cost, claimed in spend:
            cell = {"day": day.strftime(style.day), "id": cid, "name": of[cid][0], "channel": of[cid][1], "spend": style.number(cost), "claimed": style.number(claimed)}
            if not style.hourly:
                rows.append([cell[key] for key in columns])
                continue
            for hour, share in ((3, (cost // 2, claimed // 3)), (15, (cost - cost // 2, claimed - claimed // 3))):  # 03:00 in Vietnam is still the day before in UTC
                at = datetime(day.year, day.month, day.day, hour) - timedelta(hours=7)
                rows.append([(cell | {"day": f"{at:%Y-%m-%d %H:%M}", "spend": style.number(share[0]), "claimed": style.number(share[1])})[key] for key in columns])
        total = {"spend": style.number(sum((row[3] for row in spend), Decimal(0))), "claimed": style.number(sum((row[4] for row in spend), Decimal(0)))}
        total |= {"day": "Total: Campaigns"} if style.title else {}
        total_line = [total.get(key, "") for key in columns]
        files.append(_file(
            style, [style.ads[key] for key in columns], rows, rng, [["Campaign report"], ["August 1, 2026 - November 30, 2026"]] if style.title else None,
            total_line if style.totals == "top" else None, total_line if style.totals == "bottom" else None,
        ))
        if channel:
            answers[f"ads{number}.channel"] = channel
        if style.hourly:
            answers[f"ads{number}.clock"] = "utc"
    return files, answers


def orders_file(data, style: Style, rng: random.Random, lack: str = "") -> bytes:
    """Write one order per line; ``lack`` leaves something out, see ``check.LACKS``."""
    of = {cid: (name, channel) for cid, name, channel in data.campaigns}
    columns = ["id", "day", "status", "paid" if style.paid else "gross", "discount", "refund", "refund_day", "campaign", "channel"]
    drop = {
        "campaign": ["campaign"], "campaign_and_channel": ["campaign", "channel"], "refund_day": ["refund_day"], "refund": ["refund", "refund_day"],
        "discount": ["discount"],
    }.get(lack, [])
    columns = [key for key in columns if key not in drop]
    rows = []
    for oid, day, status, gross, discount in data.orders:
        back = [row for row in data.refunds if row[1] == oid]
        touched = [cid for order, cid, _ in data.credit if order == oid]
        if lack == "one_campaign":
            touched = touched[:1]
        cell = {
            "id": oid, "day": day.strftime(style.day), "gross": style.number(gross), "paid": style.number(gross - discount), "discount": style.number(discount),
            "status": "Đang giao" if lack == "open" and crc32(oid.encode()) % 4 == 0 else style.cancelled if status == "cancelled" else style.returned if back and lack == "refund" else style.done,
            "refund": "; ".join(style.number(row[3]) for row in back), "refund_day": "; ".join(row[2].strftime(style.day) for row in back),
            "campaign": "; ".join(cid if style.ids or cid not in of else of[cid][0] for cid in touched),
            "channel": "; ".join(of[cid][1] if cid in of else "khác" for cid in touched),
        }
        products = 1 if style.lines == "one" else rng.randint(1, 3)
        for line in range(products):
            keep = line == 0 or style.lines == "repeat"
            rows.append([cell[key] if keep or key == "id" else "" for key in columns] + [*PEOPLE, f"SP{line}"])
    header = [style.orders[key] for key in columns] + ["Tên khách hàng", "Số điện thoại", "Địa chỉ", "Email", "Mã sản phẩm"]
    return _file(style, header, rows, rng)


FACEBOOK = {"day": "Day", "id": "Campaign ID", "name": "Campaign name", "channel": "?", "spend": "Amount spent (VND)", "claimed": "Purchases conversion value"}
GOOGLE = {"day": "Day", "id": "Campaign ID", "name": "Campaign", "channel": "?", "spend": "Cost", "claimed": "Conv. value"}
SHOPIFY = {
    "id": "Name", "day": "Created at", "status": "Financial Status", "gross": "?", "paid": "Subtotal", "discount": "Discount Amount", "refund": "Refunded Amount",
    "refund_day": "Refunded at", "campaign": "utm_campaign", "channel": "utm_source",
}
STYLES = {
    "chuẩn": Style(),
    "số Việt, dd/mm, dấu ;": Style(number=viet, day="%d/%m/%Y", mark=";", encoding="utf-8-sig"),
    "số Mỹ, mm/dd": Style(number=us, day="%m/%d/%Y"),
    "có giờ và múi giờ": Style(day="%Y-%m-%d 23:30:00 +0700"),
    "tab UTF-16": Style(number=us, mark="\t", encoding="utf-16"),
    "ký hiệu ₫, đảo dòng và cột": Style(number=lambda value: viet(value) + " ₫", day="%d-%m-%Y", shuffle=True),
    "Facebook, dòng tổng ở đầu": Style(channel=False, totals="top", ads=FACEBOOK),
    "Google, tiêu đề + dòng tổng cuối": Style(number=us, channel=False, totals="bottom", title=True, ads=GOOGLE),
    "Shopify, đơn nhiều dòng trống": Style(lines="blank", paid=True, orders=SHOPIFY, done="paid", cancelled="voided", returned="refunded"),
    "đơn lặp lại tiền mỗi dòng": Style(number=viet, day="%d/%m/%Y %H:%M", lines="repeat"),
    "chỉ có tên chiến dịch": Style(ids=False, totals="bottom"),
    "ads theo giờ UTC": Style(hourly=True),
}


def traps(data, rng: random.Random) -> dict[str, tuple[list[bytes], bytes]]:
    """Return files that must make the loader ask: each has two readings, or no safe one."""
    plain = Style()
    ads, _ = ads_files(data, plain, rng)
    orders = orders_file(data, plain, rng)

    def change(raw: bytes, *pairs: tuple[str, str]) -> bytes:
        text = raw.decode("utf-8")
        for old, new in pairs:
            if old not in text:
                raise RuntimeError(f"trap no longer fits the file: {old!r}")
            text = text.replace(old, new, 1)
        return text.encode("utf-8")

    early = type(data)(data.campaigns, [("s0", date(2026, 10, 5), data.campaigns[0][0], Decimal(1000), Decimal(2000))], data.orders, data.refunds, data.credit)
    first = data.orders[0][0]
    return {
        "ngày 05/10 đọc được 2 cách": (ads_files(early, Style(day="%d/%m/%Y"), rng)[0], orders),
        "báo cáo bằng USD": ([change(ads[0], ("Chi phí", "Chi phí (USD)"))], orders),
        "\"Tổng tiền\" trước hay sau giảm giá": (ads, change(orders, ("Tổng tiền hàng", "Tổng tiền"))),
        "trạng thái lạ \"Giao thất bại\"": (ads, change(orders, ("Hoàn thành", "Giao thất bại"))),
        "báo cáo theo giờ, không ghi múi giờ": ([change(ads[0], (f"{data.spend[0][1]:%Y-%m-%d}", f"{data.spend[0][1]:%Y-%m-%d} 17:00"))], orders),
        "đơn đang giao mà đã hoàn quá tiền": (ads, orders + "zy,2026-10-01,Đang giao,9000,0,9500,2026-10-02,,,a,b,c,d,e\r\n".encode()),
        "dòng tổng không khớp": ([ads[0] + b",,,,123,456\r\n"], orders),
        "1 đơn 2 dòng khác tiền": (ads, orders + orders_file(data, plain, rng).split(b"\r\n")[1].replace(b",0,", b",7,", 1).replace(b"0,", b"1,", 1) + b"\r\n"),
        "2 khoản hoàn, 1 ngày hoàn": (ads, orders + "zz,2026-10-01,Hoàn thành,9000,0,1000; 2000,2026-10-02,,,a,b,c,d,e\r\n".encode()),
        "file lưu hỏng dấu": ([ads[0].decode("utf-8").encode("ascii", "replace")], orders.decode("utf-8").encode("ascii", "replace")),
        "báo cáo gộp cả tháng 1 dòng": ([change(ads[0], ("Ngày", "Bắt đầu báo cáo"), ("Kênh", "Kết thúc báo cáo"))], orders),
        "thiếu cột chi phí": ([change(ads[0], ("Chi phí", "Cột lạ"))], orders),
        "mã đơn trống": (ads, change(orders, (f"{first},", ","))),
        "2 cột chi phí": ([change(ads[0], ("Kênh", "Chi tiêu"))], orders),
    }
