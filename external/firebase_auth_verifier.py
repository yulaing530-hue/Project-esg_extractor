"""
Layer 4: Physical Architecture Layer - Firebase ID Token 驗證器 (FirebaseAuthVerifier)
使用標準函式庫與 cryptography 驗證 Google Firebase JWT (RS256)，不需額外安裝 firebase-admin。
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.request
from typing import Callable

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding


class FirebaseAuthError(Exception):
    """Firebase ID Token 驗證失敗。"""


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + pad)


class FirebaseAuthVerifier:
    """驗證 Firebase Authentication 簽發之 Google ID Token。"""

    CERTS_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"

    def __init__(
        self,
        project_id: str | None = None,
        verify_fn: Callable[[str], dict] | None = None,
    ) -> None:
        self.project_id = (project_id or os.environ.get("FIREBASE_PROJECT_ID", "esg-extractor-tku")).strip()
        self.verify_fn = verify_fn
        self._lock = threading.Lock()
        self._certs: dict[str, str] = {}
        self._certs_exp: float = 0.0

    def _get_certs(self, force_refresh: bool = False) -> dict[str, str]:
        now = time.time()
        with self._lock:
            if not force_refresh and self._certs and now < self._certs_exp:
                return dict(self._certs)
            req = urllib.request.Request(self.CERTS_URL, headers={"Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                    cc = resp.headers.get("Cache-Control", "")
            except Exception as exc:
                if self._certs:
                    return dict(self._certs)
                raise FirebaseAuthError(f"無法取得 Google 憑證公鑰：{exc}") from exc

            max_age = 3600
            m = re.search(r"max-age=(\d+)", cc or "")
            if m:
                max_age = max(60, int(m.group(1)))
            self._certs = {str(k): str(v) for k, v in raw.items()}
            self._certs_exp = now + max_age
            return dict(self._certs)

    def verify_id_token(self, id_token: str) -> dict:
        token = (id_token or "").strip()
        if not token:
            raise FirebaseAuthError("缺少 Firebase ID Token")
        if self.verify_fn is not None:
            return self.verify_fn(token)

        parts = token.split(".")
        if len(parts) != 3:
            raise FirebaseAuthError("Firebase ID Token 格式不正確")
        header_b64, payload_b64, sig_b64 = parts

        try:
            header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
            sig_bytes = _b64url_decode(sig_b64)
        except Exception as exc:
            raise FirebaseAuthError(f"Firebase ID Token 解碼失敗：{exc}") from exc

        if header.get("alg") != "RS256":
            raise FirebaseAuthError("不支援的 Token 簽章演算法")
        kid = str(header.get("kid") or "").strip()
        if not kid:
            raise FirebaseAuthError("Token 缺少憑證 kid")

        certs = self._get_certs()
        pem = certs.get(kid)
        if not pem:
            certs = self._get_certs(force_refresh=True)
            pem = certs.get(kid)
        if not pem:
            raise FirebaseAuthError("找不到對應的 Google 憑證公鑰")

        try:
            cert = x509.load_pem_x509_certificate(pem.encode("utf-8"))
            signed_data = f"{header_b64}.{payload_b64}".encode("ascii")
            cert.public_key().verify(sig_bytes, signed_data, padding.PKCS1v15(), hashes.SHA256())
        except Exception as exc:
            raise FirebaseAuthError(f"Firebase ID Token 簽章驗證失敗：{exc}") from exc

        now = int(time.time())
        expected_iss = f"https://securetoken.google.com/{self.project_id}"
        if payload.get("aud") != self.project_id:
            raise FirebaseAuthError("Token aud 與專案不符")
        if payload.get("iss") != expected_iss:
            raise FirebaseAuthError("Token iss 與專案不符")
        if int(payload.get("exp", 0)) <= now:
            raise FirebaseAuthError("Firebase ID Token 已過期")
        if int(payload.get("iat", 0)) > now + 300:
            raise FirebaseAuthError("Firebase ID Token 簽發時間無效")
        if int(payload.get("auth_time", 0)) > now + 300:
            raise FirebaseAuthError("Firebase ID Token 認證時間無效")

        sub = str(payload.get("sub") or "").strip()
        if not sub:
            raise FirebaseAuthError("Token 缺少使用者 uid")

        return {
            "uid": sub,
            "email": str(payload.get("email") or ""),
            "name": str(payload.get("name") or ""),
            "picture": str(payload.get("picture") or ""),
            "provider": "google",
        }
