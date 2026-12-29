"""GET /tickets với `If-None-Match`: không đổi → 304 rỗng; đổi, khác người hay khác bộ lọc → cả danh sách."""

import pytest

from src.api import routes
from tests.test_api.http_support import ANALYST, MANAGER, _approve_gate1, _create, _url

URL = "/api/v1/tickets"
MANAGER_2 = {"X-Role": "manager", "X-User": "mgr_02"}
MARKETING_ONLY = {"X-Role": "analyst", "X-User": "ana_mkt"}
pytestmark = pytest.mark.usefixtures("real_llm_env")


def _again(api, headers, tag, url=URL):
    return api.get(url, headers={**headers, "If-None-Match": tag})


def test_unchanged_list_is_not_sent_again(api, llm):
    _create(api)
    first = api.get(URL, headers=ANALYST)
    again = _again(api, ANALYST, first.headers["ETag"])
    assert (again.status_code, again.content) == (304, b"")
    assert again.headers["ETag"] == first.headers["ETag"]
    assert again.headers["Cache-Control"] == "private, no-cache"


def test_any_change_sends_the_whole_list(api, llm):
    ticket_id = _create(api)
    tag = api.get(URL, headers=ANALYST).headers["ETag"]
    _approve_gate1(api, ticket_id)
    changed = _again(api, ANALYST, tag)
    assert (changed.status_code, changed.json()[0]["ticket"]["status"]) == (200, "awaiting_report_review")
    api.delete(_url(ticket_id), headers=MANAGER)
    gone = _again(api, ANALYST, changed.headers["ETag"])
    assert (gone.status_code, gone.json()) == (200, [])


def test_another_viewer_never_gets_304_for_a_list_that_differs(api, llm, monkeypatch):
    """Đổi người dùng ngay trong 1 tab: dấu của người trước không được làm người sau giữ nhầm danh sách."""
    monkeypatch.setitem(routes.USERS, "mgr_02", routes.AuthUser("mgr_02", "manager", frozenset()))
    ticket_id = _create(api)
    _approve_gate1(api, ticket_id)
    held = api.get(URL, headers=ANALYST)
    for other in (MANAGER, MANAGER_2, MARKETING_ONLY):
        answer = _again(api, other, held.headers["ETag"])
        assert answer.status_code == 200, other
        assert answer.content == api.get(URL, headers=other).content != held.content


def test_filter_and_header_spellings(api, llm):
    _create(api)
    tag = api.get(URL, headers=ANALYST).headers["ETag"]
    assert _again(api, ANALYST, tag, f"{URL}?status=published").status_code == 200
    assert _again(api, ANALYST, f'"khac", W/{tag}').status_code == 304  # proxy nén lại thì thêm W/
    assert _again(api, ANALYST, "").status_code == 200


def test_not_modified_still_needs_a_valid_user(api, llm):
    tag = api.get(URL, headers=ANALYST).headers["ETag"]
    assert api.get(URL, headers={"If-None-Match": tag}).status_code == 401
