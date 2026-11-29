"""Shared-password login for a deployment that is reachable from the internet.

With ``APP_PASSWORD`` unset (local use) the API is open. With it set, every request needs
a signed token obtained from ``/api/auth/login``: normally in the ``Authorization`` header,
or as ``?access_token=`` on GET requests, because report links, file downloads and
``EventSource`` streams cannot send headers. Changing the password signs everyone out.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import threading
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

TOKEN_TTL_SECONDS = 7 * 24 * 3600
MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 300

PUBLIC_PATHS = frozenset({"/", "/favicon.ico", "/api/health", "/api/auth/status", "/api/auth/login"})

router = APIRouter()
_failures: dict[str, list[float]] = {}
_lock = threading.Lock()


def _password() -> str:
    return os.getenv("APP_PASSWORD") or ""


def check_configuration() -> None:
    """Refuse to start an internet-facing deployment that has no password."""
    if os.getenv("REQUIRE_AUTH") == "1" and not _password():
        raise RuntimeError("REQUIRE_AUTH=1 but APP_PASSWORD is not set; refusing to start without a login")


def _sign(expires: str) -> str:
    key = hashlib.sha256(b"cc-auth:" + _password().encode()).digest()
    return hmac.new(key, expires.encode(), hashlib.sha256).hexdigest()


def create_token(now: float | None = None) -> str:
    expires = str(int((time.time() if now is None else now) + TOKEN_TTL_SECONDS))
    return f"{expires}.{_sign(expires)}"


def valid_token(token: str) -> bool:
    expires, _, signature = token.partition(".")
    if not (expires.isascii() and expires.isdigit()) or int(expires) < time.time():
        return False
    return hmac.compare_digest(signature.encode(), _sign(expires).encode())


def _request_token(request: Request) -> str:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and value:
        return value.strip()
    return request.query_params.get("access_token", "") if request.method == "GET" else ""


def authenticated(request: Request) -> bool:
    return not _password() or valid_token(_request_token(request))


async def require_login(request: Request, call_next):
    """HTTP middleware: everything outside ``PUBLIC_PATHS`` needs a valid token."""
    if request.method == "OPTIONS" or request.url.path in PUBLIC_PATHS or authenticated(request):
        return await call_next(request)
    return JSONResponse({"detail": "Sign in required"}, status_code=401)


class LoginBody(BaseModel):
    password: str


@router.get("/status")
def status(request: Request):
    return {"required": bool(_password()), "authenticated": authenticated(request)}


@router.post("/login")
def login(body: LoginBody, request: Request):
    if not _password():
        return {"token": None}
    client = request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")
    now = time.time()
    with _lock:
        recent = [t for t in _failures.get(client, []) if now - t < FAILURE_WINDOW_SECONDS]
        _failures[client] = recent
        if len(recent) >= MAX_FAILURES:
            raise HTTPException(429, "Too many wrong passwords. Try again in a few minutes.")
    if not hmac.compare_digest(body.password.encode(), _password().encode()):
        with _lock:
            _failures.setdefault(client, []).append(now)
        time.sleep(0.5)
        raise HTTPException(401, "Wrong password")
    return {"token": create_token(now)}
