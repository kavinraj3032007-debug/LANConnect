from datetime import datetime, timezone
import sqlite3
from database.db import get_db_connection
from utils.security import (
    generate_session_token,
    hash_password,
    sanitize_text,
    validate_password,
    validate_username,
    verify_password,
)


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def log_activity(
    user_id: int | None,
    username: str,
    action: str,
    details: str = "",
    ip_address: str = "Unknown",
) -> None:
    """Records an auditable security or user event in activity_logs."""
    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, username, action, details[:500], ip_address, _utc_now_str()),
        )


def register_user(
    username: str,
    full_name: str,
    password: str,
    bio: str = "",
    ip_address: str = "Unknown",
) -> tuple[bool, str]:
    """Registers a new LAN user after strict input validation and bcrypt hashing."""
    username = username.strip()
    valid_u, msg_u = validate_username(username)
    if not valid_u:
        return False, msg_u

    clean_name = sanitize_text(full_name, max_length=60)
    if len(clean_name) < 2:
        return False, "Full name must be at least 2 characters."

    valid_p, msg_p = validate_password(password)
    if not valid_p:
        return False, msg_p

    clean_bio = sanitize_text(bio, max_length=250)
    pw_hash = hash_password(password)
    now = _utc_now_str()

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM users WHERE username = ? COLLATE NOCASE", (username,))
            if cursor.fetchone():
                return False, "Username already exists. Please choose another."

            cursor.execute(
                """
                INSERT INTO users (username, full_name, password_hash, role, bio, is_blocked, created_at, last_seen)
                VALUES (?, ?, ?, 'user', ?, 0, ?, ?)
                """,
                (username, clean_name, pw_hash, clean_bio, now, now),
            )
            new_user_id = cursor.lastrowid
            cursor.execute(
                """
                INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
                VALUES (?, ?, 'USER_REGISTER', 'New user registered on LANConnect', ?, ?)
                """,
                (new_user_id, username, ip_address, now),
            )
        return True, "Registration successful! You can now log in."
    except sqlite3.IntegrityError:
        return False, "Username is already taken."


def login_user(
    username: str,
    password: str,
    client_ip: str = "127.0.0.1",
) -> tuple[bool, str, dict | None]:
    """Authenticates credentials, blocks banned users, and issues a DB session token."""
    username = username.strip()
    if not username or not password:
        return False, "Please enter both username and password.", None

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
            (username,),
        )
        row = cursor.fetchone()
        if not row:
            return False, "Invalid username or password.", None

        user = dict(row)
        if not verify_password(password, user["password_hash"]):
            cursor.execute(
                """
                INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
                VALUES (?, ?, 'LOGIN_FAILED', 'Incorrect password attempt', ?, ?)
                """,
                (user["id"], user["username"], client_ip, _utc_now_str()),
            )
            return False, "Invalid username or password.", None

        if user["is_blocked"] == 1:
            cursor.execute(
                """
                INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
                VALUES (?, ?, 'BLOCKED_LOGIN_ATTEMPT', 'Blocked user attempted login', ?, ?)
                """,
                (user["id"], user["username"], client_ip, _utc_now_str()),
            )
            return False, "Your account has been blocked by the administrator.", None

        now = _utc_now_str()
        token = generate_session_token()

        cursor.execute(
            """
            INSERT INTO user_sessions (session_token, user_id, client_ip, login_time, last_seen, is_active)
            VALUES (?, ?, ?, ?, ?, 1)
            """,
            (token, user["id"], client_ip, now, now),
        )
        cursor.execute(
            "UPDATE users SET last_seen = ? WHERE id = ?",
            (now, user["id"]),
        )
        cursor.execute(
            """
            INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
            VALUES (?, ?, 'USER_LOGIN', 'User logged in successfully', ?, ?)
            """,
            (user["id"], user["username"], client_ip, now),
        )

        session_payload = {
            "session_token": token,
            "user_id": user["id"],
            "username": user["username"],
            "full_name": user["full_name"],
            "role": user["role"],
            "bio": user["bio"],
            "client_ip": client_ip,
        }
        return True, f"Welcome back, {user['full_name']}!", session_payload


def validate_session(session_token: str) -> dict | None:
    """
    Validates an active session token against the database and verifies that
    the user has not been blocked mid-session.
    """
    if not session_token:
        return None

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT s.session_token, s.client_ip, u.id AS user_id, u.username,
                   u.full_name, u.role, u.bio, u.is_blocked, u.created_at
            FROM user_sessions s
            JOIN users u ON s.user_id = u.id
            WHERE s.session_token = ? AND s.is_active = 1
            """,
            (session_token,),
        )
        row = cursor.fetchone()
        if not row:
            return None

        data = dict(row)
        if data["is_blocked"] == 1:
            cursor.execute(
                "UPDATE user_sessions SET is_active = 0 WHERE session_token = ?",
                (session_token,),
            )
            return None

        return data


def logout_user(session_token: str) -> None:
    """Deactivates a user's session in the database."""
    if not session_token:
        return

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT s.user_id, u.username, s.client_ip
            FROM user_sessions s
            JOIN users u ON s.user_id = u.id
            WHERE s.session_token = ?
            """,
            (session_token,),
        )
        row = cursor.fetchone()
        cursor.execute(
            "UPDATE user_sessions SET is_active = 0 WHERE session_token = ?",
            (session_token,),
        )
        if row:
            cursor.execute(
                """
                INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
                VALUES (?, ?, 'USER_LOGOUT', 'User logged out', ?, ?)
                """,
                (row["user_id"], row["username"], row["client_ip"], _utc_now_str()),
            )


def update_user_profile(user_id: int, full_name: str, bio: str) -> tuple[bool, str]:
    """Updates user's display name and bio."""
    clean_name = sanitize_text(full_name, max_length=60)
    if len(clean_name) < 2:
        return False, "Full name must be at least 2 characters."
    clean_bio = sanitize_text(bio, max_length=250)

    with get_db_connection() as conn:
        conn.execute(
            "UPDATE users SET full_name = ?, bio = ? WHERE id = ?",
            (clean_name, clean_bio, user_id),
        )
    return True, "Profile updated successfully."


def change_user_password(user_id: int, current_password: str, new_password: str) -> tuple[bool, str]:
    """Allows a user to update their password after verifying their current one."""
    valid_p, msg_p = validate_password(new_password)
    if not valid_p:
        return False, msg_p

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT password_hash, username FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        if not row or not verify_password(current_password, row["password_hash"]):
            return False, "Current password is incorrect."

        new_hash = hash_password(new_password)
        cursor.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user_id))
        cursor.execute(
            """
            INSERT INTO activity_logs (user_id, username, action, details, ip_address, created_at)
            VALUES (?, ?, 'PASSWORD_CHANGED', 'User updated account password', 'LAN', ?)
            """,
            (user_id, row["username"], _utc_now_str()),
        )
    return True, "Password updated successfully."