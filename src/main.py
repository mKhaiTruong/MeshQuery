from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import WrongRoleError, router, wrong_role_handler
from src.config import get_settings
from src.services.llm import llm_budget
from src.services.ticket_repository import PostgresLLMUsageStore


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    print(f"Starting {settings.app_name} in {settings.app_env} mode")
    if settings.ticket_db_url:
        # LLM10: bộ đếm lượt LLM / ngày dùng chung Postgres với ticket → không về 0 khi redeploy.
        llm_budget.attach_store(PostgresLLMUsageStore(settings.ticket_db_url))
    yield
    llm_budget.attach_store(None)
    print("Shutting down...")


app = FastAPI(
    title="AI20K Agent",
    description="AI Agent built with LangGraph",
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

app.include_router(router, prefix="/api/v1")
app.add_exception_handler(WrongRoleError, wrong_role_handler)


@app.get("/health")
async def health():
    return {"status": "ok", "env": settings.app_env}
