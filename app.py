"""
半導體產業 ESG 指標萃取系統 - Streamlit Thin Router
執行：streamlit run app.py --server.port=3000 --server.address=0.0.0.0
"""

from __future__ import annotations

import os
import streamlit as st

from data_access import (
    AuditAnnotationRepository,
    DatabaseManager,
    FileStorageDAO,
    IndicatorRepository,
    ReportRepository,
    seed_if_empty,
)
from domain import AuthController, ComparisonExportController, ESGExtractorController, QualityAuditController
from external import APIQuotaMonitor, ExternalLLMGateway, PDFParserService, WebFallbackClient
from foundation import AuthRoleHelper, ConfigManager, ROLE_ENGINEER, ROLE_LABELS, ROLE_SUPERVISOR
from presentation import (
    apply_theme,
    render_compare_view,
    render_download_view,
    render_engineer_view,
    render_login_ui,
    render_operator_card,
    render_page_header,
    render_query_view,
    render_supervisor_view,
    render_upload_view,
)

st.set_page_config(page_title="半導體 ESG 指標萃取系統", layout="wide")
apply_theme()


@st.cache_resource
def init_system() -> dict:
    cfg = ConfigManager()
    db = DatabaseManager(cfg.db_url)
    seed_if_empty(db)
    quota = APIQuotaMonitor(
        quota_limit=cfg.api_quota_limit,
        budget_limit_twd=cfg.budget_limit_twd,
        cost_per_call_twd=cfg.cost_per_call_twd,
    )
    return {
        "cfg": cfg,
        "db": db,
        "quota": quota,
        "report_repo": ReportRepository(db),
        "indicator_repo": IndicatorRepository(db),
        "audit_repo": AuditAnnotationRepository(db),
        "file_dao": FileStorageDAO(cfg.upload_dir),
    }


def resolve_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        try:
            key = st.secrets.get("GEMINI_API_KEY", "")
        except Exception:
            key = ""
    return key


sys_ctx = init_system()
db: DatabaseManager = sys_ctx["db"]
cfg: ConfigManager = sys_ctx["cfg"]
quota: APIQuotaMonitor = sys_ctx["quota"]
report_repo: ReportRepository = sys_ctx["report_repo"]
indicator_repo: IndicatorRepository = sys_ctx["indicator_repo"]
audit_repo: AuditAnnotationRepository = sys_ctx["audit_repo"]
file_dao: FileStorageDAO = sys_ctx["file_dao"]

if msg := st.session_state.pop("flash", None):
    st.success(msg)

auth_ctrl = AuthController(audit_repo)

current_user = st.session_state.get("current_user")
if not current_user:
    render_login_ui(auth_ctrl)
    st.stop()

role = current_user["role"]
operator_code = current_user["operator_code"]

with st.sidebar:
    st.markdown("### ESG 指標萃取系統")
    render_operator_card(operator_code, ROLE_LABELS.get(role, role))
    if st.button("登出系統", width="stretch"):
        auth_ctrl.log_logout(operator_code, role)
        st.session_state.pop("current_user", None)
        st.rerun()

    st.divider()
    st.subheader("模型設定")
    env_key = resolve_api_key()
    if env_key:
        api_key = env_key
        st.caption("已從環境變數載入 GEMINI_API_KEY。")
    else:
        api_key = st.text_input(
            "Gemini API Key",
            type="password",
            help="只保存在本次瀏覽器 session，不會寫入資料庫或 GitHub",
        )
    model = st.text_input("模型名稱", value=cfg.gemini_model)
    st.divider()
    st.caption(f"資料庫：`{db.display_url}`")

extractor_ctrl = ESGExtractorController(
    report_repo=report_repo,
    indicator_repo=indicator_repo,
    audit_repo=audit_repo,
    file_dao=file_dao,
    pdf_service=PDFParserService(),
    llm_gateway=ExternalLLMGateway(api_key=api_key, model=model, quota_monitor=quota),
    web_fallback_client=WebFallbackClient(),
    quota_monitor=quota,
)
compare_ctrl = ComparisonExportController(report_repo, indicator_repo, audit_repo)
quality_ctrl = QualityAuditController(report_repo, indicator_repo, audit_repo)

if role == ROLE_ENGINEER and AuthRoleHelper.has_permission(role, "ESG-05"):
    render_engineer_view(quality_ctrl, operator_code)
elif role == ROLE_SUPERVISOR and AuthRoleHelper.has_permission(role, "ESG-07"):
    render_supervisor_view(quality_ctrl, operator_code)
else:
    render_page_header(
        "半導體產業 ESG 指標萃取系統",
        "上傳台灣半導體永續報告書 PDF，進行自動化指標萃取、跨企業比較與稽核匯出",
        badge=f"OPERATOR · {operator_code}",
    )
    tabs = st.tabs(["上傳與解析", "指標查詢", "企業比較", "匯出下載"])
    with tabs[0]:
        render_upload_view(extractor_ctrl, operator_code, api_key)
    with tabs[1]:
        render_query_view(compare_ctrl)
    with tabs[2]:
        render_compare_view(compare_ctrl)
    with tabs[3]:
        render_download_view(compare_ctrl, operator_code, role)
