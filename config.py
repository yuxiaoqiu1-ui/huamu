"""Central application configuration.

Loads `.env` once, then exposes environment-aware settings. Secrets belong in
`.env`; model routing belongs in `models_config.py`.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
load_dotenv(ENV_FILE, override=False)


def env(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    return value if value else default


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() not in {"", "0", "false", "no", "off"}


APP_NAME = "华慕国际"
APP_ENV = env("APP_ENV", "development")

DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = env("DATABASE_URL", "sqlite:///./data/huamu.db")

ADMIN_USERNAME = env("ADMIN_USERNAME", "admin").lower()
ADMIN_PASSWORD = env("ADMIN_PASSWORD", "Huamu@2026")
ADMIN_DISPLAY_NAME = env("ADMIN_DISPLAY_NAME", "管理员")

CLIENT_USERNAME = env("CLIENT_USERNAME", "client").lower()
CLIENT_PASSWORD = env("CLIENT_PASSWORD", "Huamu@2026")
CLIENT_DISPLAY_NAME = env("CLIENT_DISPLAY_NAME", "客户")

SESSION_SECRET = env("SESSION_SECRET", "")
QUICK_LOGIN_ENABLED = env_bool("QUICK_LOGIN", True)
TRUST_PROXY = env_bool("TRUST_PROXY", False)


def database_path() -> Path:
    """Resolve the SQLite file path from DATABASE_URL.

    The current data layer uses SQLite. For MySQL/PostgreSQL replace the store
    implementation and this resolver together.
    """
    prefix = "sqlite:///"
    if not DATABASE_URL.startswith(prefix):
        raise RuntimeError(
            "当前版本的数据层仅支持 SQLite，DATABASE_URL 请使用 "
            "sqlite:///./data/huamu.db 或绝对路径。"
        )
    raw = DATABASE_URL[len(prefix):]
    path = Path(raw)
    if not path.is_absolute():
        path = (BASE_DIR / raw).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
