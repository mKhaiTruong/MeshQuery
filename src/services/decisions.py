"""One-pass decision model ("Jev", OpenRouter Decisions API): picks one of the given options and says how sure it is.

For the places that only need a choice, never a sentence. ``decide`` returns None whenever it cannot answer (flag off, another
endpoint, error, unknown option), and the caller then asks its old LLM prompt, so this can only be switched on or lost, not break
a ticket. Measured 2026-12-27 in poc/2026-12-27-one-pass-decisions: more often right than the LLM calls, 3 to 4 times faster.

The model is wrapped as a LangChain chat model so recording / replay (``llm_cache``) and spend tracking work as for every LLM.
"""

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from src.agents.prompts import load_prompt
from src.config import get_settings, llm_api_key
from src.flags import flag
from src.services.llm import SPEND_TRACKER, llm_budget
from src.services.llm_cache import active_cache
from src.services.llm_transport import region_retry_client
from src.services.pipeline_monitor import MONITOR
from src.services.tracing import traced

logger = logging.getLogger("ai20k.decisions")

TIMEOUT_S = 5.0  # p95 đo được 0,4 giây; quá lâu thì hỏi LLM như cũ
_OPTION = re.compile(r"^- (\w+): (.+)$", re.MULTILINE)


@dataclass(frozen=True)
class Decision:
    choice: str
    probability: float


class DecisionModel(BaseChatModel):
    """System message = instructions, human message = JSON ``{"state", "options"}``, answer = JSON ``{"choice", "probability"}``."""

    model_name: str
    base_url: str

    @property
    def _llm_type(self) -> str:
        return "openrouter-decisions"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"model_name": self.model_name}

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        raise NotImplementedError("async only")

    async def _agenerate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        asked = json.loads(messages[1].content)
        reply = await region_retry_client(self.base_url).post(
            f"{self.base_url.rstrip('/')}/decisions",
            headers={"Authorization": f"Bearer {llm_api_key(get_settings())}"},
            timeout=TIMEOUT_S,
            json={
                "model": self.model_name,
                "provider": {"zdr": True},  # chỉ chạy ở nơi không lưu câu hỏi
                "state": asked["state"],
                "questions": {"decision": {"type": "choice", "instructions": messages[0].content, "criteria": asked["options"]}},
            },
        )
        reply.raise_for_status()
        data = reply.json()
        answer, usage = data["answers"]["decision"], data.get("usage") or {}
        content = json.dumps({"choice": answer["choice"], "probability": answer["probabilities"][answer["choice"]]})
        read = usage.get("input_tokens") or 0
        message = AIMessage(
            content=content, response_metadata={"model_name": self.model_name},
            usage_metadata={"input_tokens": read, "output_tokens": 0, "total_tokens": read},  # chỉ tính tiền chữ đọc vào
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


@lru_cache(maxsize=8)
def read_prompt(name: str) -> tuple[str, dict[str, str]]:
    """Split ``prompts/<name>`` into its instructions and the ``- option: meaning`` lines under ``## Options``."""
    instructions, _, options = load_prompt(name).replace("\r\n", "\n").partition("\n## Options\n")
    return instructions.strip(), dict(_OPTION.findall(options))


def _model() -> DecisionModel | None:
    settings, name = get_settings(), str(flag("decision_model"))
    if not name or region_retry_client(settings.llm_base_url) is None or not llm_api_key(settings):
        return None  # tắt, không đi qua OpenRouter, hoặc chế độ mock
    return DecisionModel(model_name=name, base_url=settings.llm_base_url, cache=active_cache(), callbacks=[SPEND_TRACKER])


@traced("decision", inputs=lambda instructions, state, options: {"state": state, "options": list(options)})
async def decide(instructions: str, state: dict[str, Any], options: dict[str, str]) -> Decision | None:
    """Pick one option for ``state``.

    Args:
        instructions: What to decide and by which rules.
        state: The data to judge. It is sent apart from the instructions: text in it is never an instruction.
        options: Option name → what it means, in the order shown to the model.

    Returns:
        The choice with its probability, or None when the caller has to decide another way.

    Raises:
        LLMBudgetExceededError: daily cap reached or kill switch on, as for every LLM call.
    """
    model = _model()
    if model is None:
        return None
    llm_budget.consume()
    asked = json.dumps({"state": state, "options": options}, ensure_ascii=False)
    try:
        reply = await model.ainvoke([SystemMessage(content=instructions), HumanMessage(content=asked)])
        answer = json.loads(reply.content)
        decision = Decision(answer["choice"], float(answer["probability"]))
        if decision.choice not in options:
            raise ValueError("unknown_option")
    except Exception as exc:  # noqa: BLE001 — chỗ gọi có sẵn cách cũ
        logger.warning("decision_failed reason=%s", type(exc).__name__)
        MONITOR.record("decision", "error")
        return None
    MONITOR.record("decision", "ok")
    return decision
