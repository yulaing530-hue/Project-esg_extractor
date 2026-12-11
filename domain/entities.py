"""
Layer 2: Problem Domain Layer - 7 大核心領域實體類別 (Domain Entities)
對應 Class Diagram：Company, ESGReport, ESGIndicator, ExtractionRule, AnnotationTask, AuditRecord, User
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class Company:
    company_id: Optional[int]
    name: str
    stock_code: str = ""
    sector: str = "半導體產業"


@dataclass
class ESGReport:
    report_id: Optional[int]
    company_id: int
    year: int
    language: str
    filename: str
    file_hash: str
    source_type: str = "PDF"
    source_url: str = ""
    page_count: int = 0
    status: str = "PROCESSING"
    uploaded_by: str = "STU-01"


@dataclass
class ESGIndicator:
    indicator_id: Optional[int]
    report_id: int
    metric_type: str
    value: str
    page_num: Optional[int] = None
    evidence: Optional[str] = None
    confidence_score: float = 1.0
    status: str = "VALIDATED"
    review_reason: Optional[str] = None
    updated_by: str = "AUTO_PIPELINE"

    def mark_corrected(self, new_value: str, engineer_code: str, note: str = "") -> None:
        self.value = new_value
        self.status = "MANUALLY_CORRECTED"
        self.confidence_score = 1.0
        self.review_reason = note
        self.updated_by = engineer_code


@dataclass
class ExtractionRule:
    rule_id: Optional[int]
    metric_type: str
    rule_kind: str
    pattern: str
    description: str = ""
    is_active: bool = True


@dataclass
class AnnotationTask:
    task_id: Optional[int]
    indicator_id: int
    assigned_to: str = "ENG-01"
    priority: str = "HIGH"
    status: str = "OPEN"
    reason: str = ""
    resolution_note: str = ""

    def resolve(self, note: str) -> None:
        self.status = "RESOLVED"
        self.resolution_note = note


@dataclass
class AuditRecord:
    audit_id: Optional[int]
    indicator_id: int
    auditor_code: str
    result: str
    notes: str = ""


@dataclass
class User:
    user_id: Optional[int]
    username: str
    role: str
    operator_code: str
    display_label: str
    is_active: bool = True
