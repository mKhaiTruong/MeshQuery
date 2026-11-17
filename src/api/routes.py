"""API routes v2 — truyền thread_id cho checkpointer để HITL resume hoạt động.

Vì sao đổi: graph v2 compile với MemorySaver — invoke bắt buộc có
`config={"configurable": {"thread_id": ...}}`. Client giữ session_id,
gửi lại kèm Command(resume=...) khi user duyệt/từ chối hành động rủi ro.
"""

import logging
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from langgraph.types import Command
from pydantic import BaseModel

from src.agents.graph import agent
from src.models.schemas import (
    CatalogColumn,
    CatalogDomain,
    CatalogMetric,
    CatalogResponse,
    CatalogTable,
    ChatRequest,
    ChatResponse,
    DecisionRequest,
    DomainValue,
    Error,
    Plan,
    QueryRequest,
    QueryResponse,
    Result,
    Row,
    Source,
    SubQuery,
)
from src.services.session_store import SessionConflictError, SessionNotFoundError, SessionStore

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
# API contract MeshQuery (docs/api_contract.md) — MOCK Q1, chưa nối graph.
# Session HITL lưu ở SessionStore in-memory (404 / 409 theo contract mục 2).
# ---------------------------------------------------------------------------

_session_store = SessionStore()


def get_session_store() -> SessionStore:
    """Trả SessionStore dùng chung của app (override được trong test qua dependency_overrides)."""
    return _session_store


# MOCK auth (contract mục 1 #2, #5): X-User → domain được cấp.
MOCK_USERS: dict[str, set[str]] = {
    "demo_all": {"car_sales", "ride_hailing"},
    "demo_car": {"car_sales"},
}
ROLES = {"user", "domain_owner"}
DOMAIN_LABELS = {"car_sales": "Bán ô tô", "ride_hailing": "Gọi xe"}

_Q1_SQL = {
    "car_sales": (
        "SELECT DATE_FORMAT(sale_date, '%Y-%m') AS month, region_code, COUNT(sale_id) AS valid_units_sold "
        "FROM orders WHERE sale_status = 'valid' AND sale_date >= '2026-10-01' AND sale_date < '2026-11-01' "
        "GROUP BY 1, 2"
    ),
    "ride_hailing": (
        "SELECT to_char(completed_at, 'YYYY-MM') AS month, region_code, COUNT(trip_id) AS completed_trips "
        "FROM trips WHERE trip_status = 'completed' AND completed_at >= '2026-10-01' AND completed_at < '2026-11-01' "
        "GROUP BY 1, 2"
    ),
}


def _role(x_role: Annotated[str | None, Header()] = None) -> str:
    """Đọc header X-Role; thiếu hoặc sai giá trị → 401."""
    if x_role not in ROLES:
        raise HTTPException(status_code=401, detail="Thiếu hoặc sai header X-Role (user | domain_owner)")
    return x_role


def require_user(
    role: Annotated[str, Depends(_role)],
    x_user: Annotated[str | None, Header()] = None,
) -> str:
    """Chặn request không phải role `user` và trả về user mock.

    Args:
        role: Giá trị X-Role đã qua kiểm tra 401.
        x_user: Header X-User, phải là 1 user trong `MOCK_USERS`.

    Returns:
        Tên user mock, vd `"demo_all"`.

    Raises:
        HTTPException: 403 nếu role là `domain_owner`; 401 nếu thiếu / sai X-User.
    """
    if role != "user":
        raise HTTPException(status_code=403, detail="Role domain_owner không được gọi endpoint này")
    if x_user not in MOCK_USERS:
        raise HTTPException(status_code=401, detail="Thiếu hoặc sai header X-User (demo_all | demo_car)")
    return x_user


def require_domain_owner(role: Annotated[str, Depends(_role)]) -> str:
    """Chặn request không phải role `domain_owner`.

    Raises:
        HTTPException: 403 nếu role là `user`.
    """
    if role != "domain_owner":
        raise HTTPException(status_code=403, detail="Chỉ Domain Owner được xem catalog")
    return role


def _mock_q1_plan() -> Plan:
    """Dựng plan Q1 cố định (mock planner)."""
    return Plan(
        question_id="Q1",
        periods=["2026-10"],
        summary="Lấy số liệu tháng 10/2026 từ 2 mảng Ô tô và Gọi xe, rồi ghép theo tháng × khu vực.",
        sub_queries=[
            SubQuery(
                domain="car_sales",
                source="mysql",
                metric="valid_units_sold",
                description="Đếm số xe bán hợp lệ theo tháng × khu vực, tháng 10/2026",
            ),
            SubQuery(
                domain="ride_hailing",
                source="postgres",
                metric="completed_trips",
                description="Đếm số chuyến gọi xe hoàn tất theo tháng × khu vực, tháng 10/2026",
            ),
        ],
    )


def _mock_q1_result() -> Result:
    """Dựng kết quả Q1 cố định (mock executor + aggregator + writer)."""
    return Result(
        rows=[
            Row(
                month="2026-10",
                region_code="R01",
                values={
                    "car_sales": DomainValue(metric="valid_units_sold", value=120),
                    "ride_hailing": DomainValue(metric="completed_trips", value=45210),
                },
            ),
            Row(
                month="2026-10",
                region_code="R02",
                values={
                    "car_sales": DomainValue(metric="valid_units_sold", value=87),
                    "ride_hailing": DomainValue(metric="completed_trips", value=30122),
                },
            ),
        ],
        answer_text=(
            "Tháng 10/2026: R01 bán 120 xe hợp lệ và có 45.210 chuyến hoàn tất; R02 bán 87 xe và có 30.122 chuyến."
        ),
        sources=[
            Source(
                domain="car_sales",
                table="car_sales.orders",
                metric_definition="Số sale_id có sale_status = 'valid'",
                sql=_Q1_SQL["car_sales"],
            ),
            Source(
                domain="ride_hailing",
                table="ride_hailing.trips",
                metric_definition="Số trip_id có trip_status = 'completed'",
                sql=_Q1_SQL["ride_hailing"],
            ),
        ],
    )


def _forbidden_or_none(session_id: str, plan: Plan, user: str) -> QueryResponse | None:
    """Trả response `forbidden` nếu user thiếu quyền ≥ 1 domain trong plan, ngược lại None."""
    denied = sorted({sq.domain for sq in plan.sub_queries} - MOCK_USERS[user])
    if not denied:
        return None
    labels = ", ".join(DOMAIN_LABELS[d] for d in denied)
    logger.info("AUDIT forbidden user=%s denied=%s session=%s", user, denied, session_id)
    return QueryResponse(
        session_id=session_id,
        status="forbidden",
        plan=plan,
        error=Error(
            code="forbidden",
            message=f"Bạn chưa được cấp quyền domain {labels}. Yêu cầu đã được ghi vào audit log — liên hệ Domain Owner.",
            denied_domains=denied,
        ),
    )


@router.post("/query", response_model=QueryResponse)
async def query(
    request: QueryRequest,
    user: Annotated[str, Depends(require_user)],
    store: Annotated[SessionStore, Depends(get_session_store)],
) -> QueryResponse:
    """Nhận câu hỏi và trả plan bằng lời chờ duyệt (MOCK: luôn là Q1).

    Planner check RBAC mức domain trước HITL: thiếu quyền → `forbidden` ngay, không cần Approve,
    và **không lưu session** (gọi `/decision` sau đó sẽ ra 404).

    Args:
        request: Câu hỏi + session_id (tùy chọn) + domain_filter (mock chưa dùng).
        user: User mock lấy từ X-User.
        store: Session store HITL.

    Returns:
        `awaiting_approval` kèm plan, hoặc `forbidden` kèm plan + `denied_domains`.

    Raises:
        HTTPException: 409 nếu session đang `awaiting_approval` (phải approve / reject plan cũ trước)
            hoặc `session_id` thuộc user khác.
    """
    session_id = request.session_id or str(uuid4())
    plan = _mock_q1_plan()
    forbidden = _forbidden_or_none(session_id, plan, user)
    if forbidden is not None:
        return forbidden
    try:
        await store.create(session_id, user, plan)
    except SessionConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail="Không dùng được session_id này: phiên đang chờ duyệt kế hoạch cũ hoặc thuộc người dùng khác",
        ) from exc
    return QueryResponse(session_id=session_id, status="awaiting_approval", plan=plan)


@router.post("/query/{session_id}/decision", response_model=QueryResponse)
async def decision(
    session_id: str,
    request: DecisionRequest,
    user: Annotated[str, Depends(require_user)],
    store: Annotated[SessionStore, Depends(get_session_store)],
) -> QueryResponse:
    """Xử lý Approve / Reject plan ở màn 02b (MOCK: kết quả Q1 cố định).

    Thứ tự: `edit` → 501; session không có / của user khác → 404 (không dùng 403 để không lộ
    session tồn tại); đã quyết định → 409. Approve chạy lại RBAC (Validator lớp 2) trước khi trả kết quả.

    Args:
        session_id: Session của câu hỏi đang chờ duyệt.
        request: Hành động của user.
        user: User mock lấy từ X-User.
        store: Session store HITL.

    Returns:
        `done` kèm result, `rejected`, hoặc `forbidden` (lớp 2).

    Raises:
        HTTPException: 501 khi `action = edit`; 404 khi không tìm thấy session của user;
            409 khi session đã được quyết định.
    """
    if request.action == "edit":
        raise HTTPException(status_code=501, detail="Demo chưa hỗ trợ sửa plan (edit)")
    try:
        record = await store.decide(session_id, request.action, user)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên chờ duyệt") from exc
    except SessionConflictError as exc:
        raise HTTPException(status_code=409, detail="Kế hoạch này đã được duyệt / hủy trước đó") from exc
    plan = record.plan
    if request.action == "reject":
        return QueryResponse(session_id=session_id, status="rejected", plan=plan)
    forbidden = _forbidden_or_none(session_id, plan, user)
    if forbidden is not None:
        return forbidden
    return QueryResponse(session_id=session_id, status="done", plan=plan, result=_mock_q1_result())


@router.get("/catalog", response_model=CatalogResponse)
async def catalog(_: Annotated[str, Depends(require_domain_owner)]) -> CatalogResponse:
    """Trả catalog metric / bảng / cột của các domain (MOCK, chưa đọc YAML)."""
    return CatalogResponse(
        domains=[
            CatalogDomain(
                domain="car_sales",
                source="mysql",
                metrics=[
                    CatalogMetric(name="valid_units_sold", definition="Số sale_id có sale_status = 'valid'"),
                    CatalogMetric(name="revenue", definition="SUM(net_amount)", currency="VND"),
                ],
                tables=[
                    CatalogTable(
                        name="car_sales.orders",
                        columns=[
                            CatalogColumn(name="sale_id", type="bigint"),
                            CatalogColumn(name="sale_date", type="date"),
                            CatalogColumn(name="region_code", type="varchar", description="Mã khu vực dùng chung"),
                            CatalogColumn(name="sale_status", type="varchar"),
                            CatalogColumn(name="net_amount", type="decimal"),
                        ],
                    )
                ],
            ),
            CatalogDomain(
                domain="ride_hailing",
                source="postgres",
                metrics=[
                    CatalogMetric(name="completed_trips", definition="Số trip_id có trip_status = 'completed'"),
                    CatalogMetric(name="revenue", definition="SUM(fare_amount)", currency="VND"),
                ],
                tables=[
                    CatalogTable(
                        name="ride_hailing.trips",
                        columns=[
                            CatalogColumn(name="trip_id", type="bigint"),
                            CatalogColumn(name="completed_at", type="timestamp"),
                            CatalogColumn(name="region_code", type="varchar", description="Mã khu vực dùng chung"),
                            CatalogColumn(name="trip_status", type="varchar"),
                            CatalogColumn(name="fare_amount", type="decimal"),
                        ],
                    )
                ],
            ),
        ]
    )
