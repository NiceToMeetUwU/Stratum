"""Supabase Storage client (only the backend talks to it).

Uses the Storage REST API with the project's service key (config.supabase_url(),
config.supabase_service_key()); the browser never gets that key, only short-lived
signed links. Standard library only (urllib), so no extra runtime dependency.

    upload(bucket, path, data, content_type)   -> None
    signed_url(bucket, path, expires_s)        -> "https://…/storage/v1/object/sign/…?token=…"
    public_url(bucket, path)                   -> "https://…/storage/v1/object/public/…" (no request)
    signed_urls(bucket, paths, expires_s)      -> {path: url}  (one request for many objects)
    delete(bucket, paths)                      -> None

Every failure raises StorageError (StorageNotConfigured when the settings are
missing). Tests replace these functions with an in-memory fake.
"""
import json
import urllib.error
import urllib.request
from typing import Any, Dict, Iterable, Optional
from urllib.parse import quote

from . import config

TIMEOUT_S = 15


class StorageError(RuntimeError):
    """Supabase Storage could not complete a request."""


class StorageNotConfigured(StorageError):
    """SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set."""


def configured() -> bool:
    return bool(config.supabase_url() and config.supabase_service_key())


def _object_url(bucket: str, path: str, kind: str = "object") -> str:
    return f"{config.supabase_url()}/storage/v1/{kind}/{quote(bucket)}/{quote(path)}"


def _request(method: str, url: str, body: Optional[bytes] = None,
             headers: Optional[Dict[str, str]] = None) -> Any:
    if not configured():
        raise StorageNotConfigured("Supabase Storage is not configured (SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)")
    key = config.supabase_service_key()
    all_headers = {"Authorization": f"Bearer {key}", "apikey": key, **(headers or {})}
    req = urllib.request.Request(url, data=body, method=method, headers=all_headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:
            raw = res.read()
    except urllib.error.HTTPError as exc:
        # The response body may echo the request; never include the key in messages.
        raise StorageError(f"Storage {method} failed with HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise StorageError(f"Storage {method} failed: {exc.__class__.__name__}") from None
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def upload(bucket: str, path: str, data: bytes, content_type: str) -> None:
    """Store `data` at bucket/path. Never overwrites an existing object."""
    _request("POST", _object_url(bucket, path), body=data,
             headers={"Content-Type": content_type, "x-upsert": "false"})


def signed_url(bucket: str, path: str, expires_s: int) -> str:
    """A link to bucket/path that works without credentials for `expires_s` seconds."""
    res = _request("POST", _object_url(bucket, path, kind="object/sign"),
                   body=json.dumps({"expiresIn": int(expires_s)}).encode("utf-8"),
                   headers={"Content-Type": "application/json"})
    signed = (res or {}).get("signedURL") or (res or {}).get("signedUrl")
    if not signed:
        raise StorageError("Storage did not return a signed URL")
    if signed.startswith("http"):
        return signed
    return f"{config.supabase_url()}/storage/v1{signed if signed.startswith('/') else '/' + signed}"


def public_url(bucket: str, path: str) -> str:
    """The permanent link to bucket/path in a public bucket (built locally, no request)."""
    return _object_url(bucket, path, kind="object/public")


def signed_urls(bucket: str, paths: Iterable[str], expires_s: int) -> Dict[str, str]:
    """Signed links for many objects in one request: {path: url}. Paths Storage could not
    sign (e.g. missing objects) are left out."""
    wanted = list(dict.fromkeys(paths))
    if not wanted:
        return {}
    res = _request("POST", f"{config.supabase_url()}/storage/v1/object/sign/{quote(bucket)}",
                   body=json.dumps({"expiresIn": int(expires_s), "paths": wanted}).encode("utf-8"),
                   headers={"Content-Type": "application/json"})
    out: Dict[str, str] = {}
    for item in res if isinstance(res, list) else []:
        signed = item.get("signedURL") or item.get("signedUrl")
        path = item.get("path")
        if not signed or not path or item.get("error"):
            continue
        out[path] = signed if signed.startswith("http") else (
            f"{config.supabase_url()}/storage/v1{signed if signed.startswith('/') else '/' + signed}")
    return out


def delete(bucket: str, paths: Iterable[str]) -> None:
    """Remove objects (missing ones are ignored by Storage)."""
    prefixes = list(paths)
    if not prefixes:
        return
    _request("DELETE", f"{config.supabase_url()}/storage/v1/object/{quote(bucket)}",
             body=json.dumps({"prefixes": prefixes}).encode("utf-8"),
             headers={"Content-Type": "application/json"})
