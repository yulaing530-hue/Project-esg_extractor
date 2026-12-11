"""
Layer 1: HCI Layer - 查詢、指標比較與下載介面 (IndicatorComparisonUI)
對應 ESG-01 查詢、ESG-03 比較、ESG-04 下載。
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from domain.comparison_export_controller import ComparisonExportController
from foundation.number_utils import METRIC_TYPES, STATUS_LABELS
from presentation.report_upload_ui import format_metrics_df
from presentation.theme import ACCENT_HEX


def render_query_view(controller: ComparisonExportController) -> None:
    st.subheader("查詢企業與指標（ESG-01）")
    companies = controller.list_companies()
    c1, c2, c3, c4 = st.columns([2, 1, 1, 2])
    company = c1.selectbox("企業", ["（全部）", *companies])
    year = c2.number_input("年度（0 = 全部）", min_value=0, max_value=2100, value=0, step=1)
    language = c3.selectbox("語系", ["（全部）", "zh-TW", "en"])
    statuses = c4.multiselect(
        "狀態",
        list(STATUS_LABELS),
        default=list(STATUS_LABELS),
        format_func=STATUS_LABELS.get,
    )
    rows = controller.query_indicators(
        company=None if company == "（全部）" else company,
        year=year or None,
        language=None if language == "（全部）" else language,
        statuses=statuses or None,
    )
    st.dataframe(format_metrics_df(rows), width="stretch", hide_index=True)
    st.caption(f"共 {len(rows)} 筆（含 20 家台灣半導體企業示範基準資料）。")


def render_compare_view(controller: ComparisonExportController) -> None:
    st.subheader("跨企業指標數據比較（ESG-03）")
    companies = controller.list_companies()
    if not companies:
        st.info("尚無資料，請先上傳報告")
        return
    picked = st.multiselect("選擇要比較的企業", companies, default=companies[:8])
    rows = controller.get_comparison(picked or None)
    if not rows:
        st.info("所選企業尚無已驗證或人工補正的數據")
        return

    df = pd.DataFrame(rows)
    df["label"] = df["company_name"] + " " + df["year"].astype(str)
    show = df[
        [
            "company_name",
            "year",
            "language",
            "scope_1_2_emissions",
            "scope_1_2_emissions_page",
            "water_recycling_rate",
            "water_recycling_rate_page",
        ]
    ].rename(
        columns={
            "company_name": "企業",
            "year": "年度",
            "language": "語系",
            "scope_1_2_emissions": METRIC_TYPES["scope_1_2_emissions"],
            "scope_1_2_emissions_page": "排放來源頁",
            "water_recycling_rate": METRIC_TYPES["water_recycling_rate"],
            "water_recycling_rate_page": "回收率來源頁",
        }
    )
    st.dataframe(show, width="stretch", hide_index=True)

    c1, c2 = st.columns([1.25, 1])
    em = df.dropna(subset=["emissions_tonnes"])
    wa = df.dropna(subset=["water_pct"])
    with c1:
        st.markdown("**範疇一+二排放量（公噸 CO2e，自動換算單位）**")
        if em.empty:
            st.caption("無可換算的數值")
        else:
            st.bar_chart(em.set_index("label")["emissions_tonnes"], color=ACCENT_HEX)
    with c2:
        st.markdown("**製程用水回收率（%）**")
        if wa.empty:
            st.caption("無可換算的數值")
        else:
            st.bar_chart(wa.set_index("label")["water_pct"], color="#525C65")


def render_download_view(controller: ComparisonExportController, operator_code: str, role: str) -> None:
    st.subheader("下載數據與報告（ESG-04）")
    dataset = st.radio("資料範圍", ["比較清單（每份報告最佳值）", "全部指標明細"], horizontal=True)
    rows = controller.get_comparison() if dataset.startswith("比較") else controller.query_indicators()
    st.caption(f"目前選取範圍共 {len(rows)} 筆。")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    c1, c2 = st.columns(2)
    c1.download_button(
        "下載 CSV（Excel 相容）",
        controller.export_data(rows, "csv", operator_code, role) if rows else b"",
        f"esg_{stamp}.csv",
        "text/csv",
        disabled=not rows,
        width="stretch",
    )
    c2.download_button(
        "下載 JSON",
        controller.export_data(rows, "json", operator_code, role) if rows else b"",
        f"esg_{stamp}.json",
        "application/json",
        disabled=not rows,
        width="stretch",
    )
