"""
Layer 1: HCI Layer - 登入與測試帳號一鍵帶入介面 (LoginUI)
僅相依於 domain/ 與 foundation/，嚴守五層架構 DAG。
"""

from __future__ import annotations

import streamlit as st

from domain.auth_controller import AuthController
from foundation.auth_role_helper import ROLE_LABELS
from presentation.theme import render_page_header


def render_login_ui(auth_ctrl: AuthController) -> None:
    render_page_header(
        "半導體產業 ESG 指標萃取系統",
        "台灣半導體企業永續報告書解析、防幻覺驗證與跨廠數據稽核平台",
        badge="CLEANROOM AUDIT SYSTEM",
    )

    col_form, col_demo = st.columns([1.0, 1.35], gap="large")

    with col_form:
        st.subheader("系統登入")
        st.caption("請輸入帳號與密碼，或使用右側測試帳號快速切換角色。")
        with st.form("login_form"):
            username = st.text_input("帳號", placeholder="student / researcher / engineer / supervisor")
            password = st.text_input("密碼", type="password", placeholder="預設測試密碼：esg2026")
            submitted = st.form_submit_button("登入系統", type="primary", width="stretch")

        if submitted:
            user = auth_ctrl.authenticate(username, password)
            if user:
                st.session_state["current_user"] = user
                st.rerun()
            else:
                st.error("帳號或密碼錯誤，請確認後重試。")

    with col_demo:
        st.subheader("測試帳號目錄（一鍵登入）")
        st.caption("系統僅記錄去識別化操作代碼，不保存個人隱私資料。")
        for acc in auth_ctrl.get_demo_accounts():
            with st.container(border=True):
                c1, c2 = st.columns([2.2, 1], vertical_alignment="center")
                role_txt = ROLE_LABELS.get(acc["role"], acc["role"])
                c1.markdown(
                    f"**{role_txt}**　`{acc['operator_code']}`  \n"
                    f"帳號：`{acc['username']}`　｜　密碼：`{acc['password']}`"
                )
                if c2.button(f"以 {acc['operator_code']} 登入", key=f"demo_{acc['username']}", width="stretch"):
                    user = auth_ctrl.demo_login(acc["username"])
                    if user:
                        st.session_state["current_user"] = user
                        st.rerun()
