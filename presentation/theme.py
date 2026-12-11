"""
Layer 1: HCI Layer - 設計系統與主題樣式 (Theme & Typography)
依循 Cleanroom Precision & Audit Ledger 風格：
- Mineral-slate 中性色階 (#F6F7F8 / #FFFFFF / #161A1D) + 單一深森林青強調色 (#0F6B5B)
- Noto Sans TC + JetBrains Mono + tabular-nums + 4px 網格間距
- 零裝飾性 emoji、零漸層發光、嚴謹 CJK 排版
"""

from __future__ import annotations

import html
import streamlit as st

ACCENT_HEX = "#0F6B5B"

THEME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&family=Noto+Sans+TC:wght@400;500;700&display=swap');

:root {
    --esg-bg: #F6F7F8;
    --esg-surface: #FFFFFF;
    --esg-surface-subtle: #EFF1F3;
    --esg-border: rgba(22, 26, 29, 0.09);
    --esg-border-strong: rgba(22, 26, 29, 0.16);
    --esg-ink-primary: #161A1D;
    --esg-ink-secondary: #525C65;
    --esg-ink-muted: #7A858F;
    --esg-accent: #0F6B5B;
    --esg-accent-hover: #0B5548;
    --esg-accent-tint: rgba(15, 107, 91, 0.08);
    --esg-radius-control: 8px;
    --esg-radius-card: 12px;
}

html, body, [class*="css"], .stApp {
    font-family: 'Noto Sans TC', -apple-system, BlinkMacSystemFont, sans-serif;
    color: var(--esg-ink-primary);
    line-height: 1.6;
    line-break: strict;
    font-style: normal !important;
}

.stApp {
    background-color: var(--esg-bg);
}

.main .block-container {
    max-width: 1360px;
    padding-top: 2rem;
    padding-bottom: 3rem;
    padding-left: 2rem;
    padding-right: 2rem;
}

h1, h2, h3, h4 {
    font-family: 'Noto Sans TC', sans-serif;
    color: var(--esg-ink-primary);
    letter-spacing: -0.015em;
    font-weight: 700;
    text-wrap: balance;
}

code, pre, .esg-mono {
    font-family: 'JetBrains Mono', monospace !important;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: var(--esg-surface);
    border-right: 1px solid var(--esg-border);
    width: 264px !important;
}

section[data-testid="stSidebar"] .block-container {
    padding: 1.5rem 1.25rem;
}

/* Metric Cards */
div[data-testid="stMetric"] {
    background-color: var(--esg-surface);
    border: 1px solid var(--esg-border);
    border-radius: var(--esg-radius-card);
    padding: 16px 20px;
}

div[data-testid="stMetricLabel"] {
    color: var(--esg-ink-secondary);
    font-size: 0.85rem;
    font-weight: 500;
}

div[data-testid="stMetricValue"] {
    color: var(--esg-ink-primary);
    font-family: 'JetBrains Mono', 'Noto Sans TC', monospace;
    font-variant-numeric: tabular-nums;
    font-weight: 600;
    letter-spacing: -0.02em;
}

/* Tables & Dataframes */
div[data-testid="stDataFrame"], table {
    font-variant-numeric: tabular-nums;
}

div[data-testid="stDataFrame"] {
    border: 1px solid var(--esg-border);
    border-radius: var(--esg-radius-card);
    overflow: hidden;
    background-color: var(--esg-surface);
}

/* Forms & Expanders */
div[data-testid="stForm"], details[data-testid="stExpander"] {
    background-color: var(--esg-surface);
    border: 1px solid var(--esg-border);
    border-radius: var(--esg-radius-card);
}

/* Buttons */
.stButton > button, .stDownloadButton > button, div[data-testid="stFormSubmitButton"] > button {
    border-radius: var(--esg-radius-control);
    font-weight: 500;
    transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
    min-height: 40px;
}

.stButton > button[kind="primary"], div[data-testid="stFormSubmitButton"] > button[kind="primary"] {
    background-color: var(--esg-accent);
    border-color: var(--esg-accent);
    color: #FFFFFF;
}

.stButton > button[kind="primary"]:hover, div[data-testid="stFormSubmitButton"] > button[kind="primary"]:hover {
    background-color: var(--esg-accent-hover);
    border-color: var(--esg-accent-hover);
}

/* Tabs */
button[data-baseweb="tab"] {
    font-weight: 500;
    color: var(--esg-ink-secondary);
    padding: 10px 16px;
    transition: color 140ms ease;
}

button[data-baseweb="tab"][aria-selected="true"] {
    color: var(--esg-accent);
    font-weight: 600;
}

div[data-baseweb="tab-highlight"] {
    background-color: var(--esg-accent) !important;
    height: 2px !important;
}

/* Custom Header & Signature Identity */
.esg-header {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    padding-bottom: 16px;
    margin-bottom: 20px;
    border-bottom: 1px solid var(--esg-border);
}

.esg-header-title {
    margin: 0;
    font-size: 1.55rem;
    font-weight: 700;
    color: var(--esg-ink-primary);
}

.esg-header-sub {
    margin: 4px 0 0 0;
    font-size: 0.92rem;
    color: var(--esg-ink-secondary);
}

.esg-badge {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 4px 10px;
    border-radius: 6px;
    background-color: var(--esg-accent-tint);
    border: 1px solid rgba(15, 107, 91, 0.22);
    color: var(--esg-accent);
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.8rem;
    font-weight: 500;
}

.esg-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background-color: var(--esg-accent);
    display: inline-block;
}

.esg-operator-card {
    background-color: var(--esg-bg);
    border: 1px solid var(--esg-border);
    border-radius: var(--esg-radius-control);
    padding: 12px 14px;
    margin-bottom: 12px;
}

.esg-operator-role {
    font-size: 0.9rem;
    font-weight: 600;
    color: var(--esg-ink-primary);
    margin: 0 0 4px 0;
}

.esg-operator-code {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.8rem;
    color: var(--esg-accent);
}

.esg-section-head {
    margin: 20px 0 10px 0;
    padding-bottom: 6px;
    border-bottom: 1px solid var(--esg-border);
}

.esg-section-title {
    margin: 0;
    font-size: 1.05rem;
    font-weight: 700;
    color: var(--esg-ink-primary);
}

.esg-section-cap {
    margin: 2px 0 0 0;
    font-size: 0.84rem;
    color: var(--esg-ink-secondary);
}
</style>
"""


def apply_theme() -> None:
    st.markdown(THEME_CSS, unsafe_allow_html=True)


def render_section_heading(title: str, caption: str = "") -> None:
    cap_html = f'<p class="esg-section-cap">{html.escape(caption)}</p>' if caption else ""
    st.markdown(
        f"""
        <div class="esg-section-head">
            <h3 class="esg-section-title">{html.escape(title)}</h3>
            {cap_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str = "", badge: str | None = None) -> None:
    safe_title = html.escape(title)
    safe_sub = html.escape(subtitle)
    badge_html = (
        f'<span class="esg-badge"><span class="esg-dot"></span>{html.escape(badge)}</span>'
        if badge
        else ""
    )
    sub_html = f'<p class="esg-header-sub">{safe_sub}</p>' if safe_sub else ""
    st.markdown(
        f"""
        <div class="esg-header">
            <div>
                <h1 class="esg-header-title">{safe_title}</h1>
                {sub_html}
            </div>
            {badge_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_operator_card(operator_code: str, role_label: str) -> None:
    st.markdown(
        f"""
        <div class="esg-operator-card">
            <div class="esg-operator-role">{html.escape(role_label)}</div>
            <div class="esg-operator-code">
                <span class="esg-dot"></span>
                <span>操作代碼 {html.escape(operator_code)}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
