"""
Layer 5: Foundation Layer - 數值解析、單位換算與核心業務常數
"""

from __future__ import annotations

import re
from typing import Iterable

NONE_VALUE = "無"

METRIC_TYPES: dict[str, str] = {
    "scope_1_2_emissions": "範疇一+二溫室氣體排放量",
    "water_recycling_rate": "製程用水回收率",
    "renewable_energy_ratio": "再生能源使用比例",
    "waste_recycling_rate": "廢棄物回收再利用率",
    "electricity_consumption": "總用電量",
}

PERCENT_METRICS: set[str] = {
    "water_recycling_rate",
    "renewable_energy_ratio",
    "waste_recycling_rate",
}

STATUS_VALIDATED = "VALIDATED"
STATUS_NEEDS_REVIEW = "NEEDS_REVIEW"
STATUS_CORRECTED = "MANUALLY_CORRECTED"
STATUS_LABELS: dict[str, str] = {
    STATUS_VALIDATED: "已驗證",
    STATUS_NEEDS_REVIEW: "精確度待確認",
    STATUS_CORRECTED: "人工補正",
    "FAILED": "解析失敗",
}

REPORT_PROCESSING = "PROCESSING"
REPORT_COMPLETED = "COMPLETED"
REPORT_NEEDS_REVIEW = "NEEDS_REVIEW"
REPORT_FAILED = "FAILED"

DEFAULT_STRONG_KEYWORDS: tuple[str, ...] = (
    "範疇一",
    "範疇二",
    "Scope 1",
    "Scope 2",
    "回收率",
    "溫室氣體排放",
    "再生能源",
    "廢棄物回收",
    "總用電量",
)
DEFAULT_KEYWORDS: tuple[str, ...] = DEFAULT_STRONG_KEYWORDS + (
    "溫室氣體",
    "碳排放",
    "用水量",
    "水資源回收",
    "GHG",
    "recycl",
    "綠電",
    "RE100",
    "renewable",
    "再利用率",
    "waste",
    "用電量",
    "MWh",
    "GWh",
    "electricity",
)
DEFAULT_BLACKLIST: tuple[str, ...] = (
    "範疇三",
    "Scope 3",
    "scope 3",
    "供應鏈",
    "碳手印",
    "Carbon Handprint",
    "產品使用階段",
    "客戶端",
)

_NUM_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_LABEL_RE = re.compile(r"(?i)scope\s*[123]|範疇\s*[一二三123]|t?CO[2₂]e?|RE\s*100|\d{4}\s*年")
_WRAP_COMMA_RE = re.compile(r"(?<=\d),\s*\n\s*(?=\d{3})")
_WRAP_DOT_RE = re.compile(r"(?<=\d)\.\s*\n\s*(?=\d)")


def normalize_pdf_text(text: str) -> str:
    """修復 PyMuPDF 抽取表格時常見的跨行千分位逗號與小數點斷行。"""
    cleaned = _WRAP_COMMA_RE.sub(",", text or "")
    return _WRAP_DOT_RE.sub(".", cleaned)


def extract_numbers(text: str) -> list[float]:
    return [float(m.replace(",", "")) for m in _NUM_RE.findall(normalize_pdf_text(text))]


def value_number_tokens(value: str) -> list[str]:
    return _NUM_RE.findall(_LABEL_RE.sub(" ", value or ""))


def to_tonnes(value: str | None) -> float | None:
    """'8,254 千公噸CO2e' -> 8254000.0；多個數字自動加總。"""
    if not value or value == NONE_VALUE:
        return None
    nums = [float(t.replace(",", "")) for t in value_number_tokens(value)]
    if not nums:
        return None
    lower = value.lower()
    if "百萬" in value or "million" in lower or "mt" in lower.split():
        mult = 1e6
    elif "萬" in value:
        mult = 1e4
    elif "千" in value or "thousand" in lower or "kt" in lower:
        mult = 1e3
    else:
        mult = 1.0
    return sum(nums) * mult


def to_percent(value: str | None) -> float | None:
    if not value or value == NONE_VALUE:
        return None
    nums = [float(t.replace(",", "")) for t in value_number_tokens(value)]
    return nums[0] if nums and 0 <= nums[0] <= 100 else None


def to_mwh(value: str | None) -> float | None:
    """將用電量字串換算為 MWh (千度)。"""
    if not value or value == NONE_VALUE:
        return None
    nums = [float(t.replace(",", "")) for t in value_number_tokens(value)]
    if not nums:
        return None
    lower = value.lower()
    if "億度" in value:
        mult = 1e5
    elif "百萬度" in value or "gwh" in lower or "百萬kwh" in lower:
        mult = 1e3
    elif "萬度" in value:
        mult = 10.0
    elif "千度" in value or "mwh" in lower:
        mult = 1.0
    elif "度" in value or "kwh" in lower:
        mult = 1e-3
    else:
        mult = 1.0
    return sum(nums) * mult


def pick_best(rows: Iterable[dict]) -> dict | None:
    """同一指標多筆時：人工補正 > 已驗證 > 待確認，同級取最新。"""
    prio = {STATUS_CORRECTED: 0, STATUS_VALIDATED: 1, STATUS_NEEDS_REVIEW: 2}
    items = list(rows)
    if not items:
        return None
    return sorted(items, key=lambda r: (prio.get(r["status"], 9), -r.get("metric_id", r.get("indicator_id", 0))))[0]
