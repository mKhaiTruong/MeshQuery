"""Tab in the ask box turns "Ý bạn là: X?" into the question X, so the app has to read X as the plan its Yes button holds.

It could not for three of its own sentences (poc/2026-12-28-tab-sentence): "chiến dịch có … cao nhất" (how many?), "top 5 … thấp nhất"
("top" means highest), "trên 5.000.000đ" (no known unit).
"""

import re

import pytest

from src.models.schemas import ClarificationAnswer, TicketCreate
from tests.test_agents.test_ask_back_once import MGR, OCT, _service, _slots

pytestmark = pytest.mark.real_coverage
TOTAL = {"metric_scope": "total"}


def _rank(limit: int, direction: str) -> dict:
    return {"ranking": {"limit": limit, "direction": direction}}


def _filters(**channels) -> dict:
    return {"filters": {"grain": "month", "period_start": OCT[0], "period_end": OCT[1], **channels}}


CASES = [
    ("chi phí quảng cáo tháng 10", ("query_metric", "ad_spend", ["marketing"]), TOTAL, "chi phí quảng cáo tháng 10/2026"),
    ("doanh thu đối soát t10", ("query_metric", "reconciled_revenue", ["sales"]), TOTAL, "doanh thu đối soát tháng 10/2026"),
    ("roas báo cáo t10", ("query_metric", "reported_roas", ["marketing"]), TOTAL, "ROAS báo cáo tháng 10/2026"),
    ("chi phí quảng cáo facebook t10", ("query_metric", "ad_spend", ["marketing"]), TOTAL | _filters(channels=["facebook"]),
     "chi phí quảng cáo tháng 10/2026, chỉ kênh Facebook"),
    ("chi phí quảng cáo fb và gg t10", ("query_metric", "ad_spend", ["marketing"]), TOTAL | _filters(channels=["facebook", "google"]),
     "chi phí quảng cáo tháng 10/2026, chỉ kênh Facebook và Google"),
    ("chi phí quảng cáo t10 trừ email", ("query_metric", "ad_spend", ["marketing"]), TOTAL | _filters(exclude_channels=["email"]),
     "chi phí quảng cáo tháng 10/2026, không tính Email"),
    ("chi phí quảng cáo tháng 10 trừ 20 triệu", ("query_metric", "ad_spend", ["marketing"]), TOTAL,
     "chi phí quảng cáo tháng 10/2026, trừ 20.000.000đ"),
    ("campaign nào chi nhiều nhất tháng 10", ("rank_metric", "ad_spend", ["marketing"]), _rank(1, "desc"),
     "chiến dịch nào có chi phí quảng cáo cao nhất tháng 10/2026"),
    ("top 5 chiến dịch có doanh thu quy gán cao nhất t10", ("rank_metric", "attributed_revenue", ["marketing"]), _rank(5, "desc"),
     "5 chiến dịch có doanh thu quy gán quảng cáo cao nhất tháng 10/2026"),
    ("3 chiến dịch có chi phí quảng cáo thấp nhất t10", ("rank_metric", "ad_spend", ["marketing"]), _rank(3, "asc"),
     "3 chiến dịch có chi phí quảng cáo thấp nhất tháng 10/2026"),
    ("chiến dịch có chi phí quảng cáo trên 5 triệu tháng 10", ("filter_metric", "ad_spend", ["marketing"]), {},
     "các chiến dịch có chi phí quảng cáo trên 5.000.000đ tháng 10/2026"),
    ("chiến dịch có roas báo cáo dưới 1,5 tháng 10", ("filter_metric", "reported_roas", ["marketing"]), {},
     "các chiến dịch có ROAS báo cáo dưới 1,5 tháng 10/2026"),
]


def _plan(record) -> dict:
    return record.plan.model_dump(mode="json", exclude={"revision"})


@pytest.mark.parametrize(("question", "read", "more", "sentence"), CASES, ids=[case[3] for case in CASES])
async def test_the_proposed_sentence_asked_as_a_new_question_gives_the_plan_of_yes(question, read, more, sentence):
    slots = _slots("ready", *read, *OCT, **more)
    service = _service(slots)
    record = await service.create(TicketCreate(question=question), MGR)
    # Cùng cách cắt với `sentenceBack` ở web/lib/ask-back.ts
    assert re.sub(r"^Ý bạn là: |\?$", "", record.error.proposal.interpretation) == sentence
    yes = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(confirm=True), MGR)

    typed = await _service(slots).create(TicketCreate(question=sentence), MGR)
    assert typed.ticket.status == "awaiting_plan_approval", typed.error
    assert _plan(typed) == _plan(yes)
