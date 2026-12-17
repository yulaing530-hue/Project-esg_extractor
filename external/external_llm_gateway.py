"""
Layer 4: Physical Architecture Layer - 外部與備援 LLM 閘道器 (ExternalLLMGateway)
"""

from __future__ import annotations

import json
import os
import re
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


def build_bill_prompt() -> str:
    return """你是企業碳盤查與報銷稽核系統。請辨識這張台灣單據圖片（台電電費單、自來水費單、加油發票或高鐵票根）並嚴格輸出 JSON。

【欄位定義】
- bill_type: "electricity" | "water" | "fuel" | "travel_hsr"
- vendor: 開立單位或廠商名稱（如「台灣電力公司」）
- invoice_no: 發票號碼或帳單流水號（若無填 "無"）
- account_no: 電號／水號／車號（若無填 "無"）
- billing_period: 計費年月或日期（統一格式 YYYY-MM，如 "2026-08"）
- usage_amount: 用量數值（純數字，電費填度數 kWh、水費填度數 m3、油單填公升 L、高鐵填估算公里數 km）
- usage_unit: 單位（kWh / m3 / L / km）
- amount_twd: 繳費總金額新台幣（純數字）
- evidence: 單據上關鍵數字的原文摘錄
"""


def build_search_prompt(company: str, year: int, language: str = "zh-TW") -> str:
    lang_hint = "繁體中文" if language == "zh-TW" else "English"
    return f"""你是台灣企業永續 (ESG) 與碳盤查稽核員。請使用 Google Search 查證「{company}」{year} 年（或最近期對應年度）官方永續報告書、公開資訊觀測站或環境部公開資料。

【嚴格規則】
1. 只輸出單一 JSON 物件，不得有任何額外文字。
2. 找不到確切公開實績數字的指標，一律填 "{NONE_VALUE}"；嚴禁自行推算或編造。
3. scope_1_2_emissions：公司自身營運範疇一與範疇二的絕對排放量（含單位，如「12,776,800 公噸CO2e」或「1,724,621 tCO2e」），不得含範疇三。
4. water_recycling_rate：製程用水回收率百分比（如「88.1%」）；無廠房或未揭露填 "{NONE_VALUE}"。
5. renewable_energy_ratio：再生能源（綠電）使用比例百分比（如「14.1%」）。
6. waste_recycling_rate：廢棄物回收再利用率百分比（如「97.0%」）。
7. electricity_consumption：總用電量實績（含單位，如「25,550,000 MWh」或「5,767 MWh」）。
8. pdf_candidates：若搜尋結果中有該公司官方永續報告書或 ESG 報告的 PDF 下載連結（以 .pdf 結尾或明確下載連結），列出最多 5 筆。
9. 請使用 {lang_hint} 撰寫 evidence 摘要並附上查證來源說明。

【輸出格式】
{{
    "company_official_name": "<公司正式簡稱，如 台積電 TSMC>",
    "stock_code": "<股票代號，若無則空字串>",
    "sector": "<產業別，如 半導體製造 / IC 設計 / 電子代工>",
    "report_year": {year},
    "scope_1_2_emissions": "<值或 {NONE_VALUE}>",
    "water_recycling_rate": "<值或 {NONE_VALUE}>",
    "renewable_energy_ratio": "<值或 {NONE_VALUE}>",
    "waste_recycling_rate": "<值或 {NONE_VALUE}>",
    "electricity_consumption": "<值或 {NONE_VALUE}>",
    "evidence": "<附數字與來源說明的查證摘要>",
    "pdf_candidates": [
        {{"title": "<PDF 標題>", "url": "https://..."}}
    ]
}}
"""


def _extract_json_object(text: str) -> dict:
    """從可能包有 Markdown code fence 或前後說明文字的模型輸出中安全解析 JSON 物件。"""
    cleaned = (text or "").strip()
    if not cleaned:
        raise LLMError("模型未回傳任何文字")
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1).strip()
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise LLMError(f"模型搜尋結果非有效 JSON：{e}") from e
    if isinstance(parsed, list):
        parsed = parsed[0] if parsed and isinstance(parsed[0], dict) else {}
    if not isinstance(parsed, dict):
        raise LLMError(f"搜尋結果格式錯誤：{type(parsed).__name__}")
    return parsed


def build_qa_prompt(question: str, context_items: list[dict]) -> str:
    ctx_lines = []
    for item in context_items:
        ctx_lines.append(
            f"[{item['ref_id']}] 企業={item['company_name']} | 年度={item['year']} | 頁碼=p.{item.get('page_num') or '—'} | 指標={item.get('metric_label') or item.get('metric_type')} | 數值={item.get('value') or '—'} | 原文={item.get('quote') or ''}"
        )
    ctx_block = "\n".join(ctx_lines)
    return f"""你是半導體產業 ESG 實證問答稽核助理。請嚴格根據下方【已驗證證據清單】回答使用者問題，以繁體中文輸出 JSON。

【嚴格規則】
1. 只能輸出 JSON：{{"answer": "<回答內容>", "citation_ids": ["C1", ...]}}。
2. 回答中凡引用數據或事實，必須在句末附上對應編號如 [C1]、[C2]。
3. 嚴禁編造【已驗證證據清單】以外的任何數字、年份或頁碼；若證據不足請直接說明。

【已驗證證據清單】
{ctx_block}

【使用者問題】
{question}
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
        vision_fn: Callable[[bytes, str], dict] | None = None,
        qa_fn: Callable[[str, list[dict]], dict] | None = None,
        search_fn: Callable[[str, int, str], dict] | None = None,
    ) -> None:
        self.llm_fn = llm_fn
        self.vision_fn = vision_fn
        self.qa_fn = qa_fn
        self.search_fn = search_fn
        self.api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
        self.model = model or DEFAULT_MODEL
        self.max_chars = max_chars
        self.max_retries = max_retries
        self.retry_base = retry_base
        self.quota_monitor = quota_monitor or APIQuotaMonitor()
        self._client = None

    @property
    def uses_remote_llm(self) -> bool:
        return self.llm_fn is None and self.vision_fn is None

    @property
    def ready(self) -> bool:
        return (
            self.llm_fn is not None
            or self.vision_fn is not None
            or self.qa_fn is not None
            or self.search_fn is not None
            or bool(self.api_key)
            or self.quota_monitor.fallback_simulation_mode
        )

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

    def call_llm_vision(self, image_bytes: bytes, mime_type: str = "image/png", language: str = "zh-TW") -> dict:
        if self.quota_monitor.fallback_simulation_mode and self.vision_fn is None:
            raise LLMError("目前已啟用降級模擬模式（章程 A8），不呼叫雲端 Gemini Vision；已轉列人工確認。")
        if self.vision_fn is None and self.quota_monitor.is_over_quota():
            raise LLMError("API 呼叫次數已達上限，已觸發保護停止呼叫（章程 A8）。")

        prompt = build_prompt("[請直接從下方報告書頁面圖片的表格與文字辨識五項環境指標]", self.max_chars, language=language)
        raw = self.vision_fn(image_bytes, mime_type) if self.vision_fn else self._call_gemini_vision(image_bytes, mime_type, prompt)
        if isinstance(raw, list):
            raw = raw[0] if raw and isinstance(raw[0], dict) else {}
        if not isinstance(raw, dict):
            raise LLMError(f"Vision 回傳格式錯誤：{type(raw).__name__}")
        return {
            k: (str(raw.get(k)).strip() if raw.get(k) not in (None, "") else NONE_VALUE)
            for k in (*METRIC_TYPES, "evidence")
        }

    def extract_bill_from_image(self, image_bytes: bytes, mime_type: str = "image/png") -> dict:
        if self.quota_monitor.fallback_simulation_mode and self.vision_fn is None:
            raise LLMError("目前已啟用降級模擬模式（章程 A8），請改用手動欄位建單或範例單據。")
        if self.vision_fn is None and self.quota_monitor.is_over_quota():
            raise LLMError("API 呼叫次數已達上限，無法呼叫 Gemini Vision。")

        raw = self.vision_fn(image_bytes, mime_type) if self.vision_fn else self._call_gemini_vision(image_bytes, mime_type, build_bill_prompt())
        if isinstance(raw, list):
            raw = raw[0] if raw and isinstance(raw[0], dict) else {}
        if not isinstance(raw, dict):
            raise LLMError(f"單據辨識回傳格式錯誤：{type(raw).__name__}")
        return raw

    def answer_esg_question(self, question: str, context_items: list[dict]) -> dict:
        if self.quota_monitor.fallback_simulation_mode and self.qa_fn is None:
            raise LLMError("目前已啟用降級模擬模式（章程 A8），改用本地實證檢索摘要回答。")
        if self.qa_fn is None and self.quota_monitor.is_over_quota():
            raise LLMError("API 呼叫次數已達上限，改用本地實證檢索摘要回答。")

        if self.qa_fn is not None:
            raw = self.qa_fn(question, context_items)
        else:
            if not self.api_key:
                raise LLMError("缺少 GEMINI_API_KEY")
            from google import genai
            from google.genai import types

            if self._client is None:
                self._client = genai.Client(api_key=self.api_key)
            prompt = build_qa_prompt(question, context_items)
            self.quota_monitor.record_call(1)
            resp = self._client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1),
            )
            raw = json.loads(resp.text)

        if not isinstance(raw, dict):
            raise LLMError("問答回傳格式不正確")
        return {
            "answer": str(raw.get("answer") or "").strip(),
            "citation_ids": [str(c).strip() for c in (raw.get("citation_ids") or []) if str(c).strip()],
        }

    def search_esg_report(self, company: str, year: int, language: str = "zh-TW") -> dict:
        """透過 Gemini Google Search Grounding 線上搜尋並查證指定企業與年度之 ESG 指標與 PDF 候選連結。"""
        if self.quota_monitor.fallback_simulation_mode and self.search_fn is None:
            raise LLMError("目前已啟用降級模擬模式（章程 A8），不呼叫雲端 Gemini 搜尋服務。")
        if self.search_fn is None and self.quota_monitor.is_over_quota():
            raise LLMError("API 呼叫次數已達上限，無法執行線上自動搜尋（章程 A8）。")

        sources: list[dict] = []
        if self.search_fn is not None:
            raw = self.search_fn(company, year, language)
            if not isinstance(raw, dict):
                raise LLMError("搜尋回傳格式不正確")
            sources = [
                {"title": str(s.get("title") or "").strip(), "url": str(s.get("url") or "").strip()}
                for s in (raw.get("sources") or [])
                if isinstance(s, dict) and str(s.get("url") or "").startswith(("http://", "https://"))
            ][:8]
        else:
            if not self.api_key:
                raise LLMError("缺少 GEMINI_API_KEY")
            from google import genai
            from google.genai import types

            if self._client is None:
                self._client = genai.Client(api_key=self.api_key)

            prompt = build_search_prompt(company, year, language=language)
            raw = None
            last_exc: Exception | None = None
            for attempt in range(self.max_retries):
                try:
                    self.quota_monitor.record_call(1)
                    resp = self._client.models.generate_content(
                        model=self.model,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            tools=[types.Tool(google_search=types.GoogleSearch())],
                            temperature=0.0,
                        ),
                    )
                    raw = _extract_json_object(resp.text or "")
                    seen_urls: set[str] = set()
                    cands = getattr(resp, "candidates", None) or []
                    if cands:
                        gm = getattr(cands[0], "grounding_metadata", None)
                        chunks = getattr(gm, "grounding_chunks", None) or []
                        for ch in chunks:
                            web = getattr(ch, "web", None)
                            uri = str(getattr(web, "uri", "") or "").strip() if web else ""
                            title = str(getattr(web, "title", "") or "").strip() if web else ""
                            if uri.startswith(("http://", "https://")) and uri not in seen_urls:
                                seen_urls.add(uri)
                                sources.append({"title": title or uri, "url": uri})
                                if len(sources) >= 8:
                                    break
                    break
                except LLMError:
                    raise
                except Exception as e:
                    last_exc = e
                    msg = str(e)
                    if ("429" in msg or "RESOURCE_EXHAUSTED" in msg) and attempt < self.max_retries - 1:
                        time.sleep(self.retry_base * 2 ** attempt)
                        continue
                    raise LLMError(msg) from e
            if raw is None:
                raise LLMError(str(last_exc) if last_exc else "搜尋失敗")

        pdf_candidates: list[dict] = []
        seen_pdfs: set[str] = set()
        for item in raw.get("pdf_candidates") or []:
            if not isinstance(item, dict):
                continue
            u = str(item.get("url") or "").strip()
            t = str(item.get("title") or "").strip()
            if u.startswith(("http://", "https://")) and u not in seen_pdfs:
                seen_pdfs.add(u)
                pdf_candidates.append({"title": t or u, "url": u})
        for s in sources:
            u = s["url"]
            if ".pdf" in u.lower() and u not in seen_pdfs:
                seen_pdfs.add(u)
                pdf_candidates.append({"title": s["title"], "url": u})

        result = {
            k: (str(raw.get(k)).strip() if raw.get(k) not in (None, "") else NONE_VALUE)
            for k in METRIC_TYPES
        }
        result["company_official_name"] = str(raw.get("company_official_name") or company).strip()
        result["stock_code"] = str(raw.get("stock_code") or "").strip()
        result["sector"] = str(raw.get("sector") or "半導體產業").strip()
        try:
            result["report_year"] = int(raw.get("report_year") or year)
        except (TypeError, ValueError):
            result["report_year"] = int(year)
        result["evidence"] = str(raw.get("evidence") or NONE_VALUE).strip()
        result["sources"] = sources
        result["pdf_candidates"] = pdf_candidates[:5]
        return result

    def _call_gemini_vision(self, image_bytes: bytes, mime_type: str, prompt: str) -> dict:
        if not self.api_key:
            raise LLMError("缺少 GEMINI_API_KEY")
        from google import genai
        from google.genai import types

        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)

        for attempt in range(self.max_retries):
            try:
                self.quota_monitor.record_call(1)
                part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type or "image/png")
                resp = self._client.models.generate_content(
                    model=self.model,
                    contents=[prompt, part],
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
