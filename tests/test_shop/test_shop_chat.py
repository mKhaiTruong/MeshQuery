"""Questions of a shop owner are answered from their own files, those of a company Manager never are, through the real API."""

import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.agents import planner_periods, query_registry
from src.api import routes, shop_routes
from src.main import app
from src.services import auth
from src.services.ticket_records import InMemoryTicketRepository
from src.shop.database import ShopConnector
from src.shop.store import ShopStore
from tests.test_api.http_support import FakeConnector

ADS = """Ngày,Mã chiến dịch,Tên chiến dịch,Kênh,Chi phí,Doanh thu
2027-02-01,C1,Bình nước,shopee,1000000,2000000
2027-02-28,C2,Áo ấm,shopee,1500000,9000000
2027-03-31,C1,Bình nước,shopee,500000,4000000
"""
ORDERS = """Mã đơn hàng,Ngày đặt,Trạng thái,Tổng tiền hàng,Giảm giá,Tiền hoàn,Ngày hoàn,Chiến dịch
D1,2027-02-01,Hoàn thành,1500000,0,,,C1
D2,2027-02-03,Hoàn thành,8000000,0,1000000,2027-02-20,C2
D4,2027-03-31,Hoàn thành,5000000,0,,,C1
"""
NO_CAMPAIGN = "\n".join(line.rsplit(",", 1)[0] for line in ORDERS.splitlines()) + "\n"
OWNER, COMPANY, ANALYST = (auth.bearer_headers(user) for user in ("shop_01", "mgr_01", "ana_all"))


class Ai:
    """Stands for the LLM: gives ``plan`` to every question and counts how often it was asked."""

    def __init__(self) -> None:
        self.calls, self.plan = 0, {}

    def __call__(self, messages) -> AIMessage:
        self.calls += 1
        if "planner_metric" in messages[-1].content:  # the second reader, who only checks the metric
            return AIMessage(content=json.dumps({"verdict": "match", "metric": self.plan["metrics"][0], "quote": None}))
        return AIMessage(content=json.dumps(self.plan))

    def says(self, metric: str, start: str, end: str) -> None:
        domains = {"ad_spend": ["marketing"], "reconciled_revenue": ["sales"]}.get(metric, ["marketing", "sales"])
        self.plan = {"status": "ready", "intent": "query_metric", "domains": domains, "metrics": [metric], "filters": {"grain": "month", "period_start": start, "period_end": end}}


@pytest.fixture
def ai(monkeypatch):
    for name in ("PLANNER_JUNK_FILTER", "PLANNER_DECISION_MODEL", "PLANNER_CASCADE_MODEL"):
        monkeypatch.setenv(name, "")
    return Ai()


@pytest.fixture
def company(monkeypatch):
    """The company's databases: every read is written down."""
    fake = FakeConnector()

    class Registry:
        __enter__ = lambda self: fake  # noqa: E731
        __exit__ = lambda self, *_: None  # noqa: E731

    monkeypatch.setattr(routes, "ConnectorRegistry", Registry)
    return fake


@pytest.fixture
def http(tmp_path, monkeypatch, ai, company):
    monkeypatch.setenv("SHOP_PAGE", "1")
    monkeypatch.setattr(planner_periods, "data_coverage", query_registry.data_coverage)
    store, tickets = ShopStore(tmp_path / "shops"), InMemoryTicketRepository()
    app.dependency_overrides |= {shop_routes.get_shop_store: lambda: store, routes.get_ticket_repository: lambda: tickets, routes.get_planner_llm: lambda: RunnableLambda(ai)}
    yield TestClient(app)
    for used in (shop_routes.get_shop_store, routes.get_ticket_repository, routes.get_planner_llm):
        app.dependency_overrides.pop(used)


def bring(http, ads=ADS, orders=ORDERS) -> dict:
    for kind, text in (("ads", ads), ("orders", orders)):
        http.post("/api/v1/shop/files", params={"kind": kind}, content=text.encode(), headers=OWNER)
    body = http.post("/api/v1/shop/read", json={}, headers=OWNER).json()
    assert "shop" in body, body
    return body["shop"]


def ask(http, question, who=OWNER) -> dict:
    return http.post("/api/v1/tickets", json={"question": question}, headers=who).json()


def approved(http, view) -> dict:
    assert view["ticket"]["status"] == "awaiting_plan_approval", view
    url = f"/api/v1/tickets/{view['ticket']['ticket_id']}"
    done = http.post(f"{url}/plan/decision", json={"action": "approve", "revision": 1}, headers=ANALYST).json()
    return done["draft_report"]["evidence"]["metric_table"]


def total(table) -> Decimal:
    return sum(Decimal(row["value"]) for row in table["rows"])


def test_the_owner_is_answered_from_their_files_and_the_company_databases_are_not_touched(http, ai, company):
    bring(http)
    ai.says("ad_spend", "2027-02-01", "2027-03-01")
    assert total(approved(http, ask(http, "chi phí quảng cáo tháng 2/2027"))) == 2_500_000
    ai.says("reconciled_revenue", "2027-02-01", "2027-03-01")
    assert total(approved(http, ask(http, "doanh thu đối soát tháng 2/2027"))) == 8_500_000  # 1,5 + 8 − 1 refunded
    assert company.calls == []


def test_a_company_manager_never_reads_the_shop(http, ai, company, monkeypatch):
    bring(http)
    monkeypatch.setattr(ShopConnector, "run_query", lambda *_, **__: pytest.fail("read the shop"))
    ai.says("ad_spend", "2026-10-01", "2026-11-01")
    approved(http, ask(http, "chi phí quảng cáo tháng 10/2026", COMPANY))
    assert company.calls
    asked = ask(http, "chi phí quảng cáo tháng 2/2027", COMPANY)
    assert "08/2026" in json.dumps(asked, ensure_ascii=False)  # and hears about the company's months, right after a shop was asked
    assert http.get("/api/v1/shop", headers=COMPANY).json() == {"own": False, "shop": None}
    assert http.post("/api/v1/shop/files", params={"kind": "ads"}, content=b"x", headers=COMPANY).json()["code"] == "company_data"


def test_without_files_the_owner_is_told_to_bring_them(http, ai, company):
    assert http.get("/api/v1/shop", headers=OWNER).json() == {"own": True, "shop": None}
    assert ask(http, "chi phí quảng cáo tháng 10/2026")["code"] == "no_shop_data"
    assert (ai.calls, company.calls) == (0, [])


@pytest.mark.parametrize("question", ["doanh thu đối soát tháng 2/2027", "ROAS đối soát tháng 2/2027"])
def test_real_revenue_is_refused_when_the_orders_name_no_campaign(http, ai, question):
    bring(http, orders=NO_CAMPAIGN)
    view = ask(http, question)
    assert (view["ticket"]["status"], ai.calls) == ("unsupported", 0)
    assert "không ghi đơn nào đến từ chiến dịch nào" in view["error"]["message"]


def test_real_revenue_is_refused_even_when_only_the_ai_reads_it_that_way(http, ai):
    bring(http, orders=NO_CAMPAIGN)
    ai.says("reconciled_revenue", "2027-02-01", "2027-03-01")
    view = ask(http, "tháng 2/2027 thực thu bao nhiêu tiền")
    assert view["ticket"]["status"] != "awaiting_plan_approval"
    assert view.get("plan") is None
    ai.says("ad_spend", "2027-02-01", "2027-03-01")
    assert total(approved(http, ask(http, "chi phí quảng cáo tháng 2/2027"))) == 2_500_000


def test_no_button_leads_to_what_the_shop_cannot_answer(http, ai):
    bring(http, orders=NO_CAMPAIGN)
    ai.plan = {"status": "needs_clarification", "suggestions": ["Dùng ROAS đối soát.", "Dùng ROAS báo cáo."]}
    view = ask(http, "roas tháng 2/2027")
    assert view["ticket"]["status"] == "needs_clarification"
    assert not [chip for chip in view["error"]["suggestions"] if "đối soát" in chip]


def test_months_come_from_the_files_and_a_half_month_is_not_a_month(http, ai):
    bring(http, ads=ADS.replace("2027-03-31", "2027-03-20"))
    ai.says("ad_spend", "2027-03-01", "2027-04-01")
    view = ask(http, "chi phí quảng cáo tháng 3/2027")
    assert view["ticket"]["status"] == "needs_clarification"
    assert view["error"]["suggestions"] == ["Dữ liệu hiện có từ 02/2027 đến 02/2027 — chọn kỳ nằm trong khoảng này.", "Tháng 2/2027"]


def test_files_without_a_whole_month_say_so(http, ai):
    bring(http, ads=ADS.replace("2027-02-01", "2027-02-05").replace("2027-03-31", "2027-03-20"))
    view = ask(http, "chi phí quảng cáo tháng 2/2027")
    assert (view["ticket"]["status"], ai.calls) == ("unsupported", 0)
    assert "chưa có tháng nào trọn" in view["error"]["message"]


def test_channels_come_from_the_files(http, ai):
    bring(http)
    refused = ask(http, "chi phí quảng cáo facebook tháng 2/2027")
    assert refused["error"]["message"] == "Chưa có dữ liệu kênh facebook. Dữ liệu hiện có: Shopee."
    ai.says("ad_spend", "2027-02-01", "2027-03-01")
    assert total(approved(http, ask(http, "chi phí quảng cáo trên shopee tháng 2/2027"))) == 2_500_000
    assert ask(http, "chi phí quảng cáo trừ shopee tháng 2/2027")["error"]["message"].startswith("Chưa lọc riêng được kênh shopee")


def test_two_channels_are_told_apart_only_when_the_app_can(http, ai):
    bring(http, ads=ADS.replace("C2,Áo ấm,shopee", "C2,Áo ấm,facebook"))
    ai.says("ad_spend", "2027-02-01", "2027-03-01")
    ai.plan["filters"]["channels"] = ["facebook"]
    assert total(approved(http, ask(http, "chi phí quảng cáo facebook tháng 2/2027"))) == 1_500_000
    assert ask(http, "chi phí quảng cáo shopee tháng 2/2027")["error"]["message"].startswith("Chưa lọc riêng được kênh shopee")


def test_new_files_give_new_numbers_to_the_same_question(http, ai):
    bring(http)
    ai.says("ad_spend", "2027-02-01", "2027-03-01")
    view = ask(http, "chi phí quảng cáo tháng 2/2027")
    bring(http, ads=ADS.replace("1500000", "2500000"))
    assert total(approved(http, view)) == 3_500_000


def test_deleting_the_data_deletes_the_questions_about_it_and_nobody_elses(http, ai):
    bring(http)
    ai.says("ad_spend", "2027-02-01", "2027-03-01")
    ask(http, "chi phí quảng cáo tháng 2/2027")
    ai.says("ad_spend", "2026-10-01", "2026-11-01")
    ask(http, "chi phí quảng cáo tháng 10/2026", COMPANY)
    assert http.delete("/api/v1/shop", headers=OWNER).status_code == 204
    assert [view["ticket"]["created_by"] for view in http.get("/api/v1/tickets", headers=ANALYST).json()] == ["mgr_01"]


def sent(http, view) -> dict:
    """Approve the plan and the report, as the Analyst does; return the ticket the Manager gets."""
    approved(http, view)
    url = f"/api/v1/tickets/{view['ticket']['ticket_id']}/report/decision"
    done = http.post(url, json={"action": "approve", "revision": 1}, headers=ANALYST).json()
    assert done["ticket"]["status"] == "published", done
    return done


def test_an_approved_question_asked_again_is_never_answered_from_the_old_files(http, ai):
    bring(http)
    ai.says("ad_spend", "2027-02-01", "2027-03-01")
    question = "chi phí quảng cáo tháng 2/2027"
    sent(http, ask(http, question))
    assert ask(http, question)["ticket"]["status"] == "published"  # same files: the approved report, no Analyst needed
    bring(http, ads=ADS.replace("1500000", "2500000"))
    again = ask(http, question)
    assert again["ticket"]["status"] == "awaiting_report_review"  # new number: the Analyst looks first


@pytest.mark.parametrize(
    ("question", "channel", "ads", "said"),
    [
        ("chi phí quảng cáo tháng 2/2027", None, ADS.replace("2027-02-01", "2027-02-10"), "needs_clarification"),  # February is no longer whole
        ("chi phí quảng cáo facebook tháng 2/2027", "facebook", ADS, "unsupported"),  # the new files have no facebook
    ],
)
def test_an_approved_question_the_new_files_cannot_answer_is_not_run_again(http, ai, question, channel, ads, said):
    bring(http, ads=ADS.replace("C2,Áo ấm,shopee", "C2,Áo ấm,facebook"))
    ai.says("ad_spend", "2027-02-01", "2027-03-01")
    if channel:
        ai.plan["filters"]["channels"] = [channel]
    sent(http, ask(http, question))
    waiting = ask(http, question.replace("chi phí", "tổng chi phí"))
    bring(http, ads=ads)
    assert ask(http, question)["ticket"]["status"] == said
    late = http.post(f"/api/v1/tickets/{waiting['ticket']['ticket_id']}/plan/decision", json={"action": "approve", "revision": 1}, headers=ANALYST).json()
    assert late["draft_report"] is None, late  # planned on the old files, approved after the new ones: no number at all


def test_a_plan_made_before_the_new_files_counts_their_refunds(http, ai):
    bring(http)
    ai.says("reconciled_revenue", "2027-03-01", "2027-04-01")
    view = ask(http, "doanh thu đối soát tháng 3/2027")
    bring(http, orders=ORDERS.replace("D4,2027-03-31,Hoàn thành,5000000,0,,,C1", "D4,2027-03-31,Hoàn thành,5000000,0,500000,2027-04-20,C1") + "D9,2027-04-25,Hoàn thành,1000,0,,,C1\n")
    assert total(approved(http, view)) == 4_500_000
