"""
Layer 1: HCI Layer - 查詢、指標比較與下載介面 (IndicatorComparisonUI)
對應 ESG-01 查詢、ESG-03 多維度圖表比較、ESG-04 下載。
"""

from __future__ import annotations

from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

from domain.comparison_export_controller import ComparisonExportController
from foundation.number_utils import METRIC_TYPES, STATUS_LABELS
from presentation.report_upload_ui import format_metrics_df
from presentation.theme import ACCENT_HEX, render_section_heading

SECTOR_PALETTE = [
    "#0F6B5B",
    "#2E8B7A",
    "#3B596A",
    "#525C65",
    "#B87A28",
    "#7A858F",
]


def _base_chart(chart: alt.Chart) -> alt.Chart:
    return (
        chart.configure_axis(
            gridColor="rgba(22, 26, 29, 0.07)",
            domainColor="rgba(22, 26, 29, 0.16)",
            tickColor="rgba(22, 26, 29, 0.16)",
            labelColor="#525C65",
            titleColor="#161A1D",
            labelFont="Noto Sans TC, sans-serif",
            titleFont="Noto Sans TC, sans-serif",
            labelFontSize=11,
            titleFontSize=12,
        )
        .configure_legend(
            labelColor="#161A1D",
            titleColor="#525C65",
            labelFont="Noto Sans TC, sans-serif",
            titleFont="Noto Sans TC, sans-serif",
        )
        .configure_view(strokeWidth=0)
    )


def render_query_view(controller: ComparisonExportController) -> None:
    render_section_heading("企業與 ESG 指標查詢（ESG-01）", "支援依企業、年度、語系與驗證狀態即時篩選 5 項核心永續指標。")
    companies = controller.list_companies()

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([2, 1, 1, 2])
        company = c1.selectbox("企業", ["（全部）", *companies])
        year = c2.number_input("年度（0 = 全部）", min_value=0, max_value=2100, value=0, step=1)
        language = c3.selectbox("語系", ["（全部）", "zh-TW", "en"])
        statuses = c4.multiselect(
            "驗證狀態",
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

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("篩選筆數", f"{len(rows)} 筆")
    k2.metric("涵蓋企業", f"{len({r['company_name'] for r in rows})} 家")
    k3.metric("已驗證／補正", f"{sum(1 for r in rows if r['status'] != 'NEEDS_REVIEW')} 筆")
    k4.metric("待人工確認", f"{sum(1 for r in rows if r['status'] == 'NEEDS_REVIEW')} 筆")

    st.dataframe(format_metrics_df(rows), width="stretch", hide_index=True)


def render_compare_view(controller: ComparisonExportController) -> None:
    render_section_heading("跨企業多維度指標比較（ESG-03）", "比較台灣半導體供應鏈碳排放、用電規模、水回收與再生能源表現。")
    all_rows = controller.get_comparison()
    if not all_rows:
        st.info("尚無已驗證或人工補正的比較資料，請先上傳報告")
        return

    all_df = pd.DataFrame(all_rows)
    sectors = sorted(all_df["sector"].dropna().unique().tolist())

    with st.container(border=True):
        c1, c2 = st.columns([1.2, 2.8])
        picked_sectors = c1.multiselect("次產業別篩選", sectors, default=sectors)
        filtered_companies = sorted(
            all_df[all_df["sector"].isin(picked_sectors)]["company_name"].unique().tolist()
            if picked_sectors
            else []
        )
        picked_companies = c2.multiselect("比較企業清單", filtered_companies, default=filtered_companies)

    rows = [r for r in all_rows if r["company_name"] in set(picked_companies)]
    if not rows:
        st.info("請至少選擇一家企業以檢視比較圖表")
        return

    df = pd.DataFrame(rows)
    df["label"] = df["company_name"] + " " + df["year"].astype(str)

    # KPI 摘要列
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("比較企業數", f"{len(df)} 家")
    k2.metric("平均製程水回收率", f"{df['water_pct'].mean():.1f}%" if df["water_pct"].notna().any() else "—")
    k3.metric("平均再生能源比例", f"{df['renewable_pct'].mean():.1f}%" if df["renewable_pct"].notna().any() else "—")
    k4.metric("平均廢棄物再利用率", f"{df['waste_pct'].mean():.1f}%" if df["waste_pct"].notna().any() else "—")

    # Hero 圖表：碳排 vs 用電量 vs 再生能源比例 氣泡散點圖
    scatter_df = df.dropna(subset=["emissions_tonnes", "electricity_mwh"]).copy()
    if not scatter_df.empty:
        scatter_df["renewable_size"] = scatter_df["renewable_pct"].fillna(5.0)
        render_section_heading("碳排放量與總用電量關聯分析", "氣泡大小代表再生能源使用比例（%），顏色區分半導體次產業。")
        hero = (
            alt.Chart(scatter_df)
            .mark_circle(opacity=0.85, stroke="#FFFFFF", strokeWidth=1.2)
            .encode(
                x=alt.X("electricity_mwh:Q", title="總用電量 (MWh)", scale=alt.Scale(zero=False)),
                y=alt.Y("emissions_tonnes:Q", title="範疇一+二排放量 (公噸 CO2e)", scale=alt.Scale(zero=False)),
                size=alt.Size("renewable_size:Q", title="再生能源比例 (%)", scale=alt.Scale(range=[80, 720])),
                color=alt.Color("sector:N", title="次產業", scale=alt.Scale(range=SECTOR_PALETTE)),
                tooltip=[
                    alt.Tooltip("company_name:N", title="企業"),
                    alt.Tooltip("sector:N", title="次產業"),
                    alt.Tooltip("scope_1_2_emissions:N", title="範疇一+二排放"),
                    alt.Tooltip("electricity_consumption:N", title="總用電量"),
                    alt.Tooltip("renewable_energy_ratio:N", title="再生能源比例"),
                    alt.Tooltip("water_recycling_rate:N", title="製程水回收率"),
                    alt.Tooltip("waste_recycling_rate:N", title="廢棄物再利用率"),
                ],
            )
            .properties(height=340)
            .interactive()
        )
        st.altair_chart(_base_chart(hero), width="stretch")

    # 第二層：碳排放排行 (1.2) vs 總用電量排行 (1.0)
    col_em, col_el = st.columns([1.2, 1], gap="medium")
    with col_em:
        em = df.dropna(subset=["emissions_tonnes"]).sort_values("emissions_tonnes", ascending=False).head(15)
        render_section_heading("範疇一+二排放量排行（前 15 家）", "單位：公噸 CO2e")
        if em.empty:
            st.caption("無可換算的數值")
        else:
            c_em = (
                alt.Chart(em)
                .mark_bar(color=ACCENT_HEX, cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                .encode(
                    x=alt.X("emissions_tonnes:Q", title="公噸 CO2e"),
                    y=alt.Y(
                        "label:N",
                        sort="-x",
                        title=None,
                        axis=alt.Axis(labelOverlap=False, labelLimit=180),
                    ),
                    tooltip=[
                        alt.Tooltip("company_name:N", title="企業"),
                        alt.Tooltip("year:O", title="年度"),
                        alt.Tooltip("scope_1_2_emissions:N", title="原始數據"),
                    ],
                )
                .properties(height=max(380, len(em) * 28))
            )
            st.altair_chart(_base_chart(c_em), width="stretch")

    with col_el:
        el = df.dropna(subset=["electricity_mwh"]).sort_values("electricity_mwh", ascending=False).head(15)
        render_section_heading("全廠區總用電量排行（前 15 家）", "單位：MWh（千度）")
        if el.empty:
            st.caption("無可換算的數值")
        else:
            c_el = (
                alt.Chart(el)
                .mark_bar(color="#525C65", cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                .encode(
                    x=alt.X("electricity_mwh:Q", title="MWh"),
                    y=alt.Y(
                        "label:N",
                        sort="-x",
                        title=None,
                        axis=alt.Axis(labelOverlap=False, labelLimit=180),
                    ),
                    tooltip=[
                        alt.Tooltip("company_name:N", title="企業"),
                        alt.Tooltip("year:O", title="年度"),
                        alt.Tooltip("electricity_consumption:N", title="原始數據"),
                    ],
                )
                .properties(height=max(380, len(el) * 28))
            )
            st.altair_chart(_base_chart(c_el), width="stretch")

    # 第三層：次產業平均環境比率對比 vs 再生能源 & 廢棄物象限分佈
    col_sec, col_quad = st.columns(2, gap="medium")
    with col_sec:
        render_section_heading("各次產業環境績效平均對比", "比較製程水回收率、再生能源比例與廢棄物再利用率。")
        sec_agg = (
            df.groupby("sector", as_index=False)[["water_pct", "renewable_pct", "waste_pct"]]
            .mean()
            .melt(id_vars="sector", var_name="indicator", value_name="pct")
        )
        sec_agg["indicator"] = sec_agg["indicator"].map(
            {
                "water_pct": "製程用水回收率 (%)",
                "renewable_pct": "再生能源比例 (%)",
                "waste_pct": "廢棄物再利用率 (%)",
            }
        )
        c_sec = (
            alt.Chart(sec_agg)
            .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
            .encode(
                x=alt.X("sector:N", title=None, axis=alt.Axis(labelAngle=-15)),
                y=alt.Y("pct:Q", title="百分比 (%)", scale=alt.Scale(domain=[0, 100])),
                xOffset="indicator:N",
                color=alt.Color(
                    "indicator:N",
                    title="環境指標",
                    scale=alt.Scale(range=[ACCENT_HEX, "#B87A28", "#525C65"]),
                ),
                tooltip=[
                    alt.Tooltip("sector:N", title="次產業"),
                    alt.Tooltip("indicator:N", title="指標"),
                    alt.Tooltip("pct:Q", title="平均值 (%)", format=".1f"),
                ],
            )
            .properties(height=300)
        )
        st.altair_chart(_base_chart(c_sec), width="stretch")

    with col_quad:
        quad_df = df.dropna(subset=["renewable_pct", "waste_pct"]).copy()
        render_section_heading("再生能源比例 vs. 廢棄物再利用率", "虛線為所選企業之雙指標平均值基準線。")
        if quad_df.empty:
            st.caption("無足夠資料繪製分佈圖")
        else:
            pts = (
                alt.Chart(quad_df)
                .mark_circle(size=95, opacity=0.85, stroke="#FFFFFF", strokeWidth=1)
                .encode(
                    x=alt.X("renewable_pct:Q", title="再生能源比例 (%)"),
                    y=alt.Y("waste_pct:Q", title="廢棄物再利用率 (%)", scale=alt.Scale(zero=False)),
                    color=alt.Color("sector:N", title="次產業", scale=alt.Scale(range=SECTOR_PALETTE)),
                    tooltip=[
                        alt.Tooltip("company_name:N", title="企業"),
                        alt.Tooltip("renewable_energy_ratio:N", title="再生能源"),
                        alt.Tooltip("waste_recycling_rate:N", title="廢棄物再利用"),
                    ],
                )
            )
            vline = alt.Chart(quad_df).mark_rule(strokeDash=[4, 4], color="#7A858F").encode(x="mean(renewable_pct):Q")
            hline = alt.Chart(quad_df).mark_rule(strokeDash=[4, 4], color="#7A858F").encode(y="mean(waste_pct):Q")
            st.altair_chart(_base_chart((pts + vline + hline).properties(height=300)), width="stretch")

    render_section_heading("完整五項指標比較明細表")
    show = df[
        [
            "company_name",
            "sector",
            "year",
            "language",
            "scope_1_2_emissions",
            "water_recycling_rate",
            "renewable_energy_ratio",
            "waste_recycling_rate",
            "electricity_consumption",
        ]
    ].rename(
        columns={
            "company_name": "企業",
            "sector": "次產業",
            "year": "年度",
            "language": "語系",
            "scope_1_2_emissions": METRIC_TYPES["scope_1_2_emissions"],
            "water_recycling_rate": METRIC_TYPES["water_recycling_rate"],
            "renewable_energy_ratio": METRIC_TYPES["renewable_energy_ratio"],
            "waste_recycling_rate": METRIC_TYPES["waste_recycling_rate"],
            "electricity_consumption": METRIC_TYPES["electricity_consumption"],
        }
    )
    st.dataframe(show, width="stretch", hide_index=True)


def render_download_view(controller: ComparisonExportController, operator_code: str, role: str) -> None:
    render_section_heading("下載數據與報告（ESG-04）", "匯出標準化 CSV（UTF-8 BOM，Excel 直開不亂碼）或結構化 JSON。")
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
