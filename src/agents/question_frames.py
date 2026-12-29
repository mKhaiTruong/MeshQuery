"""Nhớ khung câu, code thay kỳ (issue #4, cờ `question_frames`): hỏi lại cùng câu cho tháng khác thì không gọi LLM.

    "doanh thu quy gán tháng 10/2026" → LLM hiểu 1 lần, nhớ câu trả lời thô theo khung "doanh thu quy gán <tháng>"
    "doanh thu quy gán tháng 9/2026"  → trùng khung: đọc lại câu trả lời đó cho câu mới, kỳ do code đọc

Đo trước ở `poc/2026-12-25-question-frames/`: 7 khung `ready` × 4 tháng, LLM ra cùng một plan; câu hỏi lại / từ chối thì có lệch
giữa các tháng → chỉ nhớ câu `ready`. Câu nhớ được vẫn đi qua guard + `_validate_analysis` + plan builder + Gate 1 như câu LLM vừa trả.

Chỉ nhận câu có đúng 1 tháng đủ năm, không có mốc trôi theo ngày hỏi, không phải so sánh / xu hướng. Không chắc → đi đường LLM.
Analyst sửa hoặc từ chối plan → quên khung đó (`forget`), để một lần LLM hiểu sai không lặp lại ở mọi tháng.
"""

import asyncio
import hashlib
import json
import logging
import re
from collections import OrderedDict
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from threading import Lock
from typing import Any, Protocol

from src.agents.agentic_rag.knowledge_base import KNOWLEDGE_DIR
from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.example_retriever import EXAMPLES_PATH
from src.agents.planner_code_decides import SLOT_INSTRUCTION, read_answer
from src.agents.planner_guards import run_pre_llm_guards
from src.agents.planner_models import PlannerAnalysis, PlannerRun, PlannerTicket
from src.agents.planner_patterns import MOVING_TIME, PERIOD_TOKEN, Period, _strip_accents
from src.agents.planner_periods import period_coverage_issue, ticket_periods
from src.agents.prompts import load_prompt
from src.agents.query_registry import DATA_SCOPE, DOMAIN_REGISTRY, PlannerIntent
from src.config import get_settings
from src.flags import flag
from src.models.schemas import PlannerStatus
from src.services.pipeline_monitor import MONITOR
from src.services.tracing import node

logger = logging.getLogger("ai20k.planner")

_ONE_PERIOD_INTENTS = frozenset({
    PlannerIntent.QUERY_METRIC, PlannerIntent.RANK_METRIC, PlannerIntent.FILTER_METRIC, PlannerIntent.ROAS_GAP,
})
# Ngoài tháng đã đọc mà câu còn năm hoặc "10/26": có thể là một kỳ nữa code chưa hiểu → không nhớ.
_OTHER_DATE = re.compile(r"20[23]\d|\d\s*/\s*\d")


@dataclass(frozen=True)
class Frame:
    """Khung của 1 câu: `key` giống nhau cho mọi tháng, `period` là tháng của câu này."""

    key: str
    period: Period


def read_frame(ticket: PlannerTicket) -> Frame | None:
    """Khung + tháng của câu đã chuẩn hoá; `None` khi câu không có đúng 1 tháng đủ năm."""
    question = ticket.question
    if DATA_SCOPE.get() is not None:
        return None  # a frame is shared by everyone who asks the sentence; a shop has its own channels and metrics
    tokens = list(PERIOD_TOKEN.finditer(question))
    if ticket.period_hint or len(tokens) != 1:
        return None
    token = tokens[0]
    if not (token["t_month"] or (token["kind"] or "").casefold() == "tháng"):
        return None  # tuần / quý / khoảng ngày: chưa đo
    try:
        windows, partial, _, _ = ticket_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return None
    if partial or len(windows) != 1:
        return None
    text = f"{question[:token.start()]}<tháng>{question[token.end():]}".casefold()
    if _OTHER_DATE.search(text) or MOVING_TIME.search(_strip_accents(text)):
        return None
    lines = [" ".join(line.split()) for line in text.split("\n")]  # dòng sau là câu trả lời / chip: giữ ranh giới dòng
    # Băm: Manager xoá ticket thì chữ của câu hỏi không còn nằm lại ở bảng này.
    return Frame(hashlib.sha256("\n".join([str(ticket.grain), *lines]).encode()).hexdigest(), windows[0])


@cache
def _files_digest() -> str:
    """Định nghĩa chỉ số + ví dụ few-shot: đổi file (deploy mới) thì mọi khung cũ hết hạn."""
    digest = hashlib.sha256()
    for path in (Path(EXAMPLES_PATH), *sorted(KNOWLEDGE_DIR.glob("*.yaml"))):
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def frame_version(base_prompt: str, scope: RetrievalScope | None) -> str:
    """Mọi thứ ngoài câu hỏi có thể đổi cách LLM hiểu: prompt + danh mục, model, cờ, định nghĩa, quyền xem."""
    parts = [
        base_prompt, SLOT_INSTRUCTION, load_prompt("metric_verifier.md"), load_prompt("metric_decision.md"), _files_digest(), get_settings().model_classify,
        *(str(flag(name)) for name in ("cascade_model", "decision_model", "code_decides", "rag_enabled", "rag_examples")),
        scope.role if scope else "", ",".join(sorted(scope.domains)) if scope else "",
    ]
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


class FrameStore(Protocol):
    """Nơi lưu bền (`PostgresFrameStore`): câu trả lời thô theo (khung, phiên bản)."""

    def get(self, frame: str, version: str) -> str | None: ...

    def put(self, frame: str, version: str, answer: str) -> None: ...

    def forget(self, frame: str) -> None: ...


class RamFrameStore:
    """Nhớ trong RAM, restart là mất; đầy thì bỏ khung lâu không dùng nhất."""

    def __init__(self, max_frames: int = 2000) -> None:
        self._max = max_frames
        self._answers: OrderedDict[tuple[str, str], str] = OrderedDict()
        self._lock = Lock()

    def get(self, frame: str, version: str) -> str | None:
        with self._lock:
            if (answer := self._answers.get((frame, version))) is not None:
                self._answers.move_to_end((frame, version))
            return answer

    def put(self, frame: str, version: str, answer: str) -> None:
        with self._lock:
            self._answers[frame, version] = answer
            self._answers.move_to_end((frame, version))
            while len(self._answers) > self._max:
                self._answers.popitem(last=False)

    def forget(self, frame: str) -> None:
        with self._lock:
            for key in [key for key in self._answers if key[0] == frame]:
                del self._answers[key]


class FrameMemory:
    """Store đang dùng của app. Store lỗi thì coi như chưa nhớ gì: câu hỏi vẫn đi đường LLM như cũ."""

    def __init__(self) -> None:
        self._store: FrameStore = RamFrameStore()

    def attach_store(self, store: FrameStore | None) -> None:
        """Gắn store bền lúc khởi động; `None` = về RAM trống."""
        self._store = store or RamFrameStore()

    async def _call(self, method: str, *args: str) -> str | None:
        try:
            return await asyncio.to_thread(getattr(self._store, method), *args)
        except Exception:  # noqa: BLE001 - bộ nhớ chỉ để nhanh hơn, không được làm hỏng câu hỏi
            logger.warning("question_frame_store_failed method=%s", method, exc_info=True)
            MONITOR.record("question_frame", "store_error")
            return None

    async def get(self, frame: Frame, version: str) -> str | None:
        return await self._call("get", frame.key, version)

    async def put(self, frame: Frame, version: str, answer: str) -> None:
        await self._call("put", frame.key, version, answer)

    async def forget(self, frame: Frame) -> None:
        await self._call("forget", frame.key)


FRAMES = FrameMemory()


def _answer_dict(answer: str) -> dict[str, Any]:
    data = json.loads(answer)
    if not isinstance(data, dict) or not isinstance(data.get("filters"), dict):
        raise ValueError("answer_without_filters")
    return data


async def recall(
    frame: Frame, version: str, ticket: PlannerTicket, scope: RetrievalScope | None,
) -> PlannerRun | None:
    """Trả lời `ticket` bằng câu trả lời đã nhớ của khung; `None` = chưa nhớ hoặc không còn đứng vững → gọi LLM."""
    answer = await FRAMES.get(frame, version)
    if answer is None:
        return None
    with node("planner.question_frame", input=ticket.question) as step:
        analysis = None
        if run_pre_llm_guards(ticket.question, scope) is None:  # guard chặn → để đường thường trả đúng lời của nó
            analysis = _reread(answer, frame.period, ticket, scope)
        step.output(analysis or "miss")
    MONITOR.record("question_frame", "hit" if analysis else "recheck_failed")
    logger.info("question_frame %s", "hit" if analysis else "recheck_failed")
    return PlannerRun(analysis, 0, ()) if analysis else None


def _reread(
    answer: str, period: Period, ticket: PlannerTicket, scope: RetrievalScope | None,
) -> PlannerAnalysis | None:
    try:
        data = _answer_dict(answer)
        data["filters"].update(period_start=period[0].isoformat(), period_end=period[1].isoformat())
        analysis = read_answer(json.dumps(data, ensure_ascii=False), ticket, scope)
    except ValueError:
        return None
    if analysis.status == PlannerStatus.READY:
        return analysis
    # Tháng ngoài dữ liệu: code đã biết chắc phải hỏi lại kỳ, LLM không đổi được điều đó. Lý do khác → để LLM đọc lại.
    named = [name for name in data.get("domains") or [] if name in DOMAIN_REGISTRY]
    return analysis if period_coverage_issue(named, (period,)) else None


async def remember(frame: Frame, version: str, run: PlannerRun) -> None:
    """Nhớ câu trả lời thô nếu nó ra plan cho đúng 1 kỳ và LLM đọc kỳ trùng với code."""
    analysis = run.analysis
    if run.answer is None or analysis.status != PlannerStatus.READY or analysis.intent not in _ONE_PERIOD_INTENTS:
        return
    try:
        filters = _answer_dict(run.answer)["filters"]
    except ValueError:
        return
    if (filters.get("period_start"), filters.get("period_end")) != tuple(day.isoformat() for day in frame.period):
        return
    await FRAMES.put(frame, version, run.answer)
    MONITOR.record("question_frame", "stored")


async def forget(ticket: PlannerTicket) -> None:
    """Quên khung của câu này ở mọi phiên bản: Analyst vừa sửa / từ chối plan của nó. `ticket` là câu đã chuẩn hoá."""
    if frame := read_frame(ticket):
        await FRAMES.forget(frame)
        MONITOR.record("question_frame", "forgotten")
