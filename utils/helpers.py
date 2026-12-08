from datetime import datetime, timezone
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = BASE_DIR / "assets"
UPLOADS_DIR = ASSETS_DIR / "uploads"
LOGO_PATH = ASSETS_DIR / "logo.png"

POST_CATEGORIES = [
    "General",
    "Announcement",
    "Project Update",
    "Tech & Help",
    "Ideas",
    "Events",
]


def ensure_directories() -> None:
    """Creates required asset directories and generates default logo if missing."""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    if not LOGO_PATH.exists():
        generate_default_logo(LOGO_PATH)


def generate_default_logo(logo_path: Path) -> None:
    """Generates a clean 256x256 LANConnect brand emblem using Pillow."""
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded indigo badge background
    draw.rounded_rectangle([(8, 8), (248, 248)], radius=54, fill=(37, 99, 235, 255))

    # Network node lines
    nodes = [(72, 128), (168, 76), (168, 180), (128, 128)]
    line_color = (191, 219, 254, 255)
    draw.line([nodes[0], nodes[3]], fill=line_color, width=10)
    draw.line([nodes[3], nodes[1]], fill=line_color, width=10)
    draw.line([nodes[3], nodes[2]], fill=line_color, width=10)

    # Nodes
    for cx, cy in nodes:
        r = 22 if (cx, cy) == (128, 128) else 18
        draw.ellipse([(cx - r, cy - r), (cx + r, cy + r)], fill=(255, 255, 255, 255))

    try:
        font = ImageFont.load_default()
        draw.text((84, 212), "LANConnect", fill=(255, 255, 255, 255), font=font)
    except Exception:
        pass

    img.save(logo_path, format="PNG")


def format_timestamp(ts_str: str) -> str:
    """Formats a UTC timestamp string into readable local time."""
    if not ts_str:
        return ""
    try:
        dt_utc = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        dt_local = dt_utc.astimezone()
        return dt_local.strftime("%d %b %Y, %I:%M %p")
    except ValueError:
        return ts_str


def time_ago(ts_str: str) -> str:
    """Converts a UTC timestamp string into a human-readable relative age."""
    if not ts_str:
        return "just now"
    try:
        dt_utc = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        now_utc = datetime.now(timezone.utc)
        diff = int((now_utc - dt_utc).total_seconds())
        if diff < 10:
            return "just now"
        if diff < 60:
            return f"{diff}s ago"
        if diff < 3600:
            return f"{diff // 60}m ago"
        if diff < 86400:
            return f"{diff // 3600}h ago"
        return f"{diff // 86400}d ago"
    except ValueError:
        return ts_str