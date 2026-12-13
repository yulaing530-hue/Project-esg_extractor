"""
Layer 3: Data Management Layer - 企業與報告資料倉儲 (ReportRepository)
"""

from __future__ import annotations

from data_access.database import DatabaseManager
from foundation.number_utils import REPORT_PROCESSING


class ReportRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def get_or_create_company(self, name: str, stock_code: str = "", sector: str = "半導體產業") -> int:
        clean = name.strip()
        row = self.db.run("SELECT company_id FROM companies WHERE name = ?", (clean,), fetch="one")
        if row:
            return row["company_id"]
        return self.db.run(
            "INSERT INTO companies (name, stock_code, sector) VALUES (?, ?, ?)",
            (clean, stock_code, sector),
        )["lastrowid"]

    def list_companies(self) -> list[str]:
        rows = self.db.run(
            """SELECT DISTINCT c.name FROM companies c
               JOIN esg_reports r ON r.company_id = c.company_id
               ORDER BY c.name""",
            fetch="all",
        )
        return [r["name"] for r in rows]

    def list_company_records(self) -> list[dict]:
        return self.db.run("SELECT * FROM companies ORDER BY name", fetch="all")

    def count_companies(self) -> int:
        row = self.db.run(
            "SELECT COUNT(DISTINCT company_id) AS cnt FROM esg_reports",
            fetch="one",
        )
        return int(row["cnt"]) if row else 0

    def count_reports(self) -> int:
        row = self.db.run("SELECT COUNT(*) AS cnt FROM esg_reports", fetch="one")
        return int(row["cnt"]) if row else 0

    def find_report_by_hash(self, file_hash: str) -> dict | None:
        return self.db.run(
            """SELECT r.*, c.name AS company_name
               FROM esg_reports r JOIN companies c ON c.company_id = r.company_id
               WHERE r.file_hash = ?""",
            (file_hash,),
            fetch="one",
        )

    def get_report(self, report_id: int) -> dict | None:
        return self.db.run(
            """SELECT r.*, c.name AS company_name
               FROM esg_reports r JOIN companies c ON c.company_id = r.company_id
               WHERE r.report_id = ?""",
            (report_id,),
            fetch="one",
        )

    def insert_report(
        self,
        company_name: str,
        year: int,
        filename: str,
        file_hash: str,
        file_path: str | None,
        page_count: int,
        uploaded_by: str = "STU-01",
        language: str = "zh-TW",
        source_type: str = "PDF",
        source_url: str = "",
        stock_code: str = "",
        sector: str = "半導體產業",
    ) -> int:
        company_id = self.get_or_create_company(company_name, stock_code=stock_code, sector=sector)
        return self.db.run(
            """INSERT INTO esg_reports
               (company_id, year, language, filename, file_hash, file_path, source_type, source_url, page_count, status, uploaded_by)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                company_id,
                int(year),
                language,
                filename,
                file_hash,
                file_path,
                source_type,
                source_url,
                int(page_count),
                REPORT_PROCESSING,
                uploaded_by,
            ),
        )["lastrowid"]

    def update_report_status(self, report_id: int, status: str) -> None:
        self.db.run("UPDATE esg_reports SET status = ? WHERE report_id = ?", (status, report_id))

    def delete_report(self, report_id: int) -> None:
        with self.db.transaction():
            self.db.run(
                "DELETE FROM audit_records WHERE indicator_id IN (SELECT indicator_id FROM esg_indicators WHERE report_id = ?)",
                (report_id,),
            )
            self.db.run(
                "DELETE FROM annotation_tasks WHERE indicator_id IN (SELECT indicator_id FROM esg_indicators WHERE report_id = ?)",
                (report_id,),
            )
            self.db.run("DELETE FROM esg_indicators WHERE report_id = ?", (report_id,))
            self.db.run("DELETE FROM esg_reports WHERE report_id = ?", (report_id,))
