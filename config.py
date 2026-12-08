"""Application settings.

Values come from environment variables or an optional .env file
(see .env.example). Defaults are safe for local development only.
"""
import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_SECRET = "dev-only-secret-change-me"


def load_env_file(path=BASE_DIR / ".env"):
    """Read KEY=VALUE lines from .env without needing extra packages."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()


def _database_path():
    raw = Path(os.environ.get("DATABASE_PATH", "database/pension_tracker.db"))
    return str(raw if raw.is_absolute() else BASE_DIR / raw)


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", DEFAULT_SECRET)
    DATABASE = _database_path()
    DEBUG = os.environ.get("FLASK_DEBUG", "0") == "1"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    CSRF_ENABLED = True
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024     # uploads up to 2 MB
    DATA_DIR = str(BASE_DIR / "data")
    MIN_SENIOR_AGE = 60   # registration age limit
    PER_PAGE = 15         # rows per page in the beneficiary list
    LOOKUP_MAX_ATTEMPTS = 10   # public status page tries per IP every 10 minutes
