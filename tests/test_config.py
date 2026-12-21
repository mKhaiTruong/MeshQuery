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


def test_no_switch_lives_in_both_settings_and_flag_registry():
    """1 công tắc = 1 nơi khai báo: env của cờ trong catalog/flags.yaml không được là field của Settings."""
    from src.flags import registry

    flag_envs = {spec.env.lower() for spec in registry().values()}
    both = sorted(flag_envs & set(Settings.model_fields))
    assert not both, f"Cờ khai báo 2 nơi (bỏ field khỏi src/config.py, đọc bằng flag()): {both}"
