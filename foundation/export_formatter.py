"""
Layer 5: Foundation Layer - 報表匯出格式化工具 (ExportFormatter)
提供 CSV (utf-8-sig 支援 Excel) 與 JSON 匯出位元組轉換。
"""

from __future__ import annotations

import csv
import io
import json


def rows_to_csv_bytes(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    if rows:
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def rows_to_json_bytes(rows: list[dict]) -> bytes:
    return json.dumps(rows, ensure_ascii=False, indent=2, default=str).encode("utf-8")


class ExportFormatter:
    @staticmethod
    def to_csv(rows: list[dict]) -> bytes:
        return rows_to_csv_bytes(rows)

    @staticmethod
    def to_json(rows: list[dict]) -> bytes:
        return rows_to_json_bytes(rows)
