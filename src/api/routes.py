"""API routes v2 — truyền thread_id cho checkpointer để HITL resume hoạt động.

Vì sao đổi: graph v2 compile với MemorySaver — invoke bắt buộc có
`config={"configurable": {"thread_id": ...}}`. Client giữ session_id,
gửi lại kèm Command(resume=...) khi user duyệt/từ chối hành động rủi ro.

Phần Ticket flow (docs/api_contract.md mục 2–5): route chỉ lo auth (X-Role / X-User + chặn
role của từng endpoint) và map lỗi service → HTTP code; chuyển trạng thái nằm ở
`src/services/ticket_service.py`. Store vẫn là dict trong RAM (restart server là mất).
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from langchain_core.runnables import Runnable
from langgraph.types import Command
from pydantic import BaseModel

from src.agents.graph import agent
from src.agents.plan_builder import PlanBuildError
from src.agents.planner import PlannerError, PlannerTicket
from src.agents.template_selector import TemplateError
from src.config import Settings, get_settings
from src.models.schemas import (
    ChatRequest,
    ChatResponse,
    ClarificationAnswer,
    DevRunRequest,
    DevRunResponse,
    Error,
    PlanDecision,
    QueryPlan,
    ReportDecision,
    TicketCreate,
    TicketStatus,
    TicketView,
)
from src.services.db_connectors import ConnectorRegistry
from src.services.executor import Connector, ForbiddenDomainsError, run_dev_pipeline
from src.services.llm import STUB_PLANNER_LABEL, stub_planner_llm
from src.services.report_builder import DOMAIN_LABELS
from src.services.ticket_service import (
    InvalidTicketRequestError,
    LlmPlanner,
    ReviseNotImplementedError,
    TicketConflictError,
    TicketNotFoundError,
    TicketRecord,
    TicketService,
    TicketServiceError,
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
# API contract MeshQuery — Ticket flow (docs/api_contract.md mục 2–5).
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

# Store tạm trong RAM: ticket_id → TicketRecord. Restart server là mất.
_TICKETS: dict[str, TicketRecord] = {}
# Khóa theo ticket sống cùng store (service tạo mới mỗi request, xem TicketService.locks).
_TICKET_LOCKS: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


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


class WrongRoleError(Exception):
    """Role trong X-Role không được gọi endpoint này (→ 403 `{code: wrong_role, message}`)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


async def wrong_role_handler(_request: Request, exc: WrongRoleError) -> JSONResponse:
    """Trả 403 cùng dạng body `{code, message}` với lỗi service, thay cho `{detail}` mặc định của FastAPI.

    Đăng ký ở `src/main.py` (APIRouter không gắn exception handler được).
    """
    return JSONResponse(status_code=403, content={"code": "wrong_role", "message": exc.message})


def require_manager(user: Annotated[MockUser, Depends(current_user)]) -> MockUser:
    """Chặn request không phải role `manager` (service không tự check role).

    Raises:
        WrongRoleError: Role là `analyst` (403).
    """
    if user.role != "manager":
        raise WrongRoleError("Chỉ Manager được thực hiện thao tác này")
    return user


def require_analyst(user: Annotated[MockUser, Depends(current_user)]) -> MockUser:
    """Chặn request không phải role `analyst` (service không tự check role).

    Raises:
        WrongRoleError: Role là `manager` (403).
    """
    if user.role != "analyst":
        raise WrongRoleError("Chỉ Analyst được thực hiện thao tác này")
    return user


def _now() -> datetime:
    return datetime.now(UTC)


def get_connector() -> Iterator[Connector]:
    """Cấp `ConnectorRegistry` read-only cho 1 request, đóng pool khi xong (test override được)."""
    with ConnectorRegistry() as registry:
        yield registry


def get_planner_llm(settings: Annotated[Settings, Depends(get_settings)]) -> Runnable | None:
    """Trả LLM cho Planner theo `PLANNER_LLM`.

    Returns:
        `stub_planner_llm()` (MOCK, không gọi mạng) khi `planner_llm == "stub"`;
        `None` = provider thật theo config. Test override bằng LLM giả.
    """
    return stub_planner_llm() if settings.planner_llm == "stub" else None


def get_ticket_service(
    llm: Annotated[Runnable | None, Depends(get_planner_llm)],
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
) -> TicketService:
    """Dựng `TicketService` cho 1 request trên store + lock dùng chung.

    Khi `PLANNER_LLM=stub`: summary của plan có nhãn `[MOCK PLANNER — không gọi LLM]`
    và response thành công có header `X-Planner-Mode: stub`.
    """
    stub = settings.planner_llm == "stub"
    if stub:
        response.headers["X-Planner-Mode"] = "stub"
    return TicketService(
        _TICKETS,
        LlmPlanner(llm, summary_label=STUB_PLANNER_LABEL if stub else None),
        now=lambda: _now(),  # lambda: test monkeypatch routes._now vẫn có tác dụng
        locks=_TICKET_LOCKS,
    )


Service = Annotated[TicketService, Depends(get_ticket_service)]
Manager = Annotated[MockUser, Depends(require_manager)]
Analyst = Annotated[MockUser, Depends(require_analyst)]
AnyUser = Annotated[MockUser, Depends(current_user)]

# Lỗi service → (HTTP status, code); body `{code, message}` để UI hiện thẳng message.
_SERVICE_ERRORS: tuple[tuple[type[TicketServiceError], int, str], ...] = (
    (TicketNotFoundError, 404, "not_found"),
    (TicketConflictError, 409, "conflict"),
    (InvalidTicketRequestError, 422, "invalid_request"),
    (ReviseNotImplementedError, 501, "not_implemented"),
)
_HANDLED_ERRORS = (TicketServiceError, ForbiddenDomainsError, PlannerError, PlanBuildError, TemplateError)


def _error_response(exc: Exception, ticket_id: str | None = None) -> JSONResponse:
    """Map exception của service / Planner sang HTTP response theo contract mục 2 › HTTP status code."""
    if isinstance(exc, ForbiddenDomainsError):
        error = Error(
            code="forbidden",
            message=(
                f"Bạn chưa được cấp quyền domain {', '.join(DOMAIN_LABELS[d] for d in exc.denied_domains)}. "
                "Ticket vẫn trong hàng đợi cho Analyst khác."
            ),
            denied_domains=exc.denied_domains,
        )
        return JSONResponse(status_code=403, content=error.model_dump(mode="json", exclude_none=True))
    if isinstance(exc, PlannerError):
        # Không trả `reason` ra ngoài: POST /tickets là endpoint của Manager.
        logger.error("planner failed ticket=%s reason=%s attempts=%s", ticket_id, exc, exc.attempts)
        return JSONResponse(
            status_code=502, content={"code": "planner_error", "message": "Planner tạm thời lỗi, vui lòng thử lại."}
        )
    if isinstance(exc, (PlanBuildError, TemplateError)):
        logger.error("plan build failed ticket=%s reason=%s", ticket_id, exc)
        return JSONResponse(
            status_code=500, content={"code": "plan_build_error", "message": "Không dựng được kế hoạch truy vấn."}
        )
    for error_type, status_code, code in _SERVICE_ERRORS:
        if isinstance(exc, error_type):
            return JSONResponse(status_code=status_code, content={"code": code, "message": exc.message})
    raise exc


@router.post("/tickets", response_model=TicketView)
async def create_ticket(request: TicketCreate, user: Manager, service: Service) -> TicketView | JSONResponse:
    """Tạo ticket từ câu hỏi của Manager và chạy Planner đồng bộ.

    Returns:
        Ticket ở `awaiting_plan_approval` (plan có thể `too_broad`), `needs_clarification`
        (kèm `error.suggestions`) hoặc `unsupported`; `502` / `500` khi Planner lỗi kỹ thuật
        (ticket không được lưu).
    """
    try:
        record = await service.create(request, user)
    except _HANDLED_ERRORS as exc:
        return _error_response(exc)
    return service.view(record, user)


@router.get("/tickets", response_model=list[TicketView])
async def list_tickets(user: AnyUser, service: Service, status: TicketStatus | None = None) -> list[TicketView]:
    """Liệt kê ticket mới tạo trước: Manager chỉ thấy ticket mình tạo, Analyst thấy cả hàng đợi.

    Args:
        user: User lấy từ header.
        service: Ticket service.
        status: Lọc theo `Ticket.status`; bỏ trống = mọi trạng thái.
    """
    return [service.view(record, user) for record in service.list_tickets(user, status)]


@router.get("/tickets/{ticket_id}", response_model=TicketView)
async def get_ticket(ticket_id: str, user: AnyUser, service: Service) -> TicketView | JSONResponse:
    """Xem 1 ticket theo quyền xem (contract mục 5 › Quyền xem).

    Returns:
        `TicketView`; `404` nếu không tồn tại hoặc Manager xem ticket người khác.
    """
    try:
        return service.view(service.get(ticket_id, user), user)
    except _HANDLED_ERRORS as exc:
        return _error_response(exc, ticket_id)


@router.post("/tickets/{ticket_id}/clarification", response_model=TicketView)
async def clarify_ticket(
    ticket_id: str, answer: ClarificationAnswer, user: Manager, service: Service
) -> TicketView | JSONResponse:
    """Manager chọn 1 gợi ý khi ticket `needs_clarification` → Planner chạy lại (đồng bộ).

    Returns:
        `TicketView` sau khi chạy lại Planner; `404` (không phải ticket của mình), `409` (ticket
        không cần làm rõ), `422` (`choice` ngoài `error.suggestions`), `502` / `500` (Planner lỗi).
    """
    try:
        return service.view(await service.clarify(ticket_id, answer, user), user)
    except _HANDLED_ERRORS as exc:
        return _error_response(exc, ticket_id)


@router.get("/tickets/{ticket_id}/plan", response_model=QueryPlan)
async def get_ticket_plan(ticket_id: str, user: Analyst, service: Service) -> QueryPlan | JSONResponse:
    """Analyst mở plan hiện tại (có SQL) — kiểm RBAC theo X-User (contract mục 1 #15).

    Returns:
        `QueryPlan`; `403` + `Error{forbidden, denied_domains}` khi thiếu domain (ticket giữ nguyên),
        `404` không tồn tại, `409` ticket chưa có plan.
    """
    try:
        return service.get_plan(ticket_id, user)
    except _HANDLED_ERRORS as exc:
        return _error_response(exc, ticket_id)


@router.post("/tickets/{ticket_id}/plan/decision", response_model=TicketView)
async def decide_plan(
    ticket_id: str,
    decision: PlanDecision,
    user: Analyst,
    service: Service,
    connector: Annotated[Connector, Depends(get_connector)],
) -> TicketView | JSONResponse:
    """Gate 1: approve → chạy query thật → `DraftReport`; reject → `rejected`; revise → `501` (chưa làm).

    Returns:
        `TicketView` (`awaiting_report_review` / `failed` / `rejected`); `403` RBAC, `404`,
        `409` sai trạng thái / revision, `422` `confirmed_variants` sai, `501` revise.
    """
    try:
        return service.view(await service.decide_plan(ticket_id, decision, user, connector), user)
    except _HANDLED_ERRORS as exc:
        return _error_response(exc, ticket_id)


@router.post("/tickets/{ticket_id}/report/decision", response_model=TicketView)
async def decide_report(
    ticket_id: str, decision: ReportDecision, user: Analyst, service: Service
) -> TicketView | JSONResponse:
    """Gate 2: approve → `PublishedReport` cho Manager; reject → `rejected`; revise → `501` (chưa làm).

    Returns:
        `TicketView` (`published` / `rejected`); `403` RBAC, `404`, `409` chưa có draft / lệch revision,
        `422` thiếu `edited_summary` khi draft chưa có lời, `501` revise.
    """
    try:
        return service.view(await service.decide_report(ticket_id, decision, user), user)
    except _HANDLED_ERRORS as exc:
        return _error_response(exc, ticket_id)


# ---------------------------------------------------------------------------
# Dev-only (A03, MVP1): chạy thật Planner → plan → Executor. Không thuộc contract.
# ---------------------------------------------------------------------------


def dev_only(settings: Annotated[Settings, Depends(get_settings)]) -> None:
    """Ẩn route dev khi production (404 như route không tồn tại).

    Raises:
        HTTPException: 404 nếu `app_env == "production"`.
    """
    if settings.app_env == "production":
        raise HTTPException(status_code=404, detail="Not Found")


def _dev_failure(status_code: int, code: str, message: str, reason: str) -> JSONResponse:
    # Lỗi kỹ thuật không dùng `Error` của contract vì ErrorCode không có mã cho loại này.
    return JSONResponse(status_code=status_code, content={"code": code, "message": message, "reason": reason})


@router.post("/dev/tickets/{ticket_id}/run", response_model=DevRunResponse, dependencies=[Depends(dev_only)])
async def dev_run_ticket(
    ticket_id: str,
    user: Annotated[MockUser, Depends(require_analyst)],
    connector: Annotated[Connector, Depends(get_connector)],
    llm: Annotated[Runnable | None, Depends(get_planner_llm)],
    request: Annotated[DevRunRequest | None, Body()] = None,
) -> DevRunResponse | JSONResponse:
    """Chạy Planner → build plan → RBAC → Executor cho 1 ticket, trả 2 `DomainResult` thật (DEV).

    Không đổi trạng thái ticket. Ticket MVP1 chưa lưu `grain` / `period_hint`
    nên nhận lại qua body tùy chọn.

    Args:
        ticket_id: Id ticket cần chạy.
        user: Analyst lấy từ header.
        connector: Connector read-only (inject để test thay bằng connector giả).
        llm: LLM cho Planner; `None` = provider thật.
        request: `{grain, period_hint}` tùy chọn, truyền vào `PlannerTicket`.

    Returns:
        `DevRunResponse` (200) với `status` ready / needs_clarification / unsupported / too_broad;
        `403` + `Error{code: forbidden, denied_domains}` khi thiếu quyền domain (chưa query gì);
        `502` khi Planner (LLM) lỗi; `500` khi build plan lỗi (ngân hàng SQL là bug của nhóm).

    Raises:
        HTTPException: 404 khi production hoặc ticket không tồn tại; 401 / 403 khi sai auth / role.
    """
    view = _TICKETS.get(ticket_id)
    if view is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")

    body = request or DevRunRequest()
    ticket = PlannerTicket(question=view.ticket.question, grain=body.grain, period_hint=body.period_hint)
    try:
        return await run_dev_pipeline(ticket, allowed_domains=user.domains, connector=connector, llm=llm)
    except ForbiddenDomainsError as exc:
        logger.warning("dev run forbidden ticket=%s user=%s denied=%s", ticket_id, user.user_id, exc.denied_domains)
        error = Error(
            code="forbidden",
            message="Bạn chưa được cấp quyền đủ domain của kế hoạch này.",
            denied_domains=exc.denied_domains,
        )
        return JSONResponse(status_code=403, content=error.model_dump(mode="json", exclude_none=True))
    except PlannerError as exc:
        logger.error("dev run planner failed ticket=%s reason=%s attempts=%s", ticket_id, exc, exc.attempts)
        return _dev_failure(502, "planner_error", "Planner (LLM) không trả được phân tích hợp lệ.", str(exc))
    except (PlanBuildError, TemplateError) as exc:
        logger.error("dev run plan build failed ticket=%s reason=%s", ticket_id, exc)
        return _dev_failure(500, "plan_build_error", "Không dựng được kế hoạch truy vấn.", str(exc))
