"""
Layer 4: Physical Architecture Layer - API 額度監控與降級警示 (APIQuotaMonitor)
對應專案章程 A8 風險控管：追蹤呼叫次數與估算成本，超標時觸發警示與降級模擬。
"""

from __future__ import annotations


class APIQuotaMonitor:
    def __init__(
        self,
        quota_limit: int = 200,
        budget_limit_twd: float = 20000.0,
        cost_per_call_twd: float = 0.05,
    ) -> None:
        self.quota_limit = max(1, int(quota_limit))
        self.budget_limit_twd = float(budget_limit_twd)
        self.cost_per_call_twd = float(cost_per_call_twd)
        self.calls_used: int = 0
        self.fallback_simulation_mode: bool = False

    @property
    def estimated_cost_twd(self) -> float:
        return round(self.calls_used * self.cost_per_call_twd, 2)

    def record_call(self, count: int = 1) -> None:
        self.calls_used += max(0, int(count))

    def is_over_quota(self) -> bool:
        return self.calls_used >= self.quota_limit or self.estimated_cost_twd >= self.budget_limit_twd

    def get_status(self) -> dict:
        ratio = min(1.0, self.calls_used / self.quota_limit)
        remaining = max(0, self.quota_limit - self.calls_used)
        if self.fallback_simulation_mode:
            level = "FALLBACK_SIM"
            msg = "已啟用本地開源模型降級模擬模式（章程 A8 備援展示）"
        elif self.is_over_quota():
            level = "EXCEEDED"
            msg = f"已達 API 呼叫上限（{self.calls_used}/{self.quota_limit}），建議切換本地端開源模型降級模式"
        elif ratio >= 0.8:
            level = "WARNING"
            msg = f"API 額度即將用罄（已使用 {ratio:.0%}，剩餘 {remaining} 次）"
        else:
            level = "OK"
            msg = f"API 額度正常（{self.calls_used}/{self.quota_limit} 次，估算成本 NT$ {self.estimated_cost_twd:.2f}）"
        return {
            "calls_used": self.calls_used,
            "quota_limit": self.quota_limit,
            "remaining_calls": remaining,
            "estimated_cost_twd": self.estimated_cost_twd,
            "budget_limit_twd": self.budget_limit_twd,
            "usage_ratio": ratio,
            "warning_level": level,
            "fallback_simulation_mode": self.fallback_simulation_mode,
            "message": msg,
        }
