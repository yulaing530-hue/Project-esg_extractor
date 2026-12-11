"""
半導體產業 ESG 指標萃取系統 - 向下相容 Facade 與 CLI 進入點
將所有實際職責委派至五層架構套件 (foundation / external / data_access / domain)。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Callable, Iterable

from data_access import (
    AuditAnnotationRepository,
    DatabaseManager,
    FileStorageDAO,
    IndicatorRepository,
    ReportRepository,
)
from domain import ESGExtractorController
from external import ExternalLLMGateway, LLMError, PDFParserService, PDFValidationError, build_prompt, read_page_text
from foundation import (
    DEFAULT_BLACKLIST as BLACKLIST,
    DEFAULT_DB_URL,
    DEFAULT_MODEL,
    METRIC_TYPES,
    NONE_VALUE,
    REPORT_COMPLETED,
    REPORT_FAILED,
    REPORT_NEEDS_REVIEW,
    REPORT_PROCESSING,
    STATUS_CORRECTED,
    STATUS_LABELS,
    STATUS_NEEDS_REVIEW,
    STATUS_VALIDATED,
    UPLOAD_DIR,
    extract_numbers,
    pick_best,
    rows_to_csv_bytes,
    rows_to_json_bytes,
    to_mwh,
    to_percent,
    to_tonnes,
    value_number_tokens,
)


class ESGDatabase:
    """向下相容 Facade：封裝 Layer 3 DatabaseManager 與各 Repository。"""

    def __init__(self, url: str | None = None):
        self._db = DatabaseManager(url)
        self.url = self._db.url
        self.is_mysql = self._db.is_mysql
        self.report_repo = ReportRepository(self._db)
        self.indicator_repo = IndicatorRepository(self._db)
        self.audit_repo = AuditAnnotationRepository(self._db)

    @property
    def display_url(self) -> str:
        return self._db.display_url

    def find_report_by_hash(self, file_hash: str) -> dict | None:
        return self.report_repo.find_report_by_hash(file_hash)

    def get_report(self, report_id: int) -> dict | None:
        return self.report_repo.get_report(report_id)

    def insert_report(
        self,
        company_name: str,
        year: int,
        filename: str,
        file_hash: str,
        file_path: str | None,
        page_count: int,
        uploaded_by: str = "user",
    ) -> int:
        return self.report_repo.insert_report(
            company_name=company_name,
            year=year,
            filename=filename,
            file_hash=file_hash,
            file_path=file_path,
            page_count=page_count,
            uploaded_by=uploaded_by,
        )

    def update_report_status(self, report_id: int, status: str) -> None:
        self.report_repo.update_report_status(report_id, status)

    def delete_report(self, report_id: int) -> None:
        self.report_repo.delete_report(report_id)

    def list_companies(self) -> list[str]:
        return self.report_repo.list_companies()

    def add_metric(
        self,
        report_id: int,
        metric_type: str,
        value: str,
        page_num: int | None,
        evidence: str | None,
        status: str,
        review_reason: str | None = None,
        updated_by: str = "AUTO_PIPELINE",
    ) -> int:
        return self.indicator_repo.add_indicator(
            report_id=report_id,
            metric_type=metric_type,
            value=value,
            page_num=page_num,
            evidence=evidence,
            status=status,
            review_reason=review_reason,
            updated_by=updated_by,
        )

    def get_metric(self, metric_id: int) -> dict | None:
        return self.indicator_repo.get_indicator(metric_id)

    def list_metrics(
        self,
        company: str | None = None,
        year: int | None = None,
        statuses: Iterable[str] | None = None,
        report_id: int | None = None,
        metric_type: str | None = None,
        metric_id: int | None = None,
    ) -> list[dict]:
        return self.indicator_repo.list_indicators(
            company=company,
            year=year,
            statuses=statuses,
            report_id=report_id,
            metric_type=metric_type,
            indicator_id=metric_id,
        )

    def correct_metric(
        self,
        metric_id: int,
        value: str,
        engineer: str,
        note: str = "",
        page_num: int | None = None,
        evidence: str | None = None,
    ) -> bool:
        ok = self.indicator_repo.correct_indicator(
            indicator_id=metric_id,
            value=value,
            engineer=engineer,
            note=note,
            page_num=page_num,
            evidence=evidence,
        )
        if ok:
            self.audit_repo.resolve_task_by_indicator(metric_id, resolution_note=note or "人工補正")
        return ok

    def refresh_report_status(self, report_id: int) -> str:
        return self.indicator_repo.refresh_report_status(report_id)

    def comparison_table(self, companies: Iterable[str] | None = None) -> list[dict]:
        return self.indicator_repo.comparison_table(companies=companies)

    def sample_for_audit(self, n: int, seed: int | None = None) -> list[dict]:
        return self.audit_repo.sample_for_audit(n, seed=seed)

    def add_audit(self, metric_id: int, auditor: str, result: str, notes: str = "") -> int:
        return self.audit_repo.add_audit(metric_id, auditor, result, notes)

    def list_audits(self) -> list[dict]:
        return self.audit_repo.list_audits()

    def audit_summary(self) -> dict:
        return self.audit_repo.audit_summary()


class ESGExtractor:
    """向下相容 Facade：封裝 PDFParserService、ExternalLLMGateway 與驗證邏輯。"""

    KEYWORDS_STRONG = ("範疇一", "範疇二", "Scope 1", "Scope 2", "回收率", "溫室氣體排放")
    KEYWORDS = KEYWORDS_STRONG + ("溫室氣體", "碳排放", "用水量", "水資源回收", "GHG", "recycl")

    def __init__(
        self,
        llm_fn: Callable[[str], dict] | None = None,
        api_key: str | None = None,
        model: str | None = None,
        max_chars: int = 6000,
        max_pages: int | None = None,
        max_retries: int = 3,
        retry_base: float = 10.0,
    ):
        self.gateway = ExternalLLMGateway(
            llm_fn=llm_fn,
            api_key=api_key,
            model=model,
            max_chars=max_chars,
            max_retries=max_retries,
            retry_base=retry_base,
        )
        self.max_pages = max_pages or 25

    @property
    def uses_remote_llm(self) -> bool:
        return self.gateway.uses_remote_llm

    @property
    def ready(self) -> bool:
        return self.gateway.ready

    @staticmethod
    def open_pdf(source: str | bytes):
        return PDFParserService.open_pdf(source)

    def find_candidate_pages(self, doc) -> list[dict]:
        return PDFParserService.find_candidate_pages(doc, max_pages=self.max_pages)

    def call_llm(self, page_text: str) -> dict:
        return self.gateway.call_llm(page_text)

    @staticmethod
    def verify_metric(metric_type: str, value: str, evidence: str, raw_text: str) -> tuple[bool, str]:
        ok, reason, _ = ESGExtractorController.verify_metric(metric_type, value, evidence, raw_text)
        return ok, reason


class ESGPipeline:
    """向下相容 Facade：委派至 ESGExtractorController。"""

    def __init__(
        self,
        db: ESGDatabase,
        extractor: ESGExtractor,
        request_interval: float | None = None,
        upload_dir: str = UPLOAD_DIR,
    ):
        self.db = db
        self.extractor = extractor
        self.controller = ESGExtractorController(
            report_repo=db.report_repo,
            indicator_repo=db.indicator_repo,
            audit_repo=db.audit_repo,
            file_dao=FileStorageDAO(upload_dir),
            pdf_service=PDFParserService(),
            llm_gateway=extractor.gateway,
            request_interval=request_interval,
        )

    def ingest(
        self,
        source: bytes | str,
        filename: str | None = None,
        company: str = "",
        year: int = 0,
        uploaded_by: str = "user",
        force: bool = False,
        progress=None,
    ) -> dict:
        return self.controller.ingest_pdf(
            source=source,
            filename=filename,
            company=company,
            year=year,
            uploaded_by=uploaded_by,
            force=force,
            progress=progress,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="半導體產業 ESG 指標萃取系統 CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("extract", help="ESG-02/06 上傳並解析報告")
    p.add_argument("--pdf", required=True)
    p.add_argument("--company", required=True)
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--force", action="store_true")

    p = sub.add_parser("query", help="ESG-01 查詢")
    p.add_argument("--company")

    sub.add_parser("compare", help="ESG-03 比較清單")

    p = sub.add_parser("correct", help="ESG-05 人工補正")
    p.add_argument("--id", type=int, required=True)
    p.add_argument("--value", required=True)
    p.add_argument("--engineer", required=True)
    p.add_argument("--note", default="")

    p = sub.add_parser("export", help="ESG-04 匯出")
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.add_argument("--output", required=True)

    args = parser.parse_args()
    db = ESGDatabase()

    if args.cmd == "extract":
        pipeline = ESGPipeline(db, ESGExtractor())
        res = pipeline.ingest(
            args.pdf,
            company=args.company,
            year=args.year,
            uploaded_by="cli",
            force=args.force,
            progress=lambda d, t, m: print(f"[{d}/{t}] {m}"),
        )
        res.pop("metrics", None)
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "query":
        for m in db.list_metrics(company=args.company):
            print(f"#{m['metric_id']} {m['company_name']} {m['year']} {METRIC_TYPES[m['metric_type']]}: {m['value']} (p.{m['page_num']}) {m['status']}")
    elif args.cmd == "compare":
        print(json.dumps(db.comparison_table(), ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "correct":
        print("成功" if db.correct_metric(args.id, args.value, args.engineer, args.note) else "找不到該筆數據")
    elif args.cmd == "export":
        rows = db.list_metrics()
        data = rows_to_csv_bytes(rows) if args.format == "csv" else rows_to_json_bytes(rows)
        Path(args.output).write_bytes(data)
        print(f"已匯出 {len(rows)} 筆至 {args.output}")


__all__ = [
    "BLACKLIST",
    "DEFAULT_DB_URL",
    "DEFAULT_MODEL",
    "ESGDatabase",
    "ESGExtractor",
    "ESGPipeline",
    "LLMError",
    "METRIC_TYPES",
    "NONE_VALUE",
    "PDFValidationError",
    "REPORT_COMPLETED",
    "REPORT_FAILED",
    "REPORT_NEEDS_REVIEW",
    "REPORT_PROCESSING",
    "STATUS_CORRECTED",
    "STATUS_LABELS",
    "STATUS_NEEDS_REVIEW",
    "STATUS_VALIDATED",
    "UPLOAD_DIR",
    "build_prompt",
    "extract_numbers",
    "pick_best",
    "read_page_text",
    "rows_to_csv_bytes",
    "rows_to_json_bytes",
    "to_mwh",
    "to_percent",
    "to_tonnes",
    "value_number_tokens",
]

if __name__ == "__main__":
    main()
