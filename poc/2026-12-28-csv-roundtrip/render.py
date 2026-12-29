"""Write leak.html: the leak page of the seed data, for four versions of the order file ($0).

    python render.py --output leak.html
"""

from __future__ import annotations

import argparse
import json
import random
from decimal import Decimal
from pathlib import Path

import check
import export

from src.shop import leaks as page
from src.shop import reader as loader

FILES = {"": "Đủ cột", "refund": "Chỉ ghi “đã hoàn”", "campaign": "Thiếu cột chiến dịch", "campaign_and_channel": "Thiếu cả cột kênh"}


def number(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def facts_of(built: page.Page) -> dict:
    """Return what the page needs of one month."""
    return {
        "level": built.level, "spend": number(built.spend), "claimed": number(built.claimed), "low": number(built.low), "high": number(built.high), "missing": built.missing,
        "lines": [[line.name, line.channel, number(line.spend), number(line.claimed), number(line.low), number(line.high)] for line in built.lines],
        "others": {cid: number(high) for cid, (_, high) in built.without_ads.items() if high},
        "claims": [[claim.name, claim.channel, number(claim.spend), number(claim.claimed)] for claim in built.claims],
    }


def write(output: Path, files: dict[str, str], months: list[str], pages: dict[str, dict]) -> None:
    facts = json.dumps({"files": files, "months": months, "pages": pages}, ensure_ascii=False).replace("</", "<\\/")
    output.write_text(Path(__file__).with_name("leak_template.html").read_text(encoding="utf-8").replace("/*DATA*/", facts), encoding="utf-8")
    print(output, len(pages), "trang")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("leak.html"))
    args = parser.parse_args()
    data, style = check.original(0, 5, False), export.Style()
    out, pages = check.blank_sources(data), {}
    for lack in FILES:
        loaded = loader.load(export.ads_files(out, style, random.Random(5))[0], export.orders_file(out, style, random.Random(5), lack))
        databases = page.open_both(loaded)
        for start, end in check.MONTHS:
            pages[f"{lack}|{start:%m/%Y}"] = facts_of(page.build(loaded, databases, start, end, check.MARGIN, check.audit.AS_OF))
    write(args.output, FILES, [f"{start:%m/%Y}" for start, _ in check.MONTHS], pages)


if __name__ == "__main__":
    main()
