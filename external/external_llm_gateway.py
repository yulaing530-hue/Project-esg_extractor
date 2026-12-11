"""
Layer 4: Physical Architecture Layer - 外部與備援 LLM 閘道器 (ExternalLLMGateway)
"""

from __future__ import annotations

import json
import os
import time
from typing import Callable

from external.api_quota_monitor import APIQuotaMonitor
from foundation.config_manager import DEFAULT_MODEL
from foundation.number_utils import METRIC_TYPES, NONE_VALUE


class LLMError(Exception):
    """LLM 呼叫失敗或觸發降級模擬狀態。"""


def build_prompt(page_text: str, max_chars: int = 6000, language: str = "zh-TW") -> str:
    lang_hint = "繁體中文或英文" if language == "zh-TW" else "English or Traditional Chinese"
    return f"""你是半導體產業企業永續 (ESG) 稽核系統。請從以下報告書片段（語系：{lang_hint}）萃取環境指標。

【嚴格規則】
1. 只能輸出 JSON，不得有任何額外說明文字。
2. 片段沒有提到的數據一律填 "{NONE_VALUE}"；所有值都必須是字串。
3. scope_1_2_emissions：企業「自身廠區營運」範疇一與範疇二的實際盤查絕對排放量 (含單位，如 公噸CO2e / tCO2e)。
   - 原文若有範疇一+二合計，直接填合計值；若只分別列出，填「範疇一 X；範疇二 Y」。
   - 不得填入：減量目標、百分比、範疇三、含範疇三的總排放量、碳手印、客戶端產品節能效益。
4. water_recycling_rate：製程用水回收率的百分比 (如 86.4%)。
5. renewable_energy_ratio：再生能源（綠電）使用比例百分比 (如 14.2%)。
6. waste_recycling_rate：廢棄物回收再利用率百分比 (如 95.8%)。
7. electricity_consumption：總用電量實績 (含單位，如 24,500,000 MWh 或 245 億度)。
8. 數字必須 100% 照抄原文，不得換算、四捨五入或自行發明。
9. evidence：一字不漏複製包含上述數據的原文句子或表格列。

【輸出格式】
{{
    "scope_1_2_emissions": "<值或 {NONE_VALUE}>",
    "water_recycling_rate": "<值或 {NONE_VALUE}>",
    "renewable_energy_ratio": "<值或 {NONE_VALUE}>",
    "waste_recycling_rate": "<值或 {NONE_VALUE}>",
    "electricity_consumption": "<值或 {NONE_VALUE}>",
    "evidence": "<原文佐證或 {NONE_VALUE}>"
}}

【報告書片段】
{page_text[:max_chars]}
"""


class ExternalLLMGateway:
    def __init__(
        self,
        llm_fn: Callable[[str], dict] | None = None,
        api_key: str | None = None,
        model: str | None = None,
        max_chars: int = 6000,
        max_retries: int = 3,
        retry_base: float = 10.0,
        quota_monitor: APIQuotaMonitor | None = None,
    ) -> None:
        self.llm_fn = llm_fn
        self.api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
        self.model = model or DEFAULT_MODEL
        self.max_chars = max_chars
        self.max_retries = max_retries
        self.retry_base = retry_base
        self.quota_monitor = quota_monitor or APIQuotaMonitor()
        self._client = None

    @property
    def uses_remote_llm(self) -> bool:
        return self.llm_fn is None

    @property
    def ready(self) -> bool:
        return self.llm_fn is not None or bool(self.api_key)

    def call_llm(self, page_text: str, language: str = "zh-TW") -> dict:
        if self.quota_monitor.fallback_simulation_mode and self.llm_fn is None:
            raise LLMError("目前已啟用「本地開源模型降級模擬模式」（章程 A8），不呼叫雲端 Gemini API；本筆已轉交人工補正。")
        if self.llm_fn is None and self.quota_monitor.is_over_quota():
            raise LLMError("API 呼叫次數已達上限，已觸發保護停止呼叫並轉交人工補正（章程 A8）。")

        raw = self.llm_fn(page_text) if self.llm_fn else self._call_gemini(page_text, language=language)
        if isinstance(raw, list):
            raw = raw[0] if raw and isinstance(raw[0], dict) else {}
        if not isinstance(raw, dict):
            raise LLMError(f"模型回傳格式錯誤：{type(raw).__name__}")
        return {
            k: (str(raw.get(k)).strip() if raw.get(k) not in (None, "") else NONE_VALUE)
            for k in (*METRIC_TYPES, "evidence")
        }

    def _call_gemini(self, page_text: str, language: str = "zh-TW") -> dict:
        if not self.api_key:
            raise LLMError("缺少 GEMINI_API_KEY")
        from google import genai
        from google.genai import types

        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)

        for attempt in range(self.max_retries):
            try:
                self.quota_monitor.record_call(1)
                resp = self._client.models.generate_content(
                    model=self.model,
                    contents=build_prompt(page_text, self.max_chars, language=language),
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0),
                )
                return json.loads(resp.text)
            except json.JSONDecodeError as e:
                raise LLMError(f"模型回傳非 JSON：{e}") from e
            except Exception as e:
                msg = str(e)
                if ("429" in msg or "RESOURCE_EXHAUSTED" in msg) and attempt < self.max_retries - 1:
                    time.sleep(self.retry_base * 2 ** attempt)
                    continue
                raise LLMError(msg) from e
        raise LLMError("超過重試次數")
