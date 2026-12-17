"""
Layer 5: Foundation Layer - 組態管理 (ConfigManager)
提供 .env 載入、DB 連線字串組裝與遮罩、API 額度與章程預算上限參數。
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote


def load_dotenv(path: str = ".env") -> None:
    """極簡 .env 載入器，不覆蓋既有環境變數。"""
    p = Path(path)
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_dotenv(".env")
if os.path.isfile("database.env") and not os.environ.get("ESG_DB_URL"):
    load_dotenv("database.env")


AVAILABLE_MODELS: list[dict[str, str]] = [
    {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash（推薦・穩定）"},
    {"id": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash Lite（輕量省額度）"},
    {"id": "gemini-3-flash-preview", "label": "Gemini 3 Flash Preview"},
    {"id": "gemini-4-hydrogen", "label": "Gemini 4 Hydrogen（備用）"},
]

FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3-flash-preview",
)


class ConfigManager:
    """集中管理系統組態與非功能性門檻參數。"""

    def __init__(self) -> None:
        self.gemini_model: str = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
        self.upload_dir: str = os.environ.get("ESG_UPLOAD_DIR", "uploads")
        self.max_pages: int = int(os.environ.get("ESG_MAX_PAGES", "25"))
        self.request_interval: float = float(os.environ.get("ESG_REQUEST_INTERVAL", "4"))
        self.api_quota_limit: int = int(os.environ.get("ESG_API_QUOTA_LIMIT", "200"))
        self.budget_limit_twd: float = float(os.environ.get("ESG_BUDGET_LIMIT_TWD", "20000"))
        self.cost_per_call_twd: float = float(os.environ.get("ESG_COST_PER_CALL_TWD", "0.05"))

    @property
    def gemini_api_key(self) -> str:
        return os.environ.get("GEMINI_API_KEY", "")

    @property
    def db_url(self) -> str:
        explicit = os.environ.get("ESG_DB_URL", "").strip()
        if explicit:
            return explicit
        mysql_pw = os.environ.get("MYSQL_PASSWORD", "").strip()
        mysql_db = os.environ.get("MYSQL_DATABASE", "").strip()
        if mysql_pw and mysql_db:
            user = quote(os.environ.get("MYSQL_USER", "root").strip(), safe="")
            host = os.environ.get("MYSQL_HOST", "mysql").strip()
            port = os.environ.get("MYSQL_PORT", "3306").strip()
            return f"mysql://{user}:{quote(mysql_pw, safe='')}@{host}:{port}/{mysql_db}"
        return "sqlite:///esg_data.db"

    @staticmethod
    def mask_db_url(url: str) -> str:
        import re

        return re.sub(r"//([^:/]+):[^@]+@", r"//\1:****@", url)


DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
DEFAULT_DB_URL = ConfigManager().db_url
UPLOAD_DIR = os.environ.get("ESG_UPLOAD_DIR", "uploads")
