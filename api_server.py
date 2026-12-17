"""
半導體產業 ESG 指標萃取系統 - 純 Python REST API 服務 (0.0.0.0:8000, /api/*)
不依賴 Streamlit 或第三方 Web 框架，完整串接五層架構、RBAC 權限控管與非同步背景萃取 Job。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
import traceback
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from data_access import (
    AuditAnnotationRepository,
    BillRepository,
    DatabaseManager,
    FileStorageDAO,
    IndicatorRepository,
    ReportRepository,
    seed_if_empty,
    seed_multiyear_tsmc_2025,
)
from domain import (
    AuthController,
    CarbonAuditController,
    ComparisonExportController,
    ESGExtractorController,
    EvidenceQAController,
    QualityAuditController,
)
from external import (
    APIQuotaMonitor,
    ExternalLLMGateway,
    FirebaseAuthError,
    FirebaseAuthVerifier,
    PDFParserService,
    WebFallbackClient,
)
from foundation import (
    AVAILABLE_MODELS,
    METRIC_TYPES,
    ROLE_LABELS,
    ROLE_PERMISSIONS,
    STATUS_LABELS,
    STATUS_NEEDS_REVIEW,
    AuthRoleHelper,
    ConfigManager,
)

ROOT_DIR = Path(__file__).resolve().parent
SAMPLE_PDF_PATH = ROOT_DIR / "2025_TSMC_ESGReport.pdf"
MAX_BODY_BYTES = int(os.environ.get("ESG_MAX_UPLOAD_MB", "50")) * 1024 * 1024
MAX_CHUNK_BYTES = 8 * 1024 * 1024
CHUNK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class _PayloadTooLarge(Exception):
    pass


class JobManager:
    """Thread-safe 背景萃取任務狀態管理（保留最新 100 筆）。"""

    def __init__(self, max_jobs: int = 100) -> None:
        self._lock = threading.Lock()
        self._jobs: OrderedDict[str, dict] = OrderedDict()
        self._max_jobs = max_jobs

    def create(self, owner_code: str) -> str:
        job_id = secrets.token_hex(8)
        with self._lock:
            self._jobs[job_id] = {
                "job_id": job_id,
                "owner_code": owner_code,
                "status": "RUNNING",
                "progress": {"done": 0, "total": 0, "message": "準備解析檔案..."},
                "result": None,
                "error": None,
                "created_at": time.time(),
            }
            while len(self._jobs) > self._max_jobs:
                self._jobs.popitem(last=False)
        return job_id

    def update_progress(self, job_id: str, done: int, total: int, message: str) -> None:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id]["progress"] = {"done": done, "total": total, "message": message}

    def complete(self, job_id: str, result: dict) -> None:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id]["status"] = "DONE"
                self._jobs[job_id]["result"] = result

    def fail(self, job_id: str, error: str) -> None:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id]["status"] = "ERROR"
                self._jobs[job_id]["error"] = error

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None


def _load_or_create_secret() -> str:
    env_secret = os.environ.get("ESG_TOKEN_SECRET", "").strip()
    if env_secret:
        return env_secret
    for secret_file in (ROOT_DIR / ".token_secret", Path("/tmp/.token_secret")):
        try:
            if secret_file.is_file():
                saved = secret_file.read_text(encoding="utf-8").strip()
                if saved:
                    return saved
            generated = secrets.token_hex(32)
            secret_file.write_text(generated, encoding="utf-8")
            return generated
        except OSError:
            continue
    return secrets.token_hex(32)


def _parse_int(val, default: int = 0, name: str = "參數") -> int:
    if val in (None, ""):
        return default
    try:
        return int(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name}必須為整數") from exc


def create_app_context(db_url: str | None = None, upload_dir: str | None = None) -> dict:
    cfg = ConfigManager()
    db = DatabaseManager(db_url or cfg.db_url)
    seed_if_empty(db)
    seed_multiyear_tsmc_2025(db)
    report_repo = ReportRepository(db)
    indicator_repo = IndicatorRepository(db)
    audit_repo = AuditAnnotationRepository(db)
    bill_repo = BillRepository(db)
    file_dao = FileStorageDAO(upload_dir or cfg.upload_dir)
    quota = APIQuotaMonitor(
        quota_limit=cfg.api_quota_limit,
        budget_limit_twd=cfg.budget_limit_twd,
        cost_per_call_twd=cfg.cost_per_call_twd,
        db=db,
    )
    return {
        "cfg": cfg,
        "db": db,
        "quota": quota,
        "token_secret": _load_or_create_secret(),
        "revoked_tokens": set(),
        "revoked_lock": threading.Lock(),
        "chunk_uploads": {},
        "chunk_lock": threading.Lock(),
        "jobs": JobManager(),
        "report_repo": report_repo,
        "indicator_repo": indicator_repo,
        "audit_repo": audit_repo,
        "bill_repo": bill_repo,
        "file_dao": file_dao,
        "auth_ctrl": AuthController(audit_repo),
        "firebase_verifier": FirebaseAuthVerifier(),
        "compare_ctrl": ComparisonExportController(report_repo, indicator_repo, audit_repo),
        "quality_ctrl": QualityAuditController(report_repo, indicator_repo, audit_repo),
        "carbon_ctrl": CarbonAuditController(report_repo, indicator_repo, audit_repo, bill_repo, file_dao=file_dao),
        "qa_ctrl": EvidenceQAController(report_repo, indicator_repo, audit_repo),
    }


def _sign_token(secret: str, user: dict, ttl_seconds: int = 86400) -> str:
    payload = {
        "user_id": user["user_id"],
        "username": user["username"],
        "role": user["role"],
        "operator_code": user["operator_code"],
        "display_label": user["display_label"],
        "auth_provider": user.get("auth_provider", "local"),
        "is_guest": bool(user.get("is_guest", False)),
        "exp": int(time.time()) + ttl_seconds,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii")
    sig = hmac.new(secret.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def _verify_token(secret: str, token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    raw, sig = token.split(".", 1)
    expected = hmac.new(secret.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return data
    except Exception:
        return None


def make_handler(ctx: dict):
    class ESGAPIHandler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, payload: dict | list) -> None:
            body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, code: int, data: bytes, content_type: str, filename: str) -> None:
            safe_fn = re.sub(r"[^A-Za-z0-9._\-]", "_", filename)
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Disposition", f'attachment; filename="{safe_fn}"')
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_raw_body(self, max_bytes: int | None = None) -> bytes:
            limit = MAX_BODY_BYTES if max_bytes is None else max_bytes
            length = _parse_int(self.headers.get("Content-Length", "0"), 0, "Content-Length")
            if length > limit:
                raise _PayloadTooLarge(f"上傳檔案超過大小上限 ({limit // (1024 * 1024)} MB)")
            if length <= 0:
                return b""
            return self.rfile.read(length)

        def _read_json(self) -> dict:
            raw = self._read_raw_body()
            if not raw:
                return {}
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                raise ValueError(f"JSON 格式錯誤：{exc}") from exc
            if not isinstance(data, dict):
                raise ValueError("JSON 內容必須為物件")
            return data

        def _extract_token(self) -> str:
            token = self.headers.get("X-Auth-Token", "").strip()
            if not token:
                auth_hdr = self.headers.get("Authorization", "")
                if auth_hdr.startswith("Bearer "):
                    token = auth_hdr[7:].strip()
            return token

        def _current_user(self) -> dict | None:
            token = self._extract_token()
            if not token:
                return None
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            with ctx["revoked_lock"]:
                if token_hash in ctx["revoked_tokens"]:
                    return None
            data = _verify_token(ctx["token_secret"], token)
            if not data:
                return None
            uid = int(data.get("user_id") or 0)
            if uid > 0:
                db_user = ctx["audit_repo"].get_user_by_id(uid)
                if not db_user or not db_user.get("is_active"):
                    return None
                data["role"] = db_user["role"]
            return data

        def _require_permission(self, permission: str | None = None) -> dict | None:
            user = self._current_user()
            if not user:
                self._send_json(401, {"error": "尚未登入或憑證已過期"})
                return None
            if permission and not AuthRoleHelper.has_permission(user["role"], permission):
                self._send_json(403, {"error": f"權限不足：需要 {permission}"})
                return None
            return user

        def _build_extractor(self, api_key: str = "", model: str = "") -> tuple[ESGExtractorController, str]:
            cfg: ConfigManager = ctx["cfg"]
            eff_key = (api_key or "").strip() or cfg.gemini_api_key
            eff_model = (model or "").strip() or cfg.gemini_model
            ctrl = ESGExtractorController(
                report_repo=ctx["report_repo"],
                indicator_repo=ctx["indicator_repo"],
                audit_repo=ctx["audit_repo"],
                file_dao=ctx["file_dao"],
                pdf_service=PDFParserService(),
                llm_gateway=ExternalLLMGateway(api_key=eff_key, model=eff_model, quota_monitor=ctx["quota"]),
                web_fallback_client=WebFallbackClient(),
                quota_monitor=ctx["quota"],
            )
            return ctrl, eff_key

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Auth-Token, Authorization, X-Gemini-Api-Key, X-Gemini-Model")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            try:
                self._handle_get()
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                traceback.print_exc(file=sys.stderr)
                self._send_json(500, {"error": f"伺服器內部錯誤：{exc}"})

        def do_POST(self) -> None:  # noqa: N802
            try:
                self._handle_post()
            except _PayloadTooLarge as exc:
                self._send_json(413, {"error": str(exc)})
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                traceback.print_exc(file=sys.stderr)
                self._send_json(500, {"error": f"伺服器內部錯誤：{exc}"})

        def _handle_get(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = parse_qs(parsed.query)

            if path == "/api/health":
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "service": "esg-extractor-api",
                        "companies": ctx["report_repo"].count_companies(),
                    },
                )
                return

            if path == "/api/auth/demo-accounts":
                demo_enabled = os.environ.get("ESG_ENABLE_DEMO_LOGIN", "true").lower() not in ("0", "false", "no")
                if not demo_enabled:
                    self._send_json(200, {"accounts": []})
                    return
                accounts = [
                    {k: v for k, v in acc.items() if k != "password"}
                    for acc in ctx["auth_ctrl"].get_demo_accounts()
                ]
                self._send_json(200, {"accounts": accounts})
                return

            if path == "/api/meta":
                cfg: ConfigManager = ctx["cfg"]
                self._send_json(
                    200,
                    {
                        "metric_types": METRIC_TYPES,
                        "status_labels": STATUS_LABELS,
                        "role_labels": ROLE_LABELS,
                        "has_env_api_key": bool(cfg.gemini_api_key),
                        "default_model": cfg.gemini_model,
                        "available_models": AVAILABLE_MODELS,
                        "has_sample_pdf": SAMPLE_PDF_PATH.exists(),
                        "sample_pdf_name": SAMPLE_PDF_PATH.name,
                        "db_engine": "mysql" if ctx["db"].is_mysql else "sqlite",
                        "firebase_project_id": ctx["firebase_verifier"].project_id,
                        "quota": ctx["quota"].get_status(),
                    },
                )
                return

            if path == "/api/quota":
                self._send_json(200, ctx["quota"].get_status())
                return

            if path == "/api/companies":
                if not self._require_permission("ESG-01"):
                    return
                records = ctx["report_repo"].list_company_records()
                self._send_json(
                    200,
                    {
                        "companies": ctx["compare_ctrl"].list_companies(),
                        "sectors": sorted({r.get("sector", "半導體產業") for r in records}),
                    },
                )
                return

            if path == "/api/indicators":
                if not self._require_permission("ESG-01"):
                    return
                company = (qs.get("company") or [""])[0] or None
                year_raw = (qs.get("year") or [""])[0]
                year = _parse_int(year_raw, 0, "年度") if year_raw else None
                if year is not None and year <= 0:
                    year = None
                language = (qs.get("language") or [""])[0] or None
                statuses = qs.get("status") or None
                rid_raw = (qs.get("report_id") or [""])[0]
                report_id = _parse_int(rid_raw, 0, "report_id") if rid_raw else None
                rows = ctx["compare_ctrl"].query_indicators(
                    company=company,
                    year=year,
                    language=language,
                    statuses=statuses,
                    report_id=report_id,
                )
                self._send_json(200, {"items": rows})
                return

            if path == "/api/comparison":
                if not self._require_permission("ESG-03"):
                    return
                companies = qs.get("company") or None
                sectors = set(qs.get("sector") or [])
                rows = ctx["compare_ctrl"].get_comparison(companies=companies)
                if sectors:
                    rows = [r for r in rows if r.get("sector") in sectors]
                self._send_json(200, {"items": rows})
                return

            if path == "/api/export":
                user = self._require_permission("ESG-04")
                if not user:
                    return
                scope = (qs.get("scope") or ["comparison"])[0]
                if scope not in ("comparison", "all"):
                    raise ValueError("scope 僅支援 comparison 或 all")
                fmt = (qs.get("format") or ["csv"])[0].lower()
                if fmt not in ("csv", "json"):
                    raise ValueError("匯出格式僅支援 csv 或 json")
                rows = (
                    ctx["compare_ctrl"].get_comparison()
                    if scope == "comparison"
                    else ctx["compare_ctrl"].query_indicators()
                )
                data = ctx["compare_ctrl"].export_data(rows, fmt, user["operator_code"], user["role"])
                stamp = time.strftime("%Y%m%d_%H%M")
                ctype = "text/csv; charset=utf-8" if fmt == "csv" else "application/json; charset=utf-8"
                self._send_bytes(200, data, ctype, f"esg_{scope}_{stamp}.{fmt}")
                return

            if path.startswith("/api/jobs/"):
                user = self._require_permission()
                if not user:
                    return
                job_id = path.split("/api/jobs/", 1)[1].strip()
                job = ctx["jobs"].get(job_id)
                if not job:
                    self._send_json(404, {"error": "找不到該解析任務"})
                    return
                if job["owner_code"] != user["operator_code"] and user["role"] != "supervisor":
                    self._send_json(403, {"error": "權限不足：無法檢視他人任務"})
                    return
                payload = dict(job)
                payload["quota"] = ctx["quota"].get_status()
                self._send_json(200, payload)
                return

            if path == "/api/engineer/tasks":
                if not self._require_permission("ESG-05"):
                    return
                show_all = (qs.get("all") or ["false"])[0].lower() == "true"
                indicators = (
                    ctx["quality_ctrl"].list_indicators()
                    if show_all
                    else ctx["quality_ctrl"].list_indicators(statuses=[STATUS_NEEDS_REVIEW])
                )
                self._send_json(
                    200,
                    {
                        "tasks": ctx["quality_ctrl"].list_pending_tasks(),
                        "indicators": indicators,
                    },
                )
                return

            if path == "/api/engineer/page-text":
                if not self._require_permission("ESG-05"):
                    return
                iid = _parse_int((qs.get("indicator_id") or [""])[0], 0, "indicator_id")
                if iid <= 0:
                    raise ValueError("indicator_id 必須為正整數")
                ind = ctx["quality_ctrl"].get_indicator(iid)
                if not ind:
                    self._send_json(404, {"error": "找不到該指標"})
                    return
                page = max(1, _parse_int((qs.get("page") or ["1"])[0], 1, "page"))
                text = ctx["quality_ctrl"].read_pdf_page_text(ind.get("file_path"), page)
                self._send_json(200, {"text": text, "page": page})
                return

            if path == "/api/engineer/rules":
                if not self._require_permission("MANAGE_RULES"):
                    return
                self._send_json(200, {"rules": ctx["quality_ctrl"].list_rules()})
                return

            if path == "/api/audit/summary":
                if not self._require_permission("ESG-07"):
                    return
                dash = ctx["quality_ctrl"].get_g2_dashboard()
                all_ind = ctx["quality_ctrl"].list_indicators()
                sector_map: dict[str, set[str]] = {}
                status_counts: dict[str, int] = {}
                for row in all_ind:
                    sec = row.get("sector") or "半導體產業"
                    sector_map.setdefault(sec, set()).add(row["company_name"])
                    st_lbl = STATUS_LABELS.get(row["status"], row["status"])
                    status_counts[st_lbl] = status_counts.get(st_lbl, 0) + 1
                dash["sector_counts"] = [{"sector": k, "count": len(v)} for k, v in sorted(sector_map.items())]
                dash["status_counts"] = [{"status": k, "count": v} for k, v in status_counts.items()]
                self._send_json(200, dash)
                return

            if path == "/api/audit/records":
                if not self._require_permission("ESG-07"):
                    return
                self._send_json(200, {"records": ctx["quality_ctrl"].list_audits()})
                return

            if path == "/api/audit/logs":
                if not self._require_permission("VIEW_LOGS"):
                    return
                self._send_json(200, {"logs": ctx["quality_ctrl"].list_operation_logs(limit=100)})
                return

            if path == "/api/admin/users":
                if not self._require_permission("ESG-07"):
                    return
                self._send_json(200, {"users": ctx["auth_ctrl"].list_users()})
                return

            if path.startswith("/api/reports/") and path.endswith("/page-image"):
                if not self._require_permission("ESG-01"):
                    return
                raw_rid = path[len("/api/reports/") : -len("/page-image")].strip("/")
                rid = _parse_int(raw_rid, 0, "report_id")
                if rid <= 0:
                    raise ValueError("report_id 必須為正整數")
                page_num = max(1, _parse_int((qs.get("page") or ["1"])[0], 1, "page"))
                q_term = (qs.get("q") or [""])[0]
                terms = [q_term] if q_term else []
                png = ctx["quality_ctrl"].render_report_page_png(rid, page_num=page_num, highlight_terms=terms)
                if not png:
                    self._send_json(404, {"error": "此報告無實體 PDF 頁圖可渲染"})
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(png)))
                self.end_headers()
                self.wfile.write(png)
                return

            if path.startswith("/api/indicators/") and path.endswith("/page-image"):
                if not self._require_permission("ESG-01"):
                    return
                raw_id = path[len("/api/indicators/") : -len("/page-image")].strip("/")
                iid = _parse_int(raw_id, 0, "indicator_id")
                if iid <= 0:
                    raise ValueError("indicator_id 必須為正整數")
                page_raw = (qs.get("page") or [""])[0]
                page_num = max(1, _parse_int(page_raw, 1, "page")) if page_raw else None
                png = ctx["quality_ctrl"].render_indicator_page_png(iid, page_num=page_num)
                if not png:
                    self._send_json(404, {"error": "此指標無實體 PDF 頁圖可渲染（可能為範例或純文字備援資料）"})
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(png)))
                self.end_headers()
                self.wfile.write(png)
                return

            if path == "/api/sandbox/carbon-fee":
                if not self._require_permission("ESG-03"):
                    return
                rate_raw = (qs.get("rate") or [""])[0]
                plan = (qs.get("plan") or ["general"])[0]
                min_re_raw = (qs.get("min_re") or ["20"])[0]
                sectors = qs.get("sector") or None
                try:
                    rate_val = float(rate_raw) if rate_raw else None
                    min_re = float(min_re_raw)
                except ValueError as exc:
                    raise ValueError("費率與門檻必須為數字") from exc
                data = ctx["carbon_ctrl"].simulate_carbon_fee(
                    rate_twd=rate_val,
                    plan=plan,
                    min_re_pct=min_re,
                    sectors=sectors,
                )
                self._send_json(200, data)
                return

            if path == "/api/audit/greenwashing":
                user = self._require_permission()
                if not user:
                    return
                if not (
                    AuthRoleHelper.has_permission(user["role"], "ESG-03")
                    or AuthRoleHelper.has_permission(user["role"], "ESG-07")
                ):
                    self._send_json(403, {"error": "權限不足：需要 ESG-03 或 ESG-07"})
                    return
                self._send_json(200, ctx["carbon_ctrl"].get_greenwashing_report())
                return

            if path == "/api/bills":
                if not self._require_permission("ESG-01"):
                    return
                org_unit = (qs.get("org_unit") or [""])[0] or None
                bill_type = (qs.get("bill_type") or [""])[0] or None
                audit_status = (qs.get("audit_status") or [""])[0] or None
                self._send_json(200, ctx["carbon_ctrl"].list_bills(org_unit, bill_type, audit_status))
                return

            if path.startswith("/api/bills/") and path.endswith("/image"):
                if not self._require_permission("ESG-01"):
                    return
                raw_bid = path[len("/api/bills/") : -len("/image")].strip("/")
                bid = _parse_int(raw_bid, 0, "bill_id")
                if bid <= 0:
                    raise ValueError("bill_id 必須為正整數")
                preview = ctx["carbon_ctrl"].get_bill_preview_image(bid)
                if not preview:
                    self._send_json(404, {"error": "找不到該單據憑證"})
                    return
                img_bytes, img_mime = preview
                allowed_preview_mimes = (
                    "image/png",
                    "image/jpeg",
                    "image/webp",
                    "image/svg+xml; charset=utf-8",
                    "application/pdf",
                )
                safe_mime = img_mime if img_mime in allowed_preview_mimes else "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", safe_mime)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(img_bytes)))
                self.end_headers()
                self.wfile.write(img_bytes)
                return

            if path == "/api/bills/export":
                user = self._require_permission("ESG-04")
                if not user:
                    return
                data = ctx["carbon_ctrl"].export_iso14064_csv(user["operator_code"], user["role"])
                stamp = time.strftime("%Y%m%d_%H%M")
                self._send_bytes(200, data, "text/csv; charset=utf-8", f"iso14064_bills_{stamp}.csv")
                return

            self._send_json(404, {"error": "Not Found", "path": path})

        def _handle_post(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = parse_qs(parsed.query)
            ctype = (self.headers.get("Content-Type") or "").lower()

            base_ctype = ctype.split(";", 1)[0].strip()
            if path == "/api/reports/upload" and base_ctype == "application/pdf":
                self._handle_raw_pdf_upload(qs)
                return

            if path == "/api/reports/upload-chunk" and base_ctype in ("application/octet-stream", "application/pdf"):
                self._handle_chunk_upload(qs)
                return

            allowed_bill_mimes = {"image/png", "image/jpeg", "image/webp", "application/pdf"}
            if path == "/api/bills/ingest" and base_ctype in allowed_bill_mimes:
                self._handle_raw_bill_upload(qs, base_ctype)
                return

            body = self._read_json()

            if path == "/api/auth/login":
                demo_user = (body.get("demo_username") or "").strip()
                if demo_user:
                    demo_enabled = os.environ.get("ESG_ENABLE_DEMO_LOGIN", "true").lower() not in ("0", "false", "no")
                    if not demo_enabled:
                        self._send_json(403, {"error": "正式環境已停用快速測試登入"})
                        return
                    user = ctx["auth_ctrl"].demo_login(demo_user)
                else:
                    user = ctx["auth_ctrl"].authenticate(
                        (body.get("username") or "").strip(),
                        body.get("password") or "",
                    )
                if not user:
                    self._send_json(401, {"error": "帳號或密碼錯誤"})
                    return
                user["permissions"] = sorted(ROLE_PERMISSIONS.get(user["role"], set()))
                token = _sign_token(ctx["token_secret"], user)
                self._send_json(200, {"token": token, "user": user})
                return

            if path == "/api/auth/guest":
                user = ctx["auth_ctrl"].guest_login()
                user["permissions"] = sorted(ROLE_PERMISSIONS.get(user["role"], set()))
                token = _sign_token(ctx["token_secret"], user, ttl_seconds=14400)
                self._send_json(200, {"token": token, "user": user})
                return

            if path == "/api/auth/firebase":
                id_token = (body.get("id_token") or "").strip()
                try:
                    claims = ctx["firebase_verifier"].verify_id_token(id_token)
                except FirebaseAuthError as exc:
                    self._send_json(401, {"error": str(exc)})
                    return
                try:
                    user = ctx["auth_ctrl"].firebase_login(claims)
                except PermissionError as exc:
                    self._send_json(403, {"error": str(exc)})
                    return
                if not user:
                    self._send_json(401, {"error": "Google 登入驗證失敗"})
                    return
                user["permissions"] = sorted(ROLE_PERMISSIONS.get(user["role"], set()))
                token = _sign_token(ctx["token_secret"], user)
                self._send_json(200, {"token": token, "user": user})
                return

            if path == "/api/admin/users/update":
                actor = self._require_permission("ESG-07")
                if not actor:
                    return
                uid = _parse_int(body.get("user_id"), 0, "user_id")
                if uid <= 0:
                    raise ValueError("user_id 必須為正整數")
                updated = ctx["auth_ctrl"].update_user(
                    target_user_id=uid,
                    actor_code=actor["operator_code"],
                    actor_user_id=int(actor.get("user_id") or 0),
                    role=body.get("role"),
                    is_active=body.get("is_active"),
                )
                self._send_json(200, {"ok": True, "user": updated})
                return

            if path == "/api/auth/logout":
                token = self._extract_token()
                user = self._current_user()
                if token:
                    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
                    with ctx["revoked_lock"]:
                        ctx["revoked_tokens"].add(token_hash)
                if user:
                    ctx["auth_ctrl"].log_logout(user["operator_code"], user["role"])
                self._send_json(200, {"ok": True})
                return

            if path == "/api/quota/simulate":
                user = self._require_permission()
                if not user:
                    return
                allowed = any(AuthRoleHelper.has_permission(user["role"], p) for p in ("ESG-02", "ESG-07", "MANAGE_RULES"))
                if not allowed:
                    self._send_json(403, {"error": "權限不足：不可切換降級模擬模式"})
                    return
                enabled = bool(body.get("enabled", False))
                ctx["quota"].fallback_simulation_mode = enabled
                ctx["audit_repo"].log_operation(
                    operator_code=user["operator_code"],
                    role=user["role"],
                    action="QUOTA_SIMULATE",
                    detail=f"fallback_simulation_mode={enabled}",
                )
                self._send_json(200, ctx["quota"].get_status())
                return

            if path == "/api/reports/upload":
                user = self._require_permission("ESG-02")
                if not user:
                    return
                use_sample = bool(body.get("use_sample"))
                if use_sample:
                    if not SAMPLE_PDF_PATH.exists():
                        self._send_json(404, {"error": "找不到系統內建範例 PDF"})
                        return
                    data = SAMPLE_PDF_PATH.read_bytes()
                    filename = SAMPLE_PDF_PATH.name
                else:
                    b64 = body.get("file_base64") or ""
                    if not b64:
                        raise ValueError("請選擇 PDF 檔案")
                    try:
                        data = base64.b64decode(b64)
                    except Exception as exc:
                        raise ValueError("PDF 編碼格式無效") from exc
                    filename = body.get("filename") or "report.pdf"

                company = (body.get("company") or "").strip()
                year = _parse_int(body.get("year"), 0, "報告年度")
                language = body.get("language") or "zh-TW"
                force = bool(body.get("force"))
                vision_fallback = bool(body.get("vision_fallback")) or (qs.get("vision_fallback") or [""])[0].lower() == "true"
                is_async = bool(body.get("async")) or (qs.get("async") or [""])[0].lower() == "true"
                ctrl, api_key = self._build_extractor(body.get("api_key") or "", body.get("model") or "")
                self._dispatch_pdf_ingest(
                    ctrl, api_key, data, filename, company, year, language, user["operator_code"], force, is_async, vision_fallback
                )
                return

            if path == "/api/reports/upload-complete":
                user = self._require_permission("ESG-02")
                if not user:
                    return
                upload_id = (body.get("upload_id") or "").strip()
                if not CHUNK_ID_RE.match(upload_id):
                    raise ValueError("upload_id 格式無效")
                with ctx["chunk_lock"]:
                    meta = ctx["chunk_uploads"].get(upload_id)
                    if not meta:
                        raise ValueError("找不到分片上傳紀錄或已逾時，請重新上傳")
                    if meta["owner"] != user["operator_code"]:
                        self._send_json(403, {"error": "無權限操作此分片上傳任務"})
                        return
                    if meta["received_chunks"] != meta["total_chunks"]:
                        raise ValueError(
                            f"分片尚未上傳完整（{meta['received_chunks']}/{meta['total_chunks']}）"
                        )
                    part_path = Path(meta["path"])
                    ctx["chunk_uploads"].pop(upload_id, None)
                try:
                    data = part_path.read_bytes()
                finally:
                    part_path.unlink(missing_ok=True)
                if not data:
                    raise ValueError("合併後的 PDF 檔案內容不可為空")
                if len(data) > MAX_BODY_BYTES:
                    raise _PayloadTooLarge(f"上傳檔案超過大小上限 ({MAX_BODY_BYTES // (1024 * 1024)} MB)")
                filename = (body.get("filename") or "report.pdf").strip() or "report.pdf"
                company = (body.get("company") or "").strip()
                year = _parse_int(body.get("year"), 0, "報告年度")
                language = body.get("language") or "zh-TW"
                force = bool(body.get("force"))
                vision_fallback = bool(body.get("vision_fallback")) or (qs.get("vision_fallback") or [""])[0].lower() == "true"
                is_async = bool(body.get("async")) or (qs.get("async") or [""])[0].lower() == "true"
                ctrl, api_key = self._build_extractor(body.get("api_key") or "", body.get("model") or "")
                self._dispatch_pdf_ingest(
                    ctrl, api_key, data, filename, company, year, language, user["operator_code"], force, is_async, vision_fallback
                )
                return

            if path == "/api/reports/web-fallback":
                user = self._require_permission("ESG-02")
                if not user:
                    return
                ctrl, api_key = self._build_extractor(body.get("api_key") or "", body.get("model") or "")
                if not api_key and not ctx["quota"].fallback_simulation_mode:
                    raise ValueError("缺少 GEMINI_API_KEY")
                company = (body.get("company") or "").strip()
                year = _parse_int(body.get("year"), 0, "報告年度")
                if not company or not year:
                    raise ValueError("請填寫企業名稱與報告年度")
                raw_text = body.get("raw_text") or ""
                source_url = body.get("source_url") or ""
                language = body.get("language") or "zh-TW"
                is_async = bool(body.get("async")) or (qs.get("async") or [""])[0].lower() == "true"

                if not is_async:
                    res = ctrl.ingest_web_fallback(
                        raw_text=raw_text,
                        source_url=source_url,
                        company=company,
                        year=year,
                        language=language,
                        uploaded_by=user["operator_code"],
                    )
                    res["quota"] = ctx["quota"].get_status()
                    self._send_json(200, res)
                    return

                job_id = ctx["jobs"].create(user["operator_code"])

                def _worker() -> None:
                    try:
                        res = ctrl.ingest_web_fallback(
                            raw_text=raw_text,
                            source_url=source_url,
                            company=company,
                            year=year,
                            language=language,
                            uploaded_by=user["operator_code"],
                            progress=lambda d, t, m: ctx["jobs"].update_progress(job_id, d, t, m),
                        )
                        res["quota"] = ctx["quota"].get_status()
                        ctx["jobs"].complete(job_id, res)
                    except Exception as exc:
                        ctx["jobs"].fail(job_id, str(exc))

                threading.Thread(target=_worker, daemon=True).start()
                self._send_json(202, {"job_id": job_id, "status": "RUNNING"})
                return

            if path == "/api/engineer/correct":
                user = self._require_permission("ESG-05")
                if not user:
                    return
                iid = _parse_int(body.get("indicator_id"), 0, "indicator_id")
                val = (body.get("value") or "").strip()
                if iid <= 0 or not val:
                    raise ValueError("indicator_id 與補正數值不可空白")
                cur_ind = ctx["quality_ctrl"].get_indicator(iid)
                old_val = cur_ind.get("value", "") if cur_ind else ""
                page_num = _parse_int(body.get("page_num"), 0, "page_num") if body.get("page_num") else None
                ok = ctx["quality_ctrl"].correct_indicator(
                    indicator_id=iid,
                    value=val,
                    engineer_code=user["operator_code"],
                    note=body.get("note") or "",
                    page_num=page_num,
                    evidence=body.get("evidence"),
                )
                suggested = None
                if ok and cur_ind:
                    suggested = ctx["quality_ctrl"].suggest_rule(
                        metric_type=cur_ind.get("metric_type", "ALL"),
                        old_value=old_val,
                        new_value=val,
                        evidence=body.get("evidence") or cur_ind.get("evidence") or "",
                        note=body.get("note") or "",
                    )
                self._send_json(200 if ok else 404, {"ok": ok, "suggested_rule": suggested})
                return

            if path == "/api/engineer/rules":
                user = self._require_permission("MANAGE_RULES")
                if not user:
                    return
                pattern = (body.get("pattern") or "").strip()
                if not pattern:
                    raise ValueError("規則關鍵字不可空白")
                rid = ctx["quality_ctrl"].add_rule(
                    metric_type=body.get("metric_type") or "ALL",
                    rule_kind=body.get("rule_kind") or "KEYWORD",
                    pattern=pattern,
                    description=body.get("description") or "",
                    operator_code=user["operator_code"],
                )
                self._send_json(200, {"rule_id": rid})
                return

            if path == "/api/engineer/rules/toggle":
                user = self._require_permission("MANAGE_RULES")
                if not user:
                    return
                rid = _parse_int(body.get("rule_id"), 0, "rule_id")
                ctx["quality_ctrl"].toggle_rule(rid, bool(body.get("is_active")), user["operator_code"])
                self._send_json(200, {"ok": True})
                return

            if path == "/api/audit/sample":
                if not self._require_permission("ESG-07"):
                    return
                n = max(1, min(100, _parse_int(body.get("n"), 10, "抽樣筆數")))
                items = ctx["quality_ctrl"].sample_for_audit(n)
                self._send_json(200, {"items": items})
                return

            if path == "/api/audit/submit":
                user = self._require_permission("ESG-07")
                if not user:
                    return
                iid = _parse_int(body.get("indicator_id"), 0, "indicator_id")
                result = (body.get("result") or "").upper()
                aid = ctx["quality_ctrl"].submit_audit(iid, user["operator_code"], result, body.get("notes") or "")
                self._send_json(200, {"audit_id": aid})
                return

            if path == "/api/bills/ingest":
                user = self._require_permission("ESG-02")
                if not user:
                    return
                res = ctx["carbon_ctrl"].ingest_bill(
                    org_unit=body.get("org_unit") or "",
                    bill_type=body.get("bill_type") or "electricity",
                    manual_data=body,
                    factor_year=str(body.get("factor_year") or "2024"),
                    uploaded_by=user["operator_code"],
                )
                res["quota"] = ctx["quota"].get_status()
                self._send_json(200, res)
                return

            if path == "/api/bills/delete":
                user = self._require_permission()
                if not user:
                    return
                if not (
                    AuthRoleHelper.has_permission(user["role"], "ESG-05")
                    or AuthRoleHelper.has_permission(user["role"], "ESG-07")
                ):
                    self._send_json(403, {"error": "權限不足：需要 ESG-05 或 ESG-07"})
                    return
                bid = _parse_int(body.get("bill_id"), 0, "bill_id")
                ok = ctx["carbon_ctrl"].delete_bill(bid, user["operator_code"], user["role"])
                self._send_json(200 if ok else 404, {"ok": ok})
                return

            if path == "/api/bills/review":
                user = self._require_permission("ESG-07")
                if not user:
                    return
                bid = _parse_int(body.get("bill_id"), 0, "bill_id")
                if bid <= 0:
                    raise ValueError("bill_id 必須為正整數")
                updated = ctx["carbon_ctrl"].review_bill(
                    bill_id=bid,
                    decision=body.get("decision") or "",
                    reviewer_code=user["operator_code"],
                    role=user["role"],
                    note=body.get("note") or "",
                )
                if not updated:
                    self._send_json(404, {"error": "找不到該單據"})
                    return
                self._send_json(200, {"ok": True, "bill": updated})
                return

            if path == "/api/qa/ask":
                user = self._require_permission("ESG-01")
                if not user:
                    return
                question = (body.get("question") or "").strip()
                if not question:
                    raise ValueError("提問內容不可空白")
                cfg: ConfigManager = ctx["cfg"]
                eff_key = (body.get("api_key") or "").strip() or cfg.gemini_api_key
                eff_model = (body.get("model") or "").strip() or cfg.gemini_model
                gateway = ExternalLLMGateway(api_key=eff_key, model=eff_model, quota_monitor=ctx["quota"])
                yr_raw = body.get("year")
                yr_val = _parse_int(yr_raw, 0, "年度") if yr_raw else None
                res = ctx["qa_ctrl"].ask(
                    question=question,
                    operator_code=user["operator_code"],
                    role=user["role"],
                    llm_gateway=gateway,
                    company=(body.get("company") or "").strip() or None,
                    year=yr_val if yr_val and yr_val > 0 else None,
                )
                res["quota"] = ctx["quota"].get_status()
                self._send_json(200, res)
                return

            self._send_json(404, {"error": "Not Found", "path": path})

        def _handle_raw_bill_upload(self, qs: dict[str, list[str]], ctype: str) -> None:
            user = self._require_permission("ESG-02")
            if not user:
                return
            data = self._read_raw_body()
            if not data:
                raise ValueError("單據檔案內容不可為空")
            org_unit = unquote((qs.get("org_unit") or [""])[0]).strip()
            bill_type = (qs.get("bill_type") or [""])[0] or None
            factor_year = (qs.get("factor_year") or ["2024"])[0]
            filename = unquote((qs.get("filename") or ["bill.png"])[0]) or "bill.png"
            api_key = self.headers.get("X-Gemini-Api-Key", "") or ctx["cfg"].gemini_api_key
            model = self.headers.get("X-Gemini-Model", "") or ctx["cfg"].gemini_model
            gateway = ExternalLLMGateway(api_key=api_key, model=model, quota_monitor=ctx["quota"])
            res = ctx["carbon_ctrl"].ingest_bill(
                org_unit=org_unit,
                bill_type=bill_type,
                file_bytes=data,
                filename=filename,
                mime_type=ctype.split(";")[0].strip(),
                factor_year=factor_year,
                uploaded_by=user["operator_code"],
                llm_gateway=gateway,
            )
            res["quota"] = ctx["quota"].get_status()
            self._send_json(200, res)

        def _cleanup_expired_chunks_locked(self) -> None:
            now = time.time()
            expired = [uid for uid, info in ctx["chunk_uploads"].items() if now - info["updated_at"] > 1800]
            for uid in expired:
                info = ctx["chunk_uploads"].pop(uid, None)
                if info:
                    Path(info["path"]).unlink(missing_ok=True)

        def _handle_chunk_upload(self, qs: dict[str, list[str]]) -> None:
            user = self._require_permission("ESG-02")
            if not user:
                return
            upload_id = (qs.get("upload_id") or [""])[0].strip()
            if not CHUNK_ID_RE.match(upload_id):
                raise ValueError("upload_id 格式無效")
            chunk_index = _parse_int((qs.get("chunk_index") or ["-1"])[0], -1, "chunk_index")
            total_chunks = _parse_int((qs.get("total_chunks") or ["0"])[0], 0, "total_chunks")
            if total_chunks < 1 or total_chunks > 32:
                raise ValueError("total_chunks 必須介於 1 至 32")
            if chunk_index < 0 or chunk_index >= total_chunks:
                raise ValueError("chunk_index 超出範圍")
            chunk = self._read_raw_body(max_bytes=MAX_CHUNK_BYTES)
            if not chunk:
                raise ValueError("分片內容不可為空")

            base_dir = (Path(ctx["file_dao"].upload_dir).resolve() / "_chunks")
            base_dir.mkdir(parents=True, exist_ok=True)
            part_path = (base_dir / f"{upload_id}.part").resolve()
            if not part_path.is_relative_to(base_dir):
                raise ValueError("無效的分片路徑")

            with ctx["chunk_lock"]:
                self._cleanup_expired_chunks_locked()
                meta = ctx["chunk_uploads"].get(upload_id)
                if meta is None:
                    if chunk_index != 0:
                        raise ValueError("分片上傳必須從第 0 片開始")
                    if len(ctx["chunk_uploads"]) >= 10:
                        raise ValueError("目前同時上傳任務過多，請稍後再試")
                    if len(chunk) > MAX_BODY_BYTES:
                        raise _PayloadTooLarge(f"上傳檔案超過大小上限 ({MAX_BODY_BYTES // (1024 * 1024)} MB)")
                    part_path.write_bytes(chunk)
                    ctx["chunk_uploads"][upload_id] = {
                        "owner": user["operator_code"],
                        "path": str(part_path),
                        "total_chunks": total_chunks,
                        "received_chunks": 1,
                        "bytes_written": len(chunk),
                        "updated_at": time.time(),
                    }
                    bytes_written = len(chunk)
                else:
                    if meta["owner"] != user["operator_code"]:
                        self._send_json(403, {"error": "無權限寫入此分片上傳任務"})
                        return
                    if meta["total_chunks"] != total_chunks or chunk_index != meta["received_chunks"]:
                        raise ValueError(f"分片順序不符，預期第 {meta['received_chunks']} 片")
                    new_total = meta["bytes_written"] + len(chunk)
                    if new_total > MAX_BODY_BYTES:
                        ctx["chunk_uploads"].pop(upload_id, None)
                        part_path.unlink(missing_ok=True)
                        raise _PayloadTooLarge(f"上傳檔案超過大小上限 ({MAX_BODY_BYTES // (1024 * 1024)} MB)")
                    with open(part_path, "ab") as f:
                        f.write(chunk)
                    meta["received_chunks"] += 1
                    meta["bytes_written"] = new_total
                    meta["updated_at"] = time.time()
                    bytes_written = new_total

            self._send_json(
                200,
                {"ok": True, "upload_id": upload_id, "chunk_index": chunk_index, "bytes_written": bytes_written},
            )

        def _handle_raw_pdf_upload(self, qs: dict[str, list[str]]) -> None:
            user = self._require_permission("ESG-02")
            if not user:
                return
            data = self._read_raw_body()
            if not data:
                raise ValueError("PDF 檔案內容不可為空")
            company = unquote((qs.get("company") or [""])[0]).strip()
            year = _parse_int((qs.get("year") or ["0"])[0], 0, "報告年度")
            language = (qs.get("language") or ["zh-TW"])[0] or "zh-TW"
            force = (qs.get("force") or ["false"])[0].lower() == "true"
            vision_fallback = (qs.get("vision_fallback") or ["false"])[0].lower() == "true"
            filename = unquote((qs.get("filename") or ["report.pdf"])[0]) or "report.pdf"
            is_async = (qs.get("async") or ["false"])[0].lower() == "true"
            api_key = self.headers.get("X-Gemini-Api-Key", "")
            model = self.headers.get("X-Gemini-Model", "")
            ctrl, eff_key = self._build_extractor(api_key, model)
            self._dispatch_pdf_ingest(
                ctrl, eff_key, data, filename, company, year, language, user["operator_code"], force, is_async, vision_fallback
            )

        def _dispatch_pdf_ingest(
            self,
            ctrl: ESGExtractorController,
            api_key: str,
            data: bytes,
            filename: str,
            company: str,
            year: int,
            language: str,
            operator_code: str,
            force: bool,
            is_async: bool,
            vision_fallback: bool = False,
        ) -> None:
            if not company or not year:
                raise ValueError("請填寫企業名稱與報告年度")
            if not api_key and not ctx["quota"].fallback_simulation_mode:
                raise ValueError("缺少 GEMINI_API_KEY，請於左側模型設定輸入金鑰或啟用降級模擬")
            if not is_async:
                res = ctrl.ingest_pdf(
                    source=data,
                    filename=filename,
                    company=company,
                    year=year,
                    language=language,
                    uploaded_by=operator_code,
                    force=force,
                    vision_fallback=vision_fallback,
                )
                res["quota"] = ctx["quota"].get_status()
                self._send_json(200, res)
                return

            job_id = ctx["jobs"].create(operator_code)

            def _worker() -> None:
                try:
                    res = ctrl.ingest_pdf(
                        source=data,
                        filename=filename,
                        company=company,
                        year=year,
                        language=language,
                        uploaded_by=operator_code,
                        force=force,
                        vision_fallback=vision_fallback,
                        progress=lambda d, t, m: ctx["jobs"].update_progress(job_id, d, t, m),
                    )
                    res["quota"] = ctx["quota"].get_status()
                    ctx["jobs"].complete(job_id, res)
                except Exception as exc:
                    ctx["jobs"].fail(job_id, str(exc))

            threading.Thread(target=_worker, daemon=True).start()
            self._send_json(202, {"job_id": job_id, "status": "RUNNING"})

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    return ESGAPIHandler


def run_server(host: str | None = None, port: int | None = None) -> None:
    bind_host = host or os.environ.get("HOST", "0.0.0.0")
    if port is not None:
        bind_port = int(port)
    elif os.environ.get("K_SERVICE") or os.environ.get("CLOUD_RUN"):
        bind_port = int(os.environ.get("PORT", "8080"))
    else:
        bind_port = int(os.environ.get("API_PORT", os.environ.get("PORT", "8000")))
    ctx = create_app_context()
    server = ThreadingHTTPServer((bind_host, bind_port), make_handler(ctx))
    print(f"ESG API server listening on http://{bind_host}:{bind_port}/api/health")
    server.serve_forever()


if __name__ == "__main__":
    run_server()
