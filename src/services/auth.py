"""Đăng nhập + xác thực: user từ YAML (mật khẩu băm scrypt), token JWT HS256.

Chế độ (cờ ``auth_mode``, xem ``catalog/flags.yaml``):
- ``jwt`` (shipping): chỉ nhận ``Authorization: Bearer <token>`` lấy từ ``POST /api/v1/auth/login``.
- ``mock``: nhận thêm header ``X-Role`` + ``X-User`` (test / eval / demo local). Cấm khi ``APP_ENV=production``.

Poka-yoke cho production (``check_production_ready``, gọi lúc khởi động): cấm ``mock``, cấm secret rỗng
hoặc ngắn, cấm file user demo (``demo: true``). Ngoài production, secret rỗng → secret ngẫu nhiên theo process
(token chết khi restart, mỗi worker 1 secret) + cảnh báo log.

Băm mật khẩu mới: ``python -m src.services.auth hash`` (đọc mật khẩu từ stdin, in chuỗi để dán vào YAML).
"""

from __future__ import annotations

import base64
import hmac
import logging
import secrets
import sys
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from hashlib import scrypt
from pathlib import Path
from typing import Literal

import jwt
import yaml

from src.flags import flag

logger = logging.getLogger("ai20k.auth")

Role = Literal["manager", "analyst"]
AuthMode = Literal["jwt", "mock"]
AUTH_MODES: tuple[str, ...] = ("jwt", "mock")
ROOT = Path(__file__).resolve().parents[2]
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "meshquery"
MIN_SECRET_BYTES = 32
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1
# Khoá tạm 1 user sau quá nhiều lần sai mật khẩu (trong RAM của 1 process).
MAX_FAILED_LOGINS = 5
LOCKOUT_WINDOW_SECONDS = 300


class AuthConfigError(ValueError):
    """Cấu hình auth sai (mode lạ, file user hỏng, cấu hình không được chạy ở production)."""


class AuthError(Exception):
    """Token thiếu / sai / hết hạn, hoặc đăng nhập sai (→ 401)."""


class LoginLockedError(AuthError):
    """Sai mật khẩu quá ``MAX_FAILED_LOGINS`` lần trong ``LOCKOUT_WINDOW_SECONDS`` (→ 429)."""


@dataclass(frozen=True)
class AuthUser:
    """1 user của app (contract mục 1): vai + domain dữ liệu được xem + domain tri thức của Planner."""

    user_id: str
    role: Role
    domains: frozenset[str]
    knowledge_domains: frozenset[str] = frozenset()
    own_data: bool = False  # asks about the files they bring themselves (src/shop), never about the company's databases


@dataclass(frozen=True)
class UserDirectory:
    """Nội dung file user: user + mật khẩu băm, và cờ ``demo`` (file công khai, cấm ở production)."""

    users: dict[str, AuthUser]
    password_hashes: dict[str, str]
    demo: bool


# --------------------------------------------------------------------------- mật khẩu


def hash_password(password: str) -> str:
    """Băm ``password`` bằng scrypt, muối ngẫu nhiên: ``scrypt$n$r$p$<salt b64>$<hash b64>``."""
    salt = secrets.token_bytes(16)
    digest = scrypt(password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
    b64 = base64.b64encode
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${b64(salt).decode()}${b64(digest).decode()}"


def verify_password(password: str, encoded: str) -> bool:
    """So ``password`` với chuỗi từ ``hash_password`` (so sánh hằng thời gian; chuỗi hỏng → False)."""
    try:
        scheme, n, r, p, salt, expected = encoded.split("$")
        if scheme != "scrypt":
            return False
        digest = scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, base64.b64decode(expected))


# Băm sẵn để user không tồn tại vẫn tốn cùng thời gian băm (không lộ user nào có thật qua thời gian đáp).
_DUMMY_HASH = hash_password(secrets.token_hex(8))


# --------------------------------------------------------------------------- file user


def _users_path() -> Path:
    path = Path(str(flag("auth_users_file")))
    return path if path.is_absolute() else ROOT / path


def load_directory(path: Path) -> UserDirectory:
    """Đọc file user YAML (xem ``catalog/users.yaml``).

    Raises:
        AuthConfigError: thiếu file, role lạ, thiếu ``password_hash``.
    """
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except OSError as exc:
        raise AuthConfigError(f"auth_users_file {path}: {exc}") from exc
    users: dict[str, AuthUser] = {}
    hashes: dict[str, str] = {}
    for user_id, spec in (raw.get("users") or {}).items():
        role = spec.get("role")
        if role not in ("manager", "analyst"):
            raise AuthConfigError(f"{path}: user {user_id!r} has unknown role {role!r}")
        data = spec.get("data", "company")
        if data not in ("company", "own") or (data == "own" and role != "manager"):
            raise AuthConfigError(f"{path}: user {user_id!r} has data {data!r}: company, or own for a manager")
        if not str(spec.get("password_hash", "")).startswith("scrypt$"):
            raise AuthConfigError(f"{path}: user {user_id!r} needs a scrypt password_hash (python -m src.services.auth hash)")
        users[user_id] = AuthUser(
            user_id,
            role,
            frozenset(spec.get("domains") or ()),
            knowledge_domains=frozenset(spec.get("knowledge_domains") or ()),
            own_data=data == "own",
        )
        hashes[user_id] = spec["password_hash"]
    return UserDirectory(users, hashes, demo=bool(raw.get("demo", False)))


_DIRECTORY = load_directory(_users_path())
# Dict dùng chung cho cả app: test thêm / sửa user tạm bằng ``monkeypatch.setitem(USERS, ...)``.
USERS: dict[str, AuthUser] = _DIRECTORY.users


# --------------------------------------------------------------------------- cấu hình


def auth_mode() -> AuthMode:
    """Giá trị cờ ``auth_mode``.

    Raises:
        AuthConfigError: giá trị ngoài ``AUTH_MODES`` (fail to, không lặng lẽ rơi về mock).
    """
    mode = str(flag("auth_mode")).strip().lower()
    if mode not in AUTH_MODES:
        raise AuthConfigError(f"AUTH_MODE={mode!r}: expected one of {AUTH_MODES}")
    return mode  # type: ignore[return-value]


@cache
def _ephemeral_secret() -> str:
    logger.warning("auth: AUTH_JWT_SECRET trống → dùng secret ngẫu nhiên của process này (token mất khi restart)")
    return secrets.token_urlsafe(MIN_SECRET_BYTES)


_ephemeral_lock = threading.Lock()


def _secret() -> str:
    if configured := str(flag("auth_jwt_secret")):
        return configured
    with _ephemeral_lock:  # 2 tab đăng nhập cùng lúc: cache không khoá nên mỗi bên sinh 1 khoá, token của bên đầu bị 401 (2026-12-27)
        return _ephemeral_secret()


def check_production_ready(app_env: str) -> None:
    """Gọi lúc khởi động: ở production, từ chối cấu hình auth không an toàn.

    Raises:
        AuthConfigError: production mà mode ``mock``, secret rỗng / ngắn hơn ``MIN_SECRET_BYTES``, hoặc file user demo.
    """
    mode = auth_mode()
    if app_env != "production":
        if mode == "mock":
            logger.warning("auth: AUTH_MODE=mock → ai gửi header X-Role / X-User cũng vào được (chỉ dùng local)")
        return
    if mode == "mock":
        raise AuthConfigError("AUTH_MODE=mock is forbidden when APP_ENV=production")
    if len(str(flag("auth_jwt_secret")).encode()) < MIN_SECRET_BYTES:
        raise AuthConfigError(f"AUTH_JWT_SECRET must be set (>= {MIN_SECRET_BYTES} bytes) when APP_ENV=production")
    if _DIRECTORY.demo:
        raise AuthConfigError("auth_users_file is the public demo file (demo: true): point AUTH_USERS_FILE at real users")


# --------------------------------------------------------------------------- đăng nhập + token

_failed: defaultdict[str, deque[float]] = defaultdict(deque)
_failed_lock = threading.Lock()


def _recent_failures(user_id: str, now: float) -> deque[float]:
    window = _failed[user_id]
    while window and now - window[0] > LOCKOUT_WINDOW_SECONDS:
        window.popleft()
    return window


def authenticate(user_id: str, password: str) -> AuthUser:
    """Kiểm user + mật khẩu.

    Raises:
        LoginLockedError: user này sai quá nhiều lần gần đây (kể cả khi lần này đúng).
        AuthError: sai user hoặc mật khẩu (một thông báo chung, không nói sai ô nào).
    """
    now = time.monotonic()
    with _failed_lock:
        if len(_recent_failures(user_id, now)) >= MAX_FAILED_LOGINS:
            raise LoginLockedError("Sai mật khẩu quá nhiều lần, thử lại sau vài phút")
    user = USERS.get(user_id)
    encoded = _DIRECTORY.password_hashes.get(user_id, _DUMMY_HASH)
    if verify_password(password, encoded) and user is not None:
        with _failed_lock:
            _failed.pop(user_id, None)
        return user
    with _failed_lock:
        _failed[user_id].append(now)
    raise AuthError("Sai tên đăng nhập hoặc mật khẩu")


def reset_login_failures() -> None:
    """Xoá bộ đếm sai mật khẩu (test)."""
    with _failed_lock:
        _failed.clear()


def token_ttl() -> timedelta:
    return timedelta(minutes=int(flag("auth_token_ttl_minutes")))


def issue_token(user: AuthUser, *, now: datetime | None = None) -> str:
    """JWT HS256 cho ``user``: ``sub`` = user_id, ``role``, ``iss``, ``iat``, ``exp`` (= now + ``auth_token_ttl_minutes``)."""
    issued = now or datetime.now(UTC)
    claims = {"sub": user.user_id, "role": user.role, "iss": JWT_ISSUER, "iat": issued, "exp": issued + token_ttl()}
    return jwt.encode(claims, _secret(), algorithm=JWT_ALGORITHM)


def bearer_headers(user_id: str) -> dict[str, str]:
    """``Authorization`` header cho user ``user_id`` (eval / script gọi app in-process, không qua màn đăng nhập)."""
    return {"Authorization": f"Bearer {issue_token(USERS[user_id])}"}


def user_from_token(token: str) -> AuthUser:
    """Giải mã + kiểm token, trả user hiện tại trong ``USERS``.

    Vai lấy từ file user (không tin claim ``role`` nếu đã đổi): role trong token khác → token cũ, từ chối.

    Raises:
        AuthError: token sai chữ ký / hết hạn / thiếu claim / user đã bị xoá / đổi vai.
    """
    try:
        claims = jwt.decode(
            token, _secret(), algorithms=[JWT_ALGORITHM], issuer=JWT_ISSUER, options={"require": ["sub", "exp", "iat"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Phiên đăng nhập đã hết hạn") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("Token không hợp lệ") from exc
    user = USERS.get(str(claims["sub"]))
    if user is None or user.role != claims.get("role"):
        raise AuthError("Token không còn hợp lệ cho user này")
    return user


def _main(argv: list[str]) -> int:
    if argv[1:] != ["hash"]:
        print("usage: python -m src.services.auth hash   (mật khẩu đọc từ stdin)", file=sys.stderr)
        return 2
    password = sys.stdin.readline().rstrip("\n")
    if not password:
        print("mật khẩu rỗng", file=sys.stderr)
        return 1
    print(hash_password(password))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
