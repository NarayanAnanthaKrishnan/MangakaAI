import os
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
SPONSORED_TRIAL_ENABLED = flag("SPONSORED_TRIAL_ENABLED", "false")
TRIAL_TOTAL_GEMS = int(os.getenv("TRIAL_TOTAL_GEMS", "150000"))
TRIAL_SESSION_GEMS = 2500
TRIAL_IP_SESSIONS = int(os.getenv("TRIAL_IP_SESSIONS", "3"))
REQUIRE_USER_API_KEY = flag("REQUIRE_USER_API_KEY", "false")
if SPONSORED_TRIAL_ENABLED and not REQUIRE_USER_API_KEY:
    raise RuntimeError("Sponsored trials require BYOK mode")
if not MOCK and (not REQUIRE_USER_API_KEY or SPONSORED_TRIAL_ENABLED) and not os.getenv("MAGE_API_KEY"):
    raise RuntimeError("Configure MAGE_API_KEY")
if os.getenv("VERCEL") and DATABASE_URL.startswith("sqlite"):
    raise RuntimeError("Configure DATABASE_URL for Vercel")
if not MOCK and DATABASE_URL.startswith("sqlite") and os.getenv("VERCEL"):
    raise RuntimeError("Live deployment requires PostgreSQL")

SHOW_GEM_BALANCE = flag("SHOW_GEM_BALANCE", "false")
MAX_CONCURRENT_JOBS_PER_SESSION = int(os.getenv("MAX_CONCURRENT_JOBS_PER_SESSION", "3"))
MAX_CONCURRENT_JOBS_GLOBAL = int(os.getenv("MAX_CONCURRENT_JOBS_GLOBAL", "6"))
MAX_GENERATIONS_PER_SESSION_PER_MINUTE = int(os.getenv("MAX_GENERATIONS_PER_SESSION_PER_MINUTE", "10"))
MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE = int(os.getenv("MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE", "20"))
MAX_UPLOAD_SIGNS_GLOBAL_PER_MINUTE = int(os.getenv("MAX_UPLOAD_SIGNS_GLOBAL_PER_MINUTE", "120"))
if min(MAX_CONCURRENT_JOBS_PER_SESSION, MAX_CONCURRENT_JOBS_GLOBAL,
       MAX_GENERATIONS_PER_SESSION_PER_MINUTE, MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE,
       MAX_UPLOAD_SIGNS_GLOBAL_PER_MINUTE) <= 0:
    raise ValueError("Admission limits must be positive")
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

if SPONSORED_TRIAL_ENABLED:
    AUTO["manga"] = {"architecture":"nano_banana_v2", "model_id":"nano-banana-v3", "params":{"resolution":"2K", "aspect_ratio":"2:3"}}
    AUTO["anime"] = {"architecture":"melon", "model_id":"melon-pro", "params":{"resolution":"720p", "aspect_ratio":"16:9", "duration":"5", "generate_audio":True}}
