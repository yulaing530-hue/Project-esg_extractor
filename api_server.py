"""
S14 容器規格後端 API 服務 (監聽 0.0.0.0:8000，路由保留 /api 前綴)
提供健康檢查與唯讀資料查詢端點，供 Traefik (/api/*) 轉發。
"""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from data_access import AuditAnnotationRepository, DatabaseManager, IndicatorRepository, ReportRepository, seed_if_empty
from domain import ComparisonExportController, QualityAuditController
from foundation import ConfigManager


def create_app_context() -> dict:
    cfg = ConfigManager()
    db = DatabaseManager(cfg.db_url)
    seed_if_empty(db)
    report_repo = ReportRepository(db)
    indicator_repo = IndicatorRepository(db)
    audit_repo = AuditAnnotationRepository(db)
    return {
        "report_repo": report_repo,
        "compare_ctrl": ComparisonExportController(report_repo, indicator_repo, audit_repo),
        "quality_ctrl": QualityAuditController(report_repo, indicator_repo, audit_repo),
    }


def make_handler(ctx: dict):
    class ESGAPIHandler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, payload: dict | list) -> None:
            body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path.rstrip("/") or "/"
            if path == "/api/health":
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "service": "esg-extractor-api",
                        "companies": ctx["report_repo"].count_companies(),
                    },
                )
            elif path == "/api/companies":
                self._send_json(200, {"companies": ctx["compare_ctrl"].list_companies()})
            elif path == "/api/comparison":
                self._send_json(200, {"items": ctx["compare_ctrl"].get_comparison()})
            elif path == "/api/audit/summary":
                self._send_json(200, ctx["quality_ctrl"].get_g2_dashboard())
            else:
                self._send_json(404, {"error": "Not Found", "path": path})

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    return ESGAPIHandler


def run_server(host: str | None = None, port: int | None = None) -> None:
    bind_host = host or os.environ.get("HOST", "0.0.0.0")
    bind_port = int(port or os.environ.get("API_PORT", os.environ.get("PORT", "8000")))
    ctx = create_app_context()
    server = ThreadingHTTPServer((bind_host, bind_port), make_handler(ctx))
    print(f"ESG API server listening on http://{bind_host}:{bind_port}/api/health")
    server.serve_forever()


if __name__ == "__main__":
    run_server()
