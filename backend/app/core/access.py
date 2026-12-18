"""Shared access rules: who may see or change what (docs/ARCHITECTURE.md §4 "Access").

Features keep their own visibility SQL (it is part of each query), but build it from
these pieces, so "friend" and "owner" mean the same everywhere:

- Friends are the rows of `friendships` (stored in both directions, created only when
  a friend request is accepted). `friend_ids_sql()` is the subquery to use in SQL.
- Changing or deleting something is for its owner only: `require_owner()` → 403.
  Something the viewer may not even see is a 404 (`require_found()`), so private
  things never confirm that they exist.

backend/tests/test_access.py checks every route against these rules.
"""
from typing import Any, Dict, List, Optional, TypeVar

from fastapi import HTTPException, status

from .db import Connection

T = TypeVar("T")


def friend_ids_sql(viewer_param: str = ":viewer") -> str:
    """SQL subquery of the viewer's friend ids, e.g. `c.user_id IN {friend_ids_sql()}`.
    `viewer_param` is the placeholder for the viewer id (":viewer" or "?")."""
    return f"(SELECT friend_id FROM friendships WHERE user_id = {viewer_param})"


def friend_ids(conn: Connection, user_id: str) -> List[str]:
    rows = conn.execute("SELECT friend_id FROM friendships WHERE user_id = ?", (user_id,))
    return [r["friend_id"] for r in rows]


def are_friends(conn: Connection, a: str, b: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM friendships WHERE user_id = ? AND friend_id = ?", (a, b)
    ).fetchone() is not None


def require_found(obj: Optional[T], detail: str) -> T:
    """404 with `detail` when obj is None (missing, or not visible to the viewer)."""
    if obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    return obj


def require_owner(owner_id: Optional[str], user: Dict[str, Any], detail: str) -> None:
    """403 with `detail` unless `user` is the owner."""
    if owner_id is None or owner_id != user["id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
