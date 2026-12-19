import os
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def flag(name, default):
    value = os.getenv(name, default).lower()
    if value not in {"true", "false"}:
        raise ValueError(f"{name} must be true or false")
    return value == "true"


MOCK = flag("MANGAKA_TEST_MODE", "false")
DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{ROOT / 'mangaka.sqlite3'}"
if DATABASE_URL.startswith(("postgres://", "postgresql://")):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1).replace("postgresql://", "postgresql+psycopg://", 1)
if MOCK and (os.getenv("VERCEL") or not DATABASE_URL.startswith("sqlite")):
    raise RuntimeError("Test fixtures require an isolated SQLite database")
SECRET = os.getenv("SESSION_SECRET") or ("local-mock-session-only" if MOCK and not os.getenv("VERCEL") else "")
if not SECRET:
    raise RuntimeError("Configure SESSION_SECRET")
if not MOCK and not os.getenv("MAGE_API_KEY"):
    raise RuntimeError("Configure MAGE_API_KEY")
if os.getenv("VERCEL") and DATABASE_URL.startswith("sqlite"):
    raise RuntimeError("Configure DATABASE_URL for Vercel")
if not MOCK and DATABASE_URL.startswith("sqlite") and os.getenv("VERCEL"):
    raise RuntimeError("Live deployment requires PostgreSQL")

REVIEW_GEM_BUDGET = int(os.getenv("REVIEW_GEM_BUDGET") or 0)
review_start = datetime.fromisoformat(os.getenv("REVIEW_BUDGET_START") or "1970-01-01T00:00:00+00:00")
if review_start.tzinfo is None:
    review_start = review_start.replace(tzinfo=timezone.utc)
REVIEW_BUDGET_START = review_start.astimezone(timezone.utc).isoformat()
AUTO = {
    "manga": {
        "architecture": os.getenv("AUTO_IMAGE_ARCHITECTURE", "nano_banana_v2"),
        "model_id": os.getenv("AUTO_IMAGE_MODEL", "nano-banana-v3"),
        "params": {"aspect_ratio": os.getenv("AUTO_IMAGE_ASPECT_RATIO", "2:3"), "resolution": os.getenv("AUTO_IMAGE_RESOLUTION", "2K")},
    },
    "anime": {
        "architecture": os.getenv("AUTO_VIDEO_ARCHITECTURE", "lemon"),
        "model_id": os.getenv("AUTO_VIDEO_MODEL", "lemon-2"),
        "params": {"aspect_ratio": os.getenv("AUTO_VIDEO_ASPECT_RATIO", "16:9"), "resolution": os.getenv("AUTO_VIDEO_RESOLUTION", "720p"), "duration": os.getenv("AUTO_VIDEO_DURATION", "8"), "generate_audio": flag("AUTO_VIDEO_GENERATE_AUDIO", "true")},
    },
}
