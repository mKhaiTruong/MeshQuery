"""Debug ONE question through the Planner and see every node's input → output on Phoenix.

    # terminal 1: trace UI (nhẹ, không Docker) → http://127.0.0.1:6006
    uvx --from arize-phoenix phoenix serve

    # terminal 2: replay — đưa sẵn output LLM, $0 (kill switch bật, không gọi API)
    python scripts/trace_question.py "roas bao cao google thay doi ra sao tu thang 8 den thang 11/2026?" \\
        --replay '{"status":"ready","intent":"trend_analysis",...}'

    # live — gọi LLM thật (tốn tiền, có cascade / verifier như app)
    python scripts/trace_question.py "T10/26 cho minh xem CPM va CTR cua gg voi fb nhe." --live

Replay is the cheap way to test a validation fix: copy the raw LLM output from a live trace
(span ChatOpenAI → output) once, then replay it against new code as often as needed.
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # gốc repo


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--replay", metavar="JSON", help="raw Planner LLM output to feed instead of calling the API ($0)")
    mode.add_argument("--live", action="store_true", help="call the real LLM (paid)")
    parser.add_argument("--project", default="meshquery-debug", help="project name on the trace UI")
    args = parser.parse_args()

    os.environ["TRACING_ENABLED"] = "1"
    if args.replay:
        os.environ["LLM_KILL_SWITCH"] = "1"  # chắc chắn $0: mọi LLM thật bị chặn, chỉ LLM replay chạy
        os.environ["PLANNER_JUNK_FILTER"] = "0"  # gate câu nhảm là 1 lời gọi LLM riêng

    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    from src.agents.planner import analyze_ticket
    from src.agents.planner_models import PlannerError, PlannerTicket
    from src.services.tracing import setup_tracing, shutdown_tracing

    if not setup_tracing(project=args.project):
        print("tracing did not start", file=sys.stderr)
        return 1
    llm = None
    if args.replay:
        json.loads(args.replay)  # JSON sai → lỗi ngay, trước khi chạy
        llm = RunnableLambda(lambda _messages: AIMessage(content=args.replay), name="replay_llm")

    try:
        run = asyncio.run(analyze_ticket(PlannerTicket(question=args.question), llm=llm))
    except PlannerError as exc:
        shutdown_tracing()
        print(f"error : {exc} {list(exc.validation_errors)}")
        print(f"trace : http://127.0.0.1:6006  (project '{args.project}')")
        return 2
    shutdown_tracing()
    analysis = run.analysis
    print(f"status: {analysis.status}")
    if analysis.suggestions:
        print(f"chips : {analysis.suggestions}")
    print(f"trace : http://127.0.0.1:6006  (project '{args.project}')")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
