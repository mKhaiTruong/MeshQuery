"""Export → load → compare with the rows from before the export ($0, no LLM).

    python check.py --datasets 41 --seed 5 --workers 7            # thresholds 1, 2, 3, 5 of the card
    python check.py --datasets 4 --seed 5 --workers 7 --break-it  # threshold 4: known mistakes put into the loader

Dataset 0 is the seed in ``db/``; the others come from ``eval/numbers/audit.py``. The expected numbers are worked out by
``audit.Truth`` from the original rows, never from the database that was just loaded.
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2] / "eval" / "numbers")]

import audit  # noqa: E402
import export  # noqa: E402

from src.shop import leaks as page  # noqa: E402
from src.shop import reader as loader  # noqa: E402
from src.shop.database import ShopDatabase  # noqa: E402

MARGIN = Decimal("0.3")
MONTHS = list(zip(audit.MONTHS[:4], audit.MONTHS[1:], strict=True))
LACKS = {  # what the file lacks -> codes the page must show, level it can speak at
    "campaign": ({"campaign"}, "channel"),
    "campaign_and_channel": ({"campaign_and_channel"}, "total"),
    "refund_day": ({"refund_day"}, "campaign"),
    "refund": ({"refund"}, "campaign"),
    "one_campaign": (set(), "campaign"),
    "open": ({"open"}, "campaign"),
    "discount": ({"discount"}, "campaign"),
}
MISTAKES = {  # one at a time in src/shop/reader.py: (find, replace)
    "dấu chấm nghìn đọc thành dấu thập phân": ('cell.replace(".", "").replace(",", ".") if viet else cell.replace(",", "")', 'cell.replace(",", "")'),
    "05/10 đọc bừa, không hỏi": ('raise Ask(f"{table.name}.date_order"', 'return fits["mdy"]\n            raise Ask(f"{table.name}.date_order"'),
    "giữ luôn dòng tổng": ("if when[spot] and (ids[spot] or names[spot]) and not", "if (when[spot] or ids[spot] or not names[spot]) and not"),
    "đơn nhiều dòng tính nhiều lần": ("start = first.setdefault(order_id, spot)", 'start = first.setdefault(f"{order_id}/{spot}" if order_id in first else order_id, spot)'),
    "đơn chung tính hết cho chiến dịch đầu": ("return found or [NO_SOURCE]", "return found[:1] or [NO_SOURCE]"),
    "bỏ quên ngày hoàn": ("dated.append(list(zip(when_back or", "dated.append(list(zip([when[len(dated)]] * len(money) or"),
    "trừ giảm giá 2 lần": ("gross = [value + less for", "gross = [value for"),
    "đơn hủy vẫn tính": ('"cancelled" if word == "cancelled" else "completed"', '"completed"'),
    "đơn không rõ nguồn biến mất": ("for source, weight in merged.items()]", "for source, weight in merged.items() if source != NO_SOURCE]"),
    "giờ UTC đọc như giờ Việt Nam": ('if not zone and hour and clock == "utc":', "if False:"),
    "đơn chưa giao xong coi như chắc chắn bán được": ('"cancelled" if lowest and order.open else order.status', "order.status"),
    "khoản hoàn thứ hai bị mất": ("for day, amount in order.refunds if day is not None]", "for day, amount in order.refunds[:1] if day is not None]"),
}


def original(number: int, seed: int, messy: bool) -> audit.Data:
    """Return the rows before the export, with the two rules the file format has: equal shares, and a name for "no source"."""
    data = audit.open_dataset(number, seed, messy)[1]
    touched: dict[str, list[str]] = {order[0]: [] for order in data.orders}
    for oid, cid, _ in data.credit:
        touched[oid].append(cid)
    credit = []
    for oid, cids in touched.items():
        cids = cids or [loader.NO_SOURCE]
        share = (1 / Decimal(len(cids))).quantize(Decimal("0.000001"))
        credit += [(oid, cid, share if spot else 1 - share * (len(cids) - 1)) for spot, cid in reversed(list(enumerate(reversed(cids))))]
    return audit.Data(data.campaigns, data.spend, data.orders, data.refunds, credit)


def blank_sources(data: audit.Data) -> audit.Data:
    """Return the data as the exporter should write it: an order without a source has an empty cell."""
    return audit.Data(data.campaigns, data.spend, data.orders, data.refunds, [row for row in data.credit if row[1] != loader.NO_SOURCE])


def load_like_the_owner(ads: list[bytes], orders: bytes, known: dict[str, str]) -> tuple[loader.Loaded, list[str]]:
    """Load, answering each question the way the person who made the files would."""
    answers, asked = {}, []
    while True:
        try:
            return loader.load(ads, orders, answers), asked
        except loader.Ask as question:
            key = next((name for name in known if question.key == name or question.key.endswith(name)), None)
            if key is None or question.key in answers:
                raise
            answers[question.key] = known[key]
            asked.append(question.key)


def canonical(tables: dict[str, list[tuple]], rename: dict[str, str]) -> dict[str, Counter]:
    """Return the tables without the row ids the loader makes up."""
    def same(cid):
        return rename.get(cid, cid)

    running = {row[2] for row in tables["marketing.ad_spend"]}
    return {
        "chiến dịch": Counter((same(cid), channel) for cid, _, channel in tables["marketing.campaigns"] if cid in running),
        "chi phí": Counter((day, same(cid), cost, claimed) for _, day, cid, cost, claimed in tables["marketing.ad_spend"]),
        "đơn": Counter(tables["sales.orders"]),
        "hoàn tiền": Counter((oid, day, amount) for _, oid, day, amount in tables["sales.refunds"]),
        "phân bổ": Counter((oid, same(cid), weight) for oid, cid, weight in tables["sales.order_attribution"]),
    }


def per_day(lines: Counter) -> Counter:
    """Add up the spend lines of one campaign and day."""
    total: dict[tuple, tuple] = {}
    for (day, cid, cost, claimed), times in lines.items():
        before = total.get((day, cid), (0, 0))
        total[day, cid] = (before[0] + cost * times, before[1] + claimed * times)
    return Counter((*key, *value) for key, value in total.items())


def as_tables(data: audit.Data) -> dict[str, list[tuple]]:
    return {"marketing.campaigns": data.campaigns, "marketing.ad_spend": data.spend, "sales.orders": data.orders, "sales.refunds": data.refunds, "sales.order_attribution": data.credit}


def leaked(*things) -> int:
    """Count customer details in anything that leaves the file."""
    text = repr(things)
    return sum(secret in text for secret in export.PEOPLE)


def check_styles(data: audit.Data, seed: int, result: dict) -> loader.Loaded:
    """Threshold 2: every way of writing the same rows gives the same tables."""
    first = None
    for name, style in export.STYLES.items():
        rng = random.Random(seed)
        out = blank_sources(data)
        names = [" ".join(row[1].split()) for row in data.campaigns]
        if not style.ids and (len(set(names)) < len(names) or "" in names):
            continue  # two campaigns with one name, or none: a file with names only cannot tell them apart
        ads, answers = export.ads_files(out, style, rng)
        answers["campaign.kind"] = "id" if style.ids else "name"
        answers["date_order"] = "dmy" if style.day.startswith("%d") else "mdy"
        try:
            loaded, asked = load_like_the_owner(ads, export.orders_file(out, style, rng), answers)
        except loader.Ask as question:
            result["stopped"].append(f"{name}: {question}")
            result["leaked"] += leaked(question.text, question.options)
            continue
        result["loads"] += 1
        result["asked"].update(key.split(".")[-1] for key in asked)
        rename = {} if style.ids else {campaign.replace("\u00a0", " ").strip(): cid for cid, campaign, _ in data.campaigns}
        got, want = canonical(loaded.tables(), rename), canonical(as_tables(data), {})
        if style.hourly:  # hours are added up per day, so two lines of one day become one
            got["chi phí"], want["chi phí"] = per_day(got["chi phí"]), per_day(want["chi phí"])
        result["misread"] += [f"{name}: {table} lệch {list((got[table] - want[table]).items())[:2]} thay vì {list((want[table] - got[table]).items())[:2]}" for table in want if got[table] != want[table]]
        result["misread"] += [f"{name}: báo thiếu {loaded.missing} dù file đủ"] if loaded.missing else []
        result["leaked"] += leaked(loaded)
        first = first or loaded
    return first


def check_reports(number: int, seed: int, data: audit.Data, loaded: loader.Loaded, every: int, result: dict) -> None:
    """Threshold 1: every report of the app on the loaded database, against the original rows."""
    con = ShopDatabase.create(loaded.tables())._con
    keep, audit.open_dataset = audit.open_dataset, lambda *_: (con, data)
    try:
        found = audit.run_dataset(number, seed, every=every)
    finally:
        audit.open_dataset = keep
    result["reports"] += found["asked"]
    result["wrong"] += [json.dumps(item, ensure_ascii=False)[:300] for item in (*found["wrong"], *found["crash"])]
    for start, end in MONTHS:
        truth, flags = audit.Truth(data, start, end), audit.Truth(data, start, end).flagged()
        asked = {"metric": "roas_gap", "grain": "month", "filters": {}, "marks": [start, end], "intent": "UC03", "scope": None, "span": (0, 1)}
        built = audit.build_query_plan(audit._analysis(asked, {}), validator=audit.AnyQuery(), max_rows_scanned=10**9)
        rows = audit.ReconciliationEngine().reconcile(built.plan, audit.execute_plan(built.plan, built.bindings, audit.DuckConnector(con, None))).rows
        cells = {row.campaign_id: (row.ad_spend, row.attributed_revenue, row.reconciled_revenue, row.flagged) for row in rows}
        want = {cid: (float(cost), float(truth.claimed[cid]), float(truth.earned.get(cid, 0)), flags[cid]) for cid, cost in truth.spend.items()}
        result["cells"] += len(want)
        result["cells_off"] += sum(cells.get(cid) != value for cid, value in want.items()) + len(set(cells) - set(want))


def check_page(built: page.Page, truth: audit.Truth, channel: dict[str, str], lack: str) -> list[str]:
    """Threshold 3: compare one page with the original rows at the level it speaks at; an interval must hold the real number."""
    def at(values: dict[str, Decimal]) -> dict[str, Decimal]:
        if built.level == "campaign":
            return dict(values)
        merged: dict[str, Decimal] = {}
        for cid, value in values.items():
            key = "shop" if built.level == "total" else channel.get(cid, cid if cid == loader.NO_SOURCE else "khác")
            merged[key] = merged.get(key, Decimal(0)) + value
        return merged

    spend, claimed, earned = at(truth.spend), at(truth.claimed), at(truth.earned)
    wrong = []

    def inside(what: str, low: Decimal | None, high: Decimal, real: Decimal) -> None:
        if (low is not None and low > real) or real > high or (low is not None and lack not in {"refund", "refund_day", "open"} and low != high):
            wrong.append(f"{what}: {low}…{high}, thật {real}")

    if {line.key for line in built.lines} != set(spend):
        wrong.append(f"dòng: {sorted(line.key for line in built.lines)} thay vì {sorted(spend)}")
        return wrong
    for line in built.lines:
        real = earned.get(line.key, Decimal(0))
        if (line.spend, line.claimed) != (spend[line.key], claimed[line.key]):
            wrong.append(f"{line.key} chi / nền tảng báo: {line.spend}, {line.claimed}")
        inside(f"{line.key} thực thu", line.low, line.high, real)
        if built.level == "total":  # whether ads pay is about the orders ads brought, not about everything the shop sold
            real = sum((value for cid, value in truth.earned.items() if cid in truth.spend), Decimal(0))
        loss = max(Decimal(0), line.spend - MARGIN * real)
        if loss < line.loss[0] or (line.loss[1] is not None and loss > line.loss[1]):
            wrong.append(f"{line.key} lỗ: {line.loss}, thật {loss}")
        if line.verdict != page.UNSURE and (line.verdict == page.LOSING) != (MARGIN * real < line.spend):
            wrong.append(f"{line.key} kết luận {line.verdict} sai")
    inside("tổng thực thu", built.low, built.high, sum(earned.values(), Decimal(0)))
    if built.claimed_too_much > max(Decimal(0), sum(claimed.values()) - sum(earned.values())):
        wrong.append("phần nền tảng nhận dư nói quá")
    for cid, (low, high) in built.without_ads.items():
        inside(f"nguồn {cid}", low, high, earned.get(cid, Decimal(0)))
    if silent := {cid for cid, value in earned.items() if value and cid not in spend} - set(built.without_ads):
        wrong.append(f"không nhắc nguồn {silent}")
    return wrong


def check_lacks(data: audit.Data, seed: int, messy: bool, result: dict) -> None:
    channel, out = {cid: name for cid, _, name in data.campaigns}, blank_sources(data)
    for lack, (codes, level) in {"": (set(), "campaign"), **LACKS}.items():
        if messy and lack in {"refund", "open"}:
            continue  # messy orders are refunded more than was paid: a file without amounts cannot show that, and the loader stops at an open one
        rng, style = random.Random(seed), export.Style()
        loaded, _ = load_like_the_owner(export.ads_files(out, style, rng)[0], export.orders_file(out, style, rng, lack), {"campaign.kind": "id"})
        truth_data = data
        if lack == "one_campaign":  # the file says so, and says it for every order: another rule, checked against that rule
            first: dict[str, str] = {}
            for oid, cid, _ in data.credit:
                first.setdefault(oid, cid)
            truth_data = audit.Data(data.campaigns, data.spend, data.orders, data.refunds, [(oid, cid, Decimal(1)) for oid, cid in first.items()])
        due = codes if lack != "refund" or data.refunds else {"any_refund"}
        told = set(loaded.missing) == due and loaded.level == level and (lack != "one_campaign" or any("chỉ thuộc một chiến dịch" in note for note in loaded.notes))
        result["told"][lack or "đủ cột"] += not told
        databases = page.open_both(loaded)
        for start, end in MONTHS:
            built = page.build(loaded, databases, start, end, MARGIN, audit.AS_OF)
            wrong = check_page(built, audit.Truth(truth_data, start, end), channel, lack)
            result["pages"][lack or "đủ cột"] += 1
            result["verdicts"].update((lack or "đủ cột", line.verdict) for line in built.lines)
            result["page_wrong"] += [f"{lack or 'đủ cột'} {start}: {item}" for item in wrong]
            result["leaked"] += leaked(built)


def run(number: int, seed: int, messy: bool, every: int, mistake: str | None = None) -> dict:
    result = {"loads": 0, "asked": Counter(), "stopped": [], "misread": [], "reports": 0, "wrong": [], "cells": 0, "cells_off": 0, "crash": [],
              "pages": Counter(), "told": Counter(), "page_wrong": [], "fell": [], "verdicts": Counter(), "leaked": 0}
    if mistake:
        source = Path(loader.__file__).read_text(encoding="utf-8")
        find, put = MISTAKES[mistake]
        if source.count(find) != 1:
            raise RuntimeError(f"src/shop/reader.py no longer contains {find!r} once, update MISTAKES")
        exec(compile(source.replace(find, put), loader.__file__, "exec"), loader.__dict__)  # noqa: S102 — our own file
    data = original(number, seed, messy)
    try:
        loaded = check_styles(data, seed + number, result)
        check_reports(number, seed, data, loaded, every, result)
        check_lacks(data, seed + number, messy, result)
        result["fell"] = check_traps(seed, say=lambda *_: None) if mistake and number == 0 else []
    except Exception as exc:  # a crash is a finding
        result["crash"].append(f"bộ {number}: {type(exc).__name__}: {str(exc)[:200]}")
    return result


def check_traps(seed: int, say=print) -> list[str]:
    """Return the traps the loader walked into."""
    fell = []
    for name, (ads, orders) in export.traps(blank_sources(original(0, seed, False)), random.Random(seed)).items():
        try:
            loader.load(ads, orders)
            fell.append(name)
            say(f"   IM LẶNG  {name}")
        except loader.Ask as question:
            say(f"   hỏi      {name} → {question.text[:110]}" + ("  ← LỘ" if leaked(question.text, question.options) else ""))
    midnight = loader._one_day("2026-10-31T18:30:00Z", "dmy")
    if midnight != date(2026, 11, 1):
        fell.append(f"giờ UTC: {midnight}")
    return fell


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--datasets", type=int, default=41, help="number 0 is the seed in db/")
    parser.add_argument("--seed", type=int, default=5)
    parser.add_argument("--workers", type=int, default=7)
    parser.add_argument("--every", type=int, default=1, help="ask one in N of the audit's questions")
    parser.add_argument("--messy", action="store_true", help="ugly campaign names, refunds above the order value")
    parser.add_argument("--break-it", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    print(f"csv roundtrip · commit {commit} · {args.datasets} datasets · seed {args.seed}{' · messy' if args.messy else ''} · {args.note}")
    started = time.perf_counter()
    jobs = [(number, args.seed, args.messy, args.every, mistake) for mistake in (MISTAKES if args.break_it else [None]) for number in range(args.datasets)]
    with ProcessPoolExecutor(args.workers) as pool:
        results = list(pool.map(run, *zip(*jobs, strict=True)))
    if args.break_it:
        caught = 0
        for mistake in MISTAKES:
            mine = [result for job, result in zip(jobs, results, strict=True) if job[4] == mistake]
            hits = {key: sum(len(result[key]) for result in mine) for key in ("misread", "wrong", "page_wrong", "crash", "stopped", "fell")}
            caught += any(hits.values())
            print(f"{'BẮT ĐƯỢC' if any(hits.values()) else 'IM LẶNG '} {mistake}: {hits}")
        print(f"{caught}/{len(MISTAKES)} lỗi bị bắt · {time.perf_counter() - started:.0f}s")
        return int(caught < len(MISTAKES))
    total = {key: sum((result[key] for result in results), type(results[0][key])()) for key in results[0]}
    for key in ("crash", "misread", "stopped", "wrong", "page_wrong"):
        for item in total[key][:8]:
            print(f"   {key}: {item[:330]}")
    print("Bẫy, phải hỏi:")
    fell = check_traps(args.seed)
    seed_cells = f"{results[0]['cells'] - results[0]['cells_off']}/{results[0]['cells']}"
    print(f"1. seed {seed_cells} ô · mọi bộ {total['cells'] - total['cells_off']}/{total['cells']} ô · {total['reports']} báo cáo, sai {len(total['wrong'])}, sập {len(total['crash'])}")
    print(f"2. {total['loads']} lần nạp ({len(export.STYLES)} kiểu), nạp sai {len(total['misread'])}, dừng hẳn {len(total['stopped'])}, đã hỏi {dict(total['asked'])} · bẫy im lặng {len(fell)} {fell}")
    print(f"3. {sum(total['pages'].values())} trang, số sai {len(total['page_wrong'])}, không nói đúng thứ thiếu {sum(total['told'].values())} {dict(+total['told'])}")
    for lack in total["pages"]:
        kinds = {kind: total["verdicts"][lack, kind] for kind in (page.LOSING, page.EARNING, page.UNSURE)}
        print(f"      {lack}: {kinds}")
    print(f"5. thông tin khách lọt ra: {total['leaked']} · {time.perf_counter() - started:.0f}s")
    if args.output:
        kept = {key: value if isinstance(value, (int, list)) else {str(name): count for name, count in value.items()} for key, value in total.items()}
        args.output.write_text(json.dumps({"commit": commit, "seed": args.seed, "datasets": args.datasets, "messy": args.messy, "note": args.note, "fell": fell, **kept}, ensure_ascii=False, indent=1), encoding="utf-8")
    return int(bool(total["cells_off"] or total["wrong"] or total["crash"] or total["misread"] or total["page_wrong"] or fell or total["leaked"] or sum(total["told"].values())))


if __name__ == "__main__":
    raise SystemExit(main())
