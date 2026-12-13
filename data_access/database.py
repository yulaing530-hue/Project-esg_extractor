"""
Layer 3: Data Management Layer - 資料庫連線與 Schema 管理 (DatabaseManager)
支援 SQLite (本機開發) 與 MySQL 8.4 (系上 Docker Container)，建立 7 核心領域表 + operation_logs。
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterable
from urllib.parse import unquote, urlparse

from foundation.config_manager import ConfigManager


class DatabaseManager:
    def __init__(self, url: str | None = None) -> None:
        cfg = ConfigManager()
        self.url = url or cfg.db_url
        self.is_mysql = self.url.startswith("mysql")
        self._local = threading.local()
        self._all_conns: list[Any] = []
        self._conns_lock = threading.Lock()
        self._init_schema()

    @property
    def display_url(self) -> str:
        return ConfigManager.mask_db_url(self.url)

    def _new_connection(self):
        if self.is_mysql:
            import pymysql

            u = urlparse(self.url)
            return pymysql.connect(
                host=u.hostname,
                port=u.port or 3306,
                user=unquote(u.username or ""),
                password=unquote(u.password or ""),
                database=u.path.lstrip("/"),
                charset="utf8mb4",
                cursorclass=pymysql.cursors.DictCursor,
            )
        path = self.url.removeprefix("sqlite:///")
        if path != ":memory:" and os.path.dirname(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        if path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def _get_conn(self):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._new_connection()
            self._local.conn = conn
            with self._conns_lock:
                self._all_conns.append(conn)
        elif self.is_mysql:
            conn.ping(reconnect=True)
        return conn

    def close_local_connection(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            self._local.conn = None

    def close(self) -> None:
        with self._conns_lock:
            conns = list(self._all_conns)
            self._all_conns.clear()
        for conn in conns:
            try:
                conn.close()
            except Exception:
                pass
        self._local.conn = None

    @contextmanager
    def transaction(self):
        conn = self._get_conn()
        nested = bool(getattr(self._local, "in_tx", False))
        if nested:
            yield conn
            return
        self._local.in_tx = True
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            self._local.in_tx = False

    def run(self, sql: str, params: Iterable = (), fetch: str | None = None) -> Any:
        if self.is_mysql:
            sql = sql.replace("?", "%s")
        conn = self._get_conn()
        cur = conn.cursor()
        cur.execute(sql, tuple(params))
        if fetch == "all":
            result: Any = [dict(r) for r in cur.fetchall()]
        elif fetch == "one":
            row = cur.fetchone()
            result = dict(row) if row else None
        else:
            result = {"lastrowid": cur.lastrowid, "rowcount": cur.rowcount}
        if not getattr(self._local, "in_tx", False):
            conn.commit()
        return result

    def _init_schema(self) -> None:
        if self.is_mysql:
            pk = "INT PRIMARY KEY AUTO_INCREMENT"
            suffix = " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        else:
            pk = "INTEGER PRIMARY KEY AUTOINCREMENT"
            suffix = ""

        ddl = [
            f"""CREATE TABLE IF NOT EXISTS companies (
                company_id {pk},
                name VARCHAR(255) NOT NULL UNIQUE,
                stock_code VARCHAR(32) DEFAULT '',
                sector VARCHAR(120) DEFAULT '半導體產業',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ){suffix}""",
            f"""CREATE TABLE IF NOT EXISTS esg_reports (
                report_id {pk},
                company_id INT NOT NULL,
                year INT NOT NULL,
                language VARCHAR(16) NOT NULL DEFAULT 'zh-TW',
                filename VARCHAR(255) NOT NULL,
                file_hash VARCHAR(64) NOT NULL UNIQUE,
                file_path VARCHAR(500),
                source_type VARCHAR(32) NOT NULL DEFAULT 'PDF',
                source_url VARCHAR(500) DEFAULT '',
                page_count INT DEFAULT 0,
                status VARCHAR(32) NOT NULL,
                uploaded_by VARCHAR(64),
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(company_id)
            ){suffix}""",
            f"""CREATE TABLE IF NOT EXISTS esg_indicators (
                indicator_id {pk},
                report_id INT NOT NULL,
                metric_type VARCHAR(64) NOT NULL,
                value VARCHAR(255),
                unit VARCHAR(64) DEFAULT '',
                page_num INT,
                evidence TEXT,
                confidence_score DOUBLE DEFAULT 1.0,
                status VARCHAR(32) NOT NULL,
                review_reason TEXT,
                updated_by VARCHAR(64),
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (report_id) REFERENCES esg_reports(report_id)
            ){suffix}""",
            f"""CREATE TABLE IF NOT EXISTS extraction_rules (
                rule_id {pk},
                metric_type VARCHAR(64) NOT NULL,
                rule_kind VARCHAR(32) NOT NULL,
                pattern VARCHAR(255) NOT NULL,
                description VARCHAR(255) DEFAULT '',
                is_active INT NOT NULL DEFAULT 1,
                updated_by VARCHAR(64) DEFAULT 'SYSTEM',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ){suffix}""",
            f"""CREATE TABLE IF NOT EXISTS annotation_tasks (
                task_id {pk},
                indicator_id INT NOT NULL,
                assigned_to VARCHAR(64) DEFAULT 'ENG-01',
                priority VARCHAR(16) NOT NULL DEFAULT 'NORMAL',
                status VARCHAR(32) NOT NULL DEFAULT 'OPEN',
                reason TEXT,
                resolution_note TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                resolved_at TIMESTAMP NULL,
                FOREIGN KEY (indicator_id) REFERENCES esg_indicators(indicator_id)
            ){suffix}""",
            f"""CREATE TABLE IF NOT EXISTS audit_records (
                audit_id {pk},
                indicator_id INT NOT NULL,
                auditor_code VARCHAR(64) NOT NULL,
                result VARCHAR(8) NOT NULL,
                notes TEXT,
                audited_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (indicator_id) REFERENCES esg_indicators(indicator_id)
            ){suffix}""",
            f"""CREATE TABLE IF NOT EXISTS users (
                user_id {pk},
                username VARCHAR(64) NOT NULL UNIQUE,
                password_hash VARCHAR(128) NOT NULL,
                salt VARCHAR(64) NOT NULL,
                role VARCHAR(32) NOT NULL,
                operator_code VARCHAR(32) NOT NULL UNIQUE,
                display_label VARCHAR(120) NOT NULL,
                is_active INT NOT NULL DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ){suffix}""",
            f"""CREATE TABLE IF NOT EXISTS operation_logs (
                log_id {pk},
                operator_code VARCHAR(32) NOT NULL,
                role VARCHAR(32) NOT NULL,
                action VARCHAR(64) NOT NULL,
                detail TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ){suffix}""",
            f"""CREATE TABLE IF NOT EXISTS api_quota_usage (
                usage_date VARCHAR(16) PRIMARY KEY,
                calls_used INT NOT NULL DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ){suffix}""",
            f"""CREATE TABLE IF NOT EXISTS bill_carbon_records (
                bill_id {pk},
                org_unit VARCHAR(120) NOT NULL,
                bill_type VARCHAR(32) NOT NULL,
                vendor VARCHAR(120) DEFAULT '',
                invoice_no VARCHAR(64) DEFAULT '',
                account_no VARCHAR(64) DEFAULT '',
                billing_period VARCHAR(32) DEFAULT '',
                usage_amount DOUBLE NOT NULL DEFAULT 0,
                usage_unit VARCHAR(32) DEFAULT '',
                amount_twd DOUBLE NOT NULL DEFAULT 0,
                emission_factor DOUBLE NOT NULL DEFAULT 0,
                co2e_kg DOUBLE NOT NULL DEFAULT 0,
                scope_label VARCHAR(32) DEFAULT 'Scope 2',
                audit_flags TEXT,
                audit_status VARCHAR(32) NOT NULL DEFAULT 'OK',
                source_filename VARCHAR(255) DEFAULT '',
                file_hash VARCHAR(64) DEFAULT '',
                file_path VARCHAR(500) DEFAULT '',
                file_mime VARCHAR(64) DEFAULT '',
                raw_evidence TEXT,
                uploaded_by VARCHAR(64) DEFAULT 'STU-01',
                review_status VARCHAR(32) NOT NULL DEFAULT 'NONE',
                reviewed_by VARCHAR(64) DEFAULT '',
                review_note TEXT,
                reviewed_at TIMESTAMP NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ){suffix}""",
        ]
        for sql in ddl:
            self.run(sql)

        self._ensure_bill_columns()

        indexes = [
            ("idx_reports_company", "esg_reports(company_id)"),
            ("idx_indicators_report_status", "esg_indicators(report_id, status, metric_type)"),
            ("idx_tasks_status_ind", "annotation_tasks(status, indicator_id)"),
            ("idx_audits_ind", "audit_records(indicator_id)"),
            ("idx_logs_created", "operation_logs(created_at)"),
            ("idx_bills_invoice", "bill_carbon_records(invoice_no)"),
            ("idx_bills_org_period", "bill_carbon_records(org_unit, billing_period)"),
        ]
        for idx_name, target in indexes:
            if self.is_mysql:
                try:
                    self.run(f"CREATE INDEX {idx_name} ON {target}")
                except Exception as exc:
                    if getattr(exc, "args", [None])[0] != 1061:
                        raise
            else:
                self.run(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {target}")

    def _ensure_bill_columns(self) -> None:
        bill_cols = [
            ("file_path", "VARCHAR(500) DEFAULT ''"),
            ("file_mime", "VARCHAR(64) DEFAULT ''"),
            ("review_status", "VARCHAR(32) NOT NULL DEFAULT 'NONE'"),
            ("reviewed_by", "VARCHAR(64) DEFAULT ''"),
            ("review_note", "TEXT"),
            ("reviewed_at", "TIMESTAMP NULL"),
        ]
        if self.is_mysql:
            existing = {
                r["COLUMN_NAME"]
                for r in self.run(
                    "SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bill_carbon_records'",
                    fetch="all",
                )
            }
        else:
            existing = {r["name"] for r in self.run("PRAGMA table_info(bill_carbon_records)", fetch="all")}

        for col_name, col_def in bill_cols:
            if col_name not in existing:
                self.run(f"ALTER TABLE bill_carbon_records ADD COLUMN {col_name} {col_def}")
        self.run(
            "UPDATE bill_carbon_records SET review_status = 'PENDING' WHERE audit_status IN ('FLAGGED', 'WARNING') AND (review_status IS NULL OR review_status = '' OR review_status = 'NONE')"
        )
