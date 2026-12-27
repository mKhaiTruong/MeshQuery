"""GET /metrics cho Prometheus: khoá bằng token, số khớp /monitor/pipeline, nhãn không lộ câu hỏi / id."""

import re

import pytest
from fastapi.testclient import TestClient

from src.main import app
from src.services import metrics_export
from src.services.metrics_export import BUCKETS, REQUEST_TIMES, RequestTimes, render
from src.services.pipeline_monitor import MONITOR
from tests.test_api.http_support import ANALYST, MANAGER, QUESTION, _create, _url

pytestmark = pytest.mark.usefixtures("real_llm_env")
TOKEN = "scrape-me"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SAMPLE = re.compile(r'^(?P<name>[a-z_]+)(?:\{(?P<labels>[a-z]+="(?:[^"\\]|\\.)*"(?:,[a-z]+="(?:[^"\\]|\\.)*")*)\})? (?P<value>[0-9.e+-]+)$')


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", TOKEN)
    MONITOR.reset()
    REQUEST_TIMES.reset()


def _samples(text):
    found = {}
    for line in text.splitlines():
        if not line.startswith("#"):
            match = SAMPLE.match(line)
            assert match, line
            found[match["name"], match["labels"] or ""] = float(match["value"])
    return found


def test_closed_without_a_token_and_to_a_wrong_one(api, monkeypatch):
    assert api.get("/metrics").status_code == 401
    assert api.get("/metrics", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert api.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}é".encode("latin-1")}).status_code == 401
    assert api.get("/metrics", headers=AUTH).status_code == 200
    monkeypatch.setenv("METRICS_TOKEN", "")
    assert api.get("/metrics", headers=AUTH).status_code == api.get("/metrics", headers={"Authorization": "Bearer "}).status_code == 404
    assert "/metrics" not in api.get("/openapi.json").json()["paths"]


def test_counts_are_the_ones_the_analyst_sees(api, llm):
    _create(api)
    counts = api.get("/api/v1/monitor/pipeline", headers=ANALYST).json()
    response = api.get("/metrics", headers=AUTH)
    assert response.headers["content-type"] == metrics_export.CONTENT_TYPE
    shown = {labels: value for (name, labels), value in _samples(response.text).items() if name == "meshquery_events_total"}
    assert shown == {f'stage="{s}",outcome="{o}"': n for s, outcomes in counts.items() for o, n in outcomes.items()} != {}


def test_requests_are_timed_per_route_template_and_nothing_private_is_in_a_label(api, llm):
    ticket_id = _create(api)
    for _ in range(3):
        api.get(_url(ticket_id), headers=MANAGER)
    api.get(_url("nope"), headers=MANAGER)
    api.get("/wp-login.php")
    text = api.get("/metrics", headers=AUTH).text
    samples = _samples(text)
    one = 'method="GET",route="/api/v1/tickets/{ticket_id}",status="200"'
    assert samples["meshquery_http_request_duration_seconds_count", one] == 3
    assert samples["meshquery_http_request_duration_seconds_bucket", one + ',le="+Inf"'] == 3
    assert samples["meshquery_http_request_duration_seconds_count", one.replace("200", "404")] == 1
    assert samples["meshquery_http_request_duration_seconds_count", 'method="any",route="unmatched",status="404"'] == 1
    for private in (ticket_id, "wp-login", "mgr_01", QUESTION[:12]):
        assert private not in text


def test_an_unhandled_error_is_timed_as_500(monkeypatch):
    def boom():
        raise RuntimeError("render")

    monkeypatch.setattr(metrics_export, "render", boom)
    assert TestClient(app, raise_server_exceptions=False).get("/metrics", headers=AUTH).status_code == 500
    monkeypatch.undo()
    assert ("meshquery_http_request_duration_seconds_count", 'method="GET",route="/metrics",status="500"') in _samples(render())


def test_buckets_add_up_and_an_edge_belongs_to_its_own_bucket():
    times = RequestTimes()
    for seconds in (0.0, BUCKETS[0], BUCKETS[0] + 1e-6, 3.0, 1000.0):
        times.observe("GET", "/x", "200", seconds)
    samples = _samples("\n".join(times.lines("t")))
    counts = [samples["t_bucket", f'method="GET",route="/x",status="200",le="{edge}"'] for edge in [*BUCKETS, "+Inf"]]
    assert counts == [2, 3, 3, 3, 3, 3, 4, 4, 4, 4, 5]


def test_odd_label_text_is_escaped_and_a_dead_database_hides_only_the_daily_numbers(monkeypatch):
    MONITOR.record("guard", 'a"b\\c\nd')

    class Dead:
        @property
        def usd(self):
            raise ConnectionError("db")

    monkeypatch.setattr(metrics_export, "DAILY_SPEND", Dead())
    names = {name for name, _ in _samples(render())}
    assert "meshquery_events_total" in names and "meshquery_llm_calls_cap" in names
    assert "meshquery_llm_spend_usd_today" not in names
