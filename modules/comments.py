from datetime import datetime, timezone
from database.db import get_db_connection
from utils.security import sanitize_text


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def add_comment(post_id: int, user_id: int, content: str) -> tuple[bool, str, int | None]:
    """Adds a sanitized comment to a post and notifies the post owner."""
    clean_content = sanitize_text(content, max_length=1000)
    if not clean_content:
        return False, "Comment cannot be empty.", None

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username, is_blocked FROM users WHERE id = ?", (user_id,))
        actor = cursor.fetchone()
        if not actor or actor["is_blocked"] == 1:
            return False, "Blocked or invalid user cannot comment.", None

        cursor.execute("SELECT id, user_id FROM posts WHERE id = ?", (post_id,))
        post = cursor.fetchone()
        if not post:
            return False, "Post not found.", None

        now = _utc_now_str()
        cursor.execute(
            """
            INSERT INTO comments (post_id, user_id, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (post_id, user_id, clean_content, now),
        )
        comment_id = cursor.lastrowid

        cursor.execute(
            """
            INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
            VALUES (?, ?, 'COMMENT_ADDED', ?, 'LAN', ?)
            """,
            (user_id, actor["username"], f"Commented on post #{post_id}", now),
        )

        if post["user_id"] != user_id:
            preview = clean_content[:60] + ("..." if len(clean_content) > 60 else "")
            msg = f"💬 {actor['username']} commented on your post (#{post_id}): \"{preview}\""
            cursor.execute(
                """
                INSERT INTO notifications (user_id, actor_id, post_id, notif_type, message, is_read, created_at)
                VALUES (?, ?, ?, 'comment', ?, 0, ?)
                """,
                (post["user_id"], user_id, post_id, msg, now),
            )

    return True, "Comment added!", comment_id


def get_comments_for_post(post_id: int) -> list[dict]:
    """Retrieves all comments for a post in ascending chronological order."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT c.id, c.post_id, c.user_id, c.content, c.created_at,
                   u.username, u.full_name, u.role
            FROM comments c
            JOIN users u ON c.user_id = u.id
            WHERE c.post_id = ?
            ORDER BY c.created_at ASC, c.id ASC
            """,
            (post_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


def delete_comment(comment_id: int, requester_id: int, requester_role: str) -> tuple[bool, str]:
    """Deletes a comment if the requester is the comment author or an admin."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username, is_blocked FROM users WHERE id = ?", (requester_id,))
        requester = cursor.fetchone()
        if not requester or requester["is_blocked"] == 1:
            return False, "Blocked or invalid user cannot delete comments."

        cursor.execute("SELECT id, user_id, post_id FROM comments WHERE id = ?", (comment_id,))
        comment = cursor.fetchone()
        if not comment:
            return False, "Comment not found."

        if comment["user_id"] != requester_id and requester_role != "admin":
            return False, "Permission denied: You can only delete your own comments."

        cursor.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
        cursor.execute(
            """
            INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
            VALUES (?, ?, 'COMMENT_DELETED', ?, 'LAN', ?)
            """,
            (requester_id, requester["username"], f"Deleted comment #{comment_id}", _utc_now_str()),
        )

    return True, "Comment deleted."


def get_comment_count(post_id: int) -> int:
    """Returns total number of comments on a post."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) AS cnt FROM comments WHERE post_id = ?", (post_id,))
        return int(cursor.fetchone()["cnt"])