"""
半導體產業 ESG 指標萃取系統 - 前端靜態伺服器與 /api 反向代理 (0.0.0.0:3000)
免 Node / npm / Streamlit，支援本機開發直接開箱使用與 S14 Traefik 容器架構。
"""

from __future__ import annotations

import json
import mimetypes
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parent / "web"
MAX_BODY_BYTES = int(os.environ.get("ESG_MAX_UPLOAD_MB", "50")) * 1024 * 1024


def make_web_handler(api_base_url: str, web_root: Path = WEB_ROOT):
    class WebSPAHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: dict) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _proxy_api(self, method: str) -> None:
            target = f"{api_base_url.rstrip('/')}{self.path}"
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length > MAX_BODY_BYTES:
                self._send_json(413, {"error": f"上傳檔案超過大小上限 ({MAX_BODY_BYTES // (1024 * 1024)} MB)"})
                return
            body = self.rfile.read(length) if length > 0 else None
            headers = {}
            for h in ("Content-Type", "X-Auth-Token", "Authorization", "X-Gemini-Api-Key", "X-Gemini-Model"):
                if val := self.headers.get(h):
                    headers[h] = val

            req = urllib.request.Request(target, data=body, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=180) as resp:
                    self._relay_response(resp.status, resp.headers, resp.read())
            except urllib.error.HTTPError as err:
                self._relay_response(err.code, err.headers, err.read())
            except Exception as exc:
                self._send_json(502, {"error": f"後端 API 連線失敗：{exc}"})

        def _relay_response(self, status: int, headers, data: bytes) -> None:
            self.send_response(status)
            for h in ("Content-Type", "Content-Disposition", "Cache-Control", "X-Content-Type-Options", "Content-Security-Policy"):
                if val := headers.get(h):
                    self.send_header(h, val)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _serve_static(self) -> None:
            rel = self.path.split("?", 1)[0].lstrip("/")
            if not rel or rel == "/":
                rel = "index.html"
            base = web_root.resolve()
            target = (base / rel).resolve()
            if not target.is_relative_to(base) or not target.is_file():
                target = web_root / "index.html"
                rel = "index.html"
            data = target.read_bytes()
            if target.suffix == ".js":
                ctype = "application/javascript; charset=utf-8"
            elif target.suffix == ".css":
                ctype = "text/css; charset=utf-8"
            else:
                ctype, _ = mimetypes.guess_type(str(target))
                ctype = ctype or "application/octet-stream"
            cache = "public, max-age=86400" if rel.startswith("vendor/") else "no-cache"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self) -> None:  # noqa: N802
            if self.path.startswith("/api/"):
                self._proxy_api("OPTIONS")
            else:
                self.send_response(204)
                self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/api/"):
                self._proxy_api("GET")
            else:
                self._serve_static()

        def do_POST(self) -> None:  # noqa: N802
            if self.path.startswith("/api/"):
                self._proxy_api("POST")
            else:
                self.send_error(405, "Method Not Allowed")

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    return WebSPAHandler


def run_web_server(host: str | None = None, port: int | None = None, api_port: int | None = None) -> None:
    bind_host = host or os.environ.get("HOST", "0.0.0.0")
    bind_port = int(port or os.environ.get("PORT", os.environ.get("APP_PORT", "3000")))
    backend_port = int(api_port or os.environ.get("API_PORT", "8000"))
    api_base = os.environ.get("API_BASE_URL", f"http://127.0.0.1:{backend_port}")

    server = ThreadingHTTPServer((bind_host, bind_port), make_web_handler(api_base))
    print(f"ESG Web SPA listening on http://{bind_host}:{bind_port}/ (proxying /api -> {api_base})")
    server.serve_forever()


if __name__ == "__main__":
    run_web_server()
