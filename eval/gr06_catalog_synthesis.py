"""GR06.2b development replay. The GR06 baseline runner is unchanged."""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter

from openai import APIError
from pydantic import ValidationError

from eval.gr06_insights import CASES, replay_case
from src.models.schemas import DraftReport, QueryPlan, QueryPlanStatus
from src.services.business_insights import SYNTHESIS_EXAMPLES, build_messages, build_payload, parse_synthesis
from src.services.llm import get_llm
from src.services.verified_claim_catalog import build_verified_claim_catalog

DEV_EXAMPLES = SYNTHESIS_EXAMPLES


async def run_case(question: str, plan: QueryPlan, draft: DraftReport, llm=None, *, timeout: float = 60) -> dict:
    if plan.status != QueryPlanStatus.APPROVED:
        raise ValueError("GR06.2b requires an approved plan")
    catalog = build_verified_claim_catalog(plan, draft.evidence)
    payload = build_payload(question, plan, catalog)
    result = {
        "input": payload, "evidence_id": catalog.evidence_id, "calls": 0,
        "insights": [], "reference_validation": "not_run", "prose_grounding": "not_evaluated",
    }
    if llm is None or not catalog.claims:
        return result
    messages = build_messages(payload)
    result["calls"] = 1
    start = perf_counter()
    try:
        reply = await asyncio.wait_for(llm.ainvoke(messages), timeout=timeout)
    except (APIError, TimeoutError) as exc:
        result["error"] = {"stage": "generation", "type": type(exc).__name__, "status": getattr(exc, "status_code", None)}
        return result
    finally:
        result["llm_seconds"] = round(perf_counter() - start, 3)
    result["usage"] = reply.usage_metadata
    result["model"] = reply.response_metadata.get("model_name")
    result["finish_reason"] = reply.response_metadata.get("finish_reason")
    result["raw_output"] = reply.content
    if result["finish_reason"] in {"length", "content_filter"}:
        result["error"] = {"stage": "generation", "type": "incomplete_output"}
        return result
    try:
        parsed = parse_synthesis(reply.content, set(payload["verified_claims"]))
    except (ValidationError, TypeError):
        result.update(reference_validation="fail", error={"stage": "structured_output", "type": "invalid_schema"})
    except ValueError:
        result.update(reference_validation="fail", error={"stage": "structured_output", "type": "unknown_claim_reference"})
    else:
        result.update(reference_validation="pass", insights=parsed.model_dump(mode="json", exclude_none=True)["insights"])
    return result


async def _main(live_dev: bool):
    # Replay the existing six synthetic development reports, never a held-out dataset.
    llm = get_llm("generate", max_retries=0).bind(response_format={"type": "json_object"}) if live_dev else None
    cases = [(question, *replay_case(intent, metrics)) for intent, metrics, question in CASES]
    return await asyncio.gather(*(run_case(*case, llm) for case in cases))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-dev", action="store_true", help="Send only the six synthetic development reports.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(asyncio.run(_main(args.live_dev)), ensure_ascii=False, indent=2), encoding="utf-8")
