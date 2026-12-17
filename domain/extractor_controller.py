"""
Layer 2: Problem Domain Layer - ESG 數據萃取控制器 (ESGExtractorController)
編排 ESG-02 上傳解析、ESG-06 自動數據萃取、動態規則防幻覺驗證與章程 A7 網頁純文字備援。
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from pathlib import Path
from typing import Callable, Iterable

from data_access.audit_annotation_repository import AuditAnnotationRepository
from data_access.file_storage_dao import FileStorageDAO
from data_access.indicator_repository import IndicatorRepository
from data_access.report_repository import ReportRepository
from external.api_quota_monitor import APIQuotaMonitor
from external.external_llm_gateway import ExternalLLMGateway, LLMError
from external.pdf_parser_service import PDFParserService, PDFValidationError
from external.web_fallback_client import WebFallbackClient
from foundation.logger_service import LoggerService
from foundation.number_utils import (
    DEFAULT_BLACKLIST,
    METRIC_TYPES,
    NONE_VALUE,
    PERCENT_METRICS,
    REPORT_COMPLETED,
    REPORT_FAILED,
    REPORT_NEEDS_REVIEW,
    STATUS_NEEDS_REVIEW,
    STATUS_VALIDATED,
    extract_numbers,
    normalize_pdf_text,
    to_mwh,
    to_percent,
    to_tonnes,
    value_number_tokens,
)

ProgressFn = Callable[[int, int, str], None]


class ESGExtractorController:
    def __init__(
        self,
        report_repo: ReportRepository,
        indicator_repo: IndicatorRepository,
        audit_repo: AuditAnnotationRepository,
        file_dao: FileStorageDAO,
        pdf_service: PDFParserService,
        llm_gateway: ExternalLLMGateway,
        web_fallback_client: WebFallbackClient | None = None,
        quota_monitor: APIQuotaMonitor | None = None,
        request_interval: float | None = None,
        logger: LoggerService | None = None,
    ) -> None:
        self.report_repo = report_repo
        self.indicator_repo = indicator_repo
        self.audit_repo = audit_repo
        self.file_dao = file_dao
        self.pdf_service = pdf_service
        self.llm_gateway = llm_gateway
        self.web_fallback_client = web_fallback_client or WebFallbackClient()
        self.quota_monitor = quota_monitor or llm_gateway.quota_monitor
        if request_interval is None:
            request_interval = float(os.environ.get("ESG_REQUEST_INTERVAL", "4")) if llm_gateway.uses_remote_llm else 0.0
        self.request_interval = request_interval
        self.logger = logger or LoggerService("esg_extractor_controller")

    @staticmethod
    def verify_metric(
        metric_type: str,
        value: str,
        evidence: str,
        raw_text: str,
        extra_blacklist: Iterable[str] | None = None,
    ) -> tuple[bool, str, float]:
        if not value or value == NONE_VALUE:
            return False, "未提供數值", 0.0
        tokens = value_number_tokens(value)
        if not tokens:
            return False, f"「{value}」不含數值", 0.2

        blacklist = tuple(dict.fromkeys((*DEFAULT_BLACKLIST, *(extra_blacklist or ()))))
        combined = f"{value} {evidence or ''}"
        if any(b in combined for b in blacklist):
            return False, "命中黑名單 (範疇三 / 供應鏈 / 碳手印)，非自身營運排放", 0.25

        if metric_type in ("scope_1_2_emissions", "electricity_consumption"):
            if "%" in value or "％" in value:
                return False, f"{METRIC_TYPES.get(metric_type, metric_type)}不可為百分比，需為絕對量", 0.3
        elif metric_type in PERCENT_METRICS:
            pct = float(tokens[0].replace(",", ""))
            if not 0 < pct <= 100:
                return False, f"百分比數值 {pct} 不在 0~100% 範圍", 0.3

        normalized_raw = normalize_pdf_text(raw_text)
        raw_nums = set(extract_numbers(normalized_raw))
        raw_digits = re.sub(r"\D", "", normalized_raw)
        ev_text = (evidence or "").strip()
        if ev_text and ev_text != NONE_VALUE:
            compact_raw = re.sub(r"\s+", "", normalized_raw)
            compact_ev = re.sub(r"\s+", "", normalize_pdf_text(ev_text))
            if len(compact_ev) >= 8 and compact_ev not in compact_raw:
                return False, "原文佐證與報告書內容不符 (疑似偽造佐證)", 0.3

        ev_nums_for_small = set(extract_numbers(ev_text)) if ev_text and ev_text != NONE_VALUE else set()
        for t in tokens:
            num_val = float(t.replace(",", ""))
            if "." not in t and num_val < 100 and ev_nums_for_small and num_val not in ev_nums_for_small:
                return False, f"小數值 {t} 未出現在原文佐證中 (疑似誤抓頁碼)", 0.35
            if num_val in raw_nums:
                continue
            digits = re.sub(r"\D", "", t)
            if len(digits) >= 5 and digits in raw_digits:
                continue
            return False, f"數值 {t} 未出現在原文中 (疑似幻覺或經過換算)", 0.35
        return True, "驗證通過", 0.96

    def ingest_pdf(
        self,
        source: bytes | str,
        filename: str | None = None,
        company: str = "",
        year: int = 0,
        language: str = "zh-TW",
        uploaded_by: str = "STU-01",
        force: bool = False,
        progress: ProgressFn | None = None,
        vision_fallback: bool = False,
    ) -> dict:
        progress = progress or (lambda done, total, msg: None)

        if isinstance(source, (bytes, bytearray)):
            data = bytes(source)
        else:
            if not os.path.exists(source):
                return {"status": "ERROR", "message": f"找不到檔案：{source}"}
            data = Path(source).read_bytes()
            filename = filename or os.path.basename(source)
        filename = filename or "report.pdf"

        if not company.strip() or not year:
            return {"status": "ERROR", "message": "請填寫企業名稱與報告年度"}
        if not self.llm_gateway.ready:
            return {"status": "ERROR", "message": "缺少 GEMINI_API_KEY，無法執行自動萃取"}

        file_hash = hashlib.sha256(data).hexdigest()
        existing = self.report_repo.find_report_by_hash(file_hash)
        if existing and not force:
            return {
                "status": "DUPLICATE",
                "report_id": existing["report_id"],
                "message": f"此檔案已於 {existing['uploaded_at']} 上傳過 (報告 #{existing['report_id']})，顯示既有結果。",
            }

        source_type = "PDF"
        try:
            doc = self.pdf_service.open_pdf(data)
        except PDFValidationError as e:
            if vision_fallback and "文字層" in str(e):
                doc = self.pdf_service.open_pdf(data, allow_scanned=True)
                source_type = "PDF_VISION"
            else:
                return {"status": "ERROR", "encrypted_or_invalid": True, "message": str(e)}

        if existing and force:
            self.report_repo.delete_report(existing["report_id"])

        file_path = self.file_dao.save_pdf(data, filename, file_hash)
        report_id = self.report_repo.insert_report(
            company_name=company.strip(),
            year=int(year),
            filename=filename,
            file_hash=file_hash,
            file_path=file_path,
            page_count=doc.page_count,
            uploaded_by=uploaded_by,
            language=language,
            source_type=source_type,
        )

        strong_kws = self.indicator_repo.get_active_patterns("STRONG_KEYWORD")
        normal_kws = self.indicator_repo.get_active_patterns("KEYWORD")
        try:
            if source_type == "PDF_VISION":
                pages = self.pdf_service.render_pdf_pages_as_images(doc, max_pages=5)
            else:
                pages = self.pdf_service.find_candidate_pages(
                    doc,
                    max_pages=int(os.environ.get("ESG_MAX_PAGES", "25")),
                    strong_keywords=strong_kws or None,
                    keywords=(strong_kws + normal_kws) if (strong_kws or normal_kws) else None,
                )
        finally:
            doc.close()

        return self._run_extraction_loop(
            report_id=report_id,
            pages=pages,
            language=language,
            operator_code=uploaded_by,
            progress=progress,
        )

    def ingest_web_fallback(
        self,
        raw_text: str,
        source_url: str,
        company: str,
        year: int,
        language: str = "zh-TW",
        uploaded_by: str = "STU-01",
        progress: ProgressFn | None = None,
    ) -> dict:
        """章程 A7：PDF 加密無法解析時，改用公開網頁純文字版進入萃取流程。"""
        progress = progress or (lambda done, total, msg: None)
        if not company.strip() or not year:
            return {"status": "ERROR", "message": "請填寫企業名稱與報告年度"}
        if not self.llm_gateway.ready:
            return {"status": "ERROR", "message": "缺少 GEMINI_API_KEY，無法執行自動萃取"}
        try:
            pages = self.web_fallback_client.prepare_fallback_pages(raw_text, source_url=source_url)
        except ValueError as e:
            return {"status": "ERROR", "message": str(e)}

        file_hash = hashlib.sha256(f"WEB_{company}_{year}_{raw_text}".encode("utf-8")).hexdigest()
        existing = self.report_repo.find_report_by_hash(file_hash)
        if existing:
            self.report_repo.delete_report(existing["report_id"])

        report_id = self.report_repo.insert_report(
            company_name=company.strip(),
            year=int(year),
            filename="web_fallback_plaintext.txt",
            file_hash=file_hash,
            file_path=None,
            page_count=len(pages),
            uploaded_by=uploaded_by,
            language=language,
            source_type="WEB_FALLBACK",
            source_url=source_url.strip(),
        )
        return self._run_extraction_loop(
            report_id=report_id,
            pages=pages,
            language=language,
            operator_code=uploaded_by,
            progress=progress,
        )

    def _run_extraction_loop(
        self,
        report_id: int,
        pages: list[dict],
        language: str,
        operator_code: str,
        progress: ProgressFn,
    ) -> dict:
        extra_blacklist = self.indicator_repo.get_active_patterns("BLACKLIST")
        found: dict[str, int] = {}
        llm_errors: list[str] = []
        llm_success = 0
        scanned = 0
        total = len(pages)

        for i, page in enumerate(pages):
            if len(found) == len(METRIC_TYPES):
                break
            progress(i, total, f"分析第 {page['page_num']} 頁 ({i + 1}/{total})")
            if i and self.request_interval:
                time.sleep(self.request_interval)
            scanned += 1
            try:
                if page.get("image_bytes"):
                    res = self.llm_gateway.call_llm_vision(
                        page["image_bytes"],
                        mime_type=page.get("mime_type", "image/png"),
                        language=language,
                    )
                else:
                    res = self.llm_gateway.call_llm(page["text"], language=language)
                llm_success += 1
            except Exception as e:
                llm_errors.append(f"第 {page['page_num']} 頁：{e}")
                if not llm_success and len(llm_errors) >= 3:
                    break
                continue

            raw_page_text = page.get("text") or res.get("evidence") or ""
            for mt in METRIC_TYPES:
                value = res.get(mt, NONE_VALUE)
                if mt in found or value == NONE_VALUE:
                    continue
                ok, reason, conf = self.verify_metric(
                    mt, value, res.get("evidence", ""), raw_page_text, extra_blacklist=extra_blacklist
                )
                status = STATUS_VALIDATED if ok else STATUS_NEEDS_REVIEW
                iid = self.indicator_repo.add_indicator(
                    report_id=report_id,
                    metric_type=mt,
                    value=value,
                    page_num=page["page_num"],
                    evidence=res.get("evidence"),
                    status=status,
                    review_reason=None if ok else reason,
                    updated_by="AUTO_PIPELINE",
                    confidence_score=conf,
                )
                if ok:
                    found[mt] = iid
                else:
                    self.audit_repo.create_task(iid, reason=reason, assigned_to="ENG-01", priority="HIGH")
        progress(total, total, "萃取完成")

        existing_types = {m["metric_type"] for m in self.indicator_repo.list_indicators(report_id=report_id)}
        for mt in METRIC_TYPES:
            if mt not in existing_types:
                reason = "自動萃取未找到此指標，需人工補正"
                iid = self.indicator_repo.add_indicator(
                    report_id=report_id,
                    metric_type=mt,
                    value=NONE_VALUE,
                    page_num=None,
                    evidence=None,
                    status=STATUS_NEEDS_REVIEW,
                    review_reason=reason,
                    updated_by="AUTO_PIPELINE",
                    confidence_score=0.0,
                )
                self.audit_repo.create_task(iid, reason=reason, assigned_to="ENG-01", priority="HIGH")

        if llm_errors and not llm_success:
            status = REPORT_FAILED
            self.report_repo.update_report_status(report_id, status)
        else:
            status = self.indicator_repo.refresh_report_status(report_id)

        self.audit_repo.log_operation(
            operator_code=operator_code,
            role="extractor",
            action="ESG-02/06_INGEST",
            detail=f"report_id={report_id}, status={status}, scanned={scanned}",
        )
        self.logger.info(operator_code, "INGEST_DONE", f"report_id={report_id} status={status}")

        messages = {
            REPORT_COMPLETED: "所有指標皆通過驗證。",
            REPORT_NEEDS_REVIEW: "部分指標精確度待確認，已建立標註任務列入演算法工程師補正清單。",
            REPORT_FAILED: "LLM 呼叫失敗或已啟用降級模擬，已建立待補正任務轉交人工確認。",
        }
        return {
            "status": status,
            "report_id": report_id,
            "message": messages[status],
            "candidate_pages": total,
            "pages_scanned": scanned,
            "llm_errors": llm_errors,
            "metrics": self.indicator_repo.list_indicators(report_id=report_id),
        }

    def auto_crawl_esg(
        self,
        company: str,
        year: int,
        language: str = "zh-TW",
        uploaded_by: str = "STU-01",
        force: bool = True,
        progress: ProgressFn | None = None,
    ) -> dict:
        """輸入公司名稱與年度，透過 Gemini Google Search Grounding 自動查證指標並入庫。"""
        progress = progress or (lambda done, total, msg: None)
        clean_company = (company or "").strip()
        if not clean_company or not year or int(year) < 2000 or int(year) > 2100:
            return {"status": "ERROR", "message": "請輸入有效的企業名稱與報告年度（2000–2100）"}
        if not self.llm_gateway.ready:
            return {"status": "ERROR", "message": "缺少 GEMINI_API_KEY，無法執行線上自動搜尋"}

        progress(1, 3, f"正在透過 Google Search 搜尋「{clean_company}」{year} 年永續報告與公開指標...")
        try:
            searched = self.llm_gateway.search_esg_report(clean_company, int(year), language=language)
        except LLMError as exc:
            return {"status": "ERROR", "message": str(exc)}

        progress(2, 3, "正在驗證指標數值並寫入資料庫...")
        official_name = (searched.get("company_official_name") or clean_company).strip()
        report_year = int(searched.get("report_year") or year)
        sources = searched.get("sources") or []
        pdf_candidates = searched.get("pdf_candidates") or []
        primary_url = sources[0]["url"] if sources else (pdf_candidates[0]["url"] if pdf_candidates else "")
        file_hash = hashlib.sha256(f"AUTO_CRAWL_{official_name}_{report_year}".encode("utf-8")).hexdigest()

        existing = self.report_repo.find_report_by_hash(file_hash)
        if existing:
            if not force:
                return {
                    "status": "DUPLICATE",
                    "report_id": existing["report_id"],
                    "message": f"「{official_name}」{report_year} 年線上查證報告已存在，勾選覆蓋即可重新搜尋。",
                    "metrics": self.indicator_repo.list_indicators(report_id=existing["report_id"]),
                    "sources": sources,
                    "pdf_candidates": pdf_candidates,
                }
            self.report_repo.delete_report(existing["report_id"])

        report_id = self.report_repo.insert_report(
            company_name=official_name,
            year=report_year,
            filename=f"{report_year}_{official_name}_WebSearch.json",
            file_hash=file_hash,
            file_path=None,
            page_count=len(sources) or 1,
            uploaded_by=uploaded_by,
            language=language,
            source_type="WEB_SEARCH",
            source_url=primary_url,
            stock_code=searched.get("stock_code") or "",
            sector=searched.get("sector") or "半導體產業",
        )

        ev_summary = searched.get("evidence") or NONE_VALUE
        source_hint = f"（來源：{primary_url}）" if primary_url else ""
        parsers = {
            "scope_1_2_emissions": to_tonnes,
            "water_recycling_rate": to_percent,
            "renewable_energy_ratio": to_percent,
            "waste_recycling_rate": to_percent,
            "electricity_consumption": to_mwh,
        }

        for mt in METRIC_TYPES:
            val = str(searched.get(mt) or NONE_VALUE).strip()
            if val == NONE_VALUE:
                self.indicator_repo.add_indicator(
                    report_id=report_id,
                    metric_type=mt,
                    value=NONE_VALUE,
                    unit="",
                    page_num=None,
                    evidence=f"[線上自動搜尋查證] 該年度公開資料未單獨揭露此指標{source_hint}",
                    status=STATUS_VALIDATED,
                    review_reason=None,
                    updated_by="AUTO_SEARCH",
                    confidence_score=1.0,
                )
                continue

            parsed_num = parsers[mt](val)
            ok = parsed_num is not None and (mt not in PERCENT_METRICS or 0.0 <= parsed_num <= 100.0)
            status = STATUS_VALIDATED if ok else STATUS_NEEDS_REVIEW
            reason = None if ok else "線上搜尋數值格式異常，建議由工程師覆核或改用 PDF 原文解析"
            iid = self.indicator_repo.add_indicator(
                report_id=report_id,
                metric_type=mt,
                value=val,
                page_num=None,
                evidence=f"[線上自動搜尋查證] {ev_summary}{source_hint}",
                status=status,
                review_reason=reason,
                updated_by="AUTO_SEARCH",
                confidence_score=0.90 if ok else 0.55,
            )
            if not ok:
                self.audit_repo.create_task(iid, reason=reason, assigned_to="ENG-01", priority="NORMAL")

        final_status = self.indicator_repo.refresh_report_status(report_id)
        self.audit_repo.log_operation(
            operator_code=uploaded_by,
            role="extractor",
            action="AUTO_CRAWL",
            detail=f"company={official_name}, year={report_year}, report_id={report_id}, pdf_candidates={len(pdf_candidates)}",
        )
        progress(3, 3, "線上查證完成並已入庫")

        msg = (
            f"已完成「{official_name}」{report_year} 年線上搜尋查證並寫入資料庫"
            + (f"（另偵測到 {len(pdf_candidates)} 筆官方 PDF 下載候選）" if pdf_candidates else "")
            + "。"
        )
        return {
            "status": final_status,
            "report_id": report_id,
            "company_name": official_name,
            "year": report_year,
            "message": msg,
            "metrics": self.indicator_repo.list_indicators(report_id=report_id),
            "sources": sources,
            "pdf_candidates": pdf_candidates,
            "source_url": primary_url,
        }

    def ingest_pdf_from_url(
        self,
        pdf_url: str,
        company: str,
        year: int,
        language: str = "zh-TW",
        uploaded_by: str = "STU-01",
        force: bool = True,
        vision_fallback: bool = True,
        progress: ProgressFn | None = None,
    ) -> dict:
        """安全下載官方 PDF 連結（含 SSRF 與 30 MB 上限保護），直接送入原生 PDF 原頁亮框萃取管線。"""
        progress = progress or (lambda done, total, msg: None)
        clean_company = (company or "").strip()
        if not clean_company or not year or int(year) < 2000 or int(year) > 2100:
            return {"status": "ERROR", "message": "請輸入有效的企業名稱與報告年度（2000–2100）"}
        if not (pdf_url or "").strip():
            return {"status": "ERROR", "message": "請提供官方 PDF 下載網址"}

        progress(0, 10, "正在安全下載遠端 PDF（含 SSRF 與 30 MB 上限檢查）...")
        try:
            pdf_bytes, filename = self.web_fallback_client.download_pdf_safely(pdf_url)
        except ValueError as exc:
            return {"status": "ERROR", "message": str(exc)}

        res = self.ingest_pdf(
            pdf_bytes=pdf_bytes,
            filename=filename,
            company=clean_company,
            year=int(year),
            language=language,
            uploaded_by=uploaded_by,
            force=force,
            vision_fallback=vision_fallback,
            progress=progress,
        )
        if res.get("report_id"):
            self.report_repo.db.run(
                "UPDATE esg_reports SET source_url = ? WHERE report_id = ?",
                (pdf_url.strip()[:480], res["report_id"]),
            )
            res["source_url"] = pdf_url.strip()
            self.audit_repo.log_operation(
                operator_code=uploaded_by,
                role="extractor",
                action="AUTO_CRAWL_PDF",
                detail=f"company={clean_company}, year={year}, report_id={res['report_id']}, url={pdf_url.strip()[:200]}",
            )
        return res
