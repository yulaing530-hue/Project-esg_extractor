"""
五層架構整合與章程合規驗證測試：
python -m unittest discover -s tests -v
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api_server import make_handler  # noqa: E402
from data_access import (  # noqa: E402
    AuditAnnotationRepository,
    DatabaseManager,
    FileStorageDAO,
    IndicatorRepository,
    ReportRepository,
    seed_if_empty,
)
from domain import ComparisonExportController, ESGExtractorController, QualityAuditController  # noqa: E402
from external import APIQuotaMonitor, ExternalLLMGateway, PDFParserService, WebFallbackClient  # noqa: E402
from foundation import (  # noqa: E402
    ROLE_ENGINEER,
    ROLE_STUDENT,
    ROLE_SUPERVISOR,
    STATUS_CORRECTED,
    STATUS_NEEDS_REVIEW,
    AuthRoleHelper,
)


class TestFiveLayerDAG(unittest.TestCase):
    """驗證五層架構嚴格遵守單向無循環相依 (DAG)。"""

    FORBIDDEN_IMPORTS = {
        "foundation": {"external", "data_access", "domain", "presentation"},
        "external": {"data_access", "domain", "presentation"},
        "data_access": {"external", "domain", "presentation"},
        "domain": {"presentation"},
        "presentation": {"data_access", "external"},
    }

    def test_no_upward_or_cross_layer_violations(self):
        for layer, forbidden in self.FORBIDDEN_IMPORTS.items():
            layer_dir = ROOT / layer
            for py_file in layer_dir.glob("*.py"):
                tree = ast.parse(py_file.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            top = alias.name.split(".")[0]
                            self.assertNotIn(top, forbidden, f"{py_file.name} 不可匯入 {top}")
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        top = node.module.split(".")[0]
                        self.assertNotIn(top, forbidden, f"{py_file.name} 不可匯入 {top}")


class TestFiveLayerSystem(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = DatabaseManager(f"sqlite:///{os.path.join(self.tmp, 'five_layer.db')}")
        self.report_repo = ReportRepository(self.db)
        self.indicator_repo = IndicatorRepository(self.db)
        self.audit_repo = AuditAnnotationRepository(self.db)
        self.file_dao = FileStorageDAO(os.path.join(self.tmp, "uploads"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_seed_idempotency_and_30_companies(self):
        seed_if_empty(self.db)
        seed_if_empty(self.db)  # 第二次執行不可重複新增
        self.assertEqual(self.report_repo.count_companies(), 30)
        self.assertEqual(len(self.indicator_repo.list_indicators()), 150)
        self.assertEqual(len(self.audit_repo.list_users()), 4)
        self.assertGreaterEqual(len(self.indicator_repo.list_rules()), 10)
        summary = self.audit_repo.audit_summary()
        self.assertEqual(summary["audited"], 30)
        self.assertGreaterEqual(summary["accuracy"], 0.9)

    def test_pbkdf2_auth_and_rbac(self):
        seed_if_empty(self.db)
        user = self.audit_repo.get_user_by_username("engineer")
        self.assertIsNotNone(user)
        self.assertTrue(AuthRoleHelper.verify_password("esg2026", user["password_hash"], user["salt"]))
        self.assertFalse(AuthRoleHelper.verify_password("wrong", user["password_hash"], user["salt"]))

        self.assertTrue(AuthRoleHelper.has_permission(ROLE_STUDENT, "ESG-02"))
        self.assertFalse(AuthRoleHelper.has_permission(ROLE_STUDENT, "ESG-05"))
        self.assertTrue(AuthRoleHelper.has_permission(ROLE_ENGINEER, "ESG-05"))
        self.assertFalse(AuthRoleHelper.has_permission(ROLE_ENGINEER, "ESG-07"))
        self.assertTrue(AuthRoleHelper.has_permission(ROLE_SUPERVISOR, "ESG-07"))

    def test_web_fallback_and_annotation_task_lifecycle(self):
        seed_if_empty(self.db)
        quota = APIQuotaMonitor(quota_limit=5, budget_limit_twd=100.0)

        def fake_llm(txt: str) -> dict:
            if "1,234,567" in txt:
                return {
                    "scope_1_2_emissions": "1,234,567 公噸CO2e",
                    "water_recycling_rate": "無",
                    "evidence": "自身營運排放 1,234,567 公噸CO2e",
                }
            return {"scope_1_2_emissions": "無", "water_recycling_rate": "無", "evidence": "無"}

        ctrl = ESGExtractorController(
            report_repo=self.report_repo,
            indicator_repo=self.indicator_repo,
            audit_repo=self.audit_repo,
            file_dao=self.file_dao,
            pdf_service=PDFParserService(),
            llm_gateway=ExternalLLMGateway(llm_fn=fake_llm, quota_monitor=quota),
            web_fallback_client=WebFallbackClient(),
            quota_monitor=quota,
            request_interval=0.0,
        )
        res = ctrl.ingest_web_fallback(
            raw_text="公開網頁文字：2024 自身營運排放 1,234,567 公噸CO2e",
            source_url="https://example.com/esg",
            company="測試半導體",
            year=2024,
            language="zh-TW",
            uploaded_by="STU-01",
        )
        self.assertEqual(res["status"], "NEEDS_REVIEW")
        # 水資源未萃取出 -> 自動建立待補正任務
        quality_ctrl = QualityAuditController(self.report_repo, self.indicator_repo, self.audit_repo)
        pending = quality_ctrl.list_pending_tasks()
        water_tasks = [t for t in pending if t["company_name"] == "測試半導體" and t["metric_type"] == "water_recycling_rate"]
        self.assertEqual(len(water_tasks), 1)

        # 演算法工程師補正後，任務自動結案
        ok = quality_ctrl.correct_indicator(
            water_tasks[0]["indicator_id"], "83.5%", "ENG-01", "網頁補充確認", page_num=1
        )
        self.assertTrue(ok)
        updated = self.indicator_repo.get_indicator(water_tasks[0]["indicator_id"])
        self.assertEqual(updated["status"], STATUS_CORRECTED)
        remaining = [t for t in quality_ctrl.list_pending_tasks() if t["task_id"] == water_tasks[0]["task_id"]]
        self.assertEqual(len(remaining), 0)

    def test_api_quota_monitor_and_dynamic_blacklist(self):
        quota = APIQuotaMonitor(quota_limit=2, budget_limit_twd=10.0, cost_per_call_twd=0.05)
        quota.record_call(2)
        self.assertTrue(quota.is_over_quota())
        self.assertEqual(quota.get_status()["warning_level"], "EXCEEDED")

        ok, reason, _ = ESGExtractorController.verify_metric(
            "scope_1_2_emissions",
            "500 公噸CO2e",
            "包含自訂排除詞 測試碳權抵換",
            "500 公噸CO2e",
            extra_blacklist=["測試碳權抵換"],
        )
        self.assertFalse(ok)
        self.assertIn("黑名單", reason)

    def test_api_server_health_endpoint(self):
        seed_if_empty(self.db)
        ctx = {
            "report_repo": self.report_repo,
            "compare_ctrl": ComparisonExportController(self.report_repo, self.indicator_repo, self.audit_repo),
            "quality_ctrl": QualityAuditController(self.report_repo, self.indicator_repo, self.audit_repo),
        }
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ctx))
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["status"], "ok")
                self.assertEqual(data["companies"], 30)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
