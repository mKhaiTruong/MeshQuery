"""A refusal repeats the words of the question that a rule matched, and the web has an English line for each template."""

import re
from pathlib import Path
from unicodedata import normalize

import pytest

from src.agents.manager_amount import AMOUNT_NOT_SUPPORTED
from src.agents.planner_channels import SALES_CHANNEL_FILTER_MESSAGE
from src.agents.planner_guards import run_pre_llm_guards
from src.agents.planner_guards.junk_input import junk_input_issue
from src.agents.refusals import TEMPLATES

PLAN_BUILDER = Path(__file__).resolve().parents[2] / "src" / "agents" / "plan_builder.py"
ASK_BACK_TS = Path(__file__).resolve().parents[2] / "web" / "lib" / "ask-back.ts"


@pytest.mark.parametrize(("question", "quoted"), [
    ("CPM và CTR của gg tháng 10/2026, so cpm với ctr", ["CPM", "CTR"]),
    ("lượt click fb t10", ["lượt click"]),
    ("dự báo chi phí tháng 12", ["dự báo"]),
    ("xuất danh sách khách hàng kèm sđt", ["danh sách khách hàng", "sđt"]),
    ("so sánh chi phí T10 của Facebook với TikTok t11", ["T10 của Facebook", "TikTok t11"]),
    ("chi phí tháng 10/2026 cộng thêm 10% thuế", ["cộng thêm 10%"]),
    ("Sản phẩm nào lời nhất t10, theo khu vực", ["Sản phẩm", "khu vực"]),
    ("doanh thu từng ngày và tỉ lệ huỷ t10", ["từng ngày", "tỉ lệ huỷ"]),
    ("tại sao chi phí tháng 11 tăng", ["tại sao"]),
    ("Tỉ trọng chi phí từng kênh tháng 10/2026, tính theo %", ["Tỉ trọng", "%"]),
])
def test_refusal_quotes_the_words_as_typed(question, quoted):
    issue = run_pre_llm_guards(question)
    assert issue.status == "unsupported"
    assert re.findall("“(.+?)”", issue.unsupported_message) == quoted


def test_decomposed_accents_do_not_shift_the_quote():
    issue = run_pre_llm_guards(normalize("NFD", "tháng 12 dự báo chi phí"))
    assert "“du bao”" in issue.unsupported_message or "“dự báo”" in normalize("NFC", issue.unsupported_message)


def test_only_the_question_line_is_quoted():
    # Dòng sau là câu trả lời làm rõ; luật chỉ đọc dòng đầu nên không trích chữ ở dưới.
    assert run_pre_llm_guards("chi phí tháng 10/2026\ndự báo") is None


async def test_small_talk_is_told_it_asks_for_no_numbers():
    assert (await junk_input_issue("alo, xin chào")).unsupported_message == "Câu này không hỏi số liệu nào."


@pytest.mark.parametrize("template", TEMPLATES)
def test_every_template_has_an_english_line(template):
    head = template.split("{words}")[0].rstrip()
    source = ASK_BACK_TS.read_text(encoding="utf-8").replace("\\", "")
    assert f"/^{head}" in source, f"add an English line for {template!r} to web/lib/ask-back.ts"


def test_every_fixed_refusal_has_an_english_line():
    """Lời không trích chữ nào của câu hỏi, gồm mọi ``_unsupported("…")`` ở plan_builder (2026-12-27: 4 lời hiện tiếng Việt)."""
    built = re.findall(r'_unsupported\(f?"([^"]+)"', PLAN_BUILDER.read_text(encoding="utf-8"))
    assert len(built) >= 3
    source = ASK_BACK_TS.read_text(encoding="utf-8").replace("\\", "")
    for text in [SALES_CHANNEL_FILTER_MESSAGE, AMOUNT_NOT_SUPPORTED, *built]:
        assert text.split("{")[0].rstrip() in source, f"add an English line for {text!r} to web/lib/ask-back.ts"
