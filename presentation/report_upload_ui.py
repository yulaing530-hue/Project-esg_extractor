"""
Layer 1: HCI Layer - 報告上傳與解析介面 (ReportUploadUI)
對應 ESG-02 / ESG-06 + 章程 A7 (PDF 加密轉網頁純文字備援) + 章程 A8 (API 額度警示與降級模擬)。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from domain.extractor_controller import ESGExtractorController
from foundation.export_formatter import rows_to_csv_bytes, rows_to_json_bytes
from foundation.number_utils import METRIC_TYPES, STATUS_LABELS, pick_best

SAMPLE_PDF = Path(__file__).resolve().parents[1] / "2025_TSMC_ESGReport.pdf"

METRIC_COLS = {
    "metric_id": "ID",
    "company_name": "企業",
    "year": "年度",
    "language": "語系",
    "metric_type": "指標",
    "value": "數值",
    "page_num": "頁碼",
    "confidence_score": "信心分數",
    "status": "狀態",
    "review_reason": "待確認原因",
    "evidence": "原文佐證",
    "updated_by": "更新者",
    "updated_at": "更新時間",
}


def format_metrics_df(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=list(METRIC_COLS.values()))
    df = pd.DataFrame(rows)
    df["metric_type"] = df["metric_type"].map(METRIC_TYPES)
    df["status"] = df["status"].map(STATUS_LABELS)
    return df[[c for c in METRIC_COLS if c in df.columns]].rename(columns=METRIC_COLS)


def _render_ingest_result(res: dict, controller: ESGExtractorController) -> None:
    status = res["status"]
    if status == "ERROR":
        st.error(res["message"])
        if res.get("encrypted_or_invalid"):
            st.info("若報告書 PDF 已加密或為掃描檔，請展開下方「公開網頁純文字備援（章程 A7）」貼上純文字繼續解析。")
        return

    {
        "DUPLICATE": st.info,
        "COMPLETED": st.success,
        "NEEDS_REVIEW": st.warning,
        "FAILED": st.error,
    }.get(status, st.info)(res["message"])

    if res.get("candidate_pages") is not None:
        st.caption(f"關鍵字候選頁 {res['candidate_pages']} 頁，實際送 LLM 分析 {res['pages_scanned']} 頁。")
    if res.get("llm_errors"):
        with st.expander(f"LLM 錯誤／降級紀錄（{len(res['llm_errors'])}）"):
            st.code("\n".join(res["llm_errors"]))

    metrics = controller.indicator_repo.list_indicators(report_id=res["report_id"])
    metric_items = list(METRIC_TYPES.items())
    for row_items in (metric_items[:3], metric_items[3:]):
        if not row_items:
            continue
        for col, (mt, label) in zip(st.columns(len(row_items)), row_items):
            best = pick_best(m for m in metrics if m["metric_type"] == mt)
            col.metric(label, best["value"] if best else "無")
            if best:
                col.caption(f"{STATUS_LABELS[best['status']]}｜來源頁碼：{best['page_num'] or '—'}")

    st.dataframe(format_metrics_df(metrics), width="stretch", hide_index=True)
    c1, c2 = st.columns(2)
    c1.download_button(
        "下載本報告結果 CSV",
        rows_to_csv_bytes(metrics),
        f"esg_report_{res['report_id']}.csv",
        "text/csv",
        width="stretch",
    )
    c2.download_button(
        "下載本報告結果 JSON",
        rows_to_json_bytes(metrics),
        f"esg_report_{res['report_id']}.json",
        "application/json",
        width="stretch",
    )


def render_upload_view(
    controller: ESGExtractorController,
    operator_code: str,
    api_key: str,
) -> None:
    st.subheader("上傳並解析 ESG 報告（ESG-02 / ESG-06）")

    q_status = controller.quota_monitor.get_status()
    if q_status["warning_level"] in ("WARNING", "EXCEEDED", "FALLBACK_SIM"):
        st.warning(q_status["message"])
    else:
        st.caption(f"{q_status['message']}（預算上限：NT$ {q_status['budget_limit_twd']:,.0f}）。")

    sim_fallback = st.toggle(
        "模擬雲端 API 額度超支降級模式（章程 A8 演練：不呼叫雲端 API，改列待人工確認）",
        value=controller.quota_monitor.fallback_simulation_mode,
    )
    controller.quota_monitor.fallback_simulation_mode = sim_fallback

    with st.form("upload_form"):
        uploaded = st.file_uploader("選擇 ESG 報告書 PDF", type=["pdf"])
        use_sample = False
        if SAMPLE_PDF.exists():
            use_sample = st.checkbox(f"改用專案內範例報告：{SAMPLE_PDF.name}")
        c1, c2, c3 = st.columns([2, 1, 1])
        company = c1.text_input("企業名稱", value="台積電 TSMC" if use_sample else "")
        year = c2.number_input("報告年度", min_value=2000, max_value=2100, value=datetime.now().year - 1, step=1)
        language = c3.selectbox("報告語系", ["zh-TW", "en"], format_func=lambda x: "繁體中文" if x == "zh-TW" else "English")
        force = st.checkbox("此檔案若已上傳過，仍強制重新解析")
        submitted = st.form_submit_button("開始解析 PDF", type="primary")

    if submitted:
        if use_sample:
            data, name = SAMPLE_PDF.read_bytes(), SAMPLE_PDF.name
        elif uploaded is not None:
            data, name = uploaded.getvalue(), uploaded.name
        else:
            st.warning("請先選擇 PDF 檔案")
            return
        if not company.strip():
            st.warning("請填寫企業名稱")
            return
        if not api_key and not sim_fallback:
            st.error("請在左側輸入 Gemini API Key，或設定環境變數 GEMINI_API_KEY")
            return

        bar = st.progress(0.0, text="讀取並解析 PDF...")
        with st.spinner("萃取中，依頁數可能需要 1 至 3 分鐘..."):
            st.session_state["last_result"] = controller.ingest_pdf(
                data,
                name,
                company.strip(),
                int(year),
                language=language,
                uploaded_by=operator_code,
                force=force,
                progress=lambda d, t, m: bar.progress(d / t if t else 1.0, text=m),
            )
        bar.empty()

    with st.expander("PDF 加密或損毀？改用公開網頁純文字備援（章程 A7）"):
        with st.form("web_fallback_form"):
            fb_company = st.text_input("企業名稱（備援）", placeholder="例如：聯電 UMC")
            c1, c2 = st.columns(2)
            fb_year = c1.number_input("報告年度（備援）", 2000, 2100, datetime.now().year - 1, step=1)
            fb_lang = c2.selectbox("語系（備援）", ["zh-TW", "en"])
            fb_url = st.text_input("公開網頁來源 URL", placeholder="https://...")
            fb_text = st.text_area("貼上公開永續網頁純文字內容", height=160)
            fb_submit = st.form_submit_button("以純文字備援解析")
        if fb_submit:
            if not api_key and not sim_fallback:
                st.error("請在左側輸入 Gemini API Key")
            else:
                st.session_state["last_result"] = controller.ingest_web_fallback(
                    raw_text=fb_text,
                    source_url=fb_url,
                    company=fb_company,
                    year=int(fb_year),
                    language=fb_lang,
                    uploaded_by=operator_code,
                )

    if res := st.session_state.get("last_result"):
        _render_ingest_result(res, controller)
