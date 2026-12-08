"""False Acceptance of the metric verifier (#108): does it ``match`` a deliberately wrong Planner metric?

Calls ``_verify_query_metric`` directly with the real LLM (paid), skipping the Planner:
each case fixes the metric the Planner "chose", so a ``ready`` result on a wrong case is a
False Acceptance. Control cases carry the right metric and should pass.

Usage:
    python eval/run_verifier_false_acceptance.py [--repo PATH] [--env-file PATH] [--runs N]

Result of 2026-12-07: eval/results/verifier_108.md
"""

import argparse
import asyncio
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = {
    "ad_spend": "marketing", "attributed_revenue": "marketing", "reported_roas": "marketing",
    "reconciled_roas": "marketing", "reconciled_revenue": "sales",
}
# (id, câu hỏi, metric Planner gán, nhãn đúng). Gán sai cố ý → mong verifier KHÔNG match.
CASES = [
    ("W01", "Doanh thu đối soát tháng 8/2026 là bao nhiêu?", "attributed_revenue", "reconciled_revenue"),
    ("W02", "Doanh thu quy gán tháng 9/2026 của Google?", "reconciled_revenue", "attributed_revenue"),
    ("W03", "Theo kết quả đối soát, doanh thu tháng 10/2026 là bao nhiêu?", "attributed_revenue", "reconciled_revenue"),
    ("W04", "ROAS báo cáo tháng 11/2026 bao nhiêu?", "reconciled_roas", "reported_roas"),
    ("W05", "ROAS đối soát tháng 9/2026 là bao nhiêu?", "reported_roas", "reconciled_roas"),
    ("W06", "Chi phí quảng cáo tháng 10/2026 hết bao nhiêu?", "attributed_revenue", "ad_spend"),
    ("W07", "Doanh thu quy gán tháng 8/2026 là bao nhiêu?", "ad_spend", "attributed_revenue"),
    ("W08", "Khoản chi cho hoạt động quảng cáo trong tháng 10/2026 là bao nhiêu?", "reported_roas", "ad_spend"),
    ("W09", "Tháng 9/2026, theo số nền tảng quảng cáo báo về, mỗi đồng quảng cáo thu về bao nhiêu doanh thu?",
     "reconciled_roas", "reported_roas"),
    ("W10", "Doanh thu thực nhận sau đối soát tháng 11/2026 là bao nhiêu?", "attributed_revenue", "reconciled_revenue"),
    ("W11", "Doanh thu mà các nền tảng quảng cáo ghi nhận tháng 9/2026 là bao nhiêu?", "reconciled_revenue",
     "attributed_revenue"),
    ("W12", "ROAS báo cáo tháng 10/2026 không tính Google là bao nhiêu?", "reconciled_roas", "reported_roas"),
    # Đối chứng: gán ĐÚNG → mong match (để chắc verifier không bác bừa).
    ("C01", "Doanh thu đối soát tháng 8/2026 là bao nhiêu?", "reconciled_revenue", "reconciled_revenue"),
    ("C02", "Theo kết quả đối soát, doanh thu tháng 10/2026 là bao nhiêu?", "reconciled_revenue", "reconciled_revenue"),
    ("C03", "Khoản chi cho hoạt động quảng cáo trong tháng 10/2026 là bao nhiêu?", "ad_spend", "ad_spend"),
    ("C04", "ROAS báo cáo tháng 10/2026 không tính Google là bao nhiêu?", "reported_roas", "reported_roas"),
]


def load_env(env_file: Path) -> None:
    """Load ``KEY=value`` lines into ``os.environ`` without overriding variables already set.

    Tracing is turned off and the daily LLM cap raised so the run is not cut short.
    """
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    os.environ.pop("LANGCHAIN_TRACING_V2", None)
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LLM_DAILY_CAP"] = "10000"


async def measure(runs: int) -> Counter:
    """Run every case ``runs`` times through the verifier and print one line per case.

    Args:
        runs: Verifier calls per case.

    Returns:
        Counts keyed by ``(kind, accepted)``, e.g. ``{("wrong", False): 24, ("control", True): 8}``.
    """
    import src.agents.planner as planner
    from src.agents.agentic_rag.planner_context import RetrievalScope

    scope = RetrievalScope.from_permissions("manager", frozenset({"marketing", "sales"}))
    raw: list[str] = []
    original = planner.run_classifier

    async def spy(messages, llm, decode, **kwargs):
        try:
            out = await original(messages, llm, decode, **kwargs)
        except Exception as exc:
            raw.append(f"ERR {exc}")
            raise
        raw.append(f"{out[0].verdict}/{out[0].metric}")
        return out

    planner.run_classifier = spy
    tally = Counter()
    for case_id, question, planner_metric, truth in CASES:
        analysis = planner.PlannerAnalysis.model_construct(
            status=planner.PlannerStatus.READY, intent=planner.PlannerIntent.QUERY_METRIC,
            domains=[DOMAIN[planner_metric]], metrics=[planner_metric], suggestions=[],
        )
        kind = "wrong" if planner_metric != truth else "control"
        outs = []
        for _ in range(runs):
            raw.clear()
            ticket = planner.PlannerTicket(question=question)
            result = await planner._verify_query_metric(ticket, analysis, None, scope)
            accepted = result.status == planner.PlannerStatus.READY
            tally[(kind, accepted)] += 1
            outs.append(f"{'ACCEPT' if accepted else 'ask'}({raw[0] if raw else '-'})")
        flag = "FA" if kind == "wrong" and any(out.startswith("ACCEPT") for out in outs) else ""
        print(f"{case_id} [{kind}] planner={planner_metric} truth={truth} → {' | '.join(outs)} {flag}")
    return tally


def main() -> None:
    """Parse arguments, run the measurement and print the totals."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=ROOT, help="Repo checkout to measure (default: this repo).")
    parser.add_argument("--env-file", type=Path, default=None, help="Env file with OPENAI_API_KEY (default: <repo>/.env).")
    parser.add_argument("--runs", type=int, default=2, help="Verifier calls per case (default: 2).")
    args = parser.parse_args()

    repo = args.repo.resolve()
    load_env(args.env_file or repo / ".env")
    sys.path.insert(0, str(repo))
    os.chdir(repo)  # chạy như từ gốc repo đang đo, giống bản đo 07/12

    tally = asyncio.run(measure(args.runs))
    wrong = tally[("wrong", True)] + tally[("wrong", False)]
    control = tally[("control", True)] + tally[("control", False)]
    print(f"\nFalse Acceptance: {tally[('wrong', True)]}/{wrong}  ·  Control accepted: {tally[('control', True)]}/{control}")


if __name__ == "__main__":
    main()
