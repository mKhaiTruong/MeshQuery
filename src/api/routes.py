"""API routes v2 — truyền thread_id cho checkpointer để HITL resume hoạt động.

Vì sao đổi: graph v2 compile với MemorySaver — invoke bắt buộc có
`config={"configurable": {"thread_id": ...}}`. Client giữ session_id,
gửi lại kèm Command(resume=...) khi user duyệt/từ chối hành động rủi ro.

Phần Ticket flow (docs/api_contract.md mục 2–5): route chỉ lo auth (X-Role / X-User + chặn
role của từng endpoint) và map lỗi service → HTTP code; chuyển trạng thái nằm ở
`src/services/ticket_service.py`. Store: `TICKET_DB_URL` rỗng → `InMemoryTicketRepository` (RAM,
restart là mất); có → `PostgresTicketRepository` (`src/services/ticket_repository.py`).
"""

import asyncio
import json
import logging
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from langchain_core.runnables import Runnable
from langgraph.types import Command
from pydantic import BaseModel, Field

from src.agents.graph import agent
from src.agents.plan_builder import PlanBuildError
from src.agents.planner import PlannerError
from src.agents.rag_sql import RagSqlDrafter, rag_sql_enabled
from src.agents.template_selector import TemplateError
from src.config import Settings, get_settings
from src.flags import flag, snapshot
from src.models.schemas import (
    ChatRequest,
    ChatResponse,
    ClarificationAnswer,
    Error,
    PlanDecision,
    QueryPlan,
    ReportDecision,
    TicketCreate,
    TicketStatus,
    TicketView,
)
from src.services import idempotency
from src.services.auth import (
    USERS,
    AuthError,
    AuthUser,
    LoginLockedError,
    auth_mode,
    authenticate,
    issue_token,
    token_ttl,
    user_from_token,
)
from src.services.business_insights import BusinessInsightService
from src.services.chart_selection import LlmChartSelector
from src.services.db_connectors import ConnectorRegistry
from src.services.executor import Connector, DevQueryValidator, ForbiddenDomainsError
from src.services.llm import (
    LLM_DISABLED_MESSAGE,
    RATE_LIMITED_MESSAGE,
    STUB_PLANNER_LABEL,
    LLMBudgetExceededError,
    LLMKillSwitchError,
    stub_planner_llm,
)
from src.services.pipeline_monitor import MONITOR
from src.services.report_builder import DOMAIN_LABELS
from src.services.report_regeneration import ReportRegenerationError
from src.services.ticket_repository import PostgresTicketRepository
from src.services.ticket_service import (
    InMemoryTicketRepository,
    InvalidTicketRequestError,
    LlmPlanner,
    LlmReportReviser,
    RevisionRefusedError,
    TicketConflictError,
    TicketNotFoundError,
    TicketRepository,
    TicketService,
    TicketServiceError,
)

logger = logging.getLogger("ai20k.api")

router = APIRouter()


def require_legacy_chat(settings: Annotated[Settings, Depends(get_settings)]) -> None:
    """Return 404 for the boilerplate agent routes unless LEGACY_CHAT_ENABLED is set.

    Raises:
        HTTPException: 404 Not Found when the flag is off, same body as an unknown path.
    """
    if not settings.legacy_chat_enabled:
        raise HTTPException(status_code=404, detail="Not Found")


def require_llm_allowed() -> None:
    """503 when the kill switch is on: the ReAct graph calls get_llm directly (not via llm_budget).

    Raises:
        HTTPException: 503 with the same message as the ticket flow's ``llm_disabled``.
    """
    if flag("llm_kill_switch"):
        raise HTTPException(status_code=503, detail=LLM_DISABLED_MESSAGE)


_LEGACY = [Depends(require_legacy_chat)]
_LEGACY_LLM = [*_LEGACY, Depends(require_llm_allowed)]  # /chat, /chat/resume gọi LLM; /status thì không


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


@router.post("/chat", response_model=ChatResponse, dependencies=_LEGACY_LLM, include_in_schema=False)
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


@router.post("/chat/resume", response_model=ChatResponse, dependencies=_LEGACY_LLM, include_in_schema=False)
async def chat_resume(request: ResumeRequest) -> ChatResponse:
    """Resume sau HITL interrupt — phê duyệt hoặc từ chối hành động rủi ro."""
    try:
        result = await agent.ainvoke(Command(resume=request.resume), config=_config(request.session_id))
        return _to_chat_response(result, request.session_id)
    except Exception as exc:
        logger.error("FAILED /chat/resume — %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/status", dependencies=_LEGACY, include_in_schema=False)
async def agent_status():
    """Kiểm tra trạng thái agent."""
    return {"status": "ready", "agent": "LangGraph Agent v2.0"}


# ---------------------------------------------------------------------------
# API contract MeshQuery — Ticket flow (docs/api_contract.md mục 2–5).
# ---------------------------------------------------------------------------

Role = Literal["manager", "analyst"]


class LoginRequest(BaseModel):
    """Body của POST /auth/login."""

    username: str = Field(..., min_length=1, max_length=64, description="user_id trong file user")
    password: str = Field(..., min_length=1, max_length=256)


class LoginResponse(BaseModel):
    """Token Bearer + user vừa đăng nhập."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(..., description="Số giây token còn sống")
    user_id: str
    role: Role


class MeResponse(BaseModel):
    user_id: str
    role: Role
    domains: list[str]


# Repository tạm trong RAM: ticket_id → TicketRecord. Restart server là mất.
_TICKETS = InMemoryTicketRepository()
# Khóa theo ticket sống cùng store (service tạo mới mỗi request, xem TicketService.locks).
_TICKET_LOCKS: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
# Idempotency-Key của POST /tickets: (user, key) → ticket_id, trong RAM (xem src/services/idempotency.py).
_IDEMPOTENCY = idempotency.IdempotencyStore()

_UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


def current_user(
    authorization: Annotated[str | None, Header()] = None,
    x_role: Annotated[str | None, Header()] = None,
    x_user: Annotated[str | None, Header()] = None,
) -> AuthUser:
    """Xác thực request (contract mục 1 #11): Bearer token; header X-Role + X-User chỉ khi ``AUTH_MODE=mock``.

    Args:
        authorization: ``Bearer <token>`` từ POST /auth/login.
        x_role: Header X-Role (chỉ mode mock), `manager` hoặc `analyst`.
        x_user: Header X-User (chỉ mode mock), phải là 1 user trong `USERS` có đúng role đó.

    Returns:
        User đã xác thực.

    Raises:
        HTTPException: 401 nếu token thiếu / sai / hết hạn, hoặc (mode mock) header sai.
    """
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        try:
            return user_from_token(token.strip())
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc), headers=_UNAUTHORIZED_HEADERS) from exc
    if auth_mode() == "mock":
        user = USERS.get(x_user or "")
        if user is None or user.role != x_role:
            raise HTTPException(status_code=401, detail="Thiếu hoặc sai header X-Role / X-User")
        return user
    raise HTTPException(status_code=401, detail="Chưa đăng nhập: thiếu Authorization: Bearer", headers=_UNAUTHORIZED_HEADERS)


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


def require_manager(user: Annotated[AuthUser, Depends(current_user)]) -> AuthUser:
    """Chặn request không phải role `manager` (service không tự check role).

    Raises:
        WrongRoleError: Role là `analyst` (403).
    """
    if user.role != "manager":
        raise WrongRoleError("Chỉ Manager được thực hiện thao tác này")
    return user


def require_analyst(user: Annotated[AuthUser, Depends(current_user)]) -> AuthUser:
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


@lru_cache(maxsize=1)
def _postgres_tickets(url: str) -> PostgresTicketRepository:
    # 1 repository (1 engine / connection pool) cho cả process, tạo lúc request đầu tiên.
    return PostgresTicketRepository(url)


def get_ticket_repository(settings: Annotated[Settings, Depends(get_settings)]) -> TicketRepository:
    """Chọn store ticket theo `TICKET_DB_URL`.

    Returns:
        `PostgresTicketRepository` khi có URL; rỗng thì `_TICKETS` (RAM). Test API override về `_TICKETS`.
    """
    return _postgres_tickets(settings.ticket_db_url) if settings.ticket_db_url else _TICKETS


def get_ticket_service(
    llm: Annotated[Runnable | None, Depends(get_planner_llm)],
    settings: Annotated[Settings, Depends(get_settings)],
    store: Annotated[TicketRepository, Depends(get_ticket_repository)],
    response: Response,
) -> TicketService:
    """Dựng `TicketService` cho 1 request trên store (RAM hoặc Postgres) + lock dùng chung.

    Khi `PLANNER_LLM=stub`: summary của plan có nhãn `[MOCK PLANNER — không gọi LLM]`
    và response thành công có header `X-Planner-Mode: stub`.
    """
    stub = settings.planner_llm == "stub"
    if stub:
        response.headers["X-Planner-Mode"] = "stub"
    return TicketService(
        store,
        LlmPlanner(llm, summary_label=STUB_PLANNER_LABEL if stub else None, stub_revise=stub),
        report_reviser=LlmReportReviser(llm, stub=stub),
        chart_selector=LlmChartSelector(enabled=bool(flag("dashboard_llm")), stub=stub),
        business_insights=(
            BusinessInsightService(timeout=settings.business_insights_timeout_seconds, stub=stub)
            if flag("business_insights") else None
        ),
        now=lambda: _now(),  # lambda: test monkeypatch routes._now vẫn có tác dụng
        locks=_TICKET_LOCKS,
        rag_sql=_rag_sql_drafter(llm, stub),
    )


_RAG_SQL: dict[str, RagSqlDrafter] = {}  # 1 drafter (+ hàng đợi nháp) cho cả process


def _rag_sql_drafter(llm: Runnable | None, stub: bool) -> RagSqlDrafter | None:
    """Tầng 5 (khung): chỉ bật khi PLANNER_RAG_SQL=1 và có LLM thật; mặc định None = hành vi cũ."""
    if not rag_sql_enabled() or llm is None or stub:
        return None
    return _RAG_SQL.setdefault("default", RagSqlDrafter(llm, DevQueryValidator()))


Service = Annotated[TicketService, Depends(get_ticket_service)]
Manager = Annotated[AuthUser, Depends(require_manager)]
Analyst = Annotated[AuthUser, Depends(require_analyst)]
AnyUser = Annotated[AuthUser, Depends(current_user)]


@router.post("/auth/login", response_model=LoginResponse, responses={401: {"model": Error}, 429: {"model": Error}})
def login(body: LoginRequest) -> LoginResponse | JSONResponse:
    """Đổi username + mật khẩu lấy Bearer token (JWT). Sai → 401 chung, sai quá nhiều lần → 429."""
    try:
        user = authenticate(body.username, body.password)
    except LoginLockedError as exc:
        return JSONResponse(status_code=429, content={"code": "login_locked", "message": str(exc)})
    except AuthError as exc:
        return JSONResponse(status_code=401, content={"code": "invalid_credentials", "message": str(exc)})
    return LoginResponse(
        access_token=issue_token(user),
        expires_in=int(token_ttl().total_seconds()),
        user_id=user.user_id,
        role=user.role,
    )


@router.get("/auth/me", response_model=MeResponse)
def me(user: AnyUser) -> MeResponse:
    """User của token hiện tại (web dùng để kiểm phiên còn sống)."""
    return MeResponse(user_id=user.user_id, role=user.role, domains=sorted(user.domains))

# Message 502 `planner_error`: provider_* (mạng / HTTP / cấu hình) vs output LLM sai sau retry.
PLANNER_UNAVAILABLE_MESSAGE = "Planner tạm thời lỗi, vui lòng thử lại."
INVALID_PLANNER_OUTPUT_MESSAGE = (
    "Hệ thống chưa xử lý được câu này. Bạn thử diễn đạt lại, ghi rõ chỉ số và kỳ, "
    "ví dụ 'Chi phí quảng cáo tháng 10/2026'."
)

# Lỗi service → (HTTP status, code); body `{code, message}` để UI hiện thẳng message.
_SERVICE_ERRORS: tuple[tuple[type[TicketServiceError], int, str], ...] = (
    (TicketNotFoundError, 404, "not_found"),
    (TicketConflictError, 409, "conflict"),
    (InvalidTicketRequestError, 422, "invalid_request"),
)
_HANDLED_ERRORS = (
    TicketServiceError, ForbiddenDomainsError, PlannerError, PlanBuildError, TemplateError, ReportRegenerationError,
    LLMBudgetExceededError,
)


def _error_response(exc: Exception, ticket_id: str | None = None) -> JSONResponse:
    """Map exception của service / Planner sang HTTP response và ghi 1 dòng log sự kiện.

    Log chỉ gồm `ticket_id` + HTTP status + `code` (chấm pilot #43 mục 4), không ghi `message`
    vì message có thể lặp lại input của người dùng.
    """
    response = _build_error_response(exc, ticket_id)
    code = json.loads(response.body).get("code")
    logger.info("api error ticket=%s status=%s code=%s", ticket_id, response.status_code, code)
    MONITOR.record("api_error", str(code))  # tầng 6: 502 / 429 hàng loạt → catalog/alerts.yaml
    return response


def _build_error_response(exc: Exception, ticket_id: str | None) -> JSONResponse:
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
    if isinstance(exc, RevisionRefusedError):
        # Body = `Error` (`needs_clarification` kèm `suggestions` / `unsupported`) để UI hiện chip.
        return JSONResponse(status_code=422, content=exc.error.model_dump(mode="json", exclude_none=True))
    if isinstance(exc, LLMKillSwitchError):
        # Cầu dao tổng (catalog/flags.yaml › llm_kill_switch): không gọi LLM, ticket / plan / draft không đổi.
        logger.warning("llm kill switch on ticket=%s", ticket_id)
        return JSONResponse(status_code=503, content={"code": "llm_disabled", "message": LLM_DISABLED_MESSAGE})
    if isinstance(exc, LLMBudgetExceededError):
        # LLM10: hết trần LLM_DAILY_CAP của ngày → không gọi LLM, ticket / plan / draft không đổi.
        logger.warning("llm daily cap reached ticket=%s reason=%s", ticket_id, exc)
        return JSONResponse(status_code=429, content={"code": "rate_limited", "message": RATE_LIMITED_MESSAGE})
    if isinstance(exc, ReportRegenerationError):
        logger.error("report regeneration failed ticket=%s reason=%s", ticket_id, exc)
        return JSONResponse(
            status_code=502,
            content={"code": "report_regeneration_error", "message": "Không tạo lại được báo cáo, vui lòng thử lại."},
        )
    if isinstance(exc, PlannerError):
        # Không trả `reason` ra ngoài: POST /tickets là endpoint của Manager.
        logger.error("planner failed ticket=%s reason=%s attempts=%s", ticket_id, exc, exc.attempts)
        # Output LLM sai sau retry: thường do câu hỏi khó hiểu → gợi ý diễn đạt lại; lỗi provider_* giữ message cũ.
        message = (
            INVALID_PLANNER_OUTPUT_MESSAGE if str(exc) == "invalid_planner_output" else PLANNER_UNAVAILABLE_MESSAGE
        )
        return JSONResponse(status_code=502, content={"code": "planner_error", "message": message})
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
async def create_ticket(
    request: TicketCreate,
    user: Manager,
    service: Service,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias=idempotency.HEADER)] = None,
) -> TicketView | JSONResponse:
    """Tạo ticket từ câu hỏi của Manager và chạy Planner đồng bộ.

    Header `Idempotency-Key` (tuỳ chọn, vd uuid mỗi lần soạn câu): gửi lại cùng key + cùng body → trả lại ticket
    đã tạo (header `Idempotent-Replayed: true`, không gọi Planner / LLM); cùng key khác body → 422.

    Returns:
        Ticket ở `awaiting_plan_approval` (plan có thể `too_broad`), `needs_clarification`
        (kèm `error.suggestions`) hoặc `unsupported`; `502` / `500` khi Planner lỗi kỹ thuật
        (ticket không được lưu).
    """
    try:
        if idempotency_key is None:
            return service.view(await service.create(request, user), user)
        key = idempotency.check_key(idempotency_key)
        body = idempotency.fingerprint(request.model_dump_json())
        async with _IDEMPOTENCY.slot(user.user_id, key, body) as slot:
            if slot.ticket_id is not None and service.store.get(slot.ticket_id) is not None:
                response.headers["Idempotent-Replayed"] = "true"
                MONITOR.record("idempotency", "replayed")
                return service.view(service.get(slot.ticket_id, user), user)
            record = await service.create(request, user)
            _IDEMPOTENCY.remember(slot, record.ticket.ticket_id, body)
    except _HANDLED_ERRORS as exc:
        return _error_response(exc)
    return service.view(record, user)


@router.get("/monitor/pipeline")
async def get_pipeline_monitor(user: Analyst) -> dict[str, dict[str, int]]:
    """Tầng 6 (khung): đếm quyết định từng tầng (guard theo loại, planner, report, output guard, RAG-SQL)."""
    return MONITOR.snapshot()


@router.get("/monitor/flags")
async def get_flags(user: Analyst) -> dict[str, bool | str | int]:
    """Giá trị THẬT của mọi công tắc trong catalog/flags.yaml (sau khi env ghi đè): app đang bật gì."""
    return snapshot()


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
    """Manager trả lời khi ticket `needs_clarification` (chọn chip hoặc tự gõ) → Planner chạy lại (đồng bộ).

    Returns:
        `TicketView` sau khi chạy lại Planner; `404` (không phải ticket của mình), `409` (ticket
        không cần làm rõ), `422` (body sai schema: rỗng, > 2000 ký tự, ký tự ẩn; hoặc câu ghép
        quá dài), `502` / `500` (Planner lỗi).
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
    """Gate 1: approve → chạy query thật → `DraftReport`; revise → plan `revision + 1`; reject → `rejected`.

    Returns:
        `TicketView` (`awaiting_report_review` / `failed` / `rejected`, hoặc `awaiting_plan_approval`
        sau revise); `403` RBAC, `404`, `409` sai trạng thái / revision, `422` `confirmed_variants` sai
        hoặc revise ra `needs_clarification` / `unsupported` (body `Error`, plan cũ giữ nguyên).
    """
    try:
        return service.view(await service.decide_plan(ticket_id, decision, user, connector), user)
    except _HANDLED_ERRORS as exc:
        return _error_response(exc, ticket_id)


@router.get("/tickets/{ticket_id}/report/insights/evidence", response_model=None)
async def get_insight_evidence(ticket_id: str, user: Analyst, service: Service) -> dict | JSONResponse:
    """Claim đã kiểm chứng cho Business Insights của draft (#146); `409` khi draft không có insight."""
    try:
        return service.insight_evidence(ticket_id, user)
    except _HANDLED_ERRORS as exc:
        return _error_response(exc, ticket_id)


@router.post("/tickets/{ticket_id}/report/decision", response_model=TicketView)
async def decide_report(
    ticket_id: str, decision: ReportDecision, user: Analyst, service: Service
) -> TicketView | JSONResponse:
    """Gate 2: approve → `PublishedReport` cho Manager; revise → draft `revision + 1`; reject → `rejected`.

    Returns:
        `TicketView` (`published` / `rejected` / `awaiting_report_review` sau revise, hoặc
        `awaiting_plan_approval` khi feedback đòi đổi dữ liệu); `403` RBAC, `404`, `409` chưa có draft /
        lệch `revision` / `report_revision`, `422` thiếu `edited_summary` hoặc feedback revise không dùng được
        (body `Error`), `502` LLM tạo lại báo cáo lỗi.
    """
    try:
        return service.view(await service.decide_report(ticket_id, decision, user), user)
    except _HANDLED_ERRORS as exc:
        return _error_response(exc, ticket_id)
