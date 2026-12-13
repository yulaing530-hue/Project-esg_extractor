"""
Layer 3: Data Management Layer - 單據碳盤查與報銷稽核倉儲 (BillRepository)
"""

from __future__ import annotations

from typing import Any

from data_access.database import DatabaseManager


class BillRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def insert_bill(
        self,
        org_unit: str,
        bill_type: str,
        vendor: str,
        invoice_no: str,
        account_no: str,
        billing_period: str,
        usage_amount: float,
        usage_unit: str,
        amount_twd: float,
        emission_factor: float,
        co2e_kg: float,
        scope_label: str,
        audit_flags: str,
        audit_status: str,
        source_filename: str = "",
        file_hash: str = "",
        raw_evidence: str = "",
        uploaded_by: str = "STU-01",
        file_path: str = "",
        file_mime: str = "",
        review_status: str | None = None,
    ) -> int:
        eff_review = review_status or ("PENDING" if audit_status in ("FLAGGED", "WARNING") else "NONE")
        return self.db.run(
            """INSERT INTO bill_carbon_records
               (org_unit, bill_type, vendor, invoice_no, account_no, billing_period,
                usage_amount, usage_unit, amount_twd, emission_factor, co2e_kg, scope_label,
                audit_flags, audit_status, source_filename, file_hash, file_path, file_mime,
                raw_evidence, uploaded_by, review_status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                org_unit,
                bill_type,
                vendor,
                invoice_no,
                account_no,
                billing_period,
                float(usage_amount),
                usage_unit,
                float(amount_twd),
                float(emission_factor),
                float(co2e_kg),
                scope_label,
                audit_flags,
                audit_status,
                source_filename,
                file_hash,
                file_path,
                file_mime,
                raw_evidence,
                uploaded_by,
                eff_review,
            ),
        )["lastrowid"]

    def get_bill(self, bill_id: int) -> dict | None:
        return self.db.run("SELECT * FROM bill_carbon_records WHERE bill_id = ?", (int(bill_id),), fetch="one")

    def list_bills(
        self,
        org_unit: str | None = None,
        bill_type: str | None = None,
        audit_status: str | None = None,
    ) -> list[dict]:
        sql = "SELECT * FROM bill_carbon_records WHERE 1=1"
        params: list[Any] = []
        if org_unit:
            sql += " AND org_unit LIKE ?"
            params.append(f"%{org_unit}%")
        if bill_type:
            sql += " AND bill_type = ?"
            params.append(bill_type)
        if audit_status:
            sql += " AND audit_status = ?"
            params.append(audit_status)
        sql += " ORDER BY billing_period DESC, bill_id DESC"
        return self.db.run(sql, params, fetch="all")

    def review_bill(self, bill_id: int, decision: str, reviewed_by: str, note: str = "") -> bool:
        res = self.db.run(
            """UPDATE bill_carbon_records
               SET audit_status = ?, review_status = ?, reviewed_by = ?, review_note = ?, reviewed_at = CURRENT_TIMESTAMP
               WHERE bill_id = ?""",
            (decision, decision, reviewed_by, note, int(bill_id)),
        )
        return res.get("rowcount", 0) > 0

    def find_by_invoice_no(self, invoice_no: str) -> list[dict]:
        clean = (invoice_no or "").strip()
        if not clean or clean == "無":
            return []
        return self.db.run(
            "SELECT * FROM bill_carbon_records WHERE invoice_no = ? ORDER BY bill_id",
            (clean,),
            fetch="all",
        )

    def get_avg_usage(self, org_unit: str, bill_type: str) -> float | None:
        row = self.db.run(
            "SELECT AVG(usage_amount) AS avg_u, COUNT(*) AS cnt FROM bill_carbon_records WHERE org_unit = ? AND bill_type = ? AND audit_status != 'REJECTED'",
            (org_unit, bill_type),
            fetch="one",
        )
        if not row or not row.get("cnt"):
            return None
        return float(row["avg_u"]) if row["avg_u"] is not None else None

    def delete_bill(self, bill_id: int) -> bool:
        res = self.db.run("DELETE FROM bill_carbon_records WHERE bill_id = ?", (int(bill_id),))
        return res.get("rowcount", 0) > 0

    def count_bills(self) -> int:
        row = self.db.run("SELECT COUNT(*) AS cnt FROM bill_carbon_records", fetch="one")
        return int(row["cnt"]) if row else 0

    def get_summary(self) -> dict:
        rows = self.list_bills()
        active_rows = [r for r in rows if r.get("audit_status") != "REJECTED"]
        total_co2e_kg = round(sum(float(r.get("co2e_kg") or 0) for r in active_rows), 2)
        total_twd = round(sum(float(r.get("amount_twd") or 0) for r in active_rows), 0)
        pending_review = sum(
            1
            for r in rows
            if r.get("audit_status") in ("FLAGGED", "WARNING") or r.get("review_status") == "PENDING"
        )
        rejected_count = sum(1 for r in rows if r.get("audit_status") == "REJECTED")
        flagged = sum(1 for r in rows if r.get("audit_status") not in ("OK", "APPROVED"))

        by_scope: dict[str, float] = {}
        by_period: dict[str, float] = {}
        by_org_map: dict[str, dict] = {}
        for r in active_rows:
            sc = r.get("scope_label") or "Scope 2"
            co2 = float(r.get("co2e_kg") or 0)
            twd = float(r.get("amount_twd") or 0)
            by_scope[sc] = round(by_scope.get(sc, 0.0) + co2, 2)
            pd = r.get("billing_period") or "未知"
            by_period[pd] = round(by_period.get(pd, 0.0) + co2, 2)
            org = r.get("org_unit") or "未分類單位"
            bucket = by_org_map.setdefault(
                org,
                {"org_unit": org, "co2e_kg": 0.0, "amount_twd": 0.0, "bill_count": 0, "flagged_count": 0},
            )
            bucket["co2e_kg"] = round(bucket["co2e_kg"] + co2, 2)
            bucket["amount_twd"] = round(bucket["amount_twd"] + twd, 0)
            bucket["bill_count"] += 1
            if r.get("audit_status") in ("FLAGGED", "WARNING"):
                bucket["flagged_count"] += 1

        by_org = sorted(by_org_map.values(), key=lambda x: x["co2e_kg"], reverse=True)
        return {
            "total_bills": len(rows),
            "total_co2e_kg": total_co2e_kg,
            "total_amount_twd": total_twd,
            "flagged_count": flagged,
            "pending_review_count": pending_review,
            "rejected_count": rejected_count,
            "by_scope": [{"scope": k, "co2e_kg": v} for k, v in sorted(by_scope.items())],
            "by_period": [{"period": k, "co2e_kg": v} for k, v in sorted(by_period.items())],
            "by_org": by_org,
        }
