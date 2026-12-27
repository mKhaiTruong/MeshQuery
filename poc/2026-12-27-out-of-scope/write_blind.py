"""Have another model write the exam, then lock it. Prints counts and the SHA only, never a question."""

import hashlib
import json
import os
from pathlib import Path

import httpx
import yaml

HERE = Path(__file__).parent
MODEL = "openai/gpt-4.1"
APP = """A Vietnamese marketing reporting assistant. Managers type short questions; the app answers with a number, table or trend.
It CAN answer: ad spend, attributed revenue, reconciled revenue (order revenue after discounts and refunds), reported ROAS, reconciled ROAS;
for one month, week or quarter of 2026 or a range of them; in total, by ad channel (Facebook, Google, TikTok, Email) or by campaign; compared
between two periods; as a monthly or weekly trend; the top or bottom campaigns or channels; campaigns above or below an amount or a ROAS level.
It CANNOT answer anything about: single days or hours or weekdays, number of orders, cancelled orders, refunds as such, discounts as such,
average order value, products or categories, customer groups / age / gender / region, stock, profit, competitors, staff, or WHY something changed."""
STYLES = "a mix: polite full sentences, short notes, heavy abbreviations without accents (vd: 'cp fb t10'), some typos, a few in English"
ASKS = {
    "outside": "60 questions the app CANNOT answer. Spread them evenly over the things listed under CANNOT. Many of them also name a month, a channel or a campaign.",
    "inside": "60 questions the app CAN answer. In at least 30 of them use everyday words that sound close to the CANNOT list without asking for those things "
    "(for example a campaign named after a product or a holiday, 'hôm nay cần báo cáo ...', 'cho khách hàng xem', 'sau khi trừ hoàn tiền' for reconciled revenue).",
}


def ask(client: httpx.Client, what: str) -> list[str]:
    """One batch of questions."""
    prompt = f"{APP}\n\nWrite {what}\nStyle: {STYLES}.\nAnswer with JSON only: {{\"questions\": [\"...\"]}}"
    answer = client.post("https://openrouter.ai/api/v1/chat/completions", json={
        "model": MODEL, "temperature": 1.0, "response_format": {"type": "json_object"}, "messages": [{"role": "user", "content": prompt}],
    })
    answer.raise_for_status()
    return list(dict.fromkeys(q.strip() for q in json.loads(answer.json()["choices"][0]["message"]["content"])["questions"] if q.strip()))


def main() -> None:
    """Write ``blind.yaml`` once; refuse to overwrite it."""
    out = HERE / "blind.yaml"
    if out.exists():
        raise SystemExit("blind.yaml already exists: the exam is written once")
    with httpx.Client(timeout=110, headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"}) as client:
        exam = {kind: ask(client, what) for kind, what in ASKS.items()}
    out.write_text(yaml.safe_dump(exam, allow_unicode=True, sort_keys=False, width=200), encoding="utf-8", newline="\n")
    sha = hashlib.sha256(out.read_bytes()).hexdigest()
    (HERE / "blind.sha256").write_text(sha + "\n", encoding="utf-8", newline="\n")
    print({kind: len(questions) for kind, questions in exam.items()}, sha[:16])


if __name__ == "__main__":
    main()
