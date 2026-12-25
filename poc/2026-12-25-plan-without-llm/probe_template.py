# ruff: noqa: E402
"""Dò nhanh hướng B ($0, chưa phải POC): cùng khung câu, khác tháng thì có dùng lại được cách hiểu của LLM không?

    python poc/2026-12-25-plan-without-llm/probe_template.py

Khung = câu đã chuẩn hoá, kỳ thay bằng <tháng> / <tuần>. Dùng lại được khi code tự đọc đúng 1 kỳ đủ năm trong câu.
"""

import json
from collections import Counter, defaultdict

import run

run.setup()

from act_eval import load_cases

from src.agents.planner import PlannerTicket, _expand_short_years, replace_uncovered_period, split_manager_amount
from src.agents.planner_guards import run_pre_llm_guards
from src.agents.planner_patterns import (
    PERIOD_TOKEN,
    resolve_this_year,
)
from src.agents.planner_periods import ticket_periods
from src.agents.query_registry import as_of_date
from src.agents.question_aliases import normalize_question


def read(question):
    text = resolve_this_year(normalize_question(question), as_of_date().year)
    return split_manager_amount(replace_uncovered_period(_expand_short_years(text)))[0]


def frame(text):
    """(khung, kỳ code đọc được) hoặc None khi câu không có đúng 1 kỳ rõ ràng."""
    tokens = list(PERIOD_TOKEN.finditer(text))
    windows, partial, hint, roles = ticket_periods(PlannerTicket(question=text), False)
    if len(tokens) != 1 or len(windows) != 1 or partial or hint or roles:
        return None
    start, end = windows[0]
    kind = "tuần" if (end - start).days == 7 else "tháng" if (end - start).days <= 31 else "dài"
    a, b = tokens[0].span()
    return " ".join(f"{text[:a]}<{kind}>{text[b:]}".casefold().split()), start


def shape(analysis):
    """Mọi thứ trong nhãn trừ kỳ và chữ gợi ý."""
    filters = {k: v for k, v in (analysis.get("filters") or {}).items() if not k.startswith(("period_", "compare_"))}
    return json.dumps({**{k: v for k, v in analysis.items() if k not in ("filters", "suggestions")}, "filters": filters}, sort_keys=True, ensure_ascii=False)


def main():
    groups = defaultdict(list)
    print(f"{'bộ':<12}{'tới LLM':>9}{'có khung':>10}   câu ready: có khung / kỳ code đọc = kỳ nhãn")
    for name, path in run.SETS.items():
        n = Counter()
        for case in load_cases(run.ROOT / path):
            text, label = read(case["ticket"]["question"]), case["expected_analysis"]
            if run_pre_llm_guards(text, None):
                continue
            ready, got = case["expected_status"] == "ready", frame(text)
            n["llm"] += 1
            n["ready"] += ready
            if got is None:
                continue
            n["frame"] += 1
            if ready:
                n["ready_frame"] += 1
                n["same"] += str(label["filters"]["period_start"]) == str(got[1]) and not label["filters"].get("compare_start")
            groups[got[0]].append((got[1], shape(label), case["id"], text))
        print(f"{name:<12}{n['llm']:>9}{n['frame']:>10}   {n['ready_frame']} / {n['same']} trên {n['ready']}")
    many = {k: v for k, v in groups.items() if len({p for p, *_ in v}) > 1}
    clash = {k: v for k, v in many.items() if len({s for _, s, *_ in v}) > 1}
    print(f"khung gặp ở ≥ 2 kỳ khác nhau: {len(many)} · nhãn khác nhau ngoài kỳ: {len(clash)}")
    for rows in list(clash.values())[:6]:
        for start, form, case_id, text in {(r[0], r[1]): r for r in rows}.values():
            print("  ", start, case_id, repr(text), json.loads(form)["status"], json.loads(form).get("metrics"))


if __name__ == "__main__":
    main()
