"""Thử lại khi OpenRouter từ chối vì đường mạng: 403 "This model is not available in your region".

Đo 2026-12-24 từ VN: cùng máy, cùng key, request vào trạm Cloudflare Singapore → 200, vào Hong Kong → 403 (đuôi header
`cf-ray`). Trạm chọn theo từng KẾT NỐI nên thử lại phải mở kết nối mới, dùng lại kết nối cũ là gặp lại đúng trạm đó.
Lời gọi bị từ chối không tốn tiền nên không tính vào LLM_DAILY_CAP. Mọi 403 khác (key, kiểm duyệt…) đi thẳng, không thử lại.

Hết tiền cũng là 403 / 402 / 429 nhưng gửi lại vô ích: `UNPAID`, xem `out_of_money`.
"""

import asyncio
import logging
import re
from functools import lru_cache

import openai
from langchain_openai._compat import httpx

from src.flags import flag
from src.services.pipeline_monitor import MONITOR

logger = logging.getLogger("ai20k.llm")

STAGE = "llm_region_refused"
BUSY = "provider_busy"  # `reason` của PlannerError / ReportRegenerationError → route trả 503
BUSY_MINUTES = 2
BUSY_MESSAGE = f"Đường tới AI đang kẹt xe, vui lòng thử lại sau {BUSY_MINUTES} phút."
UNPAID = "provider_unpaid"  # như BUSY, nhưng chỉ người quản trị gỡ được (nạp tiền / nâng trần)
UNPAID_MESSAGE = "AI đang tạm ngưng vì hết hạn mức chi. Câu của bạn không sai: hãy báo người quản trị, rồi gửi lại sau."
_REFUSED = "not available in your region"
# Câu đầu gặp thật 2026-12-28: "Workspace lifetime budget of $5.00 exceeded. Contact your org admin." (403).
_NO_MONEY = re.compile(r"budget of \$[\d.,]+ exceeded|key limit exceeded|insufficient credits|insufficient_quota|exceeded your current quota", re.IGNORECASE)
_FIRST_WAIT_S = 0.2


def region_refused(exc: BaseException) -> bool:
    """Lỗi SDK này có phải là bị từ chối vì đường mạng không (đã thử lại hết lượt)."""
    return isinstance(exc, openai.APIStatusError) and exc.status_code == 403 and _REFUSED in str(exc)


def out_of_money(exc: BaseException) -> bool:
    """Nhà cung cấp từ chối vì hết tiền hoặc chạm trần chi. 429 vì gửi quá nhanh thì không phải."""
    if not isinstance(exc, openai.APIStatusError):
        return False
    return exc.status_code == 402 or (exc.status_code in {403, 429} and bool(_NO_MONEY.search(str(exc))))


def refusal(exc: BaseException) -> str | None:
    """`reason` riêng khi nhà cung cấp từ chối mà câu hỏi không có lỗi: `BUSY` / `UNPAID`; None = lỗi khác."""
    return BUSY if region_refused(exc) else UNPAID if out_of_money(exc) else None


class RegionRetryClient(openai.DefaultAsyncHttpxClient):
    """Client của SDK OpenAI + tối đa `llm_region_retries` lần gửi lại, mỗi lần 1 kết nối mới."""

    def __init__(self, *, fresh: httpx.AsyncClient | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        # max_keepalive_connections=0: gửi xong là đóng, lần sau luôn là kết nối mới.
        self._fresh = fresh or openai.DefaultAsyncHttpxClient(limits=httpx.Limits(max_keepalive_connections=0))

    async def send(self, request: httpx.Request, **kwargs) -> httpx.Response:
        response = await super().send(request, **kwargs)
        retries = flag("llm_region_retries")
        for attempt in range(retries + 1):
            if response.status_code != 403 or _REFUSED.encode() not in await response.aread():
                if attempt:
                    MONITOR.record(STAGE, "recovered")
                return response
            if attempt == retries:
                break
            logger.info("llm_region_refused retry=%s/%s ray=%s", attempt + 1, retries, response.headers.get("cf-ray"))
            await asyncio.sleep(_FIRST_WAIT_S * 2**attempt)
            response = await self._fresh.send(request, **kwargs)
        logger.warning("llm_region_refused gave_up retries=%s", retries)
        MONITOR.record(STAGE, "gave_up")
        return response


@lru_cache
def _client(base_url: str) -> RegionRetryClient:
    return RegionRetryClient(base_url=base_url)


def region_retry_client(base_url: str | None) -> RegionRetryClient | None:
    """Client dùng chung cho mọi lời gọi OpenRouter; endpoint khác → None (SDK tự dựng client như cũ)."""
    return _client(base_url) if base_url and "openrouter.ai" in base_url else None
