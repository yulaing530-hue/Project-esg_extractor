"""
資安強化回歸測試：涵蓋 B-1 ~ B-7 全部 7 項修補。
python -m unittest tests/test_security_hardening.py -v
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
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api_server import create_app_context, make_handler  # noqa: E402
from data_access.file_storage_dao import FileStorageDAO  # noqa: E402
from foundation.export_formatter import rows_to_csv_bytes  # noqa: E402


class TestSecurityHardening(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        db_url = f"sqlite:///{os.path.join(self.tmp, 'sec.db')}"
        self.ctx = create_app_context(db_url=db_url, upload_dir=os.path.join(self.tmp, "up"))
        self.api_server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.ctx))
        self.port = self.api_server.server_address[1]
        self.thread = threading.Thread(target=self.api_server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.api_server.shutdown()
        self.api_server.server_close()
        self.ctx["db"].close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _req(self, path: str, method: str = "GET", body: dict | bytes | None = None, token: str = "", ctype: str = ""):
        headers = {}
        if token:
            headers["X-Auth-Token"] = token
        data = None
        if isinstance(body, dict):
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif isinstance(body, bytes):
            data = body
            if ctype:
                headers["Content-Type"] = ctype
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def test_b1_demo_login_whitelist_and_no_password_leak(self):
        # demo-accounts must not expose passwords
        code, _, raw = self._req("/api/auth/demo-accounts")
        self.assertEqual(code, 200)
        accounts = json.loads(raw)["accounts"]
        self.assertTrue(accounts)
        for acc in accounts:
            self.assertNotIn("password", acc)

        # Create a non-demo Google user and verify demo_login cannot hijack it
        self.ctx["auth_ctrl"].firebase_login({"uid": "victim123", "email": "victim@example.com", "name": "Victim"})
        hijack = self.ctx["auth_ctrl"].demo_login("g_victim123")
        self.assertIsNone(hijack)

        # Also test kill-switch env var
        os.environ["ESG_ENABLE_DEMO_LOGIN"] = "false"
        try:
            c2, _, r2 = self._req("/api/auth/login", "POST", {"demo_username": "supervisor"})
            self.assertEqual(c2, 403)
            c3, _, r3 = self._req("/api/auth/demo-accounts")
            self.assertEqual(json.loads(r3)["accounts"], [])
        finally:
            os.environ.pop("ESG_ENABLE_DEMO_LOGIN", None)

    def test_b2_export_scope_crlf_rejected(self):
        _, _, raw = self._req("/api/auth/login", "POST", {"demo_username": "student"})
        token = json.loads(raw)["token"]
        code, hdrs, _ = self._req("/api/export?scope=comparison%0d%0aX-Injected:1&format=csv", token=token)
        self.assertEqual(code, 400)
        self.assertNotIn("X-Injected", hdrs)

    def test_b3_file_storage_sibling_prefix_blocked(self):
        up_dir = os.path.join(self.tmp, "up")
        sibling_dir = os.path.join(self.tmp, "up_sibling")
        os.makedirs(sibling_dir, exist_ok=True)
        secret = Path(sibling_dir) / "secret.txt"
        secret.write_text("top-secret", encoding="utf-8")
        dao = FileStorageDAO(up_dir)
        self.assertIsNone(dao.resolve_safe_path(str(secret)))

    def test_b4_deactivated_user_token_immediately_rejected(self):
        _, _, sup_raw = self._req("/api/auth/login", "POST", {"demo_username": "supervisor"})
        sup_token = json.loads(sup_raw)["token"]
        _, _, stu_raw = self._req("/api/auth/login", "POST", {"demo_username": "student"})
        stu_data = json.loads(stu_raw)
        stu_token = stu_data["token"]
        stu_id = stu_data["user"]["user_id"]

        # Deactivate student
        c_upd, _, _ = self._req("/api/admin/users/update", "POST", {"user_id": stu_id, "is_active": False}, token=sup_token)
        self.assertEqual(c_upd, 200)

        # Existing token must now be rejected with 401
        c_chk, _, _ = self._req("/api/companies", token=stu_token)
        self.assertEqual(c_chk, 401)

    def test_b5_bill_mime_allowlist_and_preview_sandbox_headers(self):
        _, _, raw = self._req("/api/auth/login", "POST", {"demo_username": "student"})
        token = json.loads(raw)["token"]
        # Substring bypass attempt must fail (falls through to JSON parse -> 400)
        code, _, _ = self._req("/api/bills/ingest?org_unit=Fab1", "POST", b"<script>alert(1)</script>", token=token, ctype="text/html; x=image/")
        self.assertEqual(code, 400)

        # Preview image must include nosniff + sandbox CSP
        c_img, hdrs, _ = self._req("/api/bills/1/image", token=token)
        self.assertEqual(c_img, 200)
        self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("sandbox", hdrs.get("Content-Security-Policy", ""))

    def test_b6_csv_formula_injection_sanitized(self):
        csv_text = rows_to_csv_bytes([
            {"org": "=CMD|'/C calc'!A0", "note": "@SUM(1,1)", "delta": "-12.5"}
        ]).decode("utf-8-sig")
        self.assertIn("'=CMD|'/C calc'!A0", csv_text)
        self.assertIn("'@SUM(1,1)", csv_text)
        self.assertIn("-12.5", csv_text)
        self.assertNotIn("'-12.5", csv_text)

    def test_b7_meta_hides_db_url(self):
        code, _, raw = self._req("/api/meta")
        self.assertEqual(code, 200)
        meta = json.loads(raw)
        self.assertNotIn("db_url", meta)
        self.assertIn(meta.get("db_engine"), ("sqlite", "mysql"))


if __name__ == "__main__":
    unittest.main()
