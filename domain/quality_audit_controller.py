"""
Layer 2: Problem Domain Layer - 標註補正、規則管理與抽驗審查控制器 (QualityAuditController)
對應 ESG-05 演算法工程師標註補正、ESG-07 指導教授審查與抽驗。
"""

from __future__ import annotations

from data_access.audit_annotation_repository import AuditAnnotationRepository
from data_access.indicator_repository import IndicatorRepository
from data_access.report_repository import ReportRepository
from external.pdf_parser_service import read_page_text, render_page_png
from foundation.carbon_rules import suggest_rule_from_correction
from foundation.number_utils import NONE_VALUE, value_number_tokens


class QualityAuditController:
    def __init__(
        self,
        report_repo: ReportRepository,
        indicator_repo: IndicatorRepository,
        audit_repo: AuditAnnotationRepository,
    ) -> None:
        self.report_repo = report_repo
        self.indicator_repo = indicator_repo
        self.audit_repo = audit_repo

    def list_pending_tasks(self) -> list[dict]:
        return self.audit_repo.list_tasks(status="OPEN")

    def list_indicators(self, statuses=None) -> list[dict]:
        return self.indicator_repo.list_indicators(statuses=statuses)

    def get_indicator(self, indicator_id: int) -> dict | None:
        return self.indicator_repo.get_indicator(indicator_id)

    @staticmethod
    def read_pdf_page_text(file_path: str | None, page_num: int | None) -> str:
        return read_page_text(file_path, page_num)

    def render_indicator_page_png(self, indicator_id: int, page_num: int | None = None) -> bytes | None:
        ind = self.indicator_repo.get_indicator(indicator_id)
        if not ind:
            return None
        target_page = page_num or ind.get("page_num")
        terms: list[str] = []
        val = (ind.get("value") or "").strip()
        if val and val != NONE_VALUE:
            terms.append(val)
            terms.extend(value_number_tokens(val))
        ev = (ind.get("evidence") or "").strip()
        if ev and ev != NONE_VALUE:
            terms.append(ev[:40])
        return render_page_png(ind.get("file_path"), target_page, highlight_terms=terms)

    def render_report_page_png(
        self,
        report_id: int,
        page_num: int,
        highlight_terms: list[str] | None = None,
    ) -> bytes | None:
        rep = self.report_repo.get_report(report_id)
        if not rep:
            return None
        return render_page_png(rep.get("file_path"), page_num, highlight_terms=highlight_terms or ())

    @staticmethod
    def suggest_rule(metric_type: str, old_value: str, new_value: str, evidence: str, note: str) -> dict | None:
        return suggest_rule_from_correction(metric_type, old_value, new_value, evidence, note)

    def correct_indicator(
        self,
        indicator_id: int,
        value: str,
        engineer_code: str,
        note: str = "",
        page_num: int | None = None,
        evidence: str | None = None,
    ) -> bool:
        with self.indicator_repo.db.transaction():
            ok = self.indicator_repo.correct_indicator(
                indicator_id=indicator_id,
                value=value,
                engineer=engineer_code,
                note=note,
                page_num=page_num,
                evidence=evidence,
            )
            if ok:
                self.audit_repo.resolve_task_by_indicator(indicator_id, resolution_note=note or "人工補正完成")
                self.audit_repo.log_operation(
                    operator_code=engineer_code,
                    role="engineer",
                    action="ESG-05_CORRECT",
                    detail=f"indicator_id={indicator_id}, value={value}",
                )
        return ok

    # ---------- ExtractionRule 清冊 ----------
    def list_rules(self) -> list[dict]:
        return self.indicator_repo.list_rules()

    def add_rule(self, metric_type: str, rule_kind: str, pattern: str, description: str, operator_code: str) -> int:
        rid = self.indicator_repo.add_rule(metric_type, rule_kind, pattern, description, updated_by=operator_code)
        self.audit_repo.log_operation(
            operator_code=operator_code,
            role="engineer",
            action="RULE_ADD",
            detail=f"rule_id={rid}, kind={rule_kind}, pattern={pattern}",
        )
        return rid

    def toggle_rule(self, rule_id: int, is_active: bool, operator_code: str) -> None:
        self.indicator_repo.toggle_rule(rule_id, is_active, updated_by=operator_code)
        self.audit_repo.log_operation(
            operator_code=operator_code,
            role="engineer",
            action="RULE_TOGGLE",
            detail=f"rule_id={rule_id}, is_active={is_active}",
        )

    # ---------- ESG-07 指導教授抽驗與 G2 達成度 ----------
    def get_g2_dashboard(self) -> dict:
        companies = self.report_repo.count_companies()
        reports = self.report_repo.count_reports()
        pending_tasks = len(self.audit_repo.list_tasks(status="OPEN"))
        summary = self.audit_repo.audit_summary()
        return {
            "companies": companies,
            "reports": reports,
            "pending_tasks": pending_tasks,
            "audited": summary["audited"],
            "passed": summary["passed"],
            "accuracy": summary["accuracy"],
            "g2_companies_ok": companies >= 20,
            "g2_audit_ok": summary["audited"] >= 30 and (summary["accuracy"] or 0.0) >= 0.9,
        }

    def sample_for_audit(self, n: int, seed: int | None = None) -> list[dict]:
        return self.audit_repo.sample_for_audit(n, seed=seed)

    def submit_audit(self, indicator_id: int, auditor_code: str, result: str, notes: str = "") -> int:
        aid = self.audit_repo.add_audit(indicator_id, auditor_code, result, notes)
        self.audit_repo.log_operation(
            operator_code=auditor_code,
            role="supervisor",
            action="ESG-07_AUDIT",
            detail=f"indicator_id={indicator_id}, result={result}",
        )
        return aid

    def list_audits(self) -> list[dict]:
        return self.audit_repo.list_audits()

    def list_operation_logs(self, limit: int = 100) -> list[dict]:
        return self.audit_repo.list_operation_logs(limit=limit)
