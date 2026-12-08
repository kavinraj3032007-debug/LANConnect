from datetime import datetime, timedelta, timezone
from database.db import get_db_connection

ONLINE_TIMEOUT_SECONDS = 120  # Mark offline after 2 minutes of inactivity


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_str() -> str:
    return _utc_now().strftime("%Y-%m-%d %H:%M:%S")


def update_heartbeat(session_token: str, user_id: int) -> None:
    """Updates last_seen timestamp for both user_sessions and users tables."""
    if not session_token or not user_id:
        return
    now = _utc_now_str()
    with get_db_connection() as conn:
        conn.execute(
            "UPDATE user_sessions SET last_seen = ? WHERE session_token = ? AND is_active = 1",
            (now, session_token),
        )
        conn.execute(
            "UPDATE users SET last_seen = ? WHERE id = ?",
            (now, user_id),
        )


def get_online_users(timeout_seconds: int = ONLINE_TIMEOUT_SECONDS) -> list[dict]:
    """
    Returns distinct currently active users whose heartbeat is within timeout_seconds.
    Avoids counting multiple sessions/tabs from the same user twice.
    """
    cutoff = (_utc_now() - timedelta(seconds=timeout_seconds)).strftime("%Y-%m-%d %H:%M:%S")
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT DISTINCT u.id, u.username, u.full_name, u.role, u.last_seen
            FROM users u
            JOIN user_sessions s ON s.user_id = u.id
            WHERE s.is_active = 1
              AND s.last_seen >= ?
              AND u.is_blocked = 0
            ORDER BY u.full_name ASC
            """,
            (cutoff,),
        )
        return [dict(row) for row in cursor.fetchall()]


def get_online_users_count(timeout_seconds: int = ONLINE_TIMEOUT_SECONDS) -> int:
    """Returns count of distinct active online users."""
    return len(get_online_users(timeout_seconds=timeout_seconds))


def is_user_online(user_id: int, timeout_seconds: int = ONLINE_TIMEOUT_SECONDS) -> bool:
    """Checks if a specific user is currently online."""
    cutoff = (_utc_now() - timedelta(seconds=timeout_seconds)).strftime("%Y-%m-%d %H:%M:%S")
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT 1
            FROM user_sessions s
            JOIN users u ON s.user_id = u.id
            WHERE s.user_id = ?
              AND s.is_active = 1
              AND s.last_seen >= ?
              AND u.is_blocked = 0
            LIMIT 1
            """,
            (user_id, cutoff),
        )
        return cursor.fetchone() is not None


def get_all_users_status(timeout_seconds: int = ONLINE_TIMEOUT_SECONDS) -> list[dict]:
    """Returns all registered users with their live online/offline status."""
    online_ids = {u["id"] for u in get_online_users(timeout_seconds=timeout_seconds)}
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, username, full_name, role, bio, is_blocked, created_at, last_seen
            FROM users
            ORDER BY full_name ASC
            """
        )
        users = []
        for row in cursor.fetchall():
            item = dict(row)
            item["is_online"] = item["id"] in online_ids
            users.append(item)
        return users