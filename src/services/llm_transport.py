"""Thử lại khi OpenRouter từ chối vì đường mạng: 403 "This model is not available in your region".

Đo 2026-12-24 từ VN: cùng máy, cùng key, request vào trạm Cloudflare Singapore → 200, vào Hong Kong → 403 (đuôi header
`cf-ray`). Trạm chọn theo từng KẾT NỐI nên thử lại phải mở kết nối mới, dùng lại kết nối cũ là gặp lại đúng trạm đó.
Lời gọi bị từ chối không tốn tiền nên không tính vào LLM_DAILY_CAP. Mọi 403 khác (key, kiểm duyệt…) đi thẳng, không thử lại.
"""

import asyncio
import logging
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
_REFUSED = "not available in your region"
_FIRST_WAIT_S = 0.2


def region_refused(exc: BaseException) -> bool:
    """Lỗi SDK này có phải là bị từ chối vì đường mạng không (đã thử lại hết lượt)."""
    return isinstance(exc, openai.APIStatusError) and exc.status_code == 403 and _REFUSED in str(exc)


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
