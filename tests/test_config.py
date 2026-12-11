import pytest
from pydantic import ValidationError

from src.config import Settings


def test_agent_max_iterations_default_matches_env_example():
    assert Settings(_env_file=None).agent_max_iterations == 8


def test_env_example_value_is_accepted(monkeypatch):
    monkeypatch.setenv("AGENT_MAX_ITERATIONS", "8")
    assert Settings(_env_file=None).agent_max_iterations == 8


def test_planner_llm_defaults_to_openai():
    """Kiểm tra mặc định Planner gọi LLM thật; stub phải bật tay qua PLANNER_LLM."""
    assert Settings(_env_file=None).planner_llm == "openai"


def test_planner_llm_stub_from_env(monkeypatch):
    """Kiểm tra PLANNER_LLM=stub đọc được từ env (cách FE bật khi chưa có OpenAI key)."""
    monkeypatch.setenv("PLANNER_LLM", "stub")
    assert Settings(_env_file=None).planner_llm == "stub"


def test_planner_llm_stub_forbidden_in_production():
    """Kiểm tra bật stub ở production → lỗi ngay lúc đọc config, không chạy mock lẫn vào prod."""
    with pytest.raises(ValidationError, match="PLANNER_LLM=stub"):
        Settings(_env_file=None, app_env="production", planner_llm="stub")


def test_planner_llm_rejects_unknown_value():
    """Kiểm tra giá trị lạ (gõ nhầm) bị chặn thay vì rơi im lặng về provider thật."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, planner_llm="mock")


def test_dashboard_llm_is_opt_in(monkeypatch):
    monkeypatch.delenv("DASHBOARD_LLM", raising=False)
    assert Settings(_env_file=None).dashboard_llm is False
    monkeypatch.setenv("DASHBOARD_LLM", "true")
    assert Settings(_env_file=None).dashboard_llm is True
