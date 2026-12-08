from datetime import datetime, timezone
import pandas as pd
from database.db import get_db_connection
from modules.posts import delete_post
from modules.users import ONLINE_TIMEOUT_SECONDS, get_online_users, get_online_users_count


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _verify_admin(cursor, admin_id: int) -> dict | None:
    cursor.execute(
        "SELECT id, username, role, is_blocked FROM users WHERE id = ?",
        (admin_id,),
    )
    row = cursor.fetchone()
    if not row or row["role"] != "admin" or row["is_blocked"] == 1:
        return None
    return dict(row)


def get_system_stats(timeout_seconds: int = ONLINE_TIMEOUT_SECONDS) -> dict:
    """Fetches high-level platform metrics for the Admin Dashboard."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        total_users = cursor.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        blocked_users = cursor.execute("SELECT COUNT(*) FROM users WHERE is_blocked = 1").fetchone()[0]
        total_posts = cursor.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
        total_comments = cursor.execute("SELECT COUNT(*) FROM comments").fetchone()[0]
        total_likes = cursor.execute("SELECT COUNT(*) FROM likes").fetchone()[0]

    online_count = get_online_users_count(timeout_seconds=timeout_seconds)
    return {
        "total_users": int(total_users),
        "online_users": int(online_count),
        "blocked_users": int(blocked_users),
        "total_posts": int(total_posts),
        "total_comments": int(total_comments),
        "total_likes": int(total_likes),
    }


def get_all_users_df() -> pd.DataFrame:
    """Returns a Pandas DataFrame of all registered users and their online status."""
    online_ids = {u["id"] for u in get_online_users()}
    with get_db_connection() as conn:
        df = pd.read_sql_query(
            """
            SELECT id AS ID, username AS Username, full_name AS FullName,
                   role AS Role, is_blocked AS IsBlocked,
                   created_at AS JoinedUTC, last_seen AS LastSeenUTC
            FROM users
            ORDER BY id ASC
            """,
            conn,
        )
    if not df.empty:
        df["Status"] = df["ID"].apply(lambda uid: "🟢 Online" if uid in online_ids else "⚪ Offline")
        df["AccountState"] = df["IsBlocked"].apply(lambda b: "🚫 Blocked" if b == 1 else "✅ Active")
    return df


def set_user_block_status(admin_id: int, target_user_id: int, block: bool) -> tuple[bool, str]:
    """Blocks or unblocks a user account and terminates active sessions when blocking."""
    if admin_id == target_user_id:
        return False, "You cannot block your own administrator account."

    with get_db_connection() as conn:
        cursor = conn.cursor()
        admin = _verify_admin(cursor, admin_id)
        if not admin:
            return False, "Unauthorized: Administrator privileges required."

        cursor.execute("SELECT id, username, role FROM users WHERE id = ?", (target_user_id,))
        target = cursor.fetchone()
        if not target:
            return False, "Target user not found."

        new_val = 1 if block else 0
        now = _utc_now_str()
        cursor.execute("UPDATE users SET is_blocked = ? WHERE id = ?", (new_val, target_user_id))

        if block:
            cursor.execute("UPDATE user_sessions SET is_active = 0 WHERE user_id = ?", (target_user_id,))
            action_code = "USER_BLOCKED"
            detail_msg = f"Admin {admin['username']} blocked user '{target['username']}'"
        else:
            action_code = "USER_UNBLOCKED"
            detail_msg = f"Admin {admin['username']} unblocked user '{target['username']}'"
            cursor.execute(
                """
                INSERT INTO notifications (user_id, actor_id, post_id, notif_type, message, is_read, created_at)
                VALUES (?, ?, NULL, 'admin', ?, 0, ?)
                """,
                (target_user_id, admin_id, f"✅ Your account was unblocked by Admin {admin['username']}.", now),
            )

        cursor.execute(
            """
            INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
            VALUES (?, ?, ?, ?, 'LAN', ?)
            """,
            (admin_id, admin["username"], action_code, detail_msg, now),
        )

    return True, detail_msg


def change_user_role(admin_id: int, target_user_id: int, new_role: str) -> tuple[bool, str]:
    """Promotes or demotes a user between 'user' and 'admin' roles."""
    if new_role not in ("user", "admin"):
        return False, "Invalid role specified."
    if admin_id == target_user_id and new_role != "admin":
        return False, "You cannot remove your own admin privileges."

    with get_db_connection() as conn:
        cursor = conn.cursor()
        admin = _verify_admin(cursor, admin_id)
        if not admin:
            return False, "Unauthorized: Administrator privileges required."

        cursor.execute("SELECT username FROM users WHERE id = ?", (target_user_id,))
        target = cursor.fetchone()
        if not target:
            return False, "Target user not found."

        now = _utc_now_str()
        cursor.execute("UPDATE users SET role = ? WHERE id = ?", (new_role, target_user_id))
        cursor.execute(
            """
            INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
            VALUES (?, ?, 'ROLE_CHANGED', ?, 'LAN', ?)
            """,
            (
                admin_id,
                admin["username"],
                f"Changed role of '{target['username']}' to '{new_role}'",
                now,
            ),
        )
        cursor.execute(
            """
            INSERT INTO notifications (user_id, actor_id, post_id, notif_type, message, is_read, created_at)
            VALUES (?, ?, NULL, 'admin', ?, 0, ?)
            """,
            (
                target_user_id,
                admin_id,
                f"🛡️ Admin {admin['username']} updated your role to {new_role.upper()}.",
                now,
            ),
        )

    return True, f"Updated {target['username']}'s role to {new_role}."


def admin_delete_post(admin_id: int, post_id: int, reason: str = "Policy violation") -> tuple[bool, str]:
    """Allows an admin to remove any inappropriate post."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        admin = _verify_admin(cursor, admin_id)
        if not admin:
            return False, "Unauthorized: Administrator privileges required."

    ok, msg = delete_post(post_id=post_id, requester_id=admin_id, requester_role="admin")
    if ok:
        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
                VALUES (?, ?, 'ADMIN_MODERATION', ?, 'LAN', ?)
                """,
                (admin_id, admin["username"], f"Removed post #{post_id} (Reason: {reason[:120]})", _utc_now_str()),
            )
    return ok, msg


def get_activity_logs_df(limit: int = 200) -> pd.DataFrame:
    """Returns recent application activity logs as a Pandas DataFrame."""
    with get_db_connection() as conn:
        return pd.read_sql_query(
            """
            SELECT id AS LogID, created_at AS TimestampUTC, username AS Username,
                   action AS Action, details AS Details, ip_address AS IPAddress
            FROM activity_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            conn,
            params=(limit,),
        )


def get_all_posts_df() -> pd.DataFrame:
    """Returns all posts with engagement metrics as a Pandas DataFrame for moderation."""
    with get_db_connection() as conn:
        return pd.read_sql_query(
            """
            SELECT p.id AS PostID, u.username AS Author, p.category AS Category,
                   SUBSTR(p.content, 1, 90) AS Preview,
                   (SELECT COUNT(*) FROM likes l WHERE l.post_id = p.id) AS Likes,
                   (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS Comments,
                   p.created_at AS CreatedUTC
            FROM posts p
            JOIN users u ON p.user_id = u.id
            ORDER BY p.id DESC
            """,
            conn,
        )