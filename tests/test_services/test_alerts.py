"""Tầng 6 cảnh báo: catalog/alerts.yaml → AlertEngine (cửa sổ trượt + cooldown) → Discord (nền, không chặn)."""

import pytest
from fastapi.testclient import TestClient

from src import flags
from src.main import app
from src.services import alerts
from src.services.alerts import Alert, AlertConfigError, AlertEngine, DiscordSender, load_rules, parse_rules
from src.services.pipeline_monitor import MONITOR, PipelineMonitor
from tests.test_api.http_support import ANALYST

WEBHOOK = "https://discord.com/api/webhooks/1/test"


@pytest.fixture(autouse=True)
def _clean_monitor():
    MONITOR.reset()
    MONITOR.set_listener(None)
    yield
    MONITOR.reset()
    MONITOR.set_listener(None)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _engine(**rule) -> tuple[AlertEngine, list[Alert], Clock]:
    base = {"stage": "junk_gate", "outcome": "error|malformed", "threshold": 3, "window_s": 60,
            "cooldown_s": 300, "message": "gate hỏng"}
    fired: list[Alert] = []
    clock = Clock()
    return AlertEngine(parse_rules({"r": {**base, **rule}}), fired.append, clock), fired, clock


def test_catalog_rules_load_and_cover_the_monitored_stages():
    rules = load_rules()
    assert {r.name for r in rules} >= {"output_leak", "planner_errors", "junk_gate_broken"}
    assert {r.stage for r in rules} <= {"output_guard", "api_error", "junk_gate", "report", "rag_sql", "guard",
                                        "planner", "llm_budget", "rag_examples", "llm_spend", "input_shift"}


@pytest.mark.parametrize("entry", [
    {"stage": "x", "outcome": "*", "threshold": 1, "window_s": 1, "cooldown_s": 0},  # thiếu message
    {"stage": "x", "outcome": "*", "threshold": 0, "window_s": 1, "cooldown_s": 0, "message": "m"},
    {"stage": "x", "outcome": "*", "threshold": 1, "window_s": 1, "cooldown_s": 0, "message": "m", "treshold": 2},
    {"stage": "alert", "outcome": "*", "threshold": 1, "window_s": 1, "cooldown_s": 0, "message": "m"},
])
def test_bad_rule_fails_loudly(entry):
    with pytest.raises(AlertConfigError):
        parse_rules({"bad": entry})


def test_fires_at_threshold_inside_window_then_cools_down():
    engine, fired, clock = _engine()
    engine.observe("junk_gate", "error")
    engine.observe("junk_gate", "malformed")
    engine.observe("junk_gate", "ok")  # không khớp outcome
    engine.observe("planner", "error")  # không khớp stage
    assert fired == []
    engine.observe("junk_gate", "error")
    assert [(a.rule, a.count) for a in fired] == [("r", 3)]
    clock.now += 10
    for _ in range(5):
        engine.observe("junk_gate", "error")
    assert len(fired) == 1  # cooldown: không spam
    clock.now += 300
    for _ in range(3):
        engine.observe("junk_gate", "error")
    assert len(fired) == 2


def test_old_hits_slide_out_of_the_window():
    engine, fired, clock = _engine()
    engine.observe("junk_gate", "error")
    engine.observe("junk_gate", "error")
    clock.now += 61
    engine.observe("junk_gate", "error")
    assert fired == []


def test_exclude_glob_and_threshold_one():
    engine, fired, _ = _engine(stage="output_guard", outcome="*", exclude="*:clean", threshold=1)
    engine.observe("output_guard", "report_summary:clean")
    assert fired == []
    engine.observe("output_guard", "report_summary:api_key_leak")
    assert fired[0].outcome == "report_summary:api_key_leak"


def test_alert_stage_is_never_watched():
    engine, fired, _ = _engine(stage="junk_gate", threshold=1)
    assert engine.observe("alert", "error") == []


def test_monitor_listener_errors_never_break_record():
    monitor = PipelineMonitor()
    monitor.set_listener(lambda stage, outcome: 1 / 0)
    monitor.record("planner", "ready")
    assert monitor.snapshot() == {"planner": {"ready": 1}}


def test_without_webhook_only_logs_and_counts(monkeypatch, caplog):
    monkeypatch.delenv("ALERT_DISCORD_WEBHOOK", raising=False)
    posts = []
    sender = DiscordSender(post=lambda url, payload: posts.append(url))
    sender(Alert("output_leak", "output_guard", "x:api_key_leak", 1, 60, "m"))
    assert posts == []
    assert MONITOR.snapshot()["alert"] == {"output_leak": 1}
    assert "alert rule=output_leak" in caplog.text


def test_webhook_payload_is_posted_in_background_and_never_pings(monkeypatch):
    monkeypatch.setenv("ALERT_DISCORD_WEBHOOK", WEBHOOK)
    posts = []
    sender = DiscordSender(post=lambda url, payload: posts.append((url, payload)))
    sender(Alert("planner_errors", "api_error", "planner_error @everyone", 3, 300, "Kiểm tra provider."))
    sender.drain()
    [(url, payload)] = posts
    assert url == WEBHOOK
    assert payload["allowed_mentions"] == {"parse": []}
    assert "planner_errors" in payload["content"] and "Kiểm tra provider." in payload["content"]
    assert len(payload["content"]) <= 1900


def test_dead_webhook_is_logged_without_url(monkeypatch, caplog):
    monkeypatch.setenv("ALERT_DISCORD_WEBHOOK", WEBHOOK)

    def boom(url, payload):
        raise ConnectionError("down")

    sender = DiscordSender(post=boom)
    sender(Alert("r", "s", "o", 1, 1, "m"))
    sender.drain()
    assert "alert post failed type=ConnectionError" in caplog.text
    assert WEBHOOK not in caplog.text


def test_install_wires_catalog_rules_to_monitor_end_to_end(monkeypatch):
    monkeypatch.setenv("ALERT_DISCORD_WEBHOOK", WEBHOOK)
    posts = []
    sender = DiscordSender(post=lambda url, payload: posts.append(payload))
    alerts.install(sender=sender)
    MONITOR.record("output_guard", "report_summary:clean")
    MONITOR.record("output_guard", "report_summary:system_prompt_leak")
    sender.drain()
    assert len(posts) == 1 and "output_leak" in posts[0]["content"]
    assert MONITOR.snapshot()["alert"] == {"output_leak": 1}


def test_api_errors_are_counted_for_alerting():
    api = TestClient(app)
    api.get("/api/v1/tickets/does-not-exist", headers=ANALYST)
    assert MONITOR.snapshot()["api_error"] == {"not_found": 1}


def test_an_ai_account_without_money_alerts_at_the_first_refusal():
    """Three generic errors in five minutes is too slow: nothing works until somebody tops the account up."""
    engine = AlertEngine(load_rules(), lambda _alert: None)
    assert [alert.rule for alert in engine.observe("api_error", "provider_unpaid")] == ["provider_unpaid"]


def test_webhook_flag_is_secret_in_snapshot(monkeypatch):
    monkeypatch.setenv("ALERT_DISCORD_WEBHOOK", WEBHOOK)
    assert flags.flag("alert_discord_webhook") == WEBHOOK
    assert flags.snapshot()["alert_discord_webhook"] == "***"
    monkeypatch.setenv("ALERT_DISCORD_WEBHOOK", "")
    assert flags.snapshot()["alert_discord_webhook"] == ""


def test_rate_rule_needs_min_events_and_share():
    engine, fired, _ = _engine(stage="planner", outcome="unsupported", threshold=2, rate=0.5, min_events=4)
    engine.observe("planner", "unsupported")
    engine.observe("planner", "unsupported")
    assert fired == []  # mới 2 sự kiện < min_events
    for _ in range(4):
        engine.observe("planner", "ready")
    engine.observe("planner", "unsupported")
    assert fired == []  # 3 / 7 < 50%
    engine.observe("planner", "unsupported")
    assert [(a.rule, a.count) for a in fired] == [("r", 4)]  # 4 / 8 = 50% ≥ rate


def test_input_shift_rule_from_catalog_fires_only_above_eval_level():
    """Traffic giống HO1 (25% low) không bắn; vượt 35% low trong 1 giờ thì bắn."""
    (rule,) = [r for r in load_rules() if r.name == "input_shift_low"]
    fired, now = [], [0.0]
    engine = AlertEngine([rule], fired.append, lambda: now[0])
    for i in range(40):  # 10/40 = 25% low
        engine.observe("input_shift", "low" if i % 4 == 0 else "high")
    assert fired == []
    for _ in range(12):  # 22/52 = 42% low
        engine.observe("input_shift", "low")
    assert [a.rule for a in fired] == ["input_shift_low"]


def test_rate_rule_rejects_bad_config():
    with pytest.raises(AlertConfigError):
        parse_rules({"r": {"stage": "x", "outcome": "*", "threshold": 1, "window_s": 1, "cooldown_s": 0,
                           "message": "m", "rate": 1.5, "min_events": 3}})


def test_budget_milestones_recorded_once(monkeypatch):
    from src.services import llm
    from src.services.pipeline_monitor import MONITOR

    monkeypatch.setattr(llm, "ensure_llm_allowed", lambda: None)
    MONITOR.reset()
    budget = llm.LLMDailyBudget(cap=5)
    for _ in range(5):
        budget.consume()
    assert MONITOR.snapshot()["llm_budget"] == {"80pct": 1, "100pct": 1}
