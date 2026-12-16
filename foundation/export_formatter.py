"""
Layer 5: Foundation Layer - 報表匯出格式化工具 (ExportFormatter)
提供 CSV (utf-8-sig 支援 Excel) 與 JSON 匯出位元組轉換。
"""

from __future__ import annotations

import csv
import io
import json


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_csv_cell(val):
    if isinstance(val, str) and val and val[0] in _FORMULA_PREFIXES:
        if val[0] == "-" and val[1:].replace(".", "", 1).replace(",", "").isdigit():
            return val
        return "'" + val
    return val


def rows_to_csv_bytes(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    if rows:
        fieldnames = list(rows[0].keys())
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _sanitize_csv_cell(v) for k, v in row.items()})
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
