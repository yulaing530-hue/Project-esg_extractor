"""
純 Python REST API 與 Web SPA 反向代理整合測試：
python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api_server import MAX_BODY_BYTES, create_app_context, make_handler  # noqa: E402
from external import FirebaseAuthError, FirebaseAuthVerifier  # noqa: E402
from web_server import make_web_handler  # noqa: E402


def _make_pdf_bytes(text: str = "Scope 1 and Scope 2 GHG emissions: 8,254,000 tCO2e") -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


class TestWebAPIAndProxy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        db_url = f"sqlite:///{os.path.join(self.tmp, 'web_api.db')}"
        self.ctx = create_app_context(db_url=db_url, upload_dir=os.path.join(self.tmp, "up"))
        self.api_server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.ctx))
        self.api_port = self.api_server.server_address[1]
        self.api_thread = threading.Thread(target=self.api_server.serve_forever, daemon=True)
        self.api_thread.start()

        self.web_server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            make_web_handler(f"http://127.0.0.1:{self.api_port}", ROOT / "web"),
        )
        self.web_port = self.web_server.server_address[1]
        self.web_thread = threading.Thread(target=self.web_server.serve_forever, daemon=True)
        self.web_thread.start()

    def tearDown(self):
        self.web_server.shutdown()
        self.web_server.server_close()
        self.api_server.shutdown()
        self.api_server.server_close()
        self.ctx["db"].close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _req(
        self,
        path: str,
        method: str = "GET",
        body: dict | bytes | None = None,
        token: str = "",
        headers: dict | None = None,
    ) -> tuple[int, dict | bytes]:
        req_headers = dict(headers or {})
        data = None
        if token:
            req_headers["X-Auth-Token"] = token
        if isinstance(body, (bytes, bytearray)):
            data = bytes(body)
        elif body is not None:
            req_headers.setdefault("Content-Type", "application/json")
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(f"http://127.0.0.1:{self.web_port}{path}", data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read()
                if "application/json" in (resp.headers.get("Content-Type") or ""):
                    return resp.status, json.loads(raw.decode("utf-8"))
                return resp.status, raw
        except urllib.error.HTTPError as err:
            raw = err.read()
            if "application/json" in (err.headers.get("Content-Type") or ""):
                return err.code, json.loads(raw.decode("utf-8"))
            return err.code, raw

    def test_static_spa_local_assets_and_health_via_proxy(self):
        st, html = self._req("/")
        self.assertEqual(st, 200)
        self.assertIn(b"/vendor/echarts.min.js", html)
        self.assertIn(b"/vendor/utilities.css", html)
        self.assertNotIn(b"cdn.tailwindcss.com", html)
        self.assertNotIn(b"cdn.jsdelivr.net", html)

        st, css = self._req("/styles.css")
        self.assertEqual(st, 200)
        self.assertNotIn(b"fonts.googleapis.com", css)

        for asset in (
            "/vendor/echarts.min.js",
            "/vendor/utilities.css",
            "/app.js",
            "/js/state.js",
            "/js/views/compare.js",
            "/js/views/sandbox.js",
            "/js/views/bills.js",
            "/js/views/engineer.js",
            "/js/views/upload.js",
            "/js/views/query.js",
        ):
            ast, body = self._req(asset)
            self.assertEqual(ast, 200, asset)
            self.assertGreater(len(body), 100)

    def test_sandbox_greenwashing_and_bills_api(self):
        _, stu_login = self._req("/api/auth/login", "POST", {"demo_username": "student"})
        stu_token = stu_login["token"]

        st, sb = self._req("/api/sandbox/carbon-fee?rate=300&plan=general&min_re=20", token=stu_token)
        self.assertEqual(st, 200)
        self.assertEqual(sb["companies_count"], 30)

        st, gw = self._req("/api/audit/greenwashing", token=stu_token)
        self.assertEqual(st, 200)
        self.assertEqual(gw["summary"]["total"], 30)

        st, bills = self._req("/api/bills", token=stu_token)
        self.assertEqual(st, 200)
        self.assertEqual(bills["summary"]["total_bills"], 12)

        st, created = self._req(
            "/api/bills/ingest",
            "POST",
            {"org_unit": "API實驗室", "bill_type": "electricity", "invoice_no": "ZZ-99911122", "usage_amount": 500, "amount_twd": 1900},
            token=stu_token,
        )
        self.assertEqual(st, 200)
        self.assertEqual(created["co2e_kg"], 247.0)

        st, iso_csv = self._req("/api/bills/export", token=stu_token)
        self.assertEqual(st, 200)
        self.assertTrue(iso_csv.startswith(b"\xef\xbb\xbf"))

        st, health = self._req("/api/health")
        self.assertEqual(st, 200)
        self.assertEqual(health["companies"], 30)

    def test_unauthenticated_endpoints_require_login(self):
        for path in ("/api/companies", "/api/indicators", "/api/comparison", "/api/audit/summary"):
            st, _ = self._req(path)
            self.assertEqual(st, 401, path)

    def test_auth_rbac_logout_revocation_and_header_export(self):
        st, _ = self._req("/api/auth/login", "POST", {"username": "student", "password": "wrong"})
        self.assertEqual(st, 401)

        st, stu_login = self._req("/api/auth/login", "POST", {"demo_username": "student"})
        self.assertEqual(st, 200)
        stu_token = stu_login["token"]

        # 學生不可呼叫演算法工程師端點
        st, _ = self._req("/api/engineer/tasks", token=stu_token)
        self.assertEqual(st, 403)

        # Query string token 必須被拒，只能走 X-Auth-Token header
        st, _ = self._req(f"/api/export?scope=comparison&format=csv&token={stu_token}")
        self.assertEqual(st, 401)

        # Header 驗證可正常匯出 CSV
        st, csv_bytes = self._req("/api/export?scope=comparison&format=csv", token=stu_token)
        self.assertEqual(st, 200)
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))

        # 登出後該 token 立即失效
        st, _ = self._req("/api/auth/logout", "POST", {}, token=stu_token)
        self.assertEqual(st, 200)
        st, _ = self._req("/api/comparison", token=stu_token)
        self.assertEqual(st, 401)

    def test_payload_limit_and_bad_int_returns_json(self):
        _, stu_login = self._req("/api/auth/login", "POST", {"demo_username": "student"})
        stu_token = stu_login["token"]

        st, err = self._req("/api/indicators?year=abc", token=stu_token)
        self.assertEqual(st, 400)
        self.assertIn("error", err)

        st, err = self._req(
            "/api/reports/upload",
            "POST",
            body=b"x",
            token=stu_token,
            headers={"Content-Type": "application/pdf", "Content-Length": str(MAX_BODY_BYTES + 1)},
        )
        self.assertEqual(st, 413)
        self.assertIn("error", err)

    def test_raw_pdf_async_job_flow(self):
        _, stu_login = self._req("/api/auth/login", "POST", {"demo_username": "student"})
        stu_token = stu_login["token"]

        # 啟用降級模擬模式以便無金鑰即可測完整非同步 Job 生命週期
        st, sim = self._req("/api/quota/simulate", "POST", {"enabled": True}, token=stu_token)
        self.assertEqual(st, 200)
        self.assertTrue(sim["fallback_simulation_mode"])

        pdf_bytes = _make_pdf_bytes()
        st, accepted = self._req(
            "/api/reports/upload?company=TestSemi&year=2025&language=zh-TW&filename=test.pdf&async=true",
            "POST",
            body=pdf_bytes,
            token=stu_token,
            headers={"Content-Type": "application/pdf"},
        )
        self.assertEqual(st, 202)
        job_id = accepted["job_id"]

        job_res = None
        for _ in range(30):
            jst, job = self._req(f"/api/jobs/{job_id}", token=stu_token)
            self.assertEqual(jst, 200)
            if job["status"] == "DONE":
                job_res = job
                break
            time.sleep(0.1)

        self.assertIsNotNone(job_res)
        self.assertEqual(job_res["result"]["status"], "FAILED")
        self.assertEqual(len(job_res["result"]["metrics"]), 5)
        self.assertTrue(all(m["status"] == "NEEDS_REVIEW" for m in job_res["result"]["metrics"]))

    def test_engineer_correction_and_supervisor_audit_api(self):
        _, eng_login = self._req("/api/auth/login", "POST", {"demo_username": "engineer"})
        eng_token = eng_login["token"]

        st, tasks_res = self._req("/api/engineer/tasks", token=eng_token)
        self.assertEqual(st, 200)
        self.assertGreater(len(tasks_res["indicators"]), 0)
        target_id = tasks_res["indicators"][0]["metric_id"]

        st, fix_res = self._req(
            "/api/engineer/correct",
            "POST",
            {"indicator_id": target_id, "value": "888,000 公噸CO2e", "note": "API 測試補正"},
            token=eng_token,
        )
        self.assertEqual(st, 200)
        self.assertTrue(fix_res["ok"])

        _, sup_login = self._req("/api/auth/login", "POST", {"demo_username": "supervisor"})
        sup_token = sup_login["token"]
        st, samp = self._req("/api/audit/sample", "POST", {"n": 2}, token=sup_token)
        self.assertEqual(st, 200)
        self.assertEqual(len(samp["items"]), 2)

        st, sub = self._req(
            "/api/audit/submit",
            "POST",
            {"indicator_id": samp["items"][0]["metric_id"], "result": "PASS", "notes": "OK"},
            token=sup_token,
        )
        self.assertEqual(st, 200)
        self.assertIn("audit_id", sub)

    def test_guest_firebase_admin_bill_review_and_qa_api(self):
        # 1. 訪客登入：可讀比較/沙盤/單據/AI問答，不可上傳或匯出
        st, gst = self._req("/api/auth/guest", "POST", {})
        self.assertEqual(st, 200)
        self.assertEqual(gst["user"]["role"], "guest")
        self.assertTrue(gst["user"]["operator_code"].startswith("GST-"))
        gst_token = gst["token"]

        st, comp = self._req("/api/comparison", token=gst_token)
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(comp["items"]), 30)

        st, _ = self._req("/api/export?scope=comparison&format=csv", token=gst_token)
        self.assertEqual(st, 403)
        st, _ = self._req(
            "/api/bills/ingest",
            "POST",
            {"org_unit": "GuestLab", "bill_type": "electricity", "invoice_no": "G-1", "usage_amount": 100, "amount_twd": 400},
            token=gst_token,
        )
        self.assertEqual(st, 403)

        # 2. AI 實證問答（本地實證備援，避免測試呼叫外部 API 超時）+ TSMC 2025 實體頁圖
        self.ctx["quota"].fallback_simulation_mode = True
        st, qa = self._req(
            "/api/qa/ask",
            "POST",
            {"question": "台積電 2025 年排放量與用電量是多少？", "company": "台積電"},
            token=gst_token,
        )
        self.assertEqual(st, 200)
        self.assertGreater(len(qa["citations"]), 0)
        tsmc_cit = next(c for c in qa["citations"] if c["year"] == 2025 and c["has_pdf"])
        st, png = self._req(f"/api/reports/{tsmc_cit['report_id']}/page-image?page=102&q=11,130,568", token=gst_token)
        self.assertEqual(st, 200)
        self.assertTrue(png.startswith(b"\x89PNG"))

        # 3. 單據憑證圖（示範 SVG 與上傳原圖）+ 主管核准/退件 + 帳號管理
        st, bills = self._req("/api/bills", token=gst_token)
        self.assertEqual(st, 200)
        self.assertGreater(len(bills["summary"]["by_org"]), 0)
        flagged_bill = next(b for b in bills["items"] if b["audit_status"] == "FLAGGED")
        st, svg_bytes = self._req(f"/api/bills/{flagged_bill['bill_id']}/image", token=gst_token)
        self.assertEqual(st, 200)
        self.assertIn(b"<svg", svg_bytes)

        _, stu_login = self._req("/api/auth/login", "POST", {"demo_username": "student"})
        stu_token = stu_login["token"]
        st, _ = self._req("/api/bills/review", "POST", {"bill_id": flagged_bill["bill_id"], "decision": "REJECTED"}, token=stu_token)
        self.assertEqual(st, 403)

        _, sup_login = self._req("/api/auth/login", "POST", {"demo_username": "supervisor"})
        sup_token = sup_login["token"]
        st, rev = self._req(
            "/api/bills/review",
            "POST",
            {"bill_id": flagged_bill["bill_id"], "decision": "REJECTED", "note": "重複發票退件"},
            token=sup_token,
        )
        self.assertEqual(st, 200)
        self.assertEqual(rev["bill"]["audit_status"], "REJECTED")

        # 4. Firebase Google 登入（注入離線驗證器）+ 管理者停用帳號後應回 403
        def _fake_verify(tok: str) -> dict:
            if tok == "valid-google-token":
                return {"uid": "uid-tku-001", "email": "demo@tku.edu.tw", "name": "TKU Demo"}
            raise FirebaseAuthError("無效的 Firebase ID Token")

        self.ctx["firebase_verifier"] = FirebaseAuthVerifier(verify_fn=_fake_verify)
        st, _ = self._req("/api/auth/firebase", "POST", {"id_token": "bad-token"})
        self.assertEqual(st, 401)

        st, fb_login = self._req("/api/auth/firebase", "POST", {"id_token": "valid-google-token"})
        self.assertEqual(st, 200)
        self.assertTrue(fb_login["user"]["operator_code"].startswith("GOOG-"))
        uid = fb_login["user"]["user_id"]

        st, users_res = self._req("/api/admin/users", token=sup_token)
        self.assertEqual(st, 200)
        self.assertTrue(any(u["user_id"] == uid for u in users_res["users"]))

        st, upd = self._req("/api/admin/users/update", "POST", {"user_id": uid, "is_active": False}, token=sup_token)
        self.assertEqual(st, 200)
        self.assertEqual(upd["user"]["is_active"], 0)

        st, _ = self._req("/api/auth/firebase", "POST", {"id_token": "valid-google-token"})
        self.assertEqual(st, 403)

    def test_chunked_pdf_upload_flow_and_size_guard(self):
        self.assertEqual(MAX_BODY_BYTES, 50 * 1024 * 1024)
        _, stu_login = self._req("/api/auth/login", "POST", {"demo_username": "student"})
        stu_token = stu_login["token"]
        _, res_login = self._req("/api/auth/login", "POST", {"demo_username": "researcher"})
        res_token = res_login["token"]

        # 啟用模擬模式以在無金鑰下測完整分片合併與非同步任務
        st, _ = self._req("/api/quota/simulate", "POST", {"enabled": True}, token=stu_token)
        self.assertEqual(st, 200)

        # 非法 upload_id 應回 400
        st, _ = self._req(
            "/api/reports/upload-chunk?upload_id=../bad&chunk_index=0&total_chunks=2",
            "POST",
            body=b"abc",
            token=stu_token,
            headers={"Content-Type": "application/octet-stream"},
        )
        self.assertEqual(st, 400)

        # 切兩片上傳並驗證跨使用者 403 與 50 MB 上限保護
        upload_id = "chunk_test_001"
        st, c0 = self._req(
            f"/api/reports/upload-chunk?upload_id={upload_id}&chunk_index=0&total_chunks=2",
            "POST",
            body=b"%PDF-1.4\n%",
            token=stu_token,
            headers={"Content-Type": "application/octet-stream"},
        )
        self.assertEqual(st, 200)
        self.assertEqual(c0["chunk_index"], 0)

        # 另一位使用者不可劫持同一 upload_id
        st, _ = self._req(
            f"/api/reports/upload-chunk?upload_id={upload_id}&chunk_index=1&total_chunks=2",
            "POST",
            body=b"corrupt",
            token=res_token,
            headers={"Content-Type": "application/octet-stream"},
        )
        self.assertEqual(st, 403)

        st, c1 = self._req(
            f"/api/reports/upload-chunk?upload_id={upload_id}&chunk_index=1&total_chunks=2",
            "POST",
            body=b"corrupt-pdf-body",
            token=stu_token,
            headers={"Content-Type": "application/octet-stream"},
        )
        self.assertEqual(st, 200)

        st, job = self._req(
            "/api/reports/upload-complete?async=true",
            "POST",
            {
                "upload_id": upload_id,
                "filename": "chunked_50mb_test.pdf",
                "company": "測試企業",
                "year": 2025,
                "async": True,
            },
            token=stu_token,
        )
        self.assertEqual(st, 202)
        self.assertIn("job_id", job)

        for _ in range(30):
            st, polled = self._req(f"/api/jobs/{job['job_id']}", token=stu_token)
            self.assertEqual(st, 200)
            if polled["status"] == "DONE":
                self.assertEqual(polled["result"]["status"], "ERROR")
                break
            time.sleep(0.05)
        else:
            self.fail("分片合併任務未在時限內結束")


if __name__ == "__main__":
    unittest.main()
