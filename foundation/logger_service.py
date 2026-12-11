"""
Layer 5: Foundation Layer - 去識別化系統日誌服務 (LoggerService)
嚴格只記錄去識別化操作代碼與系統事件，不保存個人資料 (對應專案章程 A7)。
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone


class LoggerService:
    def __init__(self, name: str = "esg_system") -> None:
        self._logger = logging.getLogger(name)
        if not self._logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s")
            handler.setFormatter(formatter)
            self._logger.addHandler(handler)
            self._logger.setLevel(logging.INFO)

    @staticmethod
    def build_audit_entry(operator_code: str, role: str, action: str, detail: str = "") -> dict:
        return {
            "operator_code": operator_code or "SYSTEM",
            "role": role or "system",
            "action": action,
            "detail": detail,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def info(self, operator_code: str, action: str, detail: str = "") -> None:
        self._logger.info("[%s] %s | %s", operator_code or "SYSTEM", action, detail)

    def warning(self, operator_code: str, action: str, detail: str = "") -> None:
        self._logger.warning("[%s] %s | %s", operator_code or "SYSTEM", action, detail)

    def error(self, operator_code: str, action: str, detail: str = "") -> None:
        self._logger.error("[%s] %s | %s", operator_code or "SYSTEM", action, detail)
