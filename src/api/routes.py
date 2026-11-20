"""API routes v2 — truyền thread_id cho checkpointer để HITL resume hoạt động.

Vì sao đổi: graph v2 compile với MemorySaver — invoke bắt buộc có
`config={"configurable": {"thread_id": ...}}`. Client giữ session_id,
gửi lại kèm Command(resume=...) khi user duyệt/từ chối hành động rủi ro.

Phần Ticket flow (docs/api_contract.md mục 1–2) đang MOCK: store dict trong RAM,
Planner giả lập. SessionStore (src/services/session_store.py) sẽ được nối lại ở Gate 1.
"""

import logging
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from langgraph.types import Command
from pydantic import BaseModel

from src.agents.graph import agent
from src.models.schemas import (
    ChatRequest,
    ChatResponse,
    Error,
    Ticket,
    TicketCreate,
    TicketStatus,
    TicketView,
)

logger = logging.getLogger("ai20k.api")

router = APIRouter()


def _config(session_id: str) -> dict:
    return {"configurable": {"thread_id": session_id}}


def _to_chat_response(result: dict, session_id: str) -> ChatResponse:
    # Cả /chat lẫn /chat/resume đều có thể dừng ở interrupt (vd agent muốn gửi email thứ 2)
    if "__interrupt__" in result:
        interrupts = result["__interrupt__"]
        payload = getattr(interrupts[0], "value", interrupts[0])
        return ChatResponse(
            response=f"[CẦN PHÊ DUYỆT] {payload}. POST /chat/resume với resume='approve' hoặc 'reject'.",
            analysis="HITL interrupt",
            session_id=session_id,
        )
    trace = result.get("tool_trace", [])
    analysis = "; ".join(f"{t['tool']}({t['args']}) -> {str(t['output'])[:60]}" for t in trace)
    return ChatResponse(response=result.get("response", ""), analysis=analysis, session_id=session_id)


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """Chat với AI agent. Nếu agent đang chờ human review, response chứa hướng dẫn resume."""
    try:
        result = await agent.ainvoke({"query": request.message}, config=_config(request.session_id))
        return _to_chat_response(result, request.session_id)
    except Exception as exc:
        logger.error("FAILED /chat — %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


class ResumeRequest(BaseModel):
    session_id: str  # bắt buộc — lấy từ ChatResponse.session_id của /chat
    resume: str  # "approve" | "reject"


@router.post("/chat/resume", response_model=ChatResponse)
async def chat_resume(request: ResumeRequest) -> ChatResponse:
    """Resume sau HITL interrupt — phê duyệt hoặc từ chối hành động rủi ro."""
    try:
        result = await agent.ainvoke(Command(resume=request.resume), config=_config(request.session_id))
        return _to_chat_response(result, request.session_id)
    except Exception as exc:
        logger.error("FAILED /chat/resume — %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/status")
async def agent_status():
    """Kiểm tra trạng thái agent."""
    return {"status": "ready", "agent": "LangGraph Agent v2.0"}


# ---------------------------------------------------------------------------
# API contract MeshQuery — Ticket flow (docs/api_contract.md mục 1–2), MOCK MVP1.
# ---------------------------------------------------------------------------

Role = Literal["manager", "analyst"]


@dataclass(frozen=True)
class MockUser:
    """Mô tả 1 user mock của bảng "User mock" (contract mục 1)."""

    user_id: str
    role: Role
    domains: frozenset[str]


MOCK_USERS: dict[str, MockUser] = {
    "mgr_01": MockUser("mgr_01", "manager", frozenset()),
    "ana_all": MockUser("ana_all", "analyst", frozenset({"marketing", "sales"})),
    "ana_mkt": MockUser("ana_mkt", "analyst", frozenset({"marketing"})),
}

# Store tạm trong RAM: ticket_id → TicketView. Restart server là mất; Gate 1 nối SessionStore.
_TICKETS: dict[str, TicketView] = {}

_CLARIFY_SUGGESTIONS = ["Tháng 10/2026", "Tháng 9/2026", "Tháng 9 và tháng 10/2026"]


def current_user(
    x_role: Annotated[str | None, Header()] = None,
    x_user: Annotated[str | None, Header()] = None,
) -> MockUser:
    """Xác thực mock bằng header X-Role + X-User (contract mục 1 #11).

    Args:
        x_role: Header X-Role, `manager` hoặc `analyst`.
        x_user: Header X-User, phải là 1 user trong `MOCK_USERS` có đúng role đó.

    Returns:
        User mock tương ứng.

    Raises:
        HTTPException: 401 nếu thiếu header, user không tồn tại hoặc role không khớp user.
    """
    user = MOCK_USERS.get(x_user or "")
    if user is None or user.role != x_role:
        raise HTTPException(status_code=401, detail="Thiếu hoặc sai header X-Role / X-User")
    return user


def require_manager(user: Annotated[MockUser, Depends(current_user)]) -> MockUser:
    """Chặn request không phải role `manager`.

    Raises:
        HTTPException: 403 nếu role là `analyst`.
    """
    if user.role != "manager":
        raise HTTPException(status_code=403, detail="Chỉ Manager được tạo ticket")
    return user


def _now() -> datetime:
    return datetime.now(UTC)


def _mock_planner(request: TicketCreate) -> tuple[TicketStatus, Error | None]:
    """Giả lập Planner: có kỳ (period_hint hoặc chữ "tháng") thì ra plan, không thì hỏi lại.

    Returns:
        Cặp `(status, error)`, vd `("needs_clarification", Error(...))`
        hoặc `("awaiting_plan_approval", None)`.
    """
    # NFC: chuỗi tiếng Việt gõ kiểu tổ hợp (NFD) vẫn khớp "tháng".
    question = unicodedata.normalize("NFC", request.question).lower()
    if request.period_hint is not None or "tháng" in question:
        return "awaiting_plan_approval", None
    return "needs_clarification", Error(
        code="needs_clarification",
        message="Câu hỏi chưa rõ kỳ báo cáo. Bạn muốn xem số liệu kỳ nào?",
        suggestions=_CLARIFY_SUGGESTIONS,
    )


def _can_view(user: MockUser, view: TicketView) -> bool:
    """Kiểm tra quyền xem: Analyst xem mọi ticket, Manager chỉ ticket mình tạo."""
    return user.role == "analyst" or view.ticket.created_by == user.user_id


@router.post("/tickets", response_model=TicketView)
async def create_ticket(
    request: TicketCreate,
    user: Annotated[MockUser, Depends(require_manager)],
) -> TicketView:
    """Tạo ticket từ câu hỏi của Manager và chạy Planner đồng bộ (MOCK).

    Args:
        request: Câu hỏi + grain / period_hint / priority.
        user: Manager lấy từ header.

    Returns:
        Ticket ở `awaiting_plan_approval`, hoặc `needs_clarification` kèm `error.suggestions`.
    """
    status, error = _mock_planner(request)
    now = _now()
    ticket = Ticket(
        ticket_id=str(uuid4()),
        created_by=user.user_id,
        question=request.question,
        status=status,
        created_at=now,
        updated_at=now,
    )
    view = TicketView(ticket=ticket, error=error)
    _TICKETS[ticket.ticket_id] = view
    logger.info("ticket created id=%s by=%s status=%s", ticket.ticket_id, user.user_id, status)
    return view


@router.get("/tickets", response_model=list[TicketView])
async def list_tickets(
    user: Annotated[MockUser, Depends(current_user)],
    status: TicketStatus | None = None,
) -> list[TicketView]:
    """Liệt kê ticket: Manager chỉ thấy ticket mình tạo, Analyst thấy cả hàng đợi.

    Args:
        user: User lấy từ header.
        status: Lọc theo `Ticket.status`; bỏ trống = mọi trạng thái.

    Returns:
        Danh sách ticket, mới tạo trước.
    """
    # Sort theo thứ tự chèn (dict giữ insertion order), không theo created_at:
    # trên Windows 2 ticket tạo sát nhau có thể trùng timestamp → thứ tự sai.
    return [
        view
        for view in reversed(_TICKETS.values())
        if _can_view(user, view) and (status is None or view.ticket.status == status)
    ]


@router.get("/tickets/{ticket_id}", response_model=TicketView)
async def get_ticket(ticket_id: str, user: Annotated[MockUser, Depends(current_user)]) -> TicketView:
    """Xem 1 ticket; Manager chỉ xem được ticket của mình.

    Args:
        ticket_id: Id ticket cần xem.
        user: User lấy từ header.

    Returns:
        Ticket kèm error (nếu có).

    Raises:
        HTTPException: 404 nếu ticket không tồn tại, hoặc Manager xem ticket người khác
            (không lộ ticket tồn tại, contract mục 2 › HTTP status code).
    """
    view = _TICKETS.get(ticket_id)
    if view is None or not _can_view(user, view):
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    return view
