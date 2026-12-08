from datetime import datetime, timezone
from database.db import get_db_connection


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def create_notification(
    user_id: int,
    actor_id: int | None,
    notif_type: str,
    message: str,
    post_id: int | None = None,
) -> None:
    """Creates a notification entry for a single recipient."""
    valid_types = {"like", "comment", "announcement", "admin"}
    safe_type = notif_type if notif_type in valid_types else "admin"

    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO notifications (user_id, actor_id, post_id, notif_type, message, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (user_id, actor_id, post_id, safe_type, message[:300], _utc_now_str()),
        )


def broadcast_announcement(
    actor_id: int,
    actor_username: str,
    message: str,
    post_id: int | None = None,
) -> None:
    """Sends an announcement notification to all active non-blocked LAN users."""
    now = _utc_now_str()
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE id != ? AND is_blocked = 0", (actor_id,))
        for row in cursor.fetchall():
            cursor.execute(
                """
                INSERT INTO notifications (user_id, actor_id, post_id, notif_type, message, is_read, created_at)
                VALUES (?, ?, ?, 'announcement', ?, 0, ?)
                """,
                (row["id"], actor_id, post_id, f"📢 [{actor_username}] {message[:250]}", now),
            )


def get_user_notifications(user_id: int, limit: int = 30) -> list[dict]:
    """Fetches recent notifications for a user (unread first, then newest)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT n.id, n.user_id, n.actor_id, n.post_id, n.notif_type,
                   n.message, n.is_read, n.created_at,
                   u.username AS actor_username
            FROM notifications n
            LEFT JOIN users u ON n.actor_id = u.id
            WHERE n.user_id = ?
            ORDER BY n.is_read ASC, n.created_at DESC, n.id DESC
            LIMIT ?
            """,
            (user_id, limit),
        )
        return [dict(row) for row in cursor.fetchall()]


def get_unread_count(user_id: int) -> int:
    """Returns unread notification count for badge display."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = ? AND is_read = 0",
            (user_id,),
        )
        return int(cursor.fetchone()["cnt"])


def mark_notification_read(notification_id: int, user_id: int) -> bool:
    """Marks a single notification as read if it belongs to user_id."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
            (notification_id, user_id),
        )
        return cursor.rowcount > 0


def mark_all_notifications_read(user_id: int) -> bool:
    """Marks all unread notifications for a user as read."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
            (user_id,),
        )
        return cursor.rowcount > 0