"""
Layer 4: Physical Architecture Layer - API 額度監控與降級警示 (APIQuotaMonitor)
對應專案章程 A8 風險控管：追蹤呼叫次數與估算成本，超標時觸發警示與降級模擬。
"""

from __future__ import annotations

import threading
import time
from typing import Any


class APIQuotaMonitor:
    def __init__(
        self,
        quota_limit: int = 200,
        budget_limit_twd: float = 20000.0,
        cost_per_call_twd: float = 0.05,
        db: Any = None,
    ) -> None:
        self.quota_limit = max(1, int(quota_limit))
        self.budget_limit_twd = float(budget_limit_twd)
        self.cost_per_call_twd = float(cost_per_call_twd)
        self._db = db
        self._lock = threading.Lock()
        self.calls_used: int = 0
        self._fallback_simulation_mode: bool = False
        self._load_persisted_calls()

    @property
    def fallback_simulation_mode(self) -> bool:
        with self._lock:
            return self._fallback_simulation_mode

    @fallback_simulation_mode.setter
    def fallback_simulation_mode(self, value: bool) -> None:
        with self._lock:
            self._fallback_simulation_mode = bool(value)

    def _today_key(self) -> str:
        return time.strftime("%Y-%m-%d")

    def _load_persisted_calls(self) -> None:
        if self._db is None:
            return
        try:
            row = self._db.run(
                "SELECT calls_used FROM api_quota_usage WHERE usage_date = ?",
                (self._today_key(),),
                fetch="one",
            )
            if row and row.get("calls_used") is not None:
                self.calls_used = max(0, int(row["calls_used"]))
        except Exception:
            pass

    def _persist_calls(self, calls_used: int) -> None:
        if self._db is None:
            return
        day = self._today_key()
        try:
            res = self._db.run(
                "UPDATE api_quota_usage SET calls_used = ?, updated_at = CURRENT_TIMESTAMP WHERE usage_date = ?",
                (calls_used, day),
            )
            if res.get("rowcount", 0) == 0:
                self._db.run(
                    "INSERT INTO api_quota_usage (usage_date, calls_used) VALUES (?, ?)",
                    (day, calls_used),
                )
        except Exception:
            pass

    @property
    def estimated_cost_twd(self) -> float:
        with self._lock:
            return round(self.calls_used * self.cost_per_call_twd, 2)

    def record_call(self, count: int = 1) -> None:
        delta = max(0, int(count))
        with self._lock:
            self.calls_used += delta
            current = self.calls_used
        self._persist_calls(current)

    def is_over_quota(self) -> bool:
        with self._lock:
            cost = round(self.calls_used * self.cost_per_call_twd, 2)
            return self.calls_used >= self.quota_limit or cost >= self.budget_limit_twd

    def get_status(self) -> dict:
        with self._lock:
            calls_used = self.calls_used
            fallback = self._fallback_simulation_mode
        cost = round(calls_used * self.cost_per_call_twd, 2)
        ratio = min(1.0, calls_used / self.quota_limit)
        remaining = max(0, self.quota_limit - calls_used)
        over = calls_used >= self.quota_limit or cost >= self.budget_limit_twd
        if fallback:
            level = "FALLBACK_SIM"
            msg = "已啟用本地開源模型降級模擬模式（章程 A8 備援展示）"
        elif over:
            level = "EXCEEDED"
            msg = f"已達 API 呼叫上限（{calls_used}/{self.quota_limit}），建議切換本地端開源模型降級模式"
        elif ratio >= 0.8:
            level = "WARNING"
            msg = f"API 額度即將用罄（已使用 {ratio:.0%}，剩餘 {remaining} 次）"
        else:
            level = "OK"
            msg = f"API 額度正常（{calls_used}/{self.quota_limit} 次，估算成本 NT$ {cost:.2f}）"
        return {
            "calls_used": calls_used,
            "quota_limit": self.quota_limit,
            "remaining_calls": remaining,
            "estimated_cost_twd": cost,
            "budget_limit_twd": self.budget_limit_twd,
            "usage_ratio": ratio,
            "warning_level": level,
            "fallback_simulation_mode": fallback,
            "message": msg,
        }
