"""Cascade LLM router — model rẻ cho việc rẻ, model mạnh cho việc mạnh.

Vì sao tồn tại: template cũ dùng MỘT model cho mọi việc — đội nào cũng
đốt gpt-4o để classify query (bài học cost-management + good practice
router 2 tầng). `get_llm(task_type)` là điểm duy nhất quyết định model:

- "classify": model rẻ (gpt-4o-mini) — reason node, routing, guardrail mềm
- "generate": model mạnh (gpt-4o) — sinh câu trả lời cuối
- "judge":    model KHÁC generator — tránh self-preference bias khi tự
              chấm điểm (bài học team 002 DevCoach: judge phải tách khỏi
              generator, nếu không eval sẽ tự khen chính nó)

Đổi model = đổi 1 dòng .env, không sửa code. Đổi provider OpenAI-compatible
(Groq, Gemini, OpenRouter, Ollama) = set `LLM_BASE_URL` + key của provider đó.
"""

import json
import threading
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Protocol

from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_openai import ChatOpenAI

from src.config import get_settings, llm_api_key
from src.flags import flag
from src.services.llm_cache import active_cache
from src.services.llm_cost import SPEND_TRACKER
from src.services.llm_transport import region_retry_client

TaskType = Literal["classify", "generate", "judge"]

# Nhãn gắn trước QueryPlan.summary khi PLANNER_LLM=stub → Analyst thấy ngay ở Gate 1.
STUB_PLANNER_LABEL = "[MOCK PLANNER — không gọi LLM] "

# Output cố định của stub: luôn là UC03 (Reported vs Reconciled ROAS, 2 domain).
# Không có `filters`: Planner thật (_validate_analysis) tự giải kỳ từ câu hỏi / period_hint,
# thiếu kỳ thì vẫn ra needs_clarification như bình thường.
_STUB_PLANNER_ANALYSIS = {
    "status": "ready",
    "intent": "UC03",
    "domains": ["marketing", "sales"],
    "metrics": ["reported_roas", "reconciled_roas"],
}

_TASK_TO_SETTING = {
    "classify": "model_classify",
    "generate": "model_generate",
    "judge": "model_judge",
}


def get_llm(
    task_type: TaskType = "generate", *, max_retries: int | None = None, model: str | None = None
) -> ChatOpenAI:
    """Trả về LLM phù hợp với loại task (cascade router).

    Args:
        task_type: "classify" | "generate" | "judge".
        max_retries: số lần retry của SDK; None dùng mặc định của SDK.
        model: ghi đè model của task (vd Planner leo thang lên model mạnh); None = theo settings.

    Raises:
        ValueError: nếu cấu hình để judge trùng model generate — đánh mất
            tính khách quan của eval (fail loudly, không fallback im lặng).
    """
    settings = get_settings()

    if task_type == "judge" and settings.model_judge == settings.model_generate:
        raise ValueError(
            "MODEL_JUDGE phải khác MODEL_GENERATE — judge trùng generator "
            "gây self-preference bias (xem team 002 RCA về eval tự khen). "
            "Sửa MODEL_JUDGE trong .env."
        )

    model_name = model or getattr(settings, _TASK_TO_SETTING[task_type])
    # Judge cần temperature thấp để chấm điểm ổn định, không sáng tạo.
    temperature = 0.0 if task_type in ("classify", "judge") else settings.llm_temperature

    model_name = provider_model(settings.llm_base_url, model_name)
    return ChatOpenAI(
        model=model_name,
        api_key=llm_api_key(settings),
        base_url=settings.llm_base_url or None,
        temperature=temperature,
        max_retries=max_retries,
        max_tokens=settings.llm_max_tokens,  # LLM10: chặn output dài vô hạn
        extra_body=provider_routing(settings.llm_base_url, model_name),
        http_async_client=region_retry_client(settings.llm_base_url),
        callbacks=[SPEND_TRACKER],  # $ thật / ngày → alert `llm_spend` (src/services/llm_cost.py)
        cache=active_cache(),  # ghi / phát lại câu trả lời (cờ llm_cache, chỉ eval / dev); None = không cache
    )


def provider_model(base_url: str | None, model_name: str) -> str:
    """OpenRouter cần tên có vendor: tên trần (``gpt-4.1-mini``, từ cờ / code) → ``openai/gpt-4.1-mini``.

    Thiếu tiền tố thì OpenRouter vẫn nhận nhưng ``provider_routing`` không ép được provider OpenAI
    (lỗi thật 2026-12-15: cascade / verifier / junk gate chạy không ép). Endpoint khác → giữ nguyên.
    """
    if base_url and "openrouter.ai" in base_url and "/" not in model_name:
        return f"openai/{model_name}"
    return model_name


def provider_routing(base_url: str | None, model_name: str) -> dict | None:
    """OpenRouter + ``openai/*`` model → chỉ cho chạy trên server OpenAI (không fallback Azure / provider khác).

    Giữ số liệu so được với baseline gọi thẳng api.openai.com. Endpoint khác → None (không gửi gì thêm).
    """
    if not base_url or "openrouter.ai" not in base_url:
        return None
    vendor, _, _ = model_name.partition("/")
    if vendor != "openai":
        return None
    return {"provider": {"only": ["openai"], "allow_fallbacks": False}}


# Ngày tính quota theo giờ Việt Nam (UTC+7 cố định, không cần tzdata trên Windows).
_VN_TZ = timezone(timedelta(hours=7))

RATE_LIMITED_MESSAGE = "Hệ thống đã dùng hết lượt gọi AI của hôm nay, vui lòng thử lại vào ngày mai."
LLM_DISABLED_MESSAGE = (
    "Tính năng AI đang tạm tắt để bảo trì. Bạn vẫn xem được ticket và báo cáo đã duyệt; vui lòng thử lại sau."
)


def _vn_today() -> date:
    return datetime.now(_VN_TZ).date()


class LLMBudgetExceededError(RuntimeError):
    """Báo đã hết lượt gọi LLM trong ngày; route map sang HTTP 429 `rate_limited`."""


class LLMKillSwitchError(LLMBudgetExceededError):
    """Cầu dao tổng `llm_kill_switch` đang bật: không gọi LLM; route map sang HTTP 503 `llm_disabled`.

    Là con của `LLMBudgetExceededError` để MỌI đường đã xử lý "hết lượt LLM" (giữ câu hỏi lại, bỏ insights,
    gate cho qua...) tự áp dụng luôn cho kill switch, không phải sửa từng chỗ.
    """


def ensure_llm_allowed() -> None:
    """Raises `LLMKillSwitchError` khi cầu dao tổng bật. Gọi trước mọi lời gọi LLM / embedding tốn tiền."""
    if flag("llm_kill_switch"):
        raise LLMKillSwitchError("llm_kill_switch")


class LLMUsageStore(Protocol):
    """Nơi lưu bền số lượt LLM theo ngày (vd Postgres) để nhiều instance / restart dùng chung 1 bộ đếm."""

    def consume(self, day: date, cap: int) -> int:
        """Trừ 1 lượt của `day` nếu chưa đủ `cap`, trả số lượt đã dùng sau khi trừ.

        Raises:
            LLMBudgetExceededError: Đã dùng đủ `cap` lượt của `day`; không trừ thêm.
        """
        ...

    def used(self, day: date) -> int:
        """Trả số lượt đã dùng của `day` (0 nếu chưa có)."""
        ...


class LLMDailyBudget:
    """Đếm số lần gọi LLM thật trong ngày cho toàn app và chặn khi vượt trần (LLM10).

    Không có `store`: đếm in-memory, chỉ đúng khi chạy 1 instance, restart là về 0.
    Có `store` (vd `PostgresLLMUsageStore`): đếm bền theo ngày, mọi instance dùng chung.
    Trần dùng chung mọi user (auth đang mock) → 1 người spam có thể làm hết lượt của người khác.

    Args:
        cap: Trần số lần gọi / ngày; None thì đọc `LLM_DAILY_CAP` từ settings mỗi lần kiểm.
        today: Hàm trả ngày hiện tại, inject để test chuyển ngày.
        store: Store bền cho bộ đếm; None thì đếm in-memory như cũ.
    """

    def __init__(
        self, cap: int | None = None, *, today: Callable[[], date] = _vn_today, store: LLMUsageStore | None = None
    ) -> None:
        self._cap = cap
        self._today = today
        self._store = store
        self._lock = threading.Lock()
        self._day = today()
        self._used = 0

    def attach_store(self, store: LLMUsageStore | None) -> None:
        """Gắn (hoặc gỡ khi `None`) store bền, dùng lúc khởi động app cho singleton `llm_budget`."""
        with self._lock:
            self._store = store

    @property
    def cap(self) -> int:
        """Trần hiện hành."""
        return self._cap if self._cap is not None else get_settings().llm_daily_cap

    @property
    def used(self) -> int:
        """Số lần đã gọi trong ngày hiện tại."""
        store = self._store
        if store is not None:
            return store.used(self._today())
        with self._lock:
            self._roll_day()
            return self._used

    def _roll_day(self) -> None:
        today = self._today()
        if today != self._day:
            self._day, self._used = today, 0

    def consume(self) -> None:
        """Trừ 1 lượt trước khi gọi LLM.

        Raises:
            LLMKillSwitchError: Cầu dao tổng `llm_kill_switch` đang bật (kiểm trước, không trừ lượt).
            LLMBudgetExceededError: Đã dùng đủ `cap` lượt trong ngày; không trừ thêm.
        """
        ensure_llm_allowed()
        cap = self.cap
        store = self._store
        if store is not None:
            used = store.consume(self._today(), cap)
        else:
            with self._lock:
                self._roll_day()
                if self._used >= cap:
                    raise LLMBudgetExceededError(f"llm_daily_cap_reached:{cap}")
                self._used += 1
                used = self._used
        _record_budget_milestone(used, cap)

    def reset(self) -> None:
        """Đưa bộ đếm in-memory về 0 (dùng cho test); không xóa số trong store bền."""
        with self._lock:
            self._day, self._used = self._today(), 0


def _record_budget_milestone(used: int, cap: int) -> None:
    """Báo `pipeline_monitor` đúng 1 lần khi lượt LLM trong ngày chạm 80% và 100% trần (proxy cho $/ngày).

    Luật `llm_budget_*` ở catalog/alerts.yaml biến 2 mốc này thành cảnh báo Discord.
    """
    from src.services.pipeline_monitor import MONITOR  # import muộn: tránh vòng import lúc khởi động

    if used == max(1, -(-cap * 8 // 10)):
        MONITOR.record("llm_budget", "80pct")
    if used == cap:
        MONITOR.record("llm_budget", "100pct")


# Singleton dùng chung cho Planner / revise / regenerate.
llm_budget = LLMDailyBudget()


def stub_planner_llm() -> Runnable:
    """Trả LLM MOCK cho Planner (PLANNER_LLM=stub): không gọi mạng, luôn phân loại câu hỏi là UC03.

    Chỉ thay bước LLM classify; build plan, SQL mẫu, Executor, DB vẫn chạy thật.
    Dùng cho FE nối UI khi chưa có OPENAI_API_KEY, KHÔNG dùng cho demo / eval.

    Returns:
        Runnable mà `ainvoke(messages)` trả `AIMessage` chứa JSON `PlannerAnalysis` cố định.
    """
    content = json.dumps(_STUB_PLANNER_ANALYSIS)
    return RunnableLambda(lambda _messages: AIMessage(content=content), name="stub_planner_llm")
