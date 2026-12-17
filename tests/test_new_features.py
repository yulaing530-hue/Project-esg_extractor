"""
路線 1（碳費沙盤、漂綠偵測、PDF 亮框、掃描檔 Vision、規則反推）＋ 路線 2-2（單據碳盤查）單元測試
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data_access import (  # noqa: E402
    AuditAnnotationRepository,
    BillRepository,
    DatabaseManager,
    FileStorageDAO,
    IndicatorRepository,
    ReportRepository,
    seed_if_empty,
)
from domain import CarbonAuditController, ESGExtractorController, EvidenceQAController, QualityAuditController  # noqa: E402
from external import APIQuotaMonitor, ExternalLLMGateway, PDFParserService, WebFallbackClient, render_page_png  # noqa: E402
from data_access import seed_multiyear_tsmc_2025  # noqa: E402
from foundation import (  # noqa: E402
    calc_bill_carbon_kg,
    calc_taiwan_carbon_fee,
    evaluate_greenwashing_flags,
    suggest_rule_from_correction,
)


def _make_pdf(text: str = "Scope 1 and 2 emissions: 8,254,000 tCO2e") -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_scanned_pdf() -> bytes:
    # 空白文字層模擬掃描型 PDF
    return _make_pdf("")


class TestCarbonAndGreenwashingRules(unittest.TestCase):
    def test_taiwan_carbon_fee_threshold_and_savings(self):
        below = calc_taiwan_carbon_fee(20_000, rate_twd=300.0)
        self.assertFalse(below["over_threshold"])
        self.assertEqual(below["fee_twd"], 0.0)

        pref = calc_taiwan_carbon_fee(125_000, rate_twd=100.0)
        self.assertTrue(pref["over_threshold"])
        self.assertEqual(pref["taxable_tonnes"], 100_000.0)
        self.assertEqual(pref["fee_twd"], 10_000_000.0)
        self.assertEqual(pref["savings_vs_general_twd"], 20_000_000.0)

    def test_bill_carbon_factors(self):
        el = calc_bill_carbon_kg("electricity", 1000.0, factor_year="2024")
        self.assertEqual(el["emission_factor"], 0.494)
        self.assertEqual(el["co2e_kg"], 494.0)
        self.assertEqual(el["scope_label"], "Scope 2")

        fuel = calc_bill_carbon_kg("fuel", 10.0)
        self.assertEqual(fuel["co2e_kg"], 22.63)
        self.assertEqual(fuel["scope_label"], "Scope 1")

    def test_greenwashing_yoy_and_high_emission_low_re(self):
        row = {"sector": "晶圓代工", "emissions_tonnes": 500_000.0, "renewable_pct": 2.5, "water_pct": 60.0}
        avgs = {"晶圓代工": {"emissions_tonnes": 200_000.0, "water_pct": 80.0}}
        yoy = [
            {"year": 2024, "scope_1_2_emissions": "200,000 公噸CO2e"},
            {"year": 2025, "scope_1_2_emissions": "400,000 公噸CO2e"},
        ]
        flags = evaluate_greenwashing_flags(row, avgs, yoy_rows=yoy)
        codes = {f["code"] for f in flags}
        self.assertIn("GW_HIGH_EMISSION_LOW_RE", codes)
        self.assertIn("GW_WATER_BELOW_PEER", codes)
        self.assertIn("GW_YOY_SURGE", codes)

    def test_suggest_rule_from_correction(self):
        sug = suggest_rule_from_correction("scope_1_2_emissions", "12,000 公噸", "8,000 公噸", "包含減量目標 12,000 公噸", "誤抓減量目標")
        self.assertIsNotNone(sug)
        self.assertEqual(sug["rule_kind"], "BLACKLIST")
        self.assertEqual(sug["pattern"], "減量目標")


class TestVisualGroundingVisionAndBills(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = DatabaseManager(f"sqlite:///{os.path.join(self.tmp, 'feat.db')}")
        seed_if_empty(self.db)
        self.report_repo = ReportRepository(self.db)
        self.indicator_repo = IndicatorRepository(self.db)
        self.audit_repo = AuditAnnotationRepository(self.db)
        self.bill_repo = BillRepository(self.db)
        self.file_dao = FileStorageDAO(os.path.join(self.tmp, "uploads"))
        self.carbon_ctrl = CarbonAuditController(self.report_repo, self.indicator_repo, self.audit_repo, self.bill_repo)
        self.quality_ctrl = QualityAuditController(self.report_repo, self.indicator_repo, self.audit_repo)

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_render_page_png_with_highlight(self):
        pdf_path = os.path.join(self.tmp, "sample.pdf")
        with open(pdf_path, "wb") as f:
            f.write(_make_pdf("Scope 1 and 2 emissions: 8,254,000 tCO2e"))
        png = render_page_png(pdf_path, 1, highlight_terms=["8,254,000"])
        self.assertIsNotNone(png)
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_scanned_pdf_vision_fallback(self):
        quota = APIQuotaMonitor(quota_limit=20)
        gateway = ExternalLLMGateway(
            vision_fn=lambda img, mime: {
                "scope_1_2_emissions": "512,000 tCO2e",
                "water_recycling_rate": "88.5%",
                "evidence": "Scanned chart: 512,000 tCO2e and water 88.5%",
            },
            quota_monitor=quota,
        )
        ctrl = ESGExtractorController(
            report_repo=self.report_repo,
            indicator_repo=self.indicator_repo,
            audit_repo=self.audit_repo,
            file_dao=self.file_dao,
            pdf_service=PDFParserService(),
            llm_gateway=gateway,
            web_fallback_client=WebFallbackClient(),
            quota_monitor=quota,
            request_interval=0.0,
        )
        res = ctrl.ingest_pdf(_make_scanned_pdf(), "scan.pdf", "VisionSemi", 2025, vision_fallback=True)
        self.assertEqual(res["status"], "NEEDS_REVIEW")
        vals = {m["metric_type"]: m["value"] for m in res["metrics"]}
        self.assertEqual(vals["scope_1_2_emissions"], "512,000 tCO2e")
        self.assertEqual(vals["water_recycling_rate"], "88.5%")

    def test_sandbox_greenwashing_and_bills_audit_flow(self):
        sb = self.carbon_ctrl.simulate_carbon_fee(rate_twd=300.0, plan="general", min_re_pct=20.0)
        self.assertEqual(sb["companies_count"], 30)
        self.assertGreater(sb["total_fee_twd"], 0)

        gw = self.carbon_ctrl.get_greenwashing_report()
        self.assertEqual(gw["summary"]["total"], 30)

        # 預載 12 筆單據 + 測試重複發票攔截 + ISO 14064-1 CSV 匯出
        bills_before = self.carbon_ctrl.list_bills()
        self.assertEqual(bills_before["summary"]["total_bills"], 12)

        dup = self.carbon_ctrl.ingest_bill(
            org_unit="測試實驗室",
            bill_type="electricity",
            manual_data={"invoice_no": "AB-84920134", "usage_amount": 1000, "amount_twd": 3800},
        )
        self.assertEqual(dup["audit_status"], "FLAGGED")
        self.assertIn("重複發票", dup["audit_flags"])

        csv_bytes = self.carbon_ctrl.export_iso14064_csv("STU-01", "student")
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"AB-84920134", csv_bytes)

    def test_multiyear_tsmc_2025_grounding_and_evidence_qa(self):
        seed_multiyear_tsmc_2025(self.db)
        # 確認碳費沙盤與漂綠稽核仍維持 30 家獨立企業，且台積電帶有 YoY 變化資訊
        sb = self.carbon_ctrl.simulate_carbon_fee(rate_twd=300.0, plan="general", min_re_pct=20.0)
        self.assertEqual(sb["companies_count"], 30)
        gw = self.carbon_ctrl.get_greenwashing_report()
        self.assertEqual(gw["summary"]["total"], 30)
        tsmc_gw = next(x for x in gw["items"] if x["company_name"] == "台積電 TSMC")
        self.assertIsNotNone(tsmc_gw["yoy_summary"])
        self.assertEqual(tsmc_gw["yoy_summary"]["current_year"], 2025)

        # 驗證實體 TSMC 2025 節錄 PDF 第 102 頁亮框渲染
        tsmc_2025 = [
            r for r in self.indicator_repo.list_indicators(company="台積電", year=2025)
            if r["metric_type"] == "scope_1_2_emissions"
        ][0]
        png = self.quality_ctrl.render_indicator_page_png(tsmc_2025["metric_id"])
        self.assertIsNotNone(png)
        self.assertTrue(png.startswith(b"\x89PNG"))

        # 驗證 EvidenceQAController：過濾偽造 C999 引用，只保留真實實證標籤
        qa_ctrl = EvidenceQAController(self.report_repo, self.indicator_repo, self.audit_repo)
        gateway = ExternalLLMGateway(
            qa_fn=lambda q, ctx: {
                "answer": "台積電 2025 年範疇一+二排放量為 13,327,061 公噸CO2e [C1]，無效引用 [C999]。",
                "citation_ids": ["C1", "C999"],
            }
        )
        res = qa_ctrl.ask("台積電 2025 年排放量是多少？", "STU-01", "student", llm_gateway=gateway, company="台積電", year=2025)
        self.assertEqual(res["mode"], "gemini_rag")
        self.assertEqual(len(res["citations"]), 1)
        self.assertNotIn("C999", res["answer"])
        self.assertIn("台積電 TSMC 2025", res["answer"])

    def test_auto_model_fallback_on_429(self):
        calls = []

        class _FakeModels:
            def generate_content(self, model, contents, config=None):
                calls.append(model)
                if model in ("gemini-4-hydrogen", "gemini-3.8-flash"):
                    raise RuntimeError("429 RESOURCE_EXHAUSTED")
                return type("Resp", (), {"text": '{"scope_1_2_emissions": "100 tCO2e", "evidence": "ok"}'})()

        class _FakeClient:
            models = _FakeModels()

        gw = ExternalLLMGateway(api_key="fake-key", model="gemini-4-hydrogen", retry_base=0.01)
        gw._client = _FakeClient()
        res = gw.call_llm("範疇一+二排放量 100 tCO2e")
        self.assertEqual(res["scope_1_2_emissions"], "100 tCO2e")
        self.assertEqual(gw.model, "gemini-3.5-flash-lite")
        self.assertEqual(calls, ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"])


if __name__ == "__main__":
    unittest.main()
