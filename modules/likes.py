from datetime import datetime, timezone
import sqlite3
from database.db import get_db_connection


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def toggle_like(post_id: int, user_id: int) -> tuple[bool, str, bool]:
    """
    Toggles like status for a user on a post.
    Returns (success, message, is_now_liked).
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username, is_blocked FROM users WHERE id = ?", (user_id,))
        actor = cursor.fetchone()
        if not actor or actor["is_blocked"] == 1:
            return False, "Blocked or invalid user cannot like posts.", False

        cursor.execute("SELECT id, user_id FROM posts WHERE id = ?", (post_id,))
        post = cursor.fetchone()
        if not post:
            return False, "Post not found.", False

        cursor.execute(
            "SELECT id FROM likes WHERE post_id = ? AND user_id = ?",
            (post_id, user_id),
        )
        existing = cursor.fetchone()
        now = _utc_now_str()

        if existing:
            cursor.execute("DELETE FROM likes WHERE id = ?", (existing["id"],))
            return True, "Post unliked.", False
        else:
            try:
                cursor.execute(
                    "INSERT INTO likes (post_id, user_id, created_at) VALUES (?, ?, ?)",
                    (post_id, user_id, now),
                )
            except sqlite3.IntegrityError:
                return True, "Already liked.", True

            # Notify post owner if someone else liked their post
            if post["user_id"] != user_id:
                msg = f"👍 {actor['username']} liked your post (#{post_id})."
                cursor.execute(
                    """
                    INSERT INTO notifications (user_id, actor_id, post_id, notif_type, message, is_read, created_at)
                    VALUES (?, ?, ?, 'like', ?, 0, ?)
                    """,
                    (post["user_id"], user_id, post_id, msg, now),
                )
            return True, "Post liked!", True


def has_user_liked(post_id: int, user_id: int) -> bool:
    """Checks whether a specific user has liked a given post."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT 1 FROM likes WHERE post_id = ? AND user_id = ?",
            (post_id, user_id),
        )
        return cursor.fetchone() is not None


def get_post_likes(post_id: int) -> list[str]:
    """Returns a list of usernames who liked the post."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT u.username
            FROM likes l
            JOIN users u ON l.user_id = u.id
            WHERE l.post_id = ?
            ORDER BY l.created_at ASC
            """,
            (post_id,),
        )
        return [row["username"] for row in cursor.fetchall()]


def get_like_count(post_id: int) -> int:
    """Returns total number of likes for a post."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) AS cnt FROM likes WHERE post_id = ?", (post_id,))
        return int(cursor.fetchone()["cnt"])