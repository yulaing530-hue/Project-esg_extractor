"""
Layer 3: Data Management Layer - 指標與萃取規則倉儲 (IndicatorRepository)
"""

from __future__ import annotations

from typing import Any, Iterable

from data_access.database import DatabaseManager
from foundation.number_utils import (
    METRIC_TYPES,
    NONE_VALUE,
    REPORT_COMPLETED,
    REPORT_NEEDS_REVIEW,
    STATUS_CORRECTED,
    STATUS_VALIDATED,
    pick_best,
    to_mwh,
    to_percent,
    to_tonnes,
)


class IndicatorRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def add_indicator(
        self,
        report_id: int,
        metric_type: str,
        value: str,
        page_num: int | None,
        evidence: str | None,
        status: str,
        review_reason: str | None = None,
        updated_by: str = "AUTO_PIPELINE",
        confidence_score: float = 1.0,
        unit: str = "",
    ) -> int:
        if metric_type not in METRIC_TYPES:
            raise ValueError(f"未知指標類型：{metric_type}")
        return self.db.run(
            """INSERT INTO esg_indicators
               (report_id, metric_type, value, unit, page_num, evidence, confidence_score, status, review_reason, updated_by)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (report_id, metric_type, value, unit, page_num, evidence, float(confidence_score), status, review_reason, updated_by),
        )["lastrowid"]

    def get_indicator(self, indicator_id: int) -> dict | None:
        rows = self.list_indicators(indicator_id=indicator_id)
        return rows[0] if rows else None

    def list_indicators(
        self,
        company: str | None = None,
        year: int | None = None,
        language: str | None = None,
        statuses: Iterable[str] | None = None,
        report_id: int | None = None,
        metric_type: str | None = None,
        indicator_id: int | None = None,
    ) -> list[dict]:
        sql = """SELECT i.*, i.indicator_id AS metric_id,
                        c.name AS company_name, c.stock_code, c.sector,
                        r.year, r.language, r.filename, r.file_path, r.page_count, r.source_type, r.source_url
                 FROM esg_indicators i
                 JOIN esg_reports r ON r.report_id = i.report_id
                 JOIN companies c ON c.company_id = r.company_id
                 WHERE 1=1"""
        params: list[Any] = []
        if company:
            sql += " AND c.name LIKE ?"
            params.append(f"%{company}%")
        if year:
            sql += " AND r.year = ?"
            params.append(int(year))
        if language:
            sql += " AND r.language = ?"
            params.append(language)
        if statuses:
            st_list = list(statuses)
            sql += f" AND i.status IN ({','.join('?' * len(st_list))})"
            params.extend(st_list)
        if report_id is not None:
            sql += " AND i.report_id = ?"
            params.append(report_id)
        if metric_type:
            sql += " AND i.metric_type = ?"
            params.append(metric_type)
        if indicator_id is not None:
            sql += " AND i.indicator_id = ?"
            params.append(indicator_id)
        sql += " ORDER BY c.name, r.year DESC, i.metric_type, i.indicator_id"
        return self.db.run(sql, params, fetch="all")

    def correct_indicator(
        self,
        indicator_id: int,
        value: str,
        engineer: str,
        note: str = "",
        page_num: int | None = None,
        evidence: str | None = None,
    ) -> bool:
        cur = self.get_indicator(indicator_id)
        if not cur:
            return False
        self.db.run(
            """UPDATE esg_indicators
               SET value = ?, page_num = ?, evidence = ?, confidence_score = 1.0,
                   status = ?, review_reason = ?, updated_by = ?, updated_at = CURRENT_TIMESTAMP
               WHERE indicator_id = ?""",
            (
                value,
                page_num if page_num is not None else cur["page_num"],
                evidence if evidence is not None else cur["evidence"],
                STATUS_CORRECTED,
                note,
                engineer,
                indicator_id,
            ),
        )
        self.refresh_report_status(cur["report_id"])
        return True

    def refresh_report_status(self, report_id: int) -> str:
        rows = self.list_indicators(report_id=report_id, statuses=[STATUS_VALIDATED, STATUS_CORRECTED])
        done = {r["metric_type"] for r in rows}
        status = REPORT_COMPLETED if done >= set(METRIC_TYPES) else REPORT_NEEDS_REVIEW
        self.db.run("UPDATE esg_reports SET status = ? WHERE report_id = ?", (status, report_id))
        return status

    def comparison_table(self, companies: Iterable[str] | None = None) -> list[dict]:
        rows = self.list_indicators(statuses=[STATUS_VALIDATED, STATUS_CORRECTED])
        if companies:
            wanted = set(companies)
            rows = [r for r in rows if r["company_name"] in wanted]
        by_report: dict[int, dict[str, list[dict]]] = {}
        for r in rows:
            by_report.setdefault(r["report_id"], {}).setdefault(r["metric_type"], []).append(r)

        out = []
        for report_id, groups in by_report.items():
            any_row = next(iter(groups.values()))[0]
            item = {
                "report_id": report_id,
                "company_name": any_row["company_name"],
                "sector": any_row.get("sector", "半導體產業"),
                "year": any_row["year"],
                "language": any_row["language"],
            }
            for mt in METRIC_TYPES:
                best = pick_best(groups.get(mt, []))
                item[mt] = best["value"] if best else NONE_VALUE
                item[f"{mt}_page"] = best["page_num"] if best else None
                item[f"{mt}_status"] = best["status"] if best else None
            item["emissions_tonnes"] = to_tonnes(item["scope_1_2_emissions"])
            item["water_pct"] = to_percent(item["water_recycling_rate"])
            item["renewable_pct"] = to_percent(item["renewable_energy_ratio"])
            item["waste_pct"] = to_percent(item["waste_recycling_rate"])
            item["electricity_mwh"] = to_mwh(item["electricity_consumption"])
            out.append(item)
        return sorted(out, key=lambda x: (x["company_name"], -x["year"]))

    # ---------- ExtractionRule CRUD ----------
    def list_rules(self, active_only: bool = False) -> list[dict]:
        sql = "SELECT * FROM extraction_rules"
        if active_only:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY rule_kind, metric_type, rule_id"
        return self.db.run(sql, fetch="all")

    def add_rule(
        self,
        metric_type: str,
        rule_kind: str,
        pattern: str,
        description: str = "",
        updated_by: str = "ENG-01",
    ) -> int:
        return self.db.run(
            """INSERT INTO extraction_rules (metric_type, rule_kind, pattern, description, is_active, updated_by)
               VALUES (?, ?, ?, ?, 1, ?)""",
            (metric_type, rule_kind, pattern.strip(), description.strip(), updated_by),
        )["lastrowid"]

    def toggle_rule(self, rule_id: int, is_active: bool, updated_by: str = "ENG-01") -> None:
        self.db.run(
            "UPDATE extraction_rules SET is_active = ?, updated_by = ?, updated_at = CURRENT_TIMESTAMP WHERE rule_id = ?",
            (1 if is_active else 0, updated_by, rule_id),
        )

    def get_active_patterns(self, rule_kind: str) -> list[str]:
        rows = self.db.run(
            "SELECT pattern FROM extraction_rules WHERE rule_kind = ? AND is_active = 1 ORDER BY rule_id",
            (rule_kind,),
            fetch="all",
        )
        return [r["pattern"] for r in rows]
