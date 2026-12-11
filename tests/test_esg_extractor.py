"""
單元測試：python -m unittest discover -s tests -v
不會呼叫真實 Gemini API (以 fake LLM 注入)。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from esg_extractor import (  # noqa: E402
    NONE_VALUE,
    REPORT_COMPLETED,
    REPORT_FAILED,
    REPORT_NEEDS_REVIEW,
    STATUS_CORRECTED,
    STATUS_NEEDS_REVIEW,
    STATUS_VALIDATED,
    ESGDatabase,
    ESGExtractor,
    ESGPipeline,
    LLMError,
    PDFValidationError,
    extract_numbers,
    pick_best,
    rows_to_csv_bytes,
    rows_to_json_bytes,
    to_mwh,
    to_percent,
    to_tonnes,
)

SCOPE_PAGE = "溫室氣體排放\n2024年 範疇一與範疇二排放量合計 8,254,000 公噸CO2e"
WATER_PAGE = "水資源回收\n2024年 製程用水回收率 86.5%"
INTRO_PAGE = "第一章 公司簡介\n本公司成立於1987年"


def make_pdf(pages: list[str], password: str | None = None) -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((50, 72), text, fontname="china-t", fontsize=11)
    kwargs = {}
    if password:
        kwargs = {"encryption": fitz.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": password}
    data = doc.tobytes(**kwargs)
    doc.close()
    return data


def fake_llm(page_text: str) -> dict:
    """模擬正確的 LLM：依頁面內容回傳對應數據。"""
    if "8,254,000" in page_text:
        return {"scope_1_2_emissions": "8,254,000 公噸CO2e", "water_recycling_rate": NONE_VALUE,
                "evidence": "範疇一與範疇二排放量合計 8,254,000 公噸CO2e"}
    if "86.5%" in page_text:
        return {"scope_1_2_emissions": NONE_VALUE, "water_recycling_rate": "86.5%",
                "evidence": "製程用水回收率 86.5%"}
    return {"scope_1_2_emissions": NONE_VALUE, "water_recycling_rate": NONE_VALUE, "evidence": NONE_VALUE}


def hallucinating_llm(page_text: str) -> dict:
    return {"scope_1_2_emissions": "9,999,999 公噸CO2e", "water_recycling_rate": "77.7%", "evidence": "亂編的"}


class TempEnvMixin:
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = ESGDatabase(f"sqlite:///{os.path.join(self.tmp, 'test.db')}")
        self.upload_dir = os.path.join(self.tmp, "uploads")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pipeline(self, llm=fake_llm) -> ESGPipeline:
        return ESGPipeline(self.db, ESGExtractor(llm_fn=llm), request_interval=0, upload_dir=self.upload_dir)


# ==========================================
class TestNumberHelpers(unittest.TestCase):
    def test_extract_numbers(self):
        self.assertEqual(extract_numbers("排放 8,254,000 噸，回收率 86.5%"), [8254000.0, 86.5])

    def test_to_tonnes_units(self):
        self.assertEqual(to_tonnes("8,254,000 公噸CO2e"), 8254000.0)
        self.assertEqual(to_tonnes("825.4 萬公噸CO2e"), 8254000.0)
        self.assertEqual(to_tonnes("8,254 千公噸"), 8254000.0)
        self.assertEqual(to_tonnes("範疇一 1,000 公噸；範疇二 2,000 公噸"), 3000.0)
        self.assertIsNone(to_tonnes(NONE_VALUE))

    def test_to_percent(self):
        self.assertEqual(to_percent("86.5%"), 86.5)
        self.assertIsNone(to_percent("120%"))
        self.assertIsNone(to_percent(NONE_VALUE))

    def test_to_mwh_units(self):
        self.assertEqual(to_mwh("24,680,000 MWh"), 24680000.0)
        self.assertEqual(to_mwh("245 億度"), 24500000.0)
        self.assertEqual(to_mwh("1,200 GWh"), 1200000.0)
        self.assertIsNone(to_mwh(NONE_VALUE))

    def test_pick_best_priority(self):
        rows = [
            {"metric_id": 3, "status": STATUS_NEEDS_REVIEW},
            {"metric_id": 1, "status": STATUS_VALIDATED},
            {"metric_id": 2, "status": STATUS_CORRECTED},
        ]
        self.assertEqual(pick_best(rows)["metric_id"], 2)
        self.assertIsNone(pick_best([]))


# ==========================================
class TestPDFValidation(unittest.TestCase):
    def test_valid_pdf_and_chinese_roundtrip(self):
        doc = ESGExtractor.open_pdf(make_pdf([INTRO_PAGE, SCOPE_PAGE]))
        self.assertEqual(doc.page_count, 2)
        self.assertIn("8,254,000", doc[1].get_text())
        self.assertIn("範疇一", doc[1].get_text())
        doc.close()

    def test_encrypted_pdf_rejected(self):
        with self.assertRaisesRegex(PDFValidationError, "加密"):
            ESGExtractor.open_pdf(make_pdf([SCOPE_PAGE], password="secret"))

    def test_corrupted_pdf_rejected(self):
        with self.assertRaisesRegex(PDFValidationError, "損毀"):
            ESGExtractor.open_pdf(b"%PDF-1.7\nthis is garbage")

    def test_scanned_pdf_without_text_rejected(self):
        with self.assertRaisesRegex(PDFValidationError, "文字層"):
            ESGExtractor.open_pdf(make_pdf(["", ""]))

    def test_missing_file(self):
        with self.assertRaisesRegex(PDFValidationError, "找不到"):
            ESGExtractor.open_pdf("not_exist.pdf")

    def test_candidate_pages_ranked_and_filtered(self):
        ext = ESGExtractor(llm_fn=fake_llm)
        doc = ext.open_pdf(make_pdf([INTRO_PAGE, WATER_PAGE, SCOPE_PAGE]))
        pages = ext.find_candidate_pages(doc)
        doc.close()
        self.assertEqual({p["page_num"] for p in pages}, {2, 3})
        self.assertEqual(pages[0]["page_num"], 3)  # 範疇一 + 溫室氣體排放 分數較高，排第一


# ==========================================
class TestVerifyMetric(unittest.TestCase):
    v = staticmethod(ESGExtractor.verify_metric)

    def test_valid_emission(self):
        ok, _ = self.v("scope_1_2_emissions", "8,254,000 公噸CO2e", "", SCOPE_PAGE)
        self.assertTrue(ok)

    def test_split_scope_values(self):
        raw = "範疇一 1,234,567 公噸CO2e 範疇二 7,654,321 公噸CO2e"
        ok, _ = self.v("scope_1_2_emissions", "範疇一 1,234,567 公噸CO2e；範疇二 7,654,321 公噸CO2e", "", raw)
        self.assertTrue(ok)

    def test_hallucination_rejected(self):
        ok, reason = self.v("scope_1_2_emissions", "9,999,999 公噸", "", SCOPE_PAGE)
        self.assertFalse(ok)
        self.assertIn("幻覺", reason)

    def test_scope3_blacklist(self):
        ok, reason = self.v("scope_1_2_emissions", "8,254,000 公噸", "含範疇三總排放量 8,254,000", SCOPE_PAGE)
        self.assertFalse(ok)
        self.assertIn("黑名單", reason)

    def test_percentage_emission_rejected(self):
        ok, reason = self.v("scope_1_2_emissions", "減量 25%", "", "溫室氣體 減量 25%")
        self.assertFalse(ok)
        self.assertIn("百分比", reason)

    def test_water_out_of_range(self):
        ok, _ = self.v("water_recycling_rate", "186.5%", "", "回收率 186.5%")
        self.assertFalse(ok)

    def test_new_metrics_validation(self):
        self.assertTrue(self.v("renewable_energy_ratio", "14.2%", "", "再生能源 14.2%")[0])
        self.assertTrue(self.v("waste_recycling_rate", "96.4%", "", "廢棄物再利用率 96.4%")[0])
        self.assertTrue(self.v("electricity_consumption", "24,680,000 MWh", "", "總用電量 24,680,000 MWh")[0])
        self.assertFalse(self.v("electricity_consumption", "15%", "", "用電量 15%")[0])

    def test_broken_digits_in_table(self):
        raw = "範疇一+二\n8,254,\n000\n公噸"  # 表格換行把數字切斷
        ok, _ = self.v("scope_1_2_emissions", "8,254,000 公噸", "", raw)
        self.assertTrue(ok)

    def test_none_value(self):
        self.assertFalse(self.v("water_recycling_rate", NONE_VALUE, "", WATER_PAGE)[0])


# ==========================================
class TestLLMNormalization(unittest.TestCase):
    def test_list_and_missing_keys(self):
        ext = ESGExtractor(llm_fn=lambda t: [{"scope_1_2_emissions": "100 公噸"}])
        res = ext.call_llm("x")
        self.assertEqual(res["scope_1_2_emissions"], "100 公噸")
        self.assertEqual(res["water_recycling_rate"], NONE_VALUE)
        self.assertEqual(res["evidence"], NONE_VALUE)

    def test_bad_type_raises(self):
        with self.assertRaises(LLMError):
            ESGExtractor(llm_fn=lambda t: "not json").call_llm("x")

    def test_missing_api_key(self):
        ext = ESGExtractor(api_key="")
        ext.api_key = ""
        self.assertFalse(ext.ready)
        with self.assertRaises(LLMError):
            ext.call_llm("x")


# ==========================================
class TestPipeline(TempEnvMixin, unittest.TestCase):
    def test_full_flow_completed(self):
        pdf = make_pdf([INTRO_PAGE, SCOPE_PAGE, WATER_PAGE])
        res = self.pipeline().ingest(pdf, "tsmc.pdf", "台積電", 2024)
        self.assertEqual(res["status"], REPORT_NEEDS_REVIEW)
        values = {m["metric_type"]: (m["value"], m["page_num"], m["status"]) for m in res["metrics"]}
        self.assertEqual(values["scope_1_2_emissions"], ("8,254,000 公噸CO2e", 2, STATUS_VALIDATED))
        self.assertEqual(values["water_recycling_rate"], ("86.5%", 3, STATUS_VALIDATED))
        self.assertTrue(os.path.exists(self.db.get_report(res["report_id"])["file_path"]))

    def test_duplicate_and_force(self):
        pdf = make_pdf([SCOPE_PAGE, WATER_PAGE])
        p = self.pipeline()
        first = p.ingest(pdf, "a.pdf", "台積電", 2024)
        dup = p.ingest(pdf, "a.pdf", "台積電", 2024)
        self.assertEqual(dup["status"], "DUPLICATE")
        self.assertEqual(dup["report_id"], first["report_id"])
        again = p.ingest(pdf, "a.pdf", "台積電", 2024, force=True)
        self.assertEqual(again["status"], REPORT_NEEDS_REVIEW)
        self.assertIsNone(self.db.get_report(first["report_id"]))
        self.assertEqual(len(self.db.list_metrics()), 5)

    def test_hallucination_goes_to_review(self):
        res = self.pipeline(hallucinating_llm).ingest(make_pdf([SCOPE_PAGE, WATER_PAGE]), "b.pdf", "聯電", 2024)
        self.assertEqual(res["status"], REPORT_NEEDS_REVIEW)
        self.assertTrue(all(m["status"] == STATUS_NEEDS_REVIEW for m in res["metrics"]))
        self.assertTrue(any("幻覺" in (m["review_reason"] or "") for m in res["metrics"]))

    def test_missing_metric_creates_placeholder(self):
        res = self.pipeline().ingest(make_pdf([SCOPE_PAGE]), "c.pdf", "世界先進", 2024)
        self.assertEqual(res["status"], REPORT_NEEDS_REVIEW)
        water = [m for m in res["metrics"] if m["metric_type"] == "water_recycling_rate"]
        self.assertEqual(len(water), 1)
        self.assertEqual(water[0]["value"], NONE_VALUE)
        self.assertEqual(water[0]["status"], STATUS_NEEDS_REVIEW)

    def test_llm_all_fail(self):
        def broken(_):
            raise LLMError("API key not valid")

        res = self.pipeline(broken).ingest(make_pdf([SCOPE_PAGE, WATER_PAGE]), "d.pdf", "力積電", 2024)
        self.assertEqual(res["status"], REPORT_FAILED)
        self.assertTrue(res["llm_errors"])

    def test_invalid_pdf_not_saved(self):
        res = self.pipeline().ingest(make_pdf([SCOPE_PAGE], password="x"), "e.pdf", "台積電", 2024)
        self.assertEqual(res["status"], "ERROR")
        self.assertEqual(self.db.list_companies(), [])

    def test_missing_company(self):
        res = self.pipeline().ingest(make_pdf([SCOPE_PAGE]), "f.pdf", " ", 2024)
        self.assertEqual(res["status"], "ERROR")

    def test_no_api_key(self):
        p = ESGPipeline(self.db, ESGExtractor(api_key=""), request_interval=0, upload_dir=self.upload_dir)
        p.extractor.api_key = ""
        res = p.ingest(make_pdf([SCOPE_PAGE]), "g.pdf", "台積電", 2024)
        self.assertEqual(res["status"], "ERROR")
        self.assertIn("GEMINI_API_KEY", res["message"])

    def test_progress_callback(self):
        calls = []
        self.pipeline().ingest(make_pdf([SCOPE_PAGE, WATER_PAGE]), "h.pdf", "台積電", 2024,
                               progress=lambda d, t, m: calls.append((d, t)))
        self.assertEqual(calls[-1][0], calls[-1][1])


# ==========================================
class TestDatabaseFeatures(TempEnvMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        p = self.pipeline()
        self.r1 = p.ingest(make_pdf([SCOPE_PAGE, WATER_PAGE]), "a.pdf", "台積電", 2024)
        self.r2 = p.ingest(make_pdf([SCOPE_PAGE]), "b.pdf", "聯電", 2024)

    def test_query_and_companies(self):
        self.assertEqual(self.db.list_companies(), ["台積電", "聯電"])
        self.assertEqual(len(self.db.list_metrics(company="台積")), 5)
        self.assertEqual(len(self.db.list_metrics(statuses=[STATUS_NEEDS_REVIEW])), 7)

    def test_correct_metric_updates_report_status(self):
        r2_pending = self.db.list_metrics(report_id=self.r2["report_id"], statuses=[STATUS_NEEDS_REVIEW])
        first = r2_pending[0]
        self.assertTrue(self.db.correct_metric(first["metric_id"], "88.0%", "楊秉育", "人工查表", 5, "回收率 88.0%"))
        m = self.db.get_metric(first["metric_id"])
        self.assertEqual((m["value"], m["status"], m["updated_by"], m["page_num"]),
                         ("88.0%", STATUS_CORRECTED, "楊秉育", 5))
        for rest in r2_pending[1:]:
            self.db.correct_metric(rest["metric_id"], "15.0%", "楊秉育", "補齊", 6, "佐證")
        self.assertEqual(self.db.get_report(self.r2["report_id"])["status"], REPORT_COMPLETED)
        self.assertFalse(self.db.correct_metric(99999, "x", "y"))

    def test_comparison_table(self):
        rows = {r["company_name"]: r for r in self.db.comparison_table()}
        self.assertEqual(rows["台積電"]["emissions_tonnes"], 8254000.0)
        self.assertEqual(rows["台積電"]["water_pct"], 86.5)
        self.assertEqual(rows["聯電"]["water_recycling_rate"], NONE_VALUE)
        self.assertEqual(len(self.db.comparison_table(["聯電"])), 1)

    def test_corrected_overrides_validated(self):
        m = self.db.list_metrics(company="台積電", metric_type="water_recycling_rate")[0]
        self.db.correct_metric(m["metric_id"], "90.1%", "楊秉育")
        row = [r for r in self.db.comparison_table() if r["company_name"] == "台積電"][0]
        self.assertEqual(row["water_recycling_rate"], "90.1%")
        self.assertEqual(row["water_recycling_rate_status"], STATUS_CORRECTED)

    def test_audit_flow(self):
        sample = self.db.sample_for_audit(30, seed=1)
        self.assertEqual(len(sample), 3)  # 只抽已驗證 / 補正的
        self.db.add_audit(sample[0]["metric_id"], "指導教授", "PASS")
        self.db.add_audit(sample[1]["metric_id"], "指導教授", "FAIL", "數字錯")
        self.db.add_audit(sample[1]["metric_id"], "指導教授", "pass", "複查後正確")  # 以最新結果為準
        s = self.db.audit_summary()
        self.assertEqual((s["audited"], s["passed"], s["accuracy"]), (2, 2, 1.0))
        with self.assertRaises(ValueError):
            self.db.add_audit(sample[0]["metric_id"], "x", "MAYBE")

    def test_export(self):
        rows = self.db.list_metrics()
        csv_bytes = rows_to_csv_bytes(rows)
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertIn("台積電", csv_bytes.decode("utf-8-sig"))
        self.assertEqual(len(json.loads(rows_to_json_bytes(rows))), len(rows))
        self.assertEqual(rows_to_csv_bytes([]), b"\xef\xbb\xbf")

    def test_invalid_metric_type(self):
        with self.assertRaises(ValueError):
            self.db.add_metric(self.r1["report_id"], "foo", "1", 1, "", STATUS_VALIDATED)


# ==========================================
@unittest.skipUnless((ROOT / "2025_TSMC_ESGReport.pdf").exists(), "缺少台積電報告書")
class TestRealReport(unittest.TestCase):
    def test_tsmc_report_parsable(self):
        ext = ESGExtractor(llm_fn=fake_llm, max_pages=25)
        doc = ext.open_pdf(str(ROOT / "2025_TSMC_ESGReport.pdf"))
        pages = ext.find_candidate_pages(doc)
        doc.close()
        self.assertGreater(len(pages), 0)
        self.assertLessEqual(len(pages), 25)


# ==========================================
class TestStreamlitApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.old_env = {k: os.environ.get(k) for k in ("ESG_DB_URL", "GEMINI_API_KEY")}
        os.environ["ESG_DB_URL"] = f"sqlite:///{os.path.join(cls.tmp, 'app.db')}"
        os.environ.pop("GEMINI_API_KEY", None)
        db = ESGDatabase(os.environ["ESG_DB_URL"])
        ESGPipeline(db, ESGExtractor(llm_fn=fake_llm), request_interval=0,
                    upload_dir=os.path.join(cls.tmp, "up")).ingest(make_pdf([SCOPE_PAGE]), "a.pdf", "台積電", 2024)

    @classmethod
    def tearDownClass(cls):
        for k, v in cls.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _app(self):
        from streamlit.testing.v1 import AppTest

        return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)

    def test_user_view(self):
        at = self._app().run()
        self.assertFalse(at.exception, at.exception)
        next(b for b in at.button if "STU-01" in b.label).click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual(len(at.tabs), 4)

    def test_engineer_view_and_correct(self):
        at = self._app()
        at.session_state["current_user"] = {
            "user_id": 3,
            "username": "engineer",
            "role": "engineer",
            "operator_code": "ENG-01",
            "display_label": "演算法工程師",
        }
        at.run()
        self.assertFalse(at.exception, at.exception)
        next(w for w in at.text_input if w.label.startswith("補正後數值")).input("91.2%")
        next(b for b in at.button if "寫入補正" in b.label).click().run()
        self.assertFalse(at.exception, at.exception)
        db = ESGDatabase(os.environ["ESG_DB_URL"])
        self.assertEqual(db.list_metrics(statuses=[STATUS_CORRECTED])[0]["value"], "91.2%")

    def test_supervisor_view(self):
        at = self._app()
        at.session_state["current_user"] = {
            "user_id": 4,
            "username": "supervisor",
            "role": "supervisor",
            "operator_code": "SUP-01",
            "display_label": "指導教授／管理者",
        }
        at.run()
        self.assertFalse(at.exception, at.exception)
        next(b for b in at.button if "隨機抽樣" in b.label).click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertTrue(at.expander)  # 抽到樣本並顯示審查表單
        next(b for b in at.button if b.label == "送出抽驗結果").click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertGreaterEqual(ESGDatabase(os.environ["ESG_DB_URL"]).audit_summary()["audited"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
