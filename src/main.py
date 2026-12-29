import asyncio
import logging
import secrets
import sys
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware

from src.agents.planner import warm_example_bank
from src.agents.question_frames import FRAMES
from src.api import shop_routes
from src.api.routes import WrongRoleError, router, wrong_role_handler
from src.config import get_settings
from src.flags import flag, validate_all
from src.services import alerts, metrics_export
from src.services.auth import auth_mode, check_production_ready
from src.services.db_connectors import check_data_coverage
from src.services.llm import llm_budget
from src.services.llm_cost import DAILY_SPEND
from src.services.ticket_repository import PostgresFrameStore, PostgresLLMSpendStore, PostgresLLMUsageStore
from src.services.tracing import setup_tracing, shutdown_tracing
from src.shop.store import ShopError

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
NOISY_LOGGERS = ("httpx", "openai")


def configure_logging(level: str) -> None:
    """Route app logs to stdout so the platform log (Railway) captures INFO events.

    Uvicorn only attaches handlers to its own `uvicorn.*` loggers, so without this the
    root logger has no handler and every `logger.info` in `src/` is dropped. A handler is
    added only when root has none: `force=True` would also remove pytest's `caplog` handler.

    Args:
        level: Root level name from `Settings.log_level` (env `LOG_LEVEL`), e.g. `"INFO"`.
    """
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        root.addHandler(handler)
    root.setLevel(level)
    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


configure_logging(get_settings().log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    print(f"Starting {settings.app_name} in {settings.app_env} mode")
    # catalog/flags.yaml + env ghi đè: giá trị sai (vd PLANNER_JUNK_FILTER=maybe) → không khởi động, thay vì lỗi giữa request.
    print(f"Flags: {validate_all()}")
    # Auth: production cấm AUTH_MODE=mock / secret rỗng / file user demo → không khởi động.
    check_production_ready(settings.app_env)
    print(f"Auth: {auth_mode()}")
    # TRACING_ENABLED=1 → trace từng node (guard, LLM, validate…) tới Phoenix / Langfuse; tắt = no-op.
    print(f"Tracing: {setup_tracing()}")
    # Tầng 6: luật catalog/alerts.yaml nghe MONITOR; ALERT_DISCORD_WEBHOOK rỗng → chỉ log + đếm stage "alert".
    print(f"Alert rules: {[rule.name for rule in alerts.install().rules]}")
    if settings.ticket_db_url:
        # LLM10: bộ đếm lượt LLM / ngày dùng chung Postgres với ticket → không về 0 khi redeploy.
        llm_budget.attach_store(PostgresLLMUsageStore(settings.ticket_db_url))
        DAILY_SPEND.attach_store(PostgresLLMSpendStore(settings.ticket_db_url))  # $ / ngày: cảnh báo 80% / 100% không đếm lại từ 0
        if flag("question_frames"):
            FRAMES.attach_store(PostgresFrameStore(settings.ticket_db_url))  # khung câu sống qua redeploy
    # Coverage khai báo trong catalog/data_products.yaml vs tháng có dữ liệu thật: chạy nền, KHÔNG chặn startup,
    # chỉ log (data_coverage_ok / _mismatch / _check_failed). Không cấu hình DB reader → bỏ qua im lặng.
    coverage_check = asyncio.create_task(check_data_coverage(settings))
    # Embed sẵn example bank (PLANNER_RAG_EXAMPLES=1) để ticket đầu sau deploy không quá timeout RAG; chạy nền.
    rag_warm = asyncio.create_task(warm_example_bank())
    yield
    rag_warm.cancel()
    coverage_check.cancel()
    llm_budget.attach_store(None)
    DAILY_SPEND.attach_store(None)
    FRAMES.attach_store(None)
    alerts.MONITOR.set_listener(None)
    shutdown_tracing()
    print("Shutting down...")


app = FastAPI(
    title="MeshQuery API",
    description="Hỏi số liệu marketing / sales bằng tiếng Việt, có 2 bước duyệt của Analyst",
    version="1.0.0",
    lifespan=lifespan,
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(metrics_export.RequestTimer)  # thêm sau cùng = lớp ngoài cùng: đo cả thời gian của CORS

app.include_router(router, prefix="/api/v1")
app.include_router(shop_routes.router, prefix="/api/v1")
app.add_exception_handler(WrongRoleError, wrong_role_handler)
app.add_exception_handler(ShopError, shop_routes.shop_error_handler)


@app.get("/health")
async def health():
    return {"status": "ok", "env": settings.app_env}


@app.get("/metrics", include_in_schema=False)
def metrics(authorization: Annotated[str, Header()] = "") -> Response:
    """Số đếm cho Prometheus (`src/services/metrics_export.py`). Chưa đặt cờ `metrics_token` → 404 như không có trang này."""
    token = str(flag("metrics_token"))
    if not token:
        raise HTTPException(status_code=404)
    if not secrets.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(status_code=401, headers={"WWW-Authenticate": "Bearer"})
    return Response(metrics_export.render(), media_type=metrics_export.CONTENT_TYPE)
