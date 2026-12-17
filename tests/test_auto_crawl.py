"""
路線 2 單元與整合測試：
1. SSRF 阻擋（localhost / 127.0.0.1 / 169.254.169.254 / file://）與非 PDF / 超大檔案檢查
2. auto_crawl_esg（mock search_fn）寫入資料庫、缺項補 NONE_VALUE、進入比較表
3. /api/reports/auto-crawl 與 /api/reports/fetch-pdf 之 RBAC（訪客 403、學生 200）與 SSRF 拒絕
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api_server import create_app_context, make_handler  # noqa: E402
from data_access import (  # noqa: E402
    AuditAnnotationRepository,
    DatabaseManager,
    FileStorageDAO,
    IndicatorRepository,
    ReportRepository,
    seed_if_empty,
)
from domain import ComparisonExportController, ESGExtractorController  # noqa: E402
from external import APIQuotaMonitor, ExternalLLMGateway, PDFParserService, WebFallbackClient  # noqa: E402
from foundation import NONE_VALUE  # noqa: E402


class TestAutoCrawlAndSafePdf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_url = f"sqlite:///{os.path.join(self.tmp, 'auto_crawl.db')}"
        self.db = DatabaseManager(self.db_url)
        self.report_repo = ReportRepository(self.db)
        self.indicator_repo = IndicatorRepository(self.db)
        self.audit_repo = AuditAnnotationRepository(self.db)
        self.file_dao = FileStorageDAO(os.path.join(self.tmp, "uploads"))
        seed_if_empty(self.db)

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_ssrf_url_validation_blocks_private_and_local_hosts(self):
        blocked = [
            "",
            "file:///etc/passwd",
            "ftp://example.com/report.pdf",
            "http://127.0.0.1/report.pdf",
            "http://localhost:8000/report.pdf",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/internal.pdf",
            "http://192.168.1.5/internal.pdf",
            "http://metadata.google.internal/computeMetadata/v1/",
        ]
        for bad_url in blocked:
            with self.assertRaises(ValueError, msg=f"Should block: {bad_url}"):
                WebFallbackClient.validate_public_url(bad_url)

    def test_download_pdf_safely_rejects_non_pdf_and_oversize(self):
        class _FakeResp:
            def __init__(self, payload: bytes, headers: dict[str, str] | None = None):
                self._payload = payload
                self._pos = 0
                self.headers = headers or {}

            def read(self, n: int = -1) -> bytes:
                if self._pos >= len(self._payload):
                    return b""
                end = len(self._payload) if n < 0 else min(len(self._payload), self._pos + n)
                chunk = self._payload[self._pos : end]
                self._pos = end
                return chunk

            def geturl(self) -> str:
                return "https://example.com/esg_2024.pdf"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class _FakeOpener:
            def __init__(self, resp):
                self._resp = resp

            def open(self, req, timeout=20.0):
                return self._resp

        with (
            patch("external.web_fallback_client.validate_public_url", side_effect=lambda u: u),
            patch("urllib.request.build_opener", return_value=_FakeOpener(_FakeResp(b"<html>Not a PDF</html>"))),
        ):
            with self.assertRaises(ValueError):
                WebFallbackClient.download_pdf_safely("https://example.com/esg_2024.pdf")

        with (
            patch("external.web_fallback_client.validate_public_url", side_effect=lambda u: u),
            patch(
                "urllib.request.build_opener",
                return_value=_FakeOpener(_FakeResp(b"%PDF-1.4\n...", {"Content-Length": str(35 * 1024 * 1024)})),
            ),
        ):
            with self.assertRaises(ValueError):
                WebFallbackClient.download_pdf_safely("https://example.com/huge.pdf", max_bytes=30 * 1024 * 1024)

    def test_auto_crawl_esg_persists_metrics_and_none_values(self):
        def _mock_search(company: str, year: int, language: str) -> dict:
            return {
                "company_official_name": "鴻海科技集團 Hon Hai",
                "stock_code": "2317",
                "sector": "電子代工服務",
                "report_year": year,
                "scope_1_2_emissions": "1,520,000 公噸CO2e",
                "water_recycling_rate": NONE_VALUE,
                "renewable_energy_ratio": "42.5%",
                "waste_recycling_rate": "91.2%",
                "electricity_consumption": "4,100,000 MWh",
                "evidence": "2024 鴻海永續報告書揭露範疇一二排放量 152 萬公噸、綠電比例 42.5%。",
                "pdf_candidates": [{"title": "鴻海 2024 永續報告書", "url": "https://www.honhai.com/esg_2024.pdf"}],
                "sources": [{"title": "鴻海永續官網", "url": "https://www.honhai.com/zh-tw/csr"}],
            }

        ctrl = ESGExtractorController(
            report_repo=self.report_repo,
            indicator_repo=self.indicator_repo,
            audit_repo=self.audit_repo,
            file_dao=self.file_dao,
            pdf_service=PDFParserService(),
            llm_gateway=ExternalLLMGateway(search_fn=_mock_search, quota_monitor=APIQuotaMonitor()),
            web_fallback_client=WebFallbackClient(),
        )
        res = ctrl.auto_crawl_esg("鴻海", 2024, uploaded_by="STU-01")
        self.assertEqual(res["status"], "COMPLETED")
        self.assertEqual(res["company_name"], "鴻海科技集團 Hon Hai")
        self.assertEqual(len(res["metrics"]), 5)
        self.assertEqual(len(res["pdf_candidates"]), 1)
        self.assertEqual(len(res["sources"]), 1)

        comp = ComparisonExportController(self.report_repo, self.indicator_repo, self.audit_repo)
        rows = comp.get_comparison(["鴻海科技集團 Hon Hai"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["scope_1_2_emissions"], "1,520,000 公噸CO2e")
        self.assertEqual(rows[0]["water_recycling_rate"], NONE_VALUE)

    def test_api_auto_crawl_rbac_and_fetch_pdf_ssrf_block(self):
        ctx = create_app_context(
            db_url=self.db_url,
            upload_dir=os.path.join(self.tmp, "api_uploads"),
        )
        ctx["search_fn"] = lambda company, year, lang: {
            "company_official_name": f"{company}股份有限公司",
            "stock_code": "2308",
            "sector": "電源管理",
            "report_year": year,
            "scope_1_2_emissions": "240,000 公噸CO2e",
            "water_recycling_rate": "65.0%",
            "renewable_energy_ratio": "76.0%",
            "waste_recycling_rate": "88.0%",
            "electricity_consumption": "580,000 MWh",
            "evidence": "台達電 2024 永續報告書揭露全球廠區數據。",
            "pdf_candidates": [{"title": "Delta 2024 ESG PDF", "url": "https://example.com/delta_2024.pdf"}],
            "sources": [{"title": "Delta ESG", "url": "https://example.com/esg"}],
        }
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ctx))
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()

        def _req(path: str, method: str = "GET", body: dict | None = None, token: str = "") -> tuple[int, dict]:
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            data = json.dumps(body).encode("utf-8") if body is not None else None
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read().decode("utf-8"))

        try:
            _, gst = _req("/api/auth/guest", method="POST", body={})
            st_gst, _ = _req(
                "/api/reports/auto-crawl",
                method="POST",
                body={"company": "台達電", "year": 2024},
                token=gst["token"],
            )
            self.assertEqual(st_gst, 403)

            _, stu = _req("/api/auth/login", method="POST", body={"demo_username": "student"})
            st_ok, res = _req(
                "/api/reports/auto-crawl",
                method="POST",
                body={"company": "台達電", "year": 2024},
                token=stu["token"],
            )
            self.assertEqual(st_ok, 200)
            self.assertEqual(res["status"], "COMPLETED")
            self.assertEqual(res["company_name"], "台達電股份有限公司")

            st_ssrf, err_ssrf = _req(
                "/api/reports/fetch-pdf",
                method="POST",
                body={"url": "http://169.254.169.254/latest/meta-data/", "company": "台達電", "year": 2024},
                token=stu["token"],
            )
            self.assertEqual(st_ssrf, 400)
            self.assertIn("安全限制", err_ssrf["error"])
        finally:
            server.shutdown()
            server.server_close()
            ctx["db"].close()


if __name__ == "__main__":
    unittest.main()
