"""
Layer 1: HCI Layer - 標註補正、萃取規則與抽驗審查介面 (ReviewAndAnnotationUI)
對應 ESG-05 (演算法工程師) 與 ESG-07 (指導教授／管理者)。
"""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from domain.quality_audit_controller import QualityAuditController
from foundation.number_utils import METRIC_TYPES, STATUS_LABELS, STATUS_NEEDS_REVIEW
from presentation.report_upload_ui import format_metrics_df
from presentation.theme import ACCENT_HEX, render_page_header, render_section_heading


def render_engineer_view(controller: QualityAuditController, operator_code: str) -> None:
    render_page_header(
        "演算法工程師工作台",
        "處理精確度待確認的標註任務，並維護關鍵字與黑名單規則清冊（ESG-05）",
        badge=f"ENGINEER · {operator_code}",
    )
    tab_fix, tab_rules = st.tabs(["待補正標註任務", "萃取規則清冊 (D3)"])

    with tab_fix:
        tasks = controller.list_pending_tasks()
        st.caption(f"目前未結案標註任務：{len(tasks)} 筆。")
        show_all = st.toggle("顯示所有指標（含已驗證，可覆寫）")
        rows = (
            controller.list_indicators()
            if show_all
            else controller.list_indicators(statuses=[STATUS_NEEDS_REVIEW])
        )
        if not rows:
            st.success("目前沒有待補正項目。")
        else:
            st.dataframe(format_metrics_df(rows), width="stretch", hide_index=True)
            options = {r["metric_id"]: r for r in rows}
            mid = st.selectbox(
                "選擇要補正的項目",
                list(options),
                key="engineer_select_metric",
                format_func=lambda i: (
                    f"#{i}｜{options[i]['company_name']} {options[i]['year']}｜"
                    f"{METRIC_TYPES[options[i]['metric_type']]}｜{options[i]['value']}"
                ),
            )
            r = options[mid]
            left, right = st.columns(2)
            with left:
                st.markdown(f"**狀態**：{STATUS_LABELS[r['status']]}")
                if r["review_reason"]:
                    st.warning(f"待確認原因：{r['review_reason']}")
                st.markdown("**LLM 原文佐證**")
                st.write(r["evidence"] or "—")
                page_count = max(1, int(r["page_count"] or 1))
                page = st.number_input(
                    "檢視原始 PDF 頁碼",
                    1,
                    page_count,
                    value=min(int(r["page_num"] or 1), page_count),
                    key=f"view_page_{mid}",
                )
                st.text_area(
                    "原始頁面文字",
                    controller.read_pdf_page_text(r["file_path"], int(page))
                    or "（此筆為示範資料或無實體 PDF，請依原文佐證與報告書核對）",
                    height=280,
                    disabled=True,
                    key=f"page_text_{mid}_{page}",
                )
            with right:
                with st.form(f"fix_{mid}"):
                    value = st.text_input(
                        "補正後數值（含單位）",
                        value="" if r["value"] == "無" else r["value"],
                        key=f"fix_val_{mid}",
                    )
                    page_num = st.number_input("來源頁碼", 1, page_count, value=int(page), key=f"fix_page_{mid}")
                    evidence = st.text_area("原文佐證", value=r["evidence"] or "", key=f"fix_ev_{mid}")
                    engineer = st.text_input("補正操作代碼", value=operator_code, key=f"fix_eng_{mid}")
                    note = st.text_input("補正說明", value="表格跨欄 / 斷字，人工確認", key=f"fix_note_{mid}")
                    if st.form_submit_button("寫入補正並結案任務", type="primary"):
                        if not value.strip() or not engineer.strip():
                            st.error("數值與操作代碼不可空白")
                        else:
                            controller.correct_indicator(
                                mid, value.strip(), engineer.strip(), note, int(page_num), evidence
                            )
                            st.session_state["flash"] = f"#{mid} 已補正為「{value.strip()}」並結案任務。"
                            st.rerun()

    with tab_rules:
        st.subheader("萃取規則與黑名單清冊（交付物 D3）")
        rules = controller.list_rules()
        if rules:
            st.dataframe(pd.DataFrame(rules), width="stretch", hide_index=True)
        with st.form("add_rule_form"):
            c1, c2, c3 = st.columns([1, 1, 2])
            mt = c1.selectbox("適用指標", ["ALL", *METRIC_TYPES.keys()])
            kind = c2.selectbox("規則類型", ["STRONG_KEYWORD", "KEYWORD", "BLACKLIST"])
            pattern = c3.text_input("關鍵字 / 排除詞")
            desc = st.text_input("規則說明")
            if st.form_submit_button("新增規則"):
                if not pattern.strip():
                    st.error("規則關鍵字不可空白")
                else:
                    controller.add_rule(mt, kind, pattern.strip(), desc, operator_code)
                    st.session_state["flash"] = f"已新增 {kind} 規則：{pattern.strip()}"
                    st.rerun()


def render_supervisor_view(controller: QualityAuditController, operator_code: str) -> None:
    render_page_header(
        "指導教授／管理者審查儀表板",
        "檢視專案章程 G2 達成度、進行隨機抽樣核對與去識別化操作稽核（ESG-07）",
        badge=f"SUPERVISOR · {operator_code}",
    )
    dash = controller.get_g2_dashboard()

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("已收錄企業（G2 ≥ 20）", f"{dash['companies']} 家", delta="達標" if dash["g2_companies_ok"] else "未達標")
    c2.metric("報告書總數", f"{dash['reports']} 份")
    c3.metric("待補正任務", f"{dash['pending_tasks']} 筆")
    c4.metric("已抽驗筆數（G2 ≥ 30）", dash["audited"])
    c5.metric(
        "抽驗正確率（G2 ≥ 90%）",
        f"{dash['accuracy']:.1%}" if dash["accuracy"] is not None else "—",
        delta="達標" if dash["g2_audit_ok"] else "未達標",
        delta_color="normal" if dash["g2_audit_ok"] else "inverse",
    )

    all_ind = controller.list_indicators()
    if all_ind:
        ind_df = pd.DataFrame(all_ind)
        ch1, ch2 = st.columns(2, gap="medium")
        with ch1:
            render_section_heading("各半導體次產業收錄家數", "檢視資料庫產業覆蓋分佈。")
            sec_cnt = (
                ind_df[["company_name", "sector"]]
                .drop_duplicates()
                .groupby("sector", as_index=False)
                .size()
                .rename(columns={"size": "count"})
            )
            c_sec = (
                alt.Chart(sec_cnt)
                .mark_bar(color=ACCENT_HEX, cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                .encode(
                    x=alt.X("count:Q", title="企業家數"),
                    y=alt.Y("sector:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False, labelLimit=160)),
                    tooltip=[alt.Tooltip("sector:N", title="次產業"), alt.Tooltip("count:Q", title="家數")],
                )
                .properties(height=220)
            )
            st.altair_chart(c_sec, width="stretch")
        with ch2:
            render_section_heading("指標驗證狀態結構分佈", "自動驗證、人工補正與待確認佔比。")
            st_cnt = (
                ind_df.assign(status_label=ind_df["status"].map(STATUS_LABELS))
                .groupby("status_label", as_index=False)
                .size()
                .rename(columns={"size": "count"})
            )
            c_st = (
                alt.Chart(st_cnt)
                .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                .encode(
                    x=alt.X("count:Q", title="指標筆數"),
                    y=alt.Y("status_label:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False, labelLimit=160)),
                    color=alt.Color(
                        "status_label:N",
                        legend=None,
                        scale=alt.Scale(
                            domain=["已驗證", "人工補正", "精確度待確認"],
                            range=[ACCENT_HEX, "#525C65", "#B87A28"],
                        ),
                    ),
                    tooltip=[alt.Tooltip("status_label:N", title="狀態"), alt.Tooltip("count:Q", title="筆數")],
                )
                .properties(height=220)
            )
            st.altair_chart(c_st, width="stretch")

    tab_audit, tab_logs = st.tabs(["隨機抽驗與審查紀錄", "去識別化操作稽核日誌"])

    with tab_audit:
        c1, c2 = st.columns([1, 3])
        n = c1.number_input("抽樣筆數", 1, 100, 10)
        auditor = c2.text_input("抽驗者代碼", value=operator_code)
        if st.button("隨機抽樣"):
            st.session_state["audit_sample"] = [m["metric_id"] for m in controller.sample_for_audit(int(n))]

        for mid in st.session_state.get("audit_sample", []):
            m = controller.get_indicator(mid)
            if not m:
                continue
            with st.expander(f"#{mid}｜{m['company_name']} {m['year']}｜{METRIC_TYPES[m['metric_type']]}：{m['value']}"):
                st.write(f"來源頁碼：{m['page_num']}｜狀態：{STATUS_LABELS[m['status']]}")
                st.write(m["evidence"] or "—")
                with st.form(f"audit_{mid}"):
                    result = st.radio(
                        "與原文核對結果",
                        ["PASS", "FAIL"],
                        horizontal=True,
                        format_func={"PASS": "正確 (PASS)", "FAIL": "錯誤 (FAIL)"}.get,
                    )
                    notes = st.text_input("備註")
                    if st.form_submit_button("送出抽驗結果"):
                        controller.submit_audit(mid, auditor or operator_code, result, notes)
                        st.session_state["flash"] = f"#{mid} 抽驗結果已記錄。"
                        st.rerun()

        st.subheader("抽驗紀錄")
        audits = controller.list_audits()
        if audits:
            df = pd.DataFrame(audits)
            df["metric_type"] = df["metric_type"].map(METRIC_TYPES)
            st.dataframe(
                df[["audit_id", "metric_id", "company_name", "year", "metric_type", "value", "result", "auditor", "notes", "audited_at"]],
                width="stretch",
                hide_index=True,
            )

    with tab_logs:
        st.subheader("去識別化操作稽核日誌（僅記錄操作代碼，不存個資）")
        logs = controller.list_operation_logs(limit=100)
        if logs:
            st.dataframe(pd.DataFrame(logs), width="stretch", hide_index=True)
        else:
            st.caption("尚無操作日誌。")
