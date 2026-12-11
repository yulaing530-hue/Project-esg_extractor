"""
Layer 3: Data Management Layer - 資料庫連線與 Schema 管理 (DatabaseManager)
支援 SQLite (本機開發) 與 MySQL 8.4 (系上 Docker Container)，建立 7 核心領域表 + operation_logs。
"""

from __future__ import annotations

import os
import sqlite3
from typing import Any, Iterable
from urllib.parse import unquote, urlparse

from foundation.config_manager import ConfigManager


class DatabaseManager:
    def __init__(self, url: str | None = None) -> None:
        cfg = ConfigManager()
        self.url = url or cfg.db_url
        self.is_mysql = self.url.startswith("mysql")
        self._init_schema()

    @property
    def display_url(self) -> str:
        return ConfigManager.mask_db_url(self.url)

    def _connect(self):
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
        if os.path.dirname(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def run(self, sql: str, params: Iterable = (), fetch: str | None = None) -> Any:
        if self.is_mysql:
            sql = sql.replace("?", "%s")
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute(sql, tuple(params))
            if fetch == "all":
                result: Any = [dict(r) for r in cur.fetchall()]
            elif fetch == "one":
                row = cur.fetchone()
                result = dict(row) if row else None
            else:
                result = {"lastrowid": cur.lastrowid, "rowcount": cur.rowcount}
            conn.commit()
            return result
        finally:
            conn.close()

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
                resolution_note TEXT DEFAULT '',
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
        ]
        for sql in ddl:
            self.run(sql)
