import html
import re
import secrets
import uuid
from io import BytesIO
from pathlib import Path
import bcrypt
from PIL import Image, UnidentifiedImageError

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
MAX_IMAGE_SIZE_MB = 5
MAX_IMAGE_DIMENSION = 1400


def hash_password(plain_password: str) -> str:
    """Hashes a plain-text password using bcrypt with a random salt."""
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plain-text password against a stored bcrypt hash."""
    if not plain_password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except ValueError:
        return False


def generate_session_token() -> str:
    """Generates a cryptographically secure 64-character hex session token."""
    return secrets.token_hex(32)


def sanitize_text(text: str, max_length: int = 2000) -> str:
    """
    Trims whitespace, enforces max length, and escapes raw HTML tags so user
    posts/comments are strictly treated as safe plain text.
    """
    if not text:
        return ""
    cleaned = text.strip()[:max_length]
    return html.escape(cleaned, quote=False)


def validate_username(username: str) -> tuple[bool, str]:
    """Validates username format (3-24 chars, alphanumeric + underscore/dot)."""
    if not username:
        return False, "Username is required."
    username = username.strip()
    if len(username) < 3 or len(username) > 24:
        return False, "Username must be between 3 and 24 characters."
    if not re.match(r"^[a-zA-Z0-9_.]+$", username):
        return False, "Username can only contain letters, numbers, underscores (_), and dots (.)."
    return True, "Valid username."


def validate_password(password: str) -> tuple[bool, str]:
    """Enforces strong password rules."""
    if not password or len(password) < 6:
        return False, "Password must be at least 6 characters long."
    if len(password) > 72:
        return False, "Password cannot exceed 72 characters."
    return True, "Valid password."


def validate_and_save_image(
    uploaded_file: object,
    upload_dir: Path,
    max_size_mb: int = MAX_IMAGE_SIZE_MB,
) -> tuple[bool, str]:
    """
    Validates an uploaded Streamlit file using Pillow, strips EXIF metadata,
    resizes oversized images, saves safely with a UUID filename, and returns
    (True, relative_path) or (False, error_message).
    """
    if uploaded_file is None:
        return False, "No file provided."

    file_name = getattr(uploaded_file, "name", "")
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        return False, f"Invalid file format. Allowed: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}."

    raw_bytes = uploaded_file.getvalue()
    size_mb = len(raw_bytes) / (1024 * 1024)
    if size_mb > max_size_mb:
        return False, f"Image exceeds maximum allowed size of {max_size_mb} MB."

    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            img.verify()

        with Image.open(BytesIO(raw_bytes)) as img_clean:
            if img_clean.mode not in ("RGB", "RGBA"):
                img_clean = img_clean.convert("RGB")

            if img_clean.width > MAX_IMAGE_DIMENSION or img_clean.height > MAX_IMAGE_DIMENSION:
                img_clean.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)

            upload_dir.mkdir(parents=True, exist_ok=True)
            safe_ext = "png" if img_clean.mode == "RGBA" else "jpg"
            unique_name = f"{uuid.uuid4().hex}.{safe_ext}"
            dest_path = upload_dir / unique_name

            if safe_ext == "png":
                img_clean.save(dest_path, format="PNG", optimize=True)
            else:
                img_clean.save(dest_path, format="JPEG", quality=88, optimize=True)

            return True, f"assets/uploads/{unique_name}"
    except (UnidentifiedImageError, OSError, ValueError):
        return False, "Uploaded file is not a valid image."