from datetime import datetime, timezone
from pathlib import Path
from database.db import get_db_connection
from utils.helpers import BASE_DIR, POST_CATEGORIES
from utils.security import sanitize_text


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def create_post(
    user_id: int,
    category: str,
    content: str,
    image_path: str | None = None,
) -> tuple[bool, str, int | None]:
    """Creates a new text or image post and logs the event."""
    clean_content = sanitize_text(content, max_length=3000)
    if not clean_content and not image_path:
        return False, "Post cannot be empty. Add text or upload an image.", None

    safe_category = category if category in POST_CATEGORIES else "General"
    now = _utc_now_str()

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT username, is_blocked FROM users WHERE id = ?",
            (user_id,),
        )
        user_row = cursor.fetchone()
        if not user_row:
            return False, "User account not found.", None
        if user_row["is_blocked"] == 1:
            return False, "Blocked users cannot create posts.", None

        cursor.execute(
            """
            INSERT INTO posts (user_id, category, content, image_path, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, NULL)
            """,
            (user_id, safe_category, clean_content, image_path, now),
        )
        post_id = cursor.lastrowid

        cursor.execute(
            """
            INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
            VALUES (?, ?, 'POST_CREATED', ?, 'LAN', ?)
            """,
            (user_id, user_row["username"], f"Created post #{post_id} in [{safe_category}]", now),
        )

        # If category is Announcement, notify all other active users
        if safe_category == "Announcement":
            cursor.execute("SELECT id FROM users WHERE id != ? AND is_blocked = 0", (user_id,))
            recipients = cursor.fetchall()
            msg = f"📢 {user_row['username']} posted an announcement: {clean_content[:70]}..."
            for rec in recipients:
                cursor.execute(
                    """
                    INSERT INTO notifications (user_id, actor_id, post_id, notif_type, message, is_read, created_at)
                    VALUES (?, ?, ?, 'announcement', ?, 0, ?)
                    """,
                    (rec["id"], user_id, post_id, msg, now),
                )

    return True, "Post published successfully!", post_id


def get_posts(
    category_filter: str = "All",
    author_id: int | None = None,
    search_query: str = "",
    limit: int = 50,
) -> list[dict]:
    """Fetches posts in descending chronological order with author info, like count, and comment count."""
    conditions = []
    params: list = []

    if category_filter and category_filter != "All":
        conditions.append("p.category = ?")
        params.append(category_filter)

    if author_id is not None:
        conditions.append("p.user_id = ?")
        params.append(author_id)

    if search_query and search_query.strip():
        conditions.append("(p.content LIKE ? OR u.username LIKE ? OR u.full_name LIKE ?)")
        like_term = f"%{search_query.strip()}%"
        params.extend([like_term, like_term, like_term])

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(limit)

    query = f"""
        SELECT
            p.id,
            p.user_id,
            p.category,
            p.content,
            p.image_path,
            p.created_at,
            p.updated_at,
            u.username,
            u.full_name,
            u.role AS author_role,
            (SELECT COUNT(*) FROM likes l WHERE l.post_id = p.id) AS like_count,
            (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
        FROM posts p
        JOIN users u ON p.user_id = u.id
        {where_clause}
        ORDER BY p.created_at DESC, p.id DESC
        LIMIT ?
    """

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, tuple(params))
        return [dict(row) for row in cursor.fetchall()]


def get_post_by_id(post_id: int) -> dict | None:
    """Retrieves a single post by ID."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT p.*, u.username, u.full_name
            FROM posts p
            JOIN users u ON p.user_id = u.id
            WHERE p.id = ?
            """,
            (post_id,),
        )
        row = cursor.fetchone()
        return dict(row) if row else None


def edit_post(
    post_id: int,
    editor_id: int,
    editor_role: str,
    category: str,
    content: str,
) -> tuple[bool, str]:
    """Updates an existing post ONLY if requester is the owner or an admin."""
    clean_content = sanitize_text(content, max_length=3000)
    safe_category = category if category in POST_CATEGORIES else "General"

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT is_blocked, username FROM users WHERE id = ?", (editor_id,))
        editor = cursor.fetchone()
        if not editor or editor["is_blocked"] == 1:
            return False, "Access denied: Your account is blocked or invalid."

        cursor.execute("SELECT user_id, image_path FROM posts WHERE id = ?", (post_id,))
        post = cursor.fetchone()
        if not post:
            return False, "Post not found."

        if post["user_id"] != editor_id and editor_role != "admin":
            return False, "Permission denied: You can only edit your own posts."

        if not clean_content and not post["image_path"]:
            return False, "Post content cannot be empty."

        now = _utc_now_str()
        cursor.execute(
            """
            UPDATE posts
            SET category = ?, content = ?, updated_at = ?
            WHERE id = ?
            """,
            (safe_category, clean_content, now, post_id),
        )
        cursor.execute(
            """
            INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
            VALUES (?, ?, 'POST_EDITED', ?, 'LAN', ?)
            """,
            (editor_id, editor["username"], f"Edited post #{post_id}", now),
        )

    return True, "Post updated successfully."


def delete_post(
    post_id: int,
    requester_id: int,
    requester_role: str,
) -> tuple[bool, str]:
    """
    Deletes a post and its associated likes, comments, notifications, and uploaded image
    ONLY if requester is the owner or an admin.
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT is_blocked, username FROM users WHERE id = ?", (requester_id,))
        requester = cursor.fetchone()
        if not requester or requester["is_blocked"] == 1:
            return False, "Access denied: Your account is blocked or invalid."

        cursor.execute("SELECT user_id, image_path FROM posts WHERE id = ?", (post_id,))
        post = cursor.fetchone()
        if not post:
            return False, "Post not found."

        if post["user_id"] != requester_id and requester_role != "admin":
            return False, "Permission denied: You can only delete your own posts."

        image_rel_path = post["image_path"]
        now = _utc_now_str()

        # Cascading delete handles likes, comments, and post-linked notifications
        cursor.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        cursor.execute(
            """
            INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
            VALUES (?, ?, 'POST_DELETED', ?, 'LAN', ?)
            """,
            (requester_id, requester["username"], f"Deleted post #{post_id}", now),
        )

        # Notify original author if deleted by an admin
        if post["user_id"] != requester_id and requester_role == "admin":
            cursor.execute(
                """
                INSERT INTO notifications (user_id, actor_id, post_id, notif_type, message, is_read, created_at)
                VALUES (?, ?, NULL, 'admin', ?, 0, ?)
                """,
                (
                    post["user_id"],
                    requester_id,
                    f"🛡️ Admin {requester['username']} removed your post (#{post_id}).",
                    now,
                ),
            )

    # Clean up image file from disk after DB commit
    if image_rel_path:
        img_file = BASE_DIR / Path(image_rel_path)
        if img_file.exists() and img_file.is_file():
            try:
                img_file.unlink()
            except OSError:
                pass

    return True, "Post deleted successfully."