"""
Layer 4: Physical Architecture Layer - 公開網頁純文字備援 (WebFallbackClient)
對應專案章程 A7：當特定 PDF 加密無法解析時，改用公開網頁純文字版進入萃取流程。
"""

from __future__ import annotations

import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request


_BLOCKED_HOSTNAMES = {"localhost", "metadata.google.internal", "metadata"}


def _is_disallowed_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        ip_obj = ip_obj.ipv4_mapped
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_public_url(url: str) -> str:
    """驗證外部網址格式並阻擋內網／本機／雲端 Metadata 位址（防 SSRF）。"""
    clean = (url or "").strip()
    if not clean:
        raise ValueError("請輸入有效的 http:// 或 https:// 網址")
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("僅支援 http:// 或 https:// 公開網址")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("網址缺少有效主機名稱")
    if host in _BLOCKED_HOSTNAMES or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("基於安全限制，禁止存取本機或內部網域位址")

    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if _is_disallowed_ip(ip_literal):
            raise ValueError("基於安全限制，禁止存取私有、本機或保留網段 IP")
        return clean

    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"無法解析網域名稱：{host}") from exc

    if not infos:
        raise ValueError(f"無法取得主機位址：{host}")

    for _, _, _, _, sockaddr in infos:
        addr_str = sockaddr[0].split("%")[0]
        try:
            ip_obj = ipaddress.ip_address(addr_str)
        except ValueError as exc:
            raise ValueError(f"無效的目標位址：{addr_str}") from exc
        if _is_disallowed_ip(ip_obj):
            raise ValueError("基於安全限制，目標網域解析至私有或保留 IP 位址")

    return clean


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """每次 HTTP Redirect 都重新執行公開位址檢查，防止轉址繞過 SSRF 防護。"""

    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        absolute = urllib.parse.urljoin(req.full_url, newurl)
        validate_public_url(absolute)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _safe_pdf_filename(url: str) -> str:
    path = urllib.parse.urlparse(url).path or ""
    base = path.rsplit("/", 1)[-1]
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    if not base:
        return "downloaded_esg_report.pdf"
    if not base.lower().endswith(".pdf"):
        base = f"{base}.pdf"
    return base[:120]


class WebFallbackClient:
    """將貼上的公開網頁純文字切片為標準候選頁結構，並提供安全 PDF 下載。"""

    @staticmethod
    def validate_public_url(url: str) -> str:
        return validate_public_url(url)

    @staticmethod
    def download_pdf_safely(
        url: str,
        max_bytes: int = 30 * 1024 * 1024,
        timeout: float = 20.0,
    ) -> tuple[bytes, str]:
        safe_url = validate_public_url(url)
        opener = urllib.request.build_opener(_SafeRedirectHandler())
        req = urllib.request.Request(
            safe_url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; ESGExtractorBot/1.0)",
                "Accept": "application/pdf,application/octet-stream,*/*;q=0.8",
            },
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                cl = resp.headers.get("Content-Length")
                if cl and cl.isdigit() and int(cl) > max_bytes:
                    mb = int(cl) / (1024 * 1024)
                    raise ValueError(f"遠端 PDF 大小 {mb:.1f} MB 超過 30 MB 安全上限，請改用線上搜尋或手動截頁上傳")
                chunks: list[bytes] = []
                total = 0
                while True:
                    block = resp.read(65536)
                    if not block:
                        break
                    total += len(block)
                    if total > max_bytes:
                        raise ValueError("遠端 PDF 下載超過 30 MB 安全上限，已中止下載")
                    chunks.append(block)
                data = b"".join(chunks)
                final_url = resp.geturl() or safe_url
        except ValueError:
            raise
        except urllib.error.HTTPError as exc:
            raise ValueError(f"遠端網站拒絕存取 (HTTP {exc.code})，可能設有防爬蟲保護；建議改用線上搜尋結果或手動上傳 PDF") from exc
        except Exception as exc:
            raise ValueError(f"PDF 下載失敗：{exc}") from exc

        if b"%PDF-" not in data[:1024]:
            raise ValueError("目標網址回傳的不是有效的 PDF 檔案（可能為官網跳轉頁或防爬蟲驗證頁），建議改用線上搜尋入庫或手動上傳")
        return data, _safe_pdf_filename(final_url)

    @staticmethod
    def prepare_fallback_pages(raw_text: str, source_url: str = "", chunk_size: int = 4500) -> list[dict]:
        cleaned = (raw_text or "").strip()
        if not cleaned:
            raise ValueError("公開網頁純文字內容不可為空白")
        pages: list[dict] = []
        for idx in range(0, len(cleaned), chunk_size):
            chunk = cleaned[idx : idx + chunk_size]
            pages.append(
                {
                    "page_num": len(pages) + 1,
                    "text": chunk,
                    "score": 10,
                    "source_url": source_url.strip(),
                }
            )
        return pages
