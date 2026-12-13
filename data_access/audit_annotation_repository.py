"""
Layer 3: Data Management Layer - 標註任務、抽驗紀錄、使用者與操作日誌倉儲
"""

from __future__ import annotations

import random

from data_access.database import DatabaseManager
from foundation.number_utils import METRIC_TYPES, STATUS_CORRECTED, STATUS_VALIDATED


class AuditAnnotationRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    # ---------- AnnotationTask (ESG-05) ----------
    def create_task(
        self,
        indicator_id: int,
        reason: str,
        assigned_to: str = "ENG-01",
        priority: str = "HIGH",
    ) -> int:
        return self.db.run(
            """INSERT INTO annotation_tasks (indicator_id, assigned_to, priority, status, reason)
               VALUES (?, ?, ?, 'OPEN', ?)""",
            (indicator_id, assigned_to, priority, reason),
        )["lastrowid"]

    def list_tasks(self, status: str | None = None) -> list[dict]:
        sql = """SELECT t.*, i.metric_type, i.value, i.page_num, i.evidence, i.status AS indicator_status,
                        c.name AS company_name, r.year, r.file_path, r.page_count
                 FROM annotation_tasks t
                 JOIN esg_indicators i ON i.indicator_id = t.indicator_id
                 JOIN esg_reports r ON r.report_id = i.report_id
                 JOIN companies c ON c.company_id = r.company_id"""
        params: list = []
        if status:
            sql += " WHERE t.status = ?"
            params.append(status)
        sql += " ORDER BY t.task_id DESC"
        return self.db.run(sql, params, fetch="all")

    def resolve_task_by_indicator(self, indicator_id: int, resolution_note: str = "") -> None:
        self.db.run(
            """UPDATE annotation_tasks
               SET status = 'RESOLVED', resolution_note = ?, resolved_at = CURRENT_TIMESTAMP
               WHERE indicator_id = ? AND status != 'RESOLVED'""",
            (resolution_note, indicator_id),
        )

    # ---------- AuditRecord (ESG-07) ----------
    def sample_for_audit(self, n: int, seed: int | None = None) -> list[dict]:
        pool = self.db.run(
            """SELECT i.*, i.indicator_id AS metric_id, c.name AS company_name, r.year
               FROM esg_indicators i
               JOIN esg_reports r ON r.report_id = i.report_id
               JOIN companies c ON c.company_id = r.company_id
               WHERE i.status IN (?, ?)
               ORDER BY i.indicator_id""",
            (STATUS_VALIDATED, STATUS_CORRECTED),
            fetch="all",
        )
        return random.Random(seed).sample(pool, min(n, len(pool)))

    def add_audit(self, indicator_id: int, auditor_code: str, result: str, notes: str = "") -> int:
        res = result.upper()
        if res not in ("PASS", "FAIL"):
            raise ValueError("result 必須為 PASS 或 FAIL")
        return self.db.run(
            "INSERT INTO audit_records (indicator_id, auditor_code, result, notes) VALUES (?, ?, ?, ?)",
            (indicator_id, auditor_code, res, notes),
        )["lastrowid"]

    def list_audits(self) -> list[dict]:
        rows = self.db.run(
            """SELECT a.*, a.indicator_id AS metric_id, a.auditor_code AS auditor,
                      i.metric_type, i.value, i.page_num, c.name AS company_name, r.year
               FROM audit_records a
               JOIN esg_indicators i ON i.indicator_id = a.indicator_id
               JOIN esg_reports r ON r.report_id = i.report_id
               JOIN companies c ON c.company_id = r.company_id
               ORDER BY a.audit_id DESC""",
            fetch="all",
        )
        for row in rows:
            if row["metric_type"] not in METRIC_TYPES:
                row["metric_type"] = "scope_1_2_emissions"
        return rows

    def audit_summary(self) -> dict:
        latest: dict[int, str] = {}
        for a in sorted(self.list_audits(), key=lambda x: x["audit_id"]):
            latest[a["indicator_id"]] = a["result"]
        total = len(latest)
        passed = sum(1 for v in latest.values() if v == "PASS")
        return {"audited": total, "passed": passed, "accuracy": passed / total if total else None}

    # ---------- User & OperationLog ----------
    def get_user_by_username(self, username: str) -> dict | None:
        return self.db.run("SELECT * FROM users WHERE username = ? AND is_active = 1", (username.strip(),), fetch="one")

    def get_user_by_username_any_status(self, username: str) -> dict | None:
        return self.db.run("SELECT * FROM users WHERE username = ?", (username.strip(),), fetch="one")

    def get_user_by_id(self, user_id: int) -> dict | None:
        return self.db.run(
            "SELECT user_id, username, role, operator_code, display_label, is_active, created_at FROM users WHERE user_id = ?",
            (int(user_id),),
            fetch="one",
        )

    def update_user_role_status(
        self,
        user_id: int,
        role: str | None = None,
        is_active: bool | None = None,
    ) -> bool:
        sets: list[str] = []
        params: list = []
        if role is not None:
            sets.append("role = ?")
            params.append(role)
        if is_active is not None:
            sets.append("is_active = ?")
            params.append(1 if is_active else 0)
        if not sets:
            return False
        params.append(int(user_id))
        res = self.db.run(f"UPDATE users SET {', '.join(sets)} WHERE user_id = ?", params)
        return res.get("rowcount", 0) > 0

    def create_user(
        self,
        username: str,
        password_hash: str,
        salt: str,
        role: str,
        operator_code: str,
        display_label: str,
    ) -> int:
        return self.db.run(
            """INSERT INTO users (username, password_hash, salt, role, operator_code, display_label, is_active)
               VALUES (?, ?, ?, ?, ?, ?, 1)""",
            (username, password_hash, salt, role, operator_code, display_label),
        )["lastrowid"]

    def list_users(self) -> list[dict]:
        return self.db.run(
            "SELECT user_id, username, role, operator_code, display_label, is_active FROM users ORDER BY user_id",
            fetch="all",
        )

    def log_operation(self, operator_code: str, role: str, action: str, detail: str = "") -> int:
        return self.db.run(
            "INSERT INTO operation_logs (operator_code, role, action, detail) VALUES (?, ?, ?, ?)",
            (operator_code or "SYSTEM", role or "system", action, detail),
        )["lastrowid"]

    def list_operation_logs(self, limit: int = 100) -> list[dict]:
        return self.db.run(
            "SELECT * FROM operation_logs ORDER BY log_id DESC LIMIT ?",
            (int(limit),),
            fetch="all",
        )
