"""
Layer 2: Problem Domain Layer - 指標查詢、比較與匯出控制器 (ComparisonExportController)
對應 ESG-01 查詢、ESG-03 比較、ESG-04 下載。
"""

from __future__ import annotations

from typing import Iterable

from data_access.audit_annotation_repository import AuditAnnotationRepository
from data_access.indicator_repository import IndicatorRepository
from data_access.report_repository import ReportRepository
from foundation.export_formatter import ExportFormatter


class ComparisonExportController:
    def __init__(
        self,
        report_repo: ReportRepository,
        indicator_repo: IndicatorRepository,
        audit_repo: AuditAnnotationRepository,
    ) -> None:
        self.report_repo = report_repo
        self.indicator_repo = indicator_repo
        self.audit_repo = audit_repo

    def list_companies(self) -> list[str]:
        return self.report_repo.list_companies()

    def query_indicators(
        self,
        company: str | None = None,
        year: int | None = None,
        language: str | None = None,
        statuses: Iterable[str] | None = None,
        report_id: int | None = None,
    ) -> list[dict]:
        return self.indicator_repo.list_indicators(
            company=company,
            year=year,
            language=language,
            statuses=statuses,
            report_id=report_id,
        )

    def get_comparison(self, companies: Iterable[str] | None = None) -> list[dict]:
        return self.indicator_repo.comparison_table(companies=companies)

    def export_data(self, rows: list[dict], fmt: str, operator_code: str, role: str) -> bytes:
        self.audit_repo.log_operation(
            operator_code=operator_code,
            role=role,
            action="ESG-04_EXPORT",
            detail=f"format={fmt}, rows={len(rows)}",
        )
        return ExportFormatter.to_csv(rows) if fmt == "csv" else ExportFormatter.to_json(rows)
