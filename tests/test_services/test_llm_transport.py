"""Test thử lại khi OpenRouter từ chối vì đường mạng (llm_transport): không gọi mạng ngoài, chỉ server giả trên máy."""

import asyncio
import json

import openai
import pytest
from langchain_openai import ChatOpenAI

from src.services import llm_transport
from src.services.llm_transport import UNPAID, RegionRetryClient, refusal, region_refused, region_retry_client
from src.services.pipeline_monitor import MONITOR

REGION = "This model is not available in your region."
ANSWER = {
    "id": "x", "object": "chat.completion", "created": 1, "model": "m",
    "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}],
}


class Edge:
    """Server giả: mỗi KẾT NỐI rơi vào 1 trạm, trạm trả mãi 1 kiểu cho mọi request đi trên kết nối đó (như thật)."""

    def __init__(self, *stations):
        self.stations, self.connections, self.requests = list(stations), 0, 0

    async def _serve(self, reader, writer):
        status, body = self.stations[min(self.connections, len(self.stations) - 1)]
        self.connections += 1
        payload = json.dumps(body).encode()
        try:
            while True:
                head = await reader.readuntil(b"\r\n\r\n")
                size = next(int(x.split(b":")[1]) for x in head.lower().split(b"\r\n") if x.startswith(b"content-length"))
                await reader.readexactly(size)
                self.requests += 1
                writer.write(
                    b"HTTP/1.1 %d X\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % (status, len(payload))
                    + payload
                )
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    async def ask(self, times=1):
        server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1"
        client = RegionRetryClient(base_url=url)
        llm = ChatOpenAI(model="m", api_key="k", base_url=url, max_retries=0, http_async_client=client)
        try:
            return [(await llm.ainvoke("hi")).content for _ in range(times)]
        finally:
            await client.aclose()
            await client._fresh.aclose()
            server.close()


BLOCKED = (403, {"error": {"message": REGION, "code": 403}})
OPEN = (200, ANSWER)


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(llm_transport, "_FIRST_WAIT_S", 0)
    MONITOR.reset()
    yield
    MONITOR.reset()


async def test_retry_opens_a_new_connection_until_an_open_station():
    edge = Edge(BLOCKED, BLOCKED, OPEN)
    assert await edge.ask() == ["ok"]
    assert (edge.connections, edge.requests) == (3, 3)
    assert MONITOR.snapshot()["llm_region_refused"] == {"recovered": 1}


async def test_gives_up_after_three_retries_with_a_recognisable_error():
    edge = Edge(BLOCKED)
    with pytest.raises(openai.PermissionDeniedError) as exc:
        await edge.ask()
    assert region_refused(exc.value)
    assert edge.requests == 4  # 1 lần đầu + 3 lần gửi lại
    assert MONITOR.snapshot()["llm_region_refused"] == {"gave_up": 1}


async def test_retries_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("LLM_REGION_RETRIES", "0")
    edge = Edge(BLOCKED, OPEN)
    with pytest.raises(openai.PermissionDeniedError):
        await edge.ask()
    assert edge.requests == 1


@pytest.mark.parametrize("status", [401, 403, 500])
async def test_other_errors_are_not_retried(status):
    edge = Edge((status, {"error": {"message": "Key limit exceeded"}}), OPEN)
    with pytest.raises(openai.APIStatusError) as exc:
        await edge.ask()
    assert not region_refused(exc.value)
    assert edge.requests == 1


async def test_a_good_connection_is_still_reused():
    edge = Edge(OPEN)
    assert await edge.ask(times=3) == ["ok"] * 3
    assert edge.connections == 1


def test_only_openrouter_gets_the_client():
    assert region_retry_client(None) is None
    assert region_retry_client("https://api.openai.com/v1") is None
    url = "https://openrouter.ai/api/v1"
    assert region_retry_client(url) is region_retry_client(url) is not None


@pytest.mark.parametrize(
    ("status", "message", "reason"),
    [
        (403, "Workspace lifetime budget of $5.00 exceeded. Contact your org admin. $5.03 of $5.00 used; does not reset.", UNPAID),  # seen 2026-12-28
        (403, "Key limit exceeded (total limit).", UNPAID),
        (402, "This request requires more credits, or fewer max_tokens.", UNPAID),
        (429, "You exceeded your current quota, please check your plan and billing details.", UNPAID),
        (429, "Rate limit exceeded: 20 requests per minute", None),  # passes by itself
        (403, "Your input was flagged by moderation", None),
        (401, "User not found.", None),
        (500, "budget of $5.00 exceeded", None),
    ],
)
async def test_out_of_money_is_told_apart_and_not_sent_again(status, message, reason):
    edge = Edge((status, {"error": {"message": message}}), OPEN)
    with pytest.raises(openai.APIStatusError) as exc:
        await edge.ask()
    assert refusal(exc.value) == reason
    assert edge.requests == 1
