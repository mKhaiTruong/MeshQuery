from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", ".env.db"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_name: str = "AI20K Agent"
    app_env: Literal["development", "production", "test"] = "development"
    app_port: int = Field(default=8000, ge=1, le=65535)
    app_host: str = "0.0.0.0"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_origins: str = "http://localhost:3000"

    # LLM — cascade router: mỗi task type một model (bài học cost-management:
    # không đốt model mạnh cho việc classify). Judge PHẢI khác model generator
    # để tránh self-preference bias (bài học team 002 — eval judge riêng).
    openai_api_key: str = ""
    # Endpoint OpenAI-compatible cho chat model (Groq, Gemini, OpenRouter, Ollama...). Trống = api.openai.com.
    # Áp cho get_llm() và embeddings (PLANNER_RAG_EXAMPLES).
    llm_base_url: str | None = None
    # Key riêng của OpenRouter: dùng thay openai_api_key khi llm_base_url trỏ tới openrouter.ai (xem llm_api_key()).
    openrouter_api_key: str = ""
    model_name: str = "gpt-4o"  # legacy alias cho model_generate
    model_classify: str = "gpt-4o-mini"  # cheap: classify / route / quyết định tool
    model_generate: str = "gpt-4o"  # strong: sinh câu trả lời cuối
    model_judge: str = "gpt-4o-mini"  # judge: khác model_generate mặc định
    llm_temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    # Planner LLM: "openai" = gọi model_classify thật; "stub" = MOCK cố định (src/services/llm.py),
    # chỉ để FE nối UI khi chưa có OPENAI_API_KEY. Plan sinh ra có nhãn [MOCK PLANNER]; cấm ở production.
    planner_llm: Literal["openai", "stub"] = "openai"
    # LLM10 (unbounded consumption): trần output mỗi lần gọi + trần số lần gọi LLM thật mỗi ngày
    # cho toàn app (đếm in-memory, 1 instance). Vượt trần → HTTP 429 `rate_limited`, không gọi LLM.
    llm_max_tokens: int = Field(default=1024, ge=1, le=16384)
    llm_daily_cap: int = Field(default=150, ge=0)
    # #146 Business Insights trong draft Gate 2: mặc định TẮT → flow / response y hệt trước #146.
    business_insights_enabled: bool = False
    business_insights_timeout_seconds: float = Field(default=15, gt=0, le=120)
    # #144/#148: optional chart choice after query execution; off until evaluated.
    dashboard_llm: bool = False
    # Route boilerplate /chat, /chat/resume, /status: không role, không qua LLM_DAILY_CAP, dùng model_generate.
    # BFF chuyển mọi path nên mặc định TẮT (404); chỉ bật khi demo local.
    legacy_chat_enabled: bool = False

    # Agent loop — escape hatch chống loop vô hạn (bài học team 011:
    # luôn phải có một đường tới END dù LLM cứ đòi gọi tool mãi)
    agent_max_iterations: int = Field(default=8, ge=1, le=50)

    # Database
    database_url: str = "sqlite:///./data/app.db"
    marketing_db_host: str = "127.0.0.1"
    marketing_db_port: int = Field(default=5433, ge=1, le=65535)
    marketing_db_name: str = "marketing"
    marketing_db_reader_user: str = "marketing_reader"
    marketing_db_reader_password: str = ""
    sales_db_host: str = "127.0.0.1"
    sales_db_port: int = Field(default=5434, ge=1, le=65535)
    sales_db_name: str = "sales"
    sales_db_reader_user: str = "sales_reader"
    sales_db_reader_password: str = ""
    db_query_timeout_seconds: int = Field(default=10, ge=1, le=300)
    db_max_rows: int = Field(default=1000, ge=1, le=10000)
    # Ticket store: rỗng = RAM (restart / redeploy là mất); có = Postgres (bảng `tickets`, JSONB),
    # vd postgresql://user:pass@host:5432/app. Postgres tự host, không dùng Supabase.
    ticket_db_url: str = ""

    # Vector Store
    chroma_persist_dir: str = "./data/chroma"

    @model_validator(mode="after")
    def _forbid_stub_in_production(self) -> "Settings":
        if self.app_env == "production" and self.planner_llm == "stub":
            raise ValueError("PLANNER_LLM=stub là MOCK, không được bật khi APP_ENV=production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


def llm_api_key(settings: "Settings") -> str:
    """Key cho endpoint LLM đang dùng: OpenRouter → OPENROUTER_API_KEY (nếu có), còn lại → OPENAI_API_KEY."""
    if settings.llm_base_url and "openrouter.ai" in settings.llm_base_url and settings.openrouter_api_key:
        return settings.openrouter_api_key
    return settings.openai_api_key
