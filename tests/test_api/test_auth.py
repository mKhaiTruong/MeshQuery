"""Đăng nhập JWT (src/services/auth.py + /api/v1/auth/*): shipping AUTH_MODE=jwt chỉ nhận Bearer."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from src.main import app
from src.services import auth

MOCK_HEADERS = {"X-Role": "analyst", "X-User": "ana_all"}


@pytest.fixture(autouse=True)
def jwt_mode(monkeypatch):
    """Shipping mode (conftest pins mock for the other API tests) + a fixed secret, fresh lockout counter."""
    monkeypatch.setenv("AUTH_MODE", "jwt")
    monkeypatch.setenv("AUTH_JWT_SECRET", "x" * 40)
    auth.reset_login_failures()
    yield
    auth.reset_login_failures()


@pytest.fixture
def api():
    return TestClient(app)


def _login(api, username="ana_all", password="demo123"):
    return api.post("/api/v1/auth/login", json={"username": username, "password": password})


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_shipping_default_is_jwt():
    from src.flags import registry

    assert registry()["auth_mode"].default == "jwt"


def test_login_returns_token_that_authenticates(api):
    res = _login(api)
    assert res.status_code == 200
    body = res.json()
    assert body["user_id"] == "ana_all" and body["role"] == "analyst" and body["token_type"] == "bearer"
    assert body["expires_in"] == 480 * 60
    me = api.get("/api/v1/auth/me", headers=_bearer(body["access_token"]))
    assert me.json() == {"user_id": "ana_all", "role": "analyst", "domains": ["marketing", "sales"]}
    assert api.get("/api/v1/tickets", headers=_bearer(body["access_token"])).status_code == 200


@pytest.mark.parametrize("username,password", [("ana_all", "sai"), ("nobody", "demo123")])
def test_bad_credentials_get_one_generic_401(api, username, password):
    res = _login(api, username, password)
    assert res.status_code == 401
    assert res.json() == {"code": "invalid_credentials", "message": "Sai tên đăng nhập hoặc mật khẩu"}


def test_mock_headers_refused_in_jwt_mode(api):
    res = api.get("/api/v1/tickets", headers=MOCK_HEADERS)
    assert res.status_code == 401
    assert res.headers["www-authenticate"] == "Bearer"


def test_mock_headers_accepted_in_mock_mode(api, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "mock")
    assert api.get("/api/v1/tickets", headers=MOCK_HEADERS).status_code == 200


def test_role_comes_from_token_not_headers(api):
    """Analyst token + header X-Role manager → vẫn là analyst (403 khi tạo ticket)."""
    token = _login(api).json()["access_token"]
    res = api.post(
        "/api/v1/tickets",
        json={"question": "Chi phí tháng 10/2026"},
        headers={**_bearer(token), "X-Role": "manager", "X-User": "mgr_01"},
    )
    assert res.status_code == 403


def _forge(**overrides) -> str:
    now = datetime.now(UTC)
    claims = {"sub": "mgr_01", "role": "manager", "iss": auth.JWT_ISSUER, "iat": now, "exp": now + timedelta(hours=1)}
    claims.update(overrides)
    secret = claims.pop("_secret", "x" * 40)
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, secret, algorithm="HS256")


@pytest.mark.parametrize(
    "token",
    [
        _forge(_secret="y" * 40),  # chữ ký sai
        _forge(exp=datetime.now(UTC) - timedelta(seconds=5)),  # hết hạn
        _forge(iss="someone-else"),
        _forge(sub="ghost"),  # user không tồn tại
        _forge(role="analyst"),  # vai trong token khác file user
        _forge(exp=None),  # thiếu exp
        "not-a-jwt",
    ],
    ids=["bad_sig", "expired", "issuer", "unknown_user", "role_changed", "no_exp", "garbage"],
)
def test_bad_tokens_get_401(api, token):
    assert api.get("/api/v1/auth/me", headers=_bearer(token)).status_code == 401


def test_alg_none_token_refused(api):
    token = jwt.encode({"sub": "mgr_01", "role": "manager", "iss": auth.JWT_ISSUER}, None, algorithm="none")
    assert api.get("/api/v1/auth/me", headers=_bearer(token)).status_code == 401


def test_lockout_after_repeated_failures(api):
    for _ in range(auth.MAX_FAILED_LOGINS):
        assert _login(api, password="sai").status_code == 401
    locked = _login(api)  # đúng mật khẩu vẫn bị khoá tạm
    assert locked.status_code == 429 and locked.json()["code"] == "login_locked"
    assert _login(api, "ana_mkt").status_code == 200  # user khác không bị ảnh hưởng


def test_password_hash_roundtrip():
    encoded = auth.hash_password("bí mật")
    assert encoded.startswith("scrypt$") and encoded != auth.hash_password("bí mật")  # muối khác nhau
    assert auth.verify_password("bí mật", encoded)
    assert not auth.verify_password("bi mat", encoded)
    assert not auth.verify_password("x", "garbage")


def test_unknown_mode_fails_loudly(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "off")
    with pytest.raises(auth.AuthConfigError):
        auth.auth_mode()


@pytest.mark.parametrize(
    "env,match",
    [
        ({"AUTH_MODE": "mock"}, "mock"),
        ({"AUTH_JWT_SECRET": ""}, "AUTH_JWT_SECRET"),
        ({"AUTH_JWT_SECRET": "short"}, "AUTH_JWT_SECRET"),
        ({}, "demo"),  # secret ổn nhưng vẫn là file user demo công khai
    ],
)
def test_production_refuses_unsafe_auth(monkeypatch, env, match):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(auth.AuthConfigError, match=match):
        auth.check_production_ready("production")


def test_production_accepts_real_users_file(monkeypatch, tmp_path: Path):
    users = tmp_path / "users.yaml"
    users.write_text(
        f"users:\n  boss:\n    role: manager\n    password_hash: \"{auth.hash_password('pw')}\"\n", encoding="utf-8"
    )
    monkeypatch.setattr(auth, "_DIRECTORY", auth.load_directory(users))
    auth.check_production_ready("production")  # không raise


def test_demo_users_file_matches_web_demo_users():
    """catalog/users.yaml và web/lib/mock/data/users.json phải cùng id / vai / domain (web map mã nhân viên → id)."""
    import json

    root = Path(__file__).resolve().parents[2]
    web = json.loads((root / "web/lib/mock/data/users.json").read_text(encoding="utf-8"))
    directory = auth.load_directory(root / "catalog/users.yaml")
    assert directory.demo
    assert {u["id"]: (u["role"], frozenset(u["domains"])) for u in web} == {
        uid: (u.role, u.domains) for uid, u in directory.users.items()
    }
    assert all(auth.verify_password("demo123", h) for h in directory.password_hashes.values())


def test_two_first_logins_at_once_sign_with_the_same_random_secret(monkeypatch):
    # Mở /manager và /analyst cùng lúc trên máy local (không đặt AUTH_JWT_SECRET): mỗi luồng từng sinh 1 khoá riêng → 1 tab bị 401.
    monkeypatch.setenv("AUTH_JWT_SECRET", "")
    slow = auth.secrets.token_urlsafe

    def slow_token(size):
        time.sleep(0.05)
        return slow(size)

    monkeypatch.setattr(auth.secrets, "token_urlsafe", slow_token)
    # Bản cache riêng của bài này: xoá cache chung làm chết token mà file test khác đã tạo trong cùng process.
    monkeypatch.setattr(auth, "_ephemeral_secret", cache(auth._ephemeral_secret.__wrapped__))
    with ThreadPoolExecutor(4) as pool:
        assert len(set(pool.map(lambda _: auth._secret(), range(4)))) == 1
