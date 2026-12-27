import os
from pathlib import Path


def _default_data_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "SpendWise"
    return Path.home() / ".local" / "share" / "SpendWise"


def _normalize_database_url(raw_url: str | None, fallback_path: Path) -> str:
    if not raw_url:
        return f"sqlite:///{fallback_path.as_posix()}"
    if raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql://", 1)
    return raw_url


def _is_production() -> bool:
    return os.environ.get("SPENDWISE_ENV", "").strip().lower() == "production"


class Config:
    IS_PRODUCTION = _is_production()
    DATA_DIR = Path(os.environ.get("SPENDWISE_DATA_DIR") or _default_data_dir())
    DATABASE_PATH = DATA_DIR / "spendwise.sqlite3"
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(
        os.environ.get("SPENDWISE_DATABASE_URL") or os.environ.get("DATABASE_URL"),
        DATABASE_PATH,
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = (
        {"connect_args": {"check_same_thread": False, "timeout": 5}}
        if SQLALCHEMY_DATABASE_URI.startswith("sqlite")
        else {"pool_pre_ping": True}
    )
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_PRODUCTION
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = IS_PRODUCTION
    PREFERRED_URL_SCHEME = "https" if IS_PRODUCTION else "http"
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024
    TRUST_PROXY = os.environ.get("SPENDWISE_TRUST_PROXY", "0") == "1"
    ALLOW_SQLITE_IN_PROD = os.environ.get("SPENDWISE_ALLOW_SQLITE_PROD", "0") == "1"
    GATEWAY_ORIGIN = os.environ.get("SPENDWISE_GATEWAY_ORIGIN", "").strip().rstrip("/")
    WTF_CSRF_ENABLED = True
