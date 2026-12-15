"""Go-live › quyền agent: LLM không có tool trong luồng ticket, SQL chỉ đọc, bảng quyền khớp code."""

import re
from pathlib import Path

import yaml

from src.agents.query_registry import Domain
from src.config import Settings
from src.services import db_connectors

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "AGENT_PERMISSIONS.md"
# Luồng ticket thật (không tính khung ReAct của template ở src/agents/nodes/).
TICKET_FLOW = [*(ROOT / "src" / "agents").glob("planner*.py"), *(ROOT / "src" / "agents" / "planner_guards").glob("*.py"),
               ROOT / "src/services/business_insights.py", ROOT / "src/services/chart_selection.py",
               ROOT / "src/services/report_regeneration.py"]


def _llm_call_sites():
    skip = {"src/services/llm.py", "src/config.py"}
    for path in (ROOT / "src").rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()
        # get_llm(...) hoặc LLM được inject (self.llm.ainvoke, vd rag_sql) đều là lời gọi LLM.
        if rel not in skip and re.search(r"\bget_llm\(|\bself\.llm\.ainvoke\(", path.read_text(encoding="utf-8")):
            yield rel


def test_permissions_doc_lists_every_llm_call_site():
    doc = DOC.read_text(encoding="utf-8")
    missing = [rel for rel in _llm_call_sites() if f"`{rel}`" not in doc]
    assert missing == [], f"lời gọi LLM mới chưa có trong docs/AGENT_PERMISSIONS.md bảng 1: {missing}"


def test_ticket_flow_llm_has_no_tools():
    offenders = [p.relative_to(ROOT).as_posix() for p in TICKET_FLOW
                 if re.search(r"\bbind_tools\(|\btools\s*=", p.read_text(encoding="utf-8"))]
    assert offenders == [], f"LLM trong luồng ticket không được có tool: {offenders}"


def test_every_template_sql_is_one_select():
    manifest = yaml.safe_load((ROOT / "catalog" / "template_manifest.yaml").read_text(encoding="utf-8"))
    files = {ROOT / t["sql_file"] for t in manifest["templates"]} | set((ROOT / "golden" / "sql").glob("*.sql"))
    assert len(files) >= 2
    for path in sorted(files):
        db_connectors._select_statement(path.read_text(encoding="utf-8"))  # raises ReadOnlyQueryError otherwise


def test_reader_engine_session_is_read_only_with_timeout(monkeypatch):
    captured = {}
    monkeypatch.setattr(db_connectors, "create_engine", lambda url, **kwargs: captured.update(url=url, **kwargs))
    settings = Settings(_env_file=None, marketing_db_reader_user="reader", db_query_timeout_seconds=7)

    db_connectors._engine_for(Domain.MARKETING, settings)

    options = captured["connect_args"]["options"]
    assert "default_transaction_read_only=on" in options
    assert "statement_timeout=7000" in options
    assert captured["url"].username == "reader"
