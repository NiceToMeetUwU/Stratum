"""Supabase Auth client (only the backend talks to it; docs/ARCHITECTURE.md "Authentication").

Calls Supabase Auth's REST API (GoTrue) with the project's secret key
(config.supabase_url(), config.supabase_service_key()). Standard library only.

    sign_up(email, password, display_name, redirect_to) -> AuthResult
    sign_in(email, password)                            -> AuthResult
    user_for_access_token(access_token)                 -> AuthUser

Failures raise AuthError with a short `code` the router maps to HTTP statuses:
"not_configured", "invalid_credentials", "email_not_confirmed", "user_exists",
"weak_password", "invalid_email", "rate_limited", "invalid_token", "unavailable".
Passwords and tokens are never logged or put into error messages.
Tests replace sign_up / sign_in / user_for_access_token with fakes.
"""
import json
import urllib.error
import urllib.request
from typing import Any, Dict, NamedTuple, Optional
from urllib.parse import urlencode

from . import config

TIMEOUT_S = 15


class AuthError(RuntimeError):
    def __init__(self, code: str, status: Optional[int] = None):
        super().__init__(code if status is None else f"{code} (HTTP {status})")
        self.code = code
        self.status = status


class AuthUser(NamedTuple):
    id: str                 # auth.users uuid
    email: str
    display_name: Optional[str]  # from user_metadata at signup


class AuthResult(NamedTuple):
    user: AuthUser
    has_session: bool       # False: Supabase waits for the email confirmation


def configured() -> bool:
    return bool(config.supabase_url() and config.supabase_service_key())


def _user(data: Dict[str, Any]) -> AuthUser:
    meta = data.get("user_metadata") or {}
    name = meta.get("display_name")
    return AuthUser(str(data["id"]), str(data.get("email") or ""),
                    name.strip() if isinstance(name, str) and name.strip() else None)


# GoTrue error codes (error_code / error / msg) -> our codes.
_CODES = {
    "invalid_credentials": "invalid_credentials",
    "invalid_grant": "invalid_credentials",
    "email_not_confirmed": "email_not_confirmed",
    "user_already_exists": "user_exists",
    "email_exists": "user_exists",
    "weak_password": "weak_password",
    "email_address_invalid": "invalid_email",
    "validation_failed": "invalid_email",
    "over_request_rate_limit": "rate_limited",
    "over_email_send_rate_limit": "rate_limited",
    "bad_jwt": "invalid_token",
    "session_not_found": "invalid_token",
    "user_not_found": "invalid_token",
}


def _error_code(status: int, body: bytes) -> str:
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = {}
    raw = str(data.get("error_code") or data.get("error") or "")
    if raw in _CODES:
        code = _CODES[raw]
        # Older GoTrue says invalid_grant for an unconfirmed email too.
        if code == "invalid_credentials" and "confirm" in str(data.get("error_description") or data.get("msg") or "").lower():
            return "email_not_confirmed"
        return code
    if status == 429:
        return "rate_limited"
    if status in (401, 403):
        return "invalid_token"
    return "unavailable"


def _request(method: str, path: str, body: Optional[Dict[str, Any]] = None,
             bearer: Optional[str] = None, query: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    if not configured():
        raise AuthError("not_configured")
    key = config.supabase_service_key()
    url = f"{config.supabase_url()}/auth/v1{path}"
    if query:
        url += "?" + urlencode(query)
    headers = {"apikey": key, "Authorization": f"Bearer {bearer or key}"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:
            raw = res.read()
    except urllib.error.HTTPError as exc:
        raise AuthError(_error_code(exc.code, exc.read()), exc.code) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise AuthError("unavailable") from None
    try:
        return json.loads(raw or b"{}")
    except ValueError:
        raise AuthError("unavailable") from None


def sign_up(email: str, password: str, display_name: str, redirect_to: Optional[str] = None) -> AuthResult:
    """Create a Supabase account. has_session=False: a confirmation mail was sent."""
    res = _request("POST", "/signup",
                   body={"email": email, "password": password, "data": {"display_name": display_name}},
                   query={"redirect_to": redirect_to} if redirect_to else None)
    if res.get("access_token") and res.get("user"):
        return AuthResult(_user(res["user"]), True)
    if res.get("id"):
        # With "Confirm email" on, Supabase answers an already registered email with a
        # look-alike user (no identities, no mail) so emails cannot be enumerated. We keep
        # that: the caller gets the same "check your email" answer either way.
        return AuthResult(_user(res), False)
    raise AuthError("unavailable")


def sign_in(email: str, password: str) -> AuthResult:
    res = _request("POST", "/token", body={"email": email, "password": password},
                   query={"grant_type": "password"})
    if not res.get("user"):
        raise AuthError("unavailable")
    return AuthResult(_user(res["user"]), True)


def user_for_access_token(access_token: str) -> AuthUser:
    """The account behind a Supabase access token (e.g. from the confirmation link)."""
    res = _request("GET", "/user", bearer=access_token)
    if not res.get("id"):
        raise AuthError("invalid_token")
    return _user(res)
