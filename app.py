"""GST Reconciliation Assistant — Enterprise FinTech SaaS UI (Streamlit).

Presentation and interaction layer only:
- Deterministic matching, validation, ITC calculations, and Excel export: reco.py
- Vendor follow-up email drafting (Gemini API + template fallback): ai.py
- Read-only discrepancy investigation agent (Gemini function calling, max 5 steps): agent.py
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import agent
import ai
import reco

DATA_DIR = Path(__file__).parent / "data"
SAMPLE_BOOKS_PATH = DATA_DIR / "purchase_register.csv"
SAMPLE_G2B_PATH = DATA_DIR / "gstr2b.csv"

# Refined FinTech palette (Stripe / Ramp inspired)
NAVY = "#0F172A"
NAVY_SOFT = "#1E293B"
SLATE_600 = "#475569"
SLATE_500 = "#64748B"
SLATE_300 = "#CBD5E1"
SLATE_200 = "#E2E8F0"
SLATE_100 = "#F1F5F9"
CANVAS = "#F8FAFC"
WHITE = "#FFFFFF"
BLUE = "#2563EB"
BLUE_DARK = "#1D4ED8"
BLUE_SOFT = "#EFF6FF"
BLUE_BORDER = "#DBEAFE"
EMERALD = "#059669"
EMERALD_DARK = "#047857"
EMERALD_SOFT = "#ECFDF5"
AMBER = "#D97706"
AMBER_DARK = "#B45309"
AMBER_SOFT = "#FFFBEB"
CRIMSON = "#DC2626"
CRIMSON_DARK = "#B91C1C"
CRIMSON_SOFT = "#FEF2F2"

CATEGORY_COLORS = {
    "Matched": "#059669",
    "Missing in GSTR-2B": "#DC2626",
    "GSTIN mismatch": "#991B1B",
    "Duplicate invoice": "#C2410C",
    "Tax mismatch": "#D97706",
    "Taxable value mismatch": "#EA580C",
    "Date mismatch": "#2563EB",
    "Missing in books": "#64748B",
}

CATEGORY_BADGE_STYLES = {
    "Matched": ("#ECFDF5", "#047857", "#A7F3D0"),
    "Missing in GSTR-2B": ("#FEF2F2", "#B91C1C", "#FECACA"),
    "GSTIN mismatch": ("#FEF2F2", "#991B1B", "#FECACA"),
    "Duplicate invoice": ("#FFF7ED", "#9A3412", "#FED7AA"),
    "Tax mismatch": ("#FFFBEB", "#B45309", "#FDE68A"),
    "Taxable value mismatch": ("#FFF7ED", "#C2410C", "#FED7AA"),
    "Date mismatch": ("#EFF6FF", "#1D4ED8", "#BFDBFE"),
    "Missing in books": ("#F1F5F9", "#475569", "#CBD5E1"),
}

BRAND_SVG = '<svg width="34" height="34" viewBox="0 0 34 34" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><rect width="34" height="34" rx="9" fill="#0F172A"/><rect x="0.75" y="0.75" width="32.5" height="32.5" rx="8.25" stroke="rgba(255,255,255,0.08)" stroke-width="1.5"/><path d="M9.5 11.5H24.5M9.5 17H18.5M9.5 22.5H14.5" stroke="#F8FAFC" stroke-width="2" stroke-linecap="round"/><circle cx="23.25" cy="21.75" r="3.25" fill="#2563EB"/></svg>'

BRAND_SVG_SM = '<svg width="28" height="28" viewBox="0 0 34 34" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><rect width="34" height="34" rx="9" fill="#0F172A"/><path d="M9.5 11.5H24.5M9.5 17H18.5M9.5 22.5H14.5" stroke="#F8FAFC" stroke-width="2.1" stroke-linecap="round"/><circle cx="23.25" cy="21.75" r="3.25" fill="#2563EB"/></svg>'

st.set_page_config(
    page_title="GST Reconciliation Assistant",
    page_icon="▣",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

        /* Global Canvas & Typography */
        html, body, [class*="css"], .stApp {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
        }
        .stApp {
            background-color: #F8FAFC;
            color: #0F172A;
        }
        header[data-testid="stHeader"] {
            background-color: rgba(248, 250, 252, 0.9);
            backdrop-filter: blur(8px);
            border-bottom: 1px solid #E2E8F0;
        }
        .block-container {
            padding-top: 3.6rem;
            padding-bottom: 3rem;
            max-width: 1380px;
        }
        section[data-testid="stSidebar"] {
            background-color: #FFFFFF;
            border-right: 1px solid #E2E8F0;
        }
        section[data-testid="stSidebar"] .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2rem;
        }
        section[data-testid="stSidebar"] hr {
            margin: 1rem 0;
            border-color: #E2E8F0;
        }

        /* Sidebar Brand & Sections */
        .sidebar-brand {
            display: flex;
            align-items: center;
            gap: 10px;
            padding-bottom: 16px;
            margin-bottom: 16px;
            border-bottom: 1px solid #E2E8F0;
        }
        .sidebar-brand-name {
            font-size: 0.96rem;
            font-weight: 700;
            color: #0F172A;
            letter-spacing: -0.02em;
            line-height: 1.2;
        }
        .sidebar-brand-tag {
            font-size: 0.72rem;
            font-weight: 500;
            color: #64748B;
            margin-top: 1px;
        }
        .sidebar-section {
            font-size: 0.68rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.07em;
            color: #64748B;
            margin: 18px 0 8px 0;
        }
        .ai-status-box {
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 11px 12px;
            font-size: 0.78rem;
            color: #334155;
            line-height: 1.5;
        }
        .ai-status-box code {
            font-size: 0.73rem;
            background: #E2E8F0;
            color: #0F172A;
            padding: 1px 5px;
            border-radius: 4px;
        }

        /* Top Header Lockup */
        .brand-row {
            display: flex;
            align-items: center;
            gap: 12px;
            margin-bottom: 4px;
        }
        .brand-title {
            font-size: 1.48rem;
            font-weight: 700;
            letter-spacing: -0.03em;
            color: #0F172A;
            margin: 0;
            line-height: 1.2;
        }
        .brand-sub {
            font-size: 0.85rem;
            color: #64748B;
            margin: 3px 0 0 0;
            line-height: 1.45;
        }
        .pill-row {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-top: 10px;
        }
        .meta-pill {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.73rem;
            font-weight: 500;
            background: #EFF6FF;
            color: #1D4ED8;
            border: 1px solid #DBEAFE;
            line-height: 1.4;
        }
        .meta-pill-neutral {
            background: #FFFFFF;
            color: #475569;
            border: 1px solid #E2E8F0;
        }
        .meta-pill-good {
            background: #ECFDF5;
            color: #047857;
            border: 1px solid #A7F3D0;
        }
        .meta-pill-warn {
            background: #FFFBEB;
            color: #B45309;
            border: 1px solid #FDE68A;
        }
        .status-dot {
            display: inline-block;
            width: 7px;
            height: 7px;
            border-radius: 50%;
            flex-shrink: 0;
        }

        /* KPI Cards */
        .kpi-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 18px 20px;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
            min-height: 140px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            transition: border-color 0.15s ease, box-shadow 0.15s ease;
        }
        .kpi-card:hover {
            border-color: #CBD5E1;
            box-shadow: 0 4px 12px rgba(15, 23, 42, 0.05);
        }
        .kpi-top {
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 10px;
        }
        .kpi-label {
            font-size: 0.77rem;
            font-weight: 600;
            color: #64748B;
            letter-spacing: 0.01em;
        }
        .kpi-value {
            font-size: 1.72rem;
            font-weight: 700;
            color: #0F172A;
            letter-spacing: -0.03em;
            font-variant-numeric: tabular-nums;
            line-height: 1.15;
        }
        .kpi-value-risk { color: #B91C1C; }
        .kpi-value-good { color: #047857; }
        .kpi-value-amber { color: #B45309; }
        .kpi-sub {
            font-size: 0.76rem;
            color: #64748B;
            margin-top: 8px;
            font-variant-numeric: tabular-nums;
            line-height: 1.35;
        }
        .kpi-bar-track {
            width: 100%;
            height: 4px;
            border-radius: 999px;
            background: #F1F5F9;
            margin-top: 9px;
            overflow: hidden;
        }
        .kpi-bar-fill {
            height: 100%;
            border-radius: 999px;
        }

        /* Section Headers & Cards */
        .panel-header {
            font-size: 0.95rem;
            font-weight: 600;
            color: #0F172A;
            letter-spacing: -0.015em;
            margin-bottom: 2px;
            line-height: 1.3;
        }
        .panel-sub {
            font-size: 0.78rem;
            color: #64748B;
            margin-bottom: 10px;
            line-height: 1.4;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background-color: #FFFFFF;
            border: 1px solid #E2E8F0 !important;
            border-radius: 12px !important;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
            padding: 6px 8px;
        }
        .feature-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 20px 22px;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
            height: 100%;
        }
        .feature-eyebrow {
            font-size: 0.68rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.07em;
            color: #2563EB;
            margin-bottom: 6px;
        }
        .feature-title {
            font-size: 0.92rem;
            font-weight: 600;
            color: #0F172A;
            margin-bottom: 6px;
            letter-spacing: -0.01em;
        }
        .feature-body {
            font-size: 0.82rem;
            color: #475569;
            line-height: 1.55;
        }
        .insight-strip {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 12px;
            margin: 12px 0 18px 0;
        }
        .insight-mini {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 13px 15px;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
        }
        .insight-mini-label {
            font-size: 0.69rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.055em;
            color: #64748B;
            margin-bottom: 4px;
        }
        .insight-mini-val {
            font-size: 0.96rem;
            font-weight: 700;
            color: #0F172A;
            font-variant-numeric: tabular-nums;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .insight-mini-sub {
            font-size: 0.74rem;
            color: #64748B;
            margin-top: 2px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .detail-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 15px 18px;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
            margin-bottom: 12px;
            height: 100%;
        }
        .detail-label {
            font-size: 0.69rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: #64748B;
            margin-bottom: 5px;
        }
        .detail-text {
            font-size: 0.85rem;
            color: #1E293B;
            line-height: 1.5;
        }
        .status-badge {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.73rem;
            font-weight: 600;
            letter-spacing: 0.01em;
            border: 1px solid transparent;
            white-space: nowrap;
        }
        .tax-variance-strip {
            display: flex;
            flex-wrap: wrap;
            gap: 16px;
            padding: 8px 12px;
            margin-top: 4px;
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 8px;
            font-size: 0.76rem;
            color: #475569;
            font-variant-numeric: tabular-nums;
        }
        .tax-variance-strip strong {
            color: #0F172A;
            font-weight: 600;
        }
        .step-card {
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-left: 3px solid #2563EB;
            border-radius: 8px;
            padding: 10px 13px;
            margin-bottom: 6px;
        }
        .step-title {
            font-size: 0.81rem;
            font-weight: 600;
            color: #0F172A;
        }
        .step-meta {
            font-size: 0.74rem;
            color: #475569;
            font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
            margin-top: 2px;
            word-break: break-word;
        }
        .snapshot-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 10px;
            margin-top: 10px;
            padding-top: 10px;
            border-top: 1px solid #F1F5F9;
        }
        .snapshot-cell-label {
            font-size: 0.68rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #64748B;
        }
        .snapshot-cell-val {
            font-size: 0.84rem;
            font-weight: 600;
            color: #0F172A;
            font-variant-numeric: tabular-nums;
            margin-top: 2px;
        }
        .tolerance-banner {
            background: #FFFBEB;
            border: 1px solid #FDE68A;
            border-radius: 10px;
            padding: 10px 14px;
            font-size: 0.82rem;
            color: #92400E;
            margin-bottom: 12px;
        }
        .app-footer {
            margin-top: 2rem;
            padding-top: 1rem;
            border-top: 1px solid #E2E8F0;
            font-size: 0.76rem;
            color: #64748B;
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            gap: 8px;
        }

        /* Tabs */
        .stTabs [data-baseweb="tab-list"] {
            gap: 4px;
            border-bottom: 1px solid #E2E8F0;
            margin-bottom: 18px;
        }
        .stTabs [data-baseweb="tab"] {
            height: 42px;
            padding: 0 18px;
            background: transparent;
            border-radius: 8px 8px 0 0;
            font-size: 0.85rem;
            font-weight: 600;
            color: #64748B;
        }
        .stTabs [data-baseweb="tab"]:hover {
            color: #0F172A;
            background: #F1F5F9;
        }
        .stTabs [aria-selected="true"] {
            color: #2563EB !important;
            border-bottom: 2px solid #2563EB !important;
            background: transparent !important;
        }

        /* File Uploader Refinement */
        section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] {
            background-color: #F8FAFC;
            border: 1px dashed #CBD5E1;
            border-radius: 10px;
            padding: 12px;
        }
        section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"]:hover {
            border-color: #2563EB;
            background-color: #EFF6FF;
        }

        /* Buttons */
        .stButton > button, .stDownloadButton > button {
            border-radius: 8px;
            font-size: 0.82rem;
            font-weight: 600;
            padding: 0.48rem 0.92rem;
            border: 1px solid #CBD5E1;
            background-color: #FFFFFF;
            color: #0F172A;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
            transition: all 0.14s ease;
        }
        .stButton > button:hover, .stDownloadButton > button:hover {
            border-color: #94A3B8;
            background-color: #F8FAFC;
            color: #0F172A;
        }
        .stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"] {
            background-color: #0F172A;
            border-color: #0F172A;
            color: #FFFFFF;
        }
        .stButton > button[kind="primary"]:hover, .stDownloadButton > button[kind="primary"]:hover {
            background-color: #1E293B;
            border-color: #1E293B;
            color: #FFFFFF;
        }
        .stButton > button:disabled {
            background-color: #F1F5F9;
            border-color: #E2E8F0;
            color: #94A3B8;
        }

        /* Inputs & Monospace Areas */
        .stTextArea textarea {
            font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
            font-size: 0.82rem;
            line-height: 1.5;
            background: #FFFFFF;
            border: 1px solid #CBD5E1;
            border-radius: 8px;
        }
        .stTextInput input {
            border-radius: 8px;
        }
        div[data-testid="stRadio"] > div {
            gap: 12px;
        }

        /* Onboarding mini steps */
        .onboard-steps {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 10px;
            margin: 12px 0 18px 0;
        }
        .onboard-step {
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 11px 12px;
        }
        .onboard-step-num {
            font-size: 0.68rem;
            font-weight: 700;
            color: #2563EB;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            margin-bottom: 3px;
        }
        .onboard-step-title {
            font-size: 0.80rem;
            font-weight: 600;
            color: #0F172A;
            margin-bottom: 2px;
        }
        .onboard-step-desc {
            font-size: 0.73rem;
            color: #64748B;
            line-height: 1.4;
        }

        /* Equal-height side-by-side detail grid */
        .detail-grid {
            display: grid;
            grid-template-columns: 1fr 2fr 2fr;
            gap: 12px;
            margin-bottom: 14px;
            align-items: stretch;
        }
        .detail-grid .detail-card {
            margin-bottom: 0;
            display: flex;
            flex-direction: column;
            justify-content: center;
        }

        /* Clean Wrapped SaaS Data Tables */
        .saas-table-wrap {
            width: 100%;
            overflow-x: auto;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            background: #FFFFFF;
        }
        table.saas-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.82rem;
            line-height: 1.45;
            color: #1E293B;
        }
        table.saas-table thead th {
            background: #F8FAFC;
            color: #64748B;
            font-size: 0.71rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            padding: 10px 14px;
            border-bottom: 1px solid #E2E8F0;
            text-align: left;
            white-space: nowrap;
        }
        table.saas-table tbody td {
            padding: 10px 14px;
            border-bottom: 1px solid #F1F5F9;
            vertical-align: middle;
        }
        table.saas-table tbody tr:last-child td {
            border-bottom: none;
        }
        table.saas-table tbody tr:hover td {
            background: #F8FAFC;
        }
        table.saas-table th.num,
        table.saas-table td.num {
            text-align: right;
            font-variant-numeric: tabular-nums;
            white-space: nowrap;
        }
        table.saas-table td.vendor-cell {
            font-weight: 600;
            color: #0F172A;
            white-space: nowrap;
        }
        table.saas-table td.risk-pos {
            color: #B91C1C;
            font-weight: 600;
        }
        table.saas-table td.risk-zero {
            color: #64748B;
        }
        table.saas-table td.action-cell {
            color: #475569;
            font-size: 0.80rem;
            min-width: 260px;
        }

        /* Responsive adjustments */
        @media (max-width: 1024px) {
            .insight-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .snapshot-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .detail-grid { grid-template-columns: 1fr; }
        }
        @media (max-width: 768px) {
            .kpi-value { font-size: 1.42rem; }
            .brand-title { font-size: 1.24rem; }
            .block-container { padding-left: 1rem; padding-right: 1rem; padding-top: 3.2rem; }
            .insight-strip { grid-template-columns: 1fr; }
            .snapshot-grid { grid-template-columns: 1fr; }
            .onboard-steps { grid-template-columns: 1fr; }
        }

        footer { visibility: hidden; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _esc(value: Any) -> str:
    """Safely escape user-supplied text before inserting into HTML snippets."""
    return html.escape("" if value is None else str(value), quote=True)


def _html(markup: str) -> None:
    """Render HTML without leading indentation so Markdown never turns lines into code blocks."""
    cleaned = "\n".join(line.lstrip() for line in markup.splitlines() if line.strip())
    st.markdown(cleaned, unsafe_allow_html=True)


def _init_state() -> None:
    defaults: dict[str, Any] = {
        "result_df": None,
        "g2b_clean_df": None,
        "books_raw_df": None,
        "g2b_raw_df": None,
        "applied_tolerance": reco.TOLERANCE,
        "data_label": "",
        "excel_bytes": b"",
        "full_csv_bytes": b"",
        "email_drafts": {},
        "investigations": {},
        "selected_invoice_id": None,
        "last_table_sel_id": None,
        "filter_categories": None,
        "filter_vendor": "All vendors",
        "filter_search": "",
        "filter_risk_only": False,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _reset_workspace() -> None:
    for key in (
        "result_df",
        "g2b_clean_df",
        "books_raw_df",
        "g2b_raw_df",
        "excel_bytes",
        "full_csv_bytes",
        "selected_invoice_id",
        "last_table_sel_id",
        "filter_categories",
    ):
        st.session_state[key] = None if key not in {"excel_bytes", "full_csv_bytes"} else b""
    st.session_state["data_label"] = ""
    st.session_state["email_drafts"] = {}
    st.session_state["investigations"] = {}
    st.session_state["filter_vendor"] = "All vendors"
    st.session_state["filter_search"] = ""
    st.session_state["filter_risk_only"] = False
    st.session_state["applied_tolerance"] = reco.TOLERANCE


def _run_reconciliation(books_raw: pd.DataFrame, g2b_raw: pd.DataFrame, label: str, tolerance: float) -> None:
    g2b_clean = reco.validate_and_prepare(g2b_raw, "GSTR-2B")
    result_df = reco.reconcile(books_raw, g2b_raw, tolerance=tolerance)
    st.session_state["books_raw_df"] = books_raw.copy()
    st.session_state["g2b_raw_df"] = g2b_raw.copy()
    st.session_state["result_df"] = result_df
    st.session_state["g2b_clean_df"] = g2b_clean
    st.session_state["applied_tolerance"] = float(tolerance)
    st.session_state["data_label"] = label
    st.session_state["excel_bytes"] = reco.build_excel_report(result_df)
    st.session_state["full_csv_bytes"] = result_df.to_csv(index=False).encode("utf-8")
    st.session_state["email_drafts"] = {}
    st.session_state["investigations"] = {}
    st.session_state["last_table_sel_id"] = None
    st.session_state["filter_vendor"] = "All vendors"
    st.session_state["filter_search"] = ""
    st.session_state["filter_risk_only"] = False

    present_cats = [c for c in reco.CATEGORY_ORDER if c in set(result_df["category"])]
    issue_cats = [c for c in present_cats if c != "Matched"]
    st.session_state["filter_categories"] = issue_cats if issue_cats else present_cats

    issues = result_df[result_df["category"] != "Matched"].sort_values(
        by=["itc_at_risk", "category", "id"], ascending=[False, True, True]
    )
    st.session_state["selected_invoice_id"] = (
        issues.iloc[0]["id"] if not issues.empty else (result_df.iloc[0]["id"] if not result_df.empty else None)
    )


def _load_sample_data(tolerance: float) -> bool:
    """Load sample CSVs safely and return True on success, False with UI error on failure."""
    try:
        with st.spinner("Running reconciliation on sample dataset..."):
            books_raw = reco.load_table(SAMPLE_BOOKS_PATH)
            g2b_raw = reco.load_table(SAMPLE_G2B_PATH)
            _run_reconciliation(books_raw, g2b_raw, "Sample Dataset · FY 2025–26 (25 fictional vendors)", tolerance)
        return True
    except reco.ValidationError as exc:
        st.error("Could not load sample data:\n" + "\n".join(f"- {e}" for e in exc.errors))
        return False


def _render_status_badge(category: str) -> str:
    bg, fg, border = CATEGORY_BADGE_STYLES.get(category, ("#F1F5F9", "#334155", "#CBD5E1"))
    dot = CATEGORY_COLORS.get(category, SLATE_500)
    return (
        f'<span class="status-badge" style="background:{bg}; color:{fg}; border-color:{border};">'
        f'<span class="status-dot" style="background:{dot}; width:6px; height:6px;"></span>'
        f"{_esc(category)}</span>"
    )


def _render_kpi_card(
    label: str,
    value: str,
    sub: str,
    dot_color: str,
    value_class: str = "",
    progress_pct: float | None = None,
    progress_color: str = EMERALD,
) -> None:
    bar_html = ""
    if progress_pct is not None:
        clamped = max(0.0, min(100.0, float(progress_pct)))
        bar_html = (
            f'<div class="kpi-bar-track">'
            f'<div class="kpi-bar-fill" style="width:{clamped:.1f}%; background:{progress_color};"></div>'
            f"</div>"
        )
    _html(
        f"""
        <div class="kpi-card">
            <div>
                <div class="kpi-top">
                    <span class="kpi-label">{_esc(label)}</span>
                    <span class="status-dot" style="background:{dot_color};"></span>
                </div>
                <div class="kpi-value {value_class}">{_esc(value)}</div>
            </div>
            <div>
                {bar_html}
                <div class="kpi-sub">{_esc(sub)}</div>
            </div>
        </div>
        """
    )


def _compute_tax_totals(result_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate actual Purchase Register vs GSTR-2B tax amounts from reconciliation output."""
    rows = [
        ("IGST", float(result_df["books_igst"].fillna(0).sum()), float(result_df["g2b_igst"].fillna(0).sum())),
        ("CGST", float(result_df["books_cgst"].fillna(0).sum()), float(result_df["g2b_cgst"].fillna(0).sum())),
        ("SGST", float(result_df["books_sgst"].fillna(0).sum()), float(result_df["g2b_sgst"].fillna(0).sum())),
        ("Total Tax", float(result_df["books_total_tax"].fillna(0).sum()), float(result_df["g2b_total_tax"].fillna(0).sum())),
    ]
    df = pd.DataFrame(rows, columns=["Tax Component", "Purchase Register", "GSTR-2B"])
    df["Variance"] = (df["Purchase Register"] - df["GSTR-2B"]).round(2)
    return df


def _compute_monthly_trend(result_df: pd.DataFrame) -> pd.DataFrame:
    """Compute monthly matched vs mismatched counts strictly from actual invoice dates."""
    date_series = result_df["books_invoice_date"].where(
        result_df["books_invoice_date"].astype(str).str.strip() != "",
        result_df["g2b_invoice_date"],
    )
    parsed = pd.to_datetime(date_series, errors="coerce")
    valid = result_df.loc[parsed.notna()].copy()
    if valid.empty:
        return pd.DataFrame(columns=["month_sort", "month_label", "Matched", "Mismatched", "match_rate", "itc_at_risk"])

    valid["month_period"] = parsed.loc[parsed.notna()].dt.to_period("M")
    valid["is_matched"] = valid["category"] == "Matched"

    grouped = (
        valid.groupby("month_period", as_index=False)
        .agg(
            Matched=("is_matched", "sum"),
            total=("id", "count"),
            itc_at_risk=("itc_at_risk", "sum"),
        )
        .sort_values("month_period")
    )
    grouped["Mismatched"] = grouped["total"] - grouped["Matched"]
    grouped["match_rate"] = (grouped["Matched"] / grouped["total"] * 100).round(1)
    grouped["month_label"] = grouped["month_period"].dt.strftime("%b %Y")
    grouped["month_sort"] = grouped["month_period"].astype(str)
    grouped["itc_at_risk"] = grouped["itc_at_risk"].round(2)
    return grouped


def _compute_date_range_label(result_df: pd.DataFrame) -> str:
    date_series = result_df["books_invoice_date"].where(
        result_df["books_invoice_date"].astype(str).str.strip() != "",
        result_df["g2b_invoice_date"],
    )
    parsed = pd.to_datetime(date_series, errors="coerce").dropna()
    if parsed.empty:
        return "Dates unavailable"
    min_d, max_d = parsed.min(), parsed.max()
    if min_d.strftime("%b %Y") == max_d.strftime("%b %Y"):
        return min_d.strftime("%b %Y")
    return f"{min_d.strftime('%b %Y')} – {max_d.strftime('%b %Y')}"


def _compute_vendor_discrepancies(result_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate real vendor-level mismatch count, dominant category, and ITC at risk."""
    issues = result_df[result_df["category"] != "Matched"].copy()
    if issues.empty:
        return pd.DataFrame(columns=["vendor_name", "issue_count", "itc_at_risk", "top_category", "suggested_action"])

    top_cat = (
        issues.groupby(["vendor_name", "category"])
        .size()
        .reset_index(name="n")
        .sort_values(["vendor_name", "n", "category"], ascending=[True, False, True])
        .drop_duplicates(subset=["vendor_name"], keep="first")
        .rename(columns={"category": "top_category"})[["vendor_name", "top_category"]]
    )
    agg = (
        issues.groupby("vendor_name", as_index=False)
        .agg(issue_count=("id", "count"), itc_at_risk=("itc_at_risk", "sum"))
    )
    agg["itc_at_risk"] = agg["itc_at_risk"].round(2)
    merged = agg.merge(top_cat, on="vendor_name", how="left")
    merged["suggested_action"] = merged["top_category"].map(lambda c: reco.SUGGESTED_ACTIONS.get(c, "Review with vendor."))
    return merged


def _build_comparison_df(row: dict[str, Any], tolerance: float) -> tuple[pd.DataFrame, list[bool]]:
    fields = [
        ("Vendor Name", row["books_vendor_name"], row["g2b_vendor_name"], False),
        ("GSTIN", row["books_gstin"], row["g2b_gstin"], False),
        ("Invoice Number", row["books_invoice_no"], row["g2b_invoice_no"], False),
        ("Invoice Date", row["books_invoice_date"], row["g2b_invoice_date"], False),
        ("Taxable Value", row["books_taxable_value"], row["g2b_taxable_value"], True),
        ("IGST", row["books_igst"], row["g2b_igst"], True),
        ("CGST", row["books_cgst"], row["g2b_cgst"], True),
        ("SGST", row["books_sgst"], row["g2b_sgst"], True),
        ("Total Tax", row["books_total_tax"], row["g2b_total_tax"], True),
    ]

    records = []
    diff_flags = []
    for label, b_val, g_val, is_money in fields:
        if is_money:
            b_missing = b_val is None or pd.isna(b_val)
            g_missing = g_val is None or pd.isna(g_val)
            b_disp = reco.format_inr(b_val) if not b_missing else "—"
            g_disp = reco.format_inr(g_val) if not g_missing else "—"
            if b_missing or g_missing:
                has_diff = True
                diff_disp = "One side missing"
            else:
                delta = round(float(b_val) - float(g_val), 2)
                has_diff = abs(delta) > tolerance
                diff_disp = reco.format_inr(delta) if abs(delta) > 0 else "₹0.00"
        else:
            b_disp = b_val or "—"
            g_disp = g_val or "—"
            if label == "GSTIN":
                has_diff = reco.normalize_gstin(b_val) != reco.normalize_gstin(g_val)
            elif label == "Invoice Number":
                has_diff = reco.normalize_invoice_no(b_val) != reco.normalize_invoice_no(g_val)
            else:
                has_diff = (b_val or "").strip().lower() != (g_val or "").strip().lower()
            diff_disp = "Differs" if has_diff else "Match"

        records.append({
            "Field": label,
            "Purchase Register (Books)": b_disp,
            "GSTR-2B (Vendor)": g_disp,
            "Difference": diff_disp,
        })
        diff_flags.append(has_diff)

    return pd.DataFrame(records), diff_flags


def _style_comparison(comp_df: pd.DataFrame, diff_flags: list[bool]):
    def _row_style(s: pd.Series) -> list[str]:
        if diff_flags[s.name]:
            return ["background-color: #FEF2F2; color: #991B1B; font-weight: 600"] * len(s)
        return ["background-color: #FFFFFF; color: #334155"] * len(s)

    return comp_df.style.apply(_row_style, axis=1)


def _style_status_cell(val: object) -> str:
    text = str(val)
    bg, fg, _ = CATEGORY_BADGE_STYLES.get(text, ("#FFFFFF", "#334155", "#E2E8F0"))
    return f"background-color: {bg}; color: {fg}; font-weight: 600;"


def _style_risk_cell(val: object) -> str:
    text = str(val)
    if text not in {"₹0.00", "—", ""}:
        return "color: #B91C1C; font-weight: 600;"
    return "color: #64748B;"


def _format_discrepancy(row: pd.Series) -> str:
    cat = row["category"]
    if cat == "Matched":
        return "Within tolerance"
    if cat == "Missing in GSTR-2B":
        return "Missing in GSTR-2B"
    if cat == "Missing in books":
        return "Missing in books"
    if cat == "Duplicate invoice":
        return "Duplicate entry"
    if cat == "GSTIN mismatch":
        return "GSTIN differs"
    if cat == "Date mismatch":
        return "Date differs"
    if cat == "Taxable value mismatch":
        return f"Taxable Δ {reco.format_inr(row['diff_taxable'])}"
    if cat == "Tax mismatch":
        return f"Tax Δ {reco.format_inr(row['diff_total_tax'])}"
    return cat


@st.cache_data(show_spinner=False)
def _df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def _base_chart_layout(height: int = 300) -> dict[str, Any]:
    return dict(
        height=height,
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        font=dict(family="Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif", color="#334155", size=12),
        hoverlabel=dict(bgcolor=NAVY, font_color=WHITE, font_size=12, bordercolor=NAVY),
    )


def _apply_preset_filter(present_cats: list[str], mode: str) -> None:
    if mode == "issues":
        st.session_state["filter_categories"] = [c for c in present_cats if c != "Matched"]
        st.session_state["filter_risk_only"] = False
    elif mode == "risk":
        st.session_state["filter_categories"] = [c for c in present_cats if c != "Matched"]
        st.session_state["filter_risk_only"] = True
    elif mode == "matched":
        st.session_state["filter_categories"] = ["Matched"] if "Matched" in present_cats else []
        st.session_state["filter_risk_only"] = False
    elif mode == "all":
        st.session_state["filter_categories"] = list(present_cats)
        st.session_state["filter_vendor"] = "All vendors"
        st.session_state["filter_search"] = ""
        st.session_state["filter_risk_only"] = False
    st.session_state["last_table_sel_id"] = None


def _render_sidebar() -> float:
    with st.sidebar:
        _html(
            f"""
            <div class="sidebar-brand">
                {BRAND_SVG_SM}
                <div>
                    <div class="sidebar-brand-name">GST Recon</div>
                    <div class="sidebar-brand-tag">ITC Reconciliation Platform</div>
                </div>
            </div>
            """
        )

        st.markdown('<div class="sidebar-section">Data Input</div>', unsafe_allow_html=True)
        books_file = st.file_uploader(
            "Purchase Register (Books)",
            type=["csv", "xlsx", "xls"],
            key="books_upload",
        )
        g2b_file = st.file_uploader(
            "GSTR-2B (Vendor Reported)",
            type=["csv", "xlsx", "xls"],
            key="g2b_upload",
        )

        tolerance = st.number_input(
            "Rounding tolerance (₹)",
            min_value=0.0,
            max_value=50.0,
            value=reco.TOLERANCE,
            step=0.5,
            key="tolerance_input",
            help="Differences within this rupee amount are treated as rounding and matched.",
        )

        if st.button(
            "Run Reconciliation",
            type="primary",
            width="stretch",
            disabled=not (books_file and g2b_file),
        ):
            try:
                with st.spinner("Validating files and reconciling invoices..."):
                    books_raw = reco.load_table(books_file, filename=books_file.name)
                    g2b_raw = reco.load_table(g2b_file, filename=g2b_file.name)
                    _run_reconciliation(
                        books_raw,
                        g2b_raw,
                        f"{books_file.name} vs {g2b_file.name}",
                        tolerance,
                    )
                st.rerun()
            except reco.ValidationError as exc:
                st.error("File validation failed:\n" + "\n".join(f"- {e}" for e in exc.errors))

        if st.button("Try with sample data", width="stretch", key="sidebar_sample_btn"):
            if _load_sample_data(tolerance):
                st.rerun()

        if st.session_state["result_df"] is not None:
            if st.button("Clear results", width="stretch", key="sidebar_reset_btn"):
                _reset_workspace()
                st.rerun()

        st.markdown('<div class="sidebar-section">AI Integration</div>', unsafe_allow_html=True)
        api_key, model = ai.get_gemini_config()
        if api_key:
            _html(
                f"""
                <div class="ai-status-box">
                    <div style="display:flex; align-items:center; gap:7px; margin-bottom:3px;">
                        <span class="status-dot" style="background:{EMERALD};"></span>
                        <strong style="color:#0F172A;">Gemini Connected</strong>
                    </div>
                    <div style="color:#64748B;">Model: <code>{_esc(model)}</code></div>
                </div>
                """
            )
        else:
            _html(
                f"""
                <div class="ai-status-box">
                    <div style="display:flex; align-items:center; gap:7px; margin-bottom:3px;">
                        <span class="status-dot" style="background:{AMBER};"></span>
                        <strong style="color:#0F172A;">Template Mode</strong>
                    </div>
                    <div style="color:#64748B;">Add <code>GEMINI_API_KEY</code> to enable live email drafting and the investigation agent.</div>
                </div>
                """
            )

        st.markdown('<div class="sidebar-section">Schema Reference</div>', unsafe_allow_html=True)
        with st.expander("Required columns (8)"):
            st.code("\n".join(reco.REQUIRED_COLUMNS), language=None)
            st.caption("Simplified flat CSV/Excel table — not the official GST Portal GSTR-2B JSON/Excel file.")

    return float(tolerance)


def _render_empty_state(tolerance: float) -> None:
    _html(
        f"""
        <div class="brand-row">
            {BRAND_SVG}
            <h1 class="brand-title">GST Reconciliation Assistant</h1>
        </div>
        <p class="brand-sub">
            Automated Purchase Register vs GSTR-2B matching, Input Tax Credit risk analytics, and bounded Gemini AI discrepancy resolution.
        </p>
        <div class="pill-row" style="margin-bottom: 24px;">
            <span class="meta-pill">Deterministic Matching Engine</span>
            <span class="meta-pill meta-pill-neutral">Simplified 8-Column CSV / Excel Schema</span>
            <span class="meta-pill meta-pill-neutral">Rounding Tolerance: {_esc(reco.format_inr(tolerance))}</span>
        </div>
        """
    )

    hero_l, hero_r = st.columns([1.45, 1], gap="large")
    with hero_l:
        with st.container(border=True):
            _html(
                """
                <div style="padding: 10px 8px 0 8px;">
                    <div class="feature-eyebrow">Getting Started</div>
                    <div class="panel-header" style="font-size:1.15rem; margin-bottom:8px;">
                        Run your first reconciliation
                    </div>
                    <p class="feature-body" style="margin:0 0 8px 0;">
                        Upload your <strong>Purchase Register (Books)</strong> and <strong>GSTR-2B</strong> files from the left panel
                        and click <strong>Run Reconciliation</strong>, or explore the dashboard right away with the included synthetic
                        dataset (25 fictional vendors, 508 reconciliation records).
                    </p>
                    <div class="onboard-steps">
                        <div class="onboard-step">
                            <div class="onboard-step-num">Step 1</div>
                            <div class="onboard-step-title">Upload Ledgers</div>
                            <div class="onboard-step-desc">CSV or Excel files using the 8-column schema.</div>
                        </div>
                        <div class="onboard-step">
                            <div class="onboard-step-num">Step 2</div>
                            <div class="onboard-step-title">Analyze ITC Risk</div>
                            <div class="onboard-step-desc">Deterministic 1-to-1 matching with rupee tolerance.</div>
                        </div>
                        <div class="onboard-step">
                            <div class="onboard-step-num">Step 3</div>
                            <div class="onboard-step-title">Resolve with AI</div>
                            <div class="onboard-step-desc">Read-only GSTR-2B search and email drafts.</div>
                        </div>
                    </div>
                </div>
                """
            )
            btn_col1, btn_col2 = st.columns([1.25, 1.35], vertical_alignment="center")
            with btn_col1:
                if st.button("Try with sample data", type="primary", key="hero_sample_btn", width="stretch"):
                    if _load_sample_data(tolerance):
                        st.rerun()
            with btn_col2:
                st.caption("All reconciliation math executes deterministically in Python.")
            st.write("")

    with hero_r:
        with st.container(border=True):
            _html(
                """
                <div style="padding: 6px 4px 2px 4px;">
                    <div class="panel-header">Expected Input Format</div>
                    <div class="panel-sub">Flat 8-column table (not official GST Portal JSON/Excel)</div>
                </div>
                """
            )
            schema_df = pd.DataFrame([
                {"Column": "vendor_name", "Type": "Text", "Example": "Aarav Supplies"},
                {"Column": "gstin", "Type": "Text", "Example": "27AABCA1021A1Z5"},
                {"Column": "invoice_no", "Type": "Text", "Example": "INV/25-26/0004"},
                {"Column": "invoice_date", "Type": "Date", "Example": "2025-07-11"},
                {"Column": "taxable_value", "Type": "Amount", "Example": "130303.43"},
                {"Column": "igst / cgst / sgst", "Type": "Amount", "Example": "18242.48"},
            ])
            st.dataframe(schema_df, width="stretch", hide_index=True, height=256)

    st.write("")
    c1, c2, c3 = st.columns(3, gap="medium")
    with c1:
        _html(
            """
            <div class="feature-card">
                <div class="feature-eyebrow">Accuracy</div>
                <div class="feature-title">Deterministic Matching</div>
                <div class="feature-body">
                    One-to-one invoice matching with GSTIN and invoice normalization (case, separators, leading zeros)
                    and a configurable rupee rounding tolerance.
                </div>
            </div>
            """
        )
    with c2:
        _html(
            """
            <div class="feature-card">
                <div class="feature-eyebrow">Exposure</div>
                <div class="feature-title">ITC Risk Quantification</div>
                <div class="feature-body">
                    Computes exact Input Tax Credit at risk in Indian rupee notation across missing GSTR-2B filings,
                    GSTIN mismatches, duplicates, and excess tax claims.
                </div>
            </div>
            """
        )
    with c3:
        _html(
            """
            <div class="feature-card">
                <div class="feature-eyebrow">Resolution</div>
                <div class="feature-title">Bounded Gemini AI</div>
                <div class="feature-body">
                    Optional Gemini integration drafts vendor follow-up emails from one row's facts and
                    investigates GSTR-2B with three read-only tools capped at 5 steps.
                </div>
            </div>
            """
        )


def _render_overview_tab(result_df: pd.DataFrame, summary: dict[str, Any]) -> None:
    cat_df = summary["category_summary"].copy()
    tax_df = _compute_tax_totals(result_df)
    vendor_df = _compute_vendor_discrepancies(result_df)
    trend_df = _compute_monthly_trend(result_df)

    # Row 1: Reconciliation Status Donut + Purchase Register vs GSTR-2B Tax Comparison
    r1_c1, r1_c2 = st.columns(2, gap="medium")

    with r1_c1:
        with st.container(border=True):
            st.markdown(
                """
                <div class="panel-header">Reconciliation Status</div>
                <div class="panel-sub">Invoice distribution across match and discrepancy categories</div>
                """,
                unsafe_allow_html=True,
            )
            ordered_cats = [c for c in reco.CATEGORY_ORDER if c in set(cat_df["category"])]
            cat_ordered = cat_df.set_index("category").loc[ordered_cats].reset_index()
            colors = [CATEGORY_COLORS.get(c, SLATE_500) for c in cat_ordered["category"]]
            risk_strings = [reco.format_inr(v) for v in cat_ordered["itc_at_risk"]]

            fig_donut = go.Figure(
                data=[
                    go.Pie(
                        labels=cat_ordered["category"],
                        values=cat_ordered["count"],
                        hole=0.66,
                        marker=dict(colors=colors, line=dict(color=WHITE, width=2)),
                        textinfo="none",
                        customdata=risk_strings,
                        hovertemplate=(
                            "<b>%{label}</b><br>"
                            "Invoices: %{value:,} (%{percent})<br>"
                            "ITC at Risk: %{customdata}<extra></extra>"
                        ),
                        sort=False,
                        domain=dict(x=[0.0, 0.56], y=[0.02, 0.98]),
                    )
                ]
            )
            fig_donut.update_layout(
                **_base_chart_layout(height=300),
                margin=dict(l=4, r=4, t=12, b=12),
                showlegend=True,
                legend=dict(
                    orientation="v",
                    yanchor="middle",
                    y=0.5,
                    xanchor="left",
                    x=0.60,
                    font=dict(size=11.5, color="#334155"),
                    itemsizing="constant",
                ),
                annotations=[
                    dict(
                        text=(
                            f"<b>{summary['match_rate']:.1f}%</b><br>"
                            f"<span style='font-size:11px;color:#64748B;'>Matched</span>"
                        ),
                        x=0.28,
                        y=0.5,
                        font=dict(size=20, color=NAVY),
                        showarrow=False,
                        xref="paper",
                        yref="paper",
                    )
                ],
            )
            st.plotly_chart(fig_donut, width="stretch", config={"displayModeBar": False})

            # Subtle real count footer matching right card variance strip height
            top_issue_row = cat_df[cat_df["category"] != "Matched"].sort_values("itc_at_risk", ascending=False)
            top_issue_text = (
                f"<strong>{top_issue_row.iloc[0]['category']}</strong> ({int(top_issue_row.iloc[0]['count'])} inv)"
                if not top_issue_row.empty
                else "<strong>None</strong>"
            )
            _html(
                f"""
                <div class="tax-variance-strip">
                    <span>Matched: <strong>{summary['matched_count']:,}</strong></span>
                    <span>Issues: <strong>{summary['issue_count']:,}</strong></span>
                    <span>Top risk driver: {top_issue_text}</span>
                </div>
                """
            )

    with r1_c2:
        with st.container(border=True):
            st.markdown(
                """
                <div class="panel-header">Purchase Register vs GSTR-2B Tax Values</div>
                <div class="panel-sub">Aggregate booked tax compared with vendor-reported GSTR-2B amounts (₹)</div>
                """,
                unsafe_allow_html=True,
            )
            fig_tax = go.Figure()
            fig_tax.add_trace(
                go.Bar(
                    name="Purchase Register",
                    x=tax_df["Tax Component"],
                    y=tax_df["Purchase Register"],
                    marker=dict(color=NAVY, cornerradius=4),
                    customdata=[reco.format_inr(v) for v in tax_df["Purchase Register"]],
                    hovertemplate="<b>Purchase Register — %{x}</b><br>%{customdata}<extra></extra>",
                )
            )
            fig_tax.add_trace(
                go.Bar(
                    name="GSTR-2B",
                    x=tax_df["Tax Component"],
                    y=tax_df["GSTR-2B"],
                    marker=dict(color=BLUE, cornerradius=4),
                    customdata=[reco.format_inr(v) for v in tax_df["GSTR-2B"]],
                    hovertemplate="<b>GSTR-2B — %{x}</b><br>%{customdata}<extra></extra>",
                )
            )
            fig_tax.update_layout(
                **_base_chart_layout(height=300),
                barmode="group",
                bargap=0.30,
                bargroupgap=0.10,
                margin=dict(l=12, r=12, t=24, b=12),
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=1.02,
                    xanchor="right",
                    x=1.0,
                    font=dict(size=11.5, color="#334155"),
                ),
                yaxis=dict(gridcolor=SLATE_100, zerolinecolor=SLATE_200, tickprefix="₹", tickfont=dict(size=11)),
                xaxis=dict(showgrid=False, tickfont=dict(size=11.5, color=NAVY)),
            )
            st.plotly_chart(fig_tax, width="stretch", config={"displayModeBar": False})

            total_books = float(tax_df.loc[tax_df["Tax Component"] == "Total Tax", "Purchase Register"].iloc[0])
            total_g2b = float(tax_df.loc[tax_df["Tax Component"] == "Total Tax", "GSTR-2B"].iloc[0])
            net_diff = total_books - total_g2b
            _html(
                f"""
                <div class="tax-variance-strip">
                    <span>Books: <strong>{_esc(reco.format_inr(total_books))}</strong></span>
                    <span>GSTR-2B: <strong>{_esc(reco.format_inr(total_g2b))}</strong></span>
                    <span>Net Δ: <strong style="color:{CRIMSON_DARK if net_diff > 0 else EMERALD_DARK};">{_esc(reco.format_inr(net_diff))}</strong></span>
                </div>
                """
            )

    st.write("")

    # Row 2: Vendor-Wise Discrepancies + Monthly Reconciliation Trend
    r2_c1, r2_c2 = st.columns(2, gap="medium")

    with r2_c1:
        with st.container(border=True):
            v_head_l, v_head_r = st.columns([1.35, 1.1], vertical_alignment="center")
            with v_head_l:
                _html(
                    """
                    <div style="min-height:46px; display:flex; flex-direction:column; justify-content:center;">
                        <div class="panel-header">Vendor-Wise Discrepancies</div>
                        <div class="panel-sub" style="margin-bottom:0;">Top 10 vendors ranked by exposure or issue volume</div>
                    </div>
                    """
                )
            with v_head_r:
                metric_choice = st.radio(
                    "Rank vendors by",
                    options=["ITC at Risk", "Issue Count"],
                    horizontal=True,
                    label_visibility="collapsed",
                    key="vendor_rank_toggle",
                )

            if vendor_df.empty:
                st.success("No vendor discrepancies detected in this dataset.")
            else:
                if metric_choice == "ITC at Risk":
                    top_v = vendor_df[vendor_df["itc_at_risk"] > 0].sort_values("itc_at_risk", ascending=False).head(10)
                    if top_v.empty:
                        st.info("No vendors currently have positive ITC at risk. Switch to Issue Count to view mismatches.")
                    else:
                        top_v = top_v.sort_values("itc_at_risk", ascending=True)
                        x_vals = top_v["itc_at_risk"]
                        labels = [reco.format_inr(v) for v in x_vals]
                        x_max = float(x_vals.max()) * 1.38
                        fig_vendor = go.Figure(
                            go.Bar(
                                x=x_vals,
                                y=top_v["vendor_name"],
                                orientation="h",
                                marker=dict(color=BLUE, cornerradius=4),
                                text=labels,
                                textposition="outside",
                                textfont=dict(size=10.5, color=SLATE_600),
                                cliponaxis=False,
                                customdata=top_v["issue_count"],
                                hovertemplate=(
                                    "<b>%{y}</b><br>"
                                    "ITC at Risk: %{text}<br>"
                                    "Issues: %{customdata}<extra></extra>"
                                ),
                            )
                        )
                        fig_vendor.update_layout(
                            **_base_chart_layout(height=294),
                            margin=dict(l=6, r=70, t=8, b=14),
                            xaxis=dict(range=[0, x_max], gridcolor=SLATE_100, showticklabels=False, zerolinecolor=SLATE_200),
                            yaxis=dict(automargin=True, showgrid=False, tickfont=dict(size=11, color=NAVY_SOFT)),
                        )
                        st.plotly_chart(fig_vendor, width="stretch", config={"displayModeBar": False})
                else:
                    top_v = vendor_df.sort_values(["issue_count", "itc_at_risk"], ascending=False).head(10)
                    top_v = top_v.sort_values("issue_count", ascending=True)
                    x_vals = top_v["issue_count"]
                    labels = [f"{int(v)} inv" for v in x_vals]
                    x_max = float(x_vals.max()) * 1.28
                    fig_vendor = go.Figure(
                        go.Bar(
                            x=x_vals,
                            y=top_v["vendor_name"],
                            orientation="h",
                            marker=dict(color=NAVY, cornerradius=4),
                            text=labels,
                            textposition="outside",
                            textfont=dict(size=10.5, color=SLATE_600),
                            cliponaxis=False,
                            customdata=[reco.format_inr(v) for v in top_v["itc_at_risk"]],
                            hovertemplate=(
                                "<b>%{y}</b><br>"
                                "Discrepancies: %{x}<br>"
                                "ITC at Risk: %{customdata}<extra></extra>"
                            ),
                        )
                    )
                    fig_vendor.update_layout(
                        **_base_chart_layout(height=294),
                        margin=dict(l=6, r=52, t=8, b=14),
                        xaxis=dict(range=[0, x_max], gridcolor=SLATE_100, showticklabels=False, zerolinecolor=SLATE_200),
                        yaxis=dict(automargin=True, showgrid=False, tickfont=dict(size=11, color=NAVY_SOFT)),
                    )
                    st.plotly_chart(fig_vendor, width="stretch", config={"displayModeBar": False})

    with r2_c2:
        with st.container(border=True):
            t_head_l, t_head_r = st.columns([1.75, 0.9], vertical_alignment="center")
            with t_head_l:
                _html(
                    """
                    <div style="min-height:46px; display:flex; flex-direction:column; justify-content:center;">
                        <div class="panel-header">Monthly Reconciliation Trend</div>
                        <div class="panel-sub" style="margin-bottom:0;">Matched vs mismatched volume from actual invoice dates</div>
                    </div>
                    """
                )
            with t_head_r:
                months_count = len(trend_df)
                pill_text = f"{months_count} month{'s' if months_count != 1 else ''}" if months_count else "No dates"
                _html(
                    f'<div style="text-align:right; min-height:46px; display:flex; align-items:center; justify-content:flex-end;">'
                    f'<span class="meta-pill meta-pill-neutral">{_esc(pill_text)}</span>'
                    f"</div>"
                )
            if trend_df.empty:
                st.info("No valid invoice dates are available in the uploaded files to render a monthly trend.")
            else:
                fig_trend = go.Figure()
                fig_trend.add_trace(
                    go.Bar(
                        name="Matched",
                        x=trend_df["month_label"],
                        y=trend_df["Matched"],
                        marker=dict(color=EMERALD),
                        hovertemplate="<b>%{x}</b><br>Matched: %{y:,}<extra></extra>",
                    )
                )
                fig_trend.add_trace(
                    go.Bar(
                        name="Mismatched",
                        x=trend_df["month_label"],
                        y=trend_df["Mismatched"],
                        marker=dict(color=CRIMSON),
                        customdata=[reco.format_inr(v) for v in trend_df["itc_at_risk"]],
                        hovertemplate="<b>%{x}</b><br>Mismatched: %{y:,}<br>ITC at Risk: %{customdata}<extra></extra>",
                    )
                )
                if len(trend_df) > 1:
                    fig_trend.add_trace(
                        go.Scatter(
                            name="Match Rate %",
                            x=trend_df["month_label"],
                            y=trend_df["match_rate"],
                            yaxis="y2",
                            mode="lines+markers",
                            line=dict(color=BLUE, width=2.2),
                            marker=dict(size=6, color=BLUE, line=dict(color=WHITE, width=1.5)),
                            hovertemplate="<b>%{x}</b><br>Match Rate: %{y:.1f}%<extra></extra>",
                        )
                    )
                fig_trend.update_layout(
                    **_base_chart_layout(height=310),
                    barmode="stack",
                    bargap=0.34,
                    margin=dict(l=12, r=12, t=24, b=16),
                    legend=dict(
                        orientation="h",
                        yanchor="bottom",
                        y=1.02,
                        xanchor="right",
                        x=1.0,
                        font=dict(size=11.5, color="#334155"),
                    ),
                    xaxis=dict(showgrid=False, tickfont=dict(size=11, color=NAVY_SOFT)),
                    yaxis=dict(title="Invoices", title_font=dict(size=11, color=SLATE_500), gridcolor=SLATE_100, zerolinecolor=SLATE_200),
                    yaxis2=dict(
                        title="Match %",
                        title_font=dict(size=11, color=SLATE_500),
                        overlaying="y",
                        side="right",
                        range=[0, 108],
                        showgrid=False,
                        ticksuffix="%",
                        tickfont=dict(size=10.5, color=SLATE_500),
                    ),
                )
                st.plotly_chart(fig_trend, width="stretch", config={"displayModeBar": False})

    st.write("")

    # Compact Category Breakdown Table (HTML for clean wrapping and zero clipping)
    with st.container(border=True):
        _html(
            """
            <div class="panel-header">Category Breakdown</div>
            <div class="panel-sub">Exact counts, share of total invoices, ITC at risk, and recommended finance action</div>
            """
        )
        total_count = max(summary["total_invoices"], 1)
        cat_table = cat_df.copy()
        cat_table["order"] = cat_table["category"].map(lambda c: reco.CATEGORY_ORDER.index(c) if c in reco.CATEGORY_ORDER else 99)
        cat_table = cat_table.sort_values("order").reset_index(drop=True)

        rows_html = []
        for _, r in cat_table.iterrows():
            cat_name = str(r["category"])
            cnt = int(r["count"])
            share = f"{(cnt / total_count) * 100:.1f}%"
            risk_val = float(r["itc_at_risk"])
            risk_cls = "num risk-pos" if risk_val > 0 else "num risk-zero"
            action = reco.SUGGESTED_ACTIONS.get(cat_name, "")
            rows_html.append(
                f"<tr>"
                f"<td>{_render_status_badge(cat_name)}</td>"
                f'<td class="num" style="font-weight:600; color:#0F172A;">{cnt:,}</td>'
                f'<td class="num" style="color:#475569;">{share}</td>'
                f'<td class="{risk_cls}">{_esc(reco.format_inr(risk_val))}</td>'
                f'<td class="action-cell">{_esc(action)}</td>'
                f"</tr>"
            )
        _html(
            '<div class="saas-table-wrap">'
            '<table class="saas-table">'
            "<thead><tr>"
            "<th>Status</th>"
            '<th class="num">Invoices</th>'
            '<th class="num">Share</th>'
            '<th class="num">ITC at Risk</th>'
            "<th>Recommended Action</th>"
            "</tr></thead>"
            f"<tbody>{''.join(rows_html)}</tbody>"
            "</table></div>"
        )


def _render_table_tab(result_df: pd.DataFrame, applied_tolerance: float) -> None:
    present_cats = [c for c in reco.CATEGORY_ORDER if c in set(result_df["category"])]
    if st.session_state["filter_categories"] is None:
        issue_cats = [c for c in present_cats if c != "Matched"]
        st.session_state["filter_categories"] = issue_cats if issue_cats else present_cats

    # Clamp stored categories to currently present categories (safe after dataset swap)
    valid_selected = [c for c in (st.session_state["filter_categories"] or []) if c in present_cats]
    if valid_selected != st.session_state["filter_categories"]:
        st.session_state["filter_categories"] = valid_selected

    with st.container(border=True):
        top_l, top_r = st.columns([1.4, 2.2], vertical_alignment="center")
        with top_l:
            st.markdown(
                """
                <div class="panel-header">Reconciliation Ledger</div>
                <div class="panel-sub">Search, filter, click a row to compare, or export CSV</div>
                """,
                unsafe_allow_html=True,
            )
        with top_r:
            p1, p2, p3, p4 = st.columns(4)
            p1.button(
                "Issues Only",
                key="preset_issues",
                width="stretch",
                on_click=_apply_preset_filter,
                args=(present_cats, "issues"),
            )
            p2.button(
                "ITC at Risk",
                key="preset_risk",
                width="stretch",
                on_click=_apply_preset_filter,
                args=(present_cats, "risk"),
            )
            p3.button(
                "Matched Only",
                key="preset_matched",
                width="stretch",
                on_click=_apply_preset_filter,
                args=(present_cats, "matched"),
            )
            p4.button(
                "All Invoices",
                key="preset_all",
                width="stretch",
                on_click=_apply_preset_filter,
                args=(present_cats, "all"),
            )

        f1, f2, f3 = st.columns([1.55, 1.1, 1.35])
        with f1:
            selected_cats = st.multiselect(
                "Match status",
                options=present_cats,
                key="filter_categories",
            )
        with f2:
            vendors = ["All vendors"] + sorted(result_df["vendor_name"].unique().tolist())
            if st.session_state["filter_vendor"] not in vendors:
                st.session_state["filter_vendor"] = "All vendors"
            selected_vendor = st.selectbox("Vendor", options=vendors, key="filter_vendor")
        with f3:
            search_query = st.text_input(
                "Search",
                placeholder="Invoice no, vendor, GSTIN, or reason",
                key="filter_search",
            )

    filtered = result_df.copy()
    if selected_cats:
        filtered = filtered[filtered["category"].isin(selected_cats)]
    else:
        filtered = filtered.iloc[0:0]

    if st.session_state.get("filter_risk_only"):
        filtered = filtered[filtered["itc_at_risk"] > 0]

    if selected_vendor != "All vendors":
        filtered = filtered[filtered["vendor_name"] == selected_vendor]

    if search_query.strip():
        q = search_query.strip().lower()
        mask = (
            filtered["invoice_ref"].str.lower().str.contains(q, na=False, regex=False)
            | filtered["vendor_name"].str.lower().str.contains(q, na=False, regex=False)
            | filtered["gstin_ref"].str.lower().str.contains(q, na=False, regex=False)
            | filtered["reason"].str.lower().str.contains(q, na=False, regex=False)
            | filtered["id"].str.lower().str.contains(q, na=False, regex=False)
        )
        filtered = filtered[mask]

    filtered = filtered.sort_values(by=["itc_at_risk", "category", "id"], ascending=[False, True, True]).reset_index(drop=True)
    filtered_risk = float(filtered["itc_at_risk"].sum()) if not filtered.empty else 0.0

    st.write("")
    bar_l, bar_r = st.columns([3, 1], vertical_alignment="center")
    with bar_l:
        risk_pill = (
            f' · Filtered ITC at risk: <strong style="color:{CRIMSON_DARK};">{_esc(reco.format_inr(filtered_risk))}</strong>'
            if filtered_risk > 0
            else f' · Filtered ITC at risk: <strong>{reco.format_inr(0)}</strong>'
        )
        active_note = ' <span class="meta-pill meta-pill-warn" style="margin-left:6px;">ITC at Risk &gt; ₹0</span>' if st.session_state.get("filter_risk_only") else ""
        st.markdown(
            f'<div style="font-size:0.83rem; color:#475569; font-variant-numeric:tabular-nums;">'
            f'Showing <strong>{len(filtered):,}</strong> of <strong>{len(result_df):,}</strong> invoices{risk_pill}{active_note}'
            f"</div>",
            unsafe_allow_html=True,
        )
    with bar_r:
        export_cols = [
            "id", "category", "vendor_name", "gstin_ref", "invoice_ref",
            "books_invoice_date", "g2b_invoice_date",
            "books_taxable_value", "g2b_taxable_value",
            "books_total_tax", "g2b_total_tax",
            "diff_taxable", "diff_total_tax", "itc_at_risk", "reason", "suggested_action",
        ]
        export_df = filtered[export_cols].copy()
        st.download_button(
            label="Export Filtered CSV",
            data=_df_to_csv_bytes(export_df),
            file_name="gst_reconciliation_filtered.csv",
            mime="text/csv",
            width="stretch",
            disabled=filtered.empty,
        )

    if filtered.empty:
        st.info("No records match the active filters. Click a preset above or adjust status, vendor, or search terms.")
        return

    taxable_display = filtered["books_taxable_value"].where(
        filtered["books_taxable_value"].notna(), filtered["g2b_taxable_value"]
    )
    gst_display = filtered["books_total_tax"].where(
        filtered["books_total_tax"].notna(), filtered["g2b_total_tax"]
    )

    table_df = pd.DataFrame({
        "ID": filtered["id"],
        "Invoice No": filtered["invoice_ref"],
        "Vendor": filtered["vendor_name"],
        "Taxable Amount": taxable_display.map(reco.format_inr),
        "GST Amount": gst_display.map(reco.format_inr),
        "Match Status": filtered["category"],
        "Discrepancy": filtered.apply(_format_discrepancy, axis=1),
        "ITC at Risk": filtered["itc_at_risk"].map(reco.format_inr),
    })

    styled_table = (
        table_df.style
        .map(_style_status_cell, subset=["Match Status"])
        .map(_style_risk_cell, subset=["ITC at Risk"])
    )

    event = st.dataframe(
        styled_table,
        width="stretch",
        hide_index=True,
        height=370,
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "ID": st.column_config.TextColumn("ID", width=92),
            "Invoice No": st.column_config.TextColumn("Invoice No", width=150),
            "Vendor": st.column_config.TextColumn("Vendor", width=215),
            "Taxable Amount": st.column_config.TextColumn("Taxable Value", width=128, alignment="right"),
            "GST Amount": st.column_config.TextColumn("GST Amount", width=118, alignment="right"),
            "Match Status": st.column_config.TextColumn("Match Status", width=172),
            "Discrepancy": st.column_config.TextColumn("Discrepancy", width=172),
            "ITC at Risk": st.column_config.TextColumn("ITC at Risk", width=120, alignment="right"),
        },
    )

    # Sync clicked table row smoothly without overriding selectbox changes
    sel_rows = getattr(getattr(event, "selection", None), "rows", []) or []
    if sel_rows and sel_rows[0] < len(filtered):
        clicked_id = str(filtered.iloc[sel_rows[0]]["id"])
        if clicked_id != st.session_state.get("last_table_sel_id"):
            st.session_state["last_table_sel_id"] = clicked_id
            st.session_state["selected_invoice_id"] = clicked_id

    st.write("")

    with st.container(border=True):
        option_ids = filtered["id"].tolist()
        row_lookup = filtered.set_index("id").to_dict(orient="index")

        current_selected = st.session_state.get("selected_invoice_id")
        default_idx = option_ids.index(current_selected) if current_selected in option_ids else 0

        def _format_opt(rec_id: str) -> str:
            r = row_lookup[rec_id]
            return f"{rec_id} · {r['category']} · {r['vendor_name']} · {r['invoice_ref']} · {reco.format_inr(r['itc_at_risk'])}"

        st.markdown(
            """
            <div class="panel-header">Side-by-Side Invoice Comparison</div>
            <div class="panel-sub">Click any row above or choose an invoice below to inspect Books vs GSTR-2B field-by-field</div>
            """,
            unsafe_allow_html=True,
        )
        selected_id = st.selectbox(
            "Inspect invoice",
            options=option_ids,
            index=default_idx,
            format_func=_format_opt,
            key="table_invoice_selector",
            label_visibility="collapsed",
        )
        st.session_state["selected_invoice_id"] = selected_id

        selected_row = dict(row_lookup[selected_id])
        selected_row["id"] = selected_id

        _html(
            f"""
            <div style="margin: 6px 0 12px 0; display:flex; flex-wrap:wrap; align-items:center; gap:8px;">
                {_render_status_badge(selected_row["category"])}
                <span style="font-weight:700; color:#0F172A; font-size:0.92rem;">{_esc(selected_row["id"])}</span>
                <span style="color:#64748B; font-size:0.86rem;">
                    · {_esc(selected_row["vendor_name"])} · Invoice <code>{_esc(selected_row["invoice_ref"])}</code>
                </span>
            </div>
            """
        )

        risk_cls = "kpi-value-risk" if selected_row["itc_at_risk"] > 0 else "kpi-value-good"
        _html(
            f"""
            <div class="detail-grid">
                <div class="detail-card">
                    <div class="detail-label">ITC at Risk</div>
                    <div class="kpi-value {risk_cls}" style="font-size:1.45rem;">{_esc(reco.format_inr(selected_row["itc_at_risk"]))}</div>
                </div>
                <div class="detail-card">
                    <div class="detail-label">Discrepancy Reason</div>
                    <div class="detail-text">{_esc(selected_row["reason"])}</div>
                </div>
                <div class="detail-card">
                    <div class="detail-label">Suggested Next Action</div>
                    <div class="detail-text">{_esc(selected_row["suggested_action"])}</div>
                </div>
            </div>
            """
        )

        comp_df, diff_flags = _build_comparison_df(selected_row, applied_tolerance)
        st.dataframe(
            _style_comparison(comp_df, diff_flags),
            width="stretch",
            hide_index=True,
            column_config={
                "Field": st.column_config.TextColumn("Field", width="medium"),
                "Purchase Register (Books)": st.column_config.TextColumn("Purchase Register (Books)", width="medium"),
                "GSTR-2B (Vendor)": st.column_config.TextColumn("GSTR-2B (Vendor)", width="medium"),
                "Difference": st.column_config.TextColumn("Difference", width="small"),
            },
        )
        st.caption(
            "Differences exceeding the applied rounding tolerance are highlighted in red. "
            "Open the **AI Insights** tab to investigate this invoice or draft a vendor follow-up email."
        )


def _render_ai_insights_tab(result_df: pd.DataFrame) -> None:
    issues_df = result_df[result_df["category"] != "Matched"].sort_values(
        by=["itc_at_risk", "category", "id"], ascending=[False, True, True]
    )
    api_key, model = ai.get_gemini_config()

    # Header with live engine status pill
    h_l, h_r = st.columns([2.6, 1], vertical_alignment="center")
    with h_l:
        st.markdown(
            """
            <div class="panel-header" style="font-size:1.06rem;">Gemini AI Insights & Vendor Resolution</div>
            <div class="panel-sub">
                AI never modifies reconciliation figures or ITC at risk. Only the selected issue's facts are shared with Gemini,
                and investigation tools are strictly read-only (capped at 5 steps).
            </div>
            """,
            unsafe_allow_html=True,
        )
    with h_r:
        if api_key:
            st.markdown(
                f'<div style="text-align:right;"><span class="meta-pill meta-pill-good">'
                f'<span class="status-dot" style="background:{EMERALD}; width:6px; height:6px;"></span>'
                f"Gemini Live · {_esc(model)}</span></div>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div style="text-align:right;"><span class="meta-pill meta-pill-warn">'
                f'<span class="status-dot" style="background:{AMBER}; width:6px; height:6px;"></span>'
                f"Template Fallback Mode</span></div>",
                unsafe_allow_html=True,
            )

    if issues_df.empty:
        st.success("All invoices matched within tolerance — no discrepancies require AI investigation or vendor follow-up.")
        return

    # Deterministic Executive Highlights Strip (100% real data, never fabricated)
    vendor_df = _compute_vendor_discrepancies(result_df)
    top_vendor_row = vendor_df.sort_values(["itc_at_risk", "issue_count"], ascending=[False, False]).iloc[0]
    cat_risk = (
        issues_df.groupby("category", as_index=False)
        .agg(count=("id", "count"), itc_at_risk=("itc_at_risk", "sum"))
        .sort_values(["itc_at_risk", "count"], ascending=[False, False])
        .iloc[0]
    )
    risk_invoices_count = int((issues_df["itc_at_risk"] > 0).sum())
    total_books_tax = float(result_df["books_total_tax"].fillna(0).sum())
    total_g2b_tax = float(result_df["g2b_total_tax"].fillna(0).sum())

    _html(
        f"""
        <div class="insight-strip">
            <div class="insight-mini">
                <div class="insight-mini-label">Primary Risk Category</div>
                <div class="insight-mini-val">{_esc(cat_risk["category"])}</div>
                <div class="insight-mini-sub">{int(cat_risk["count"])} invoice(s) · {_esc(reco.format_inr(cat_risk["itc_at_risk"]))}</div>
            </div>
            <div class="insight-mini">
                <div class="insight-mini-label">Highest-Exposure Vendor</div>
                <div class="insight-mini-val" title="{_esc(top_vendor_row['vendor_name'])}">{_esc(top_vendor_row["vendor_name"])}</div>
                <div class="insight-mini-sub">{int(top_vendor_row["issue_count"])} issue(s) · {_esc(reco.format_inr(top_vendor_row["itc_at_risk"]))}</div>
            </div>
            <div class="insight-mini">
                <div class="insight-mini-label">Invoices Putting ITC at Risk</div>
                <div class="insight-mini-val">{risk_invoices_count:,} of {len(issues_df):,} issues</div>
                <div class="insight-mini-sub">Remaining {len(issues_df) - risk_invoices_count:,} have ₹0.00 ITC risk</div>
            </div>
            <div class="insight-mini">
                <div class="insight-mini-label">Books vs GSTR-2B Net Tax Δ</div>
                <div class="insight-mini-val">{_esc(reco.format_inr(total_books_tax - total_g2b_tax))}</div>
                <div class="insight-mini-sub">Total booked: {_esc(reco.format_inr(total_books_tax))}</div>
            </div>
        </div>
        """
    )

    issue_ids = issues_df["id"].tolist()
    row_lookup = issues_df.set_index("id").to_dict(orient="index")
    current_selected = st.session_state.get("selected_invoice_id")
    default_idx = issue_ids.index(current_selected) if current_selected in issue_ids else 0

    def _fmt_issue(rec_id: str) -> str:
        r = row_lookup[rec_id]
        return f"{rec_id} · {r['category']} · {r['vendor_name']} · {r['invoice_ref']} · {reco.format_inr(r['itc_at_risk'])}"

    selected_id = st.selectbox(
        "Select discrepancy to investigate or draft follow-up",
        options=issue_ids,
        index=default_idx,
        format_func=_fmt_issue,
        key="ai_invoice_selector",
    )
    st.session_state["selected_invoice_id"] = selected_id
    selected_row = dict(row_lookup[selected_id])
    selected_row["id"] = selected_id

    b_tax_str = reco.format_inr(selected_row["books_total_tax"]) if pd.notna(selected_row["books_total_tax"]) else "—"
    g_tax_str = reco.format_inr(selected_row["g2b_total_tax"]) if pd.notna(selected_row["g2b_total_tax"]) else "Not found"
    b_date_str = selected_row["books_invoice_date"] or "—"
    g_date_str = selected_row["g2b_invoice_date"] or "Not found"

    # Snapshot Header Card
    _html(
        f"""
        <div class="detail-card" style="margin-bottom:16px;">
            <div style="display:flex; flex-wrap:wrap; justify-content:space-between; align-items:flex-start; gap:12px;">
                <div style="flex:1; min-width:260px;">
                    <div style="display:flex; flex-wrap:wrap; align-items:center; gap:8px;">
                        {_render_status_badge(selected_row["category"])}
                        <span style="font-weight:700; color:#0F172A; font-size:0.95rem;">{_esc(selected_row["vendor_name"])}</span>
                        <span style="color:#64748B; font-size:0.84rem;">· <code>{_esc(selected_row["invoice_ref"])}</code> · {_esc(selected_row["gstin_ref"])}</span>
                    </div>
                    <div style="font-size:0.84rem; color:#334155; margin-top:7px; line-height:1.45;">
                        {_esc(selected_row["reason"])}
                    </div>
                </div>
                <div style="text-align:right; min-width:140px;">
                    <div class="detail-label">ITC at Risk</div>
                    <div style="font-size:1.4rem; font-weight:700; color:{CRIMSON_DARK if selected_row['itc_at_risk'] > 0 else EMERALD_DARK}; font-variant-numeric:tabular-nums;">
                        {_esc(reco.format_inr(selected_row["itc_at_risk"]))}
                    </div>
                </div>
            </div>
            <div class="snapshot-grid">
                <div>
                    <div class="snapshot-cell-label">Books Tax</div>
                    <div class="snapshot-cell-val">{_esc(b_tax_str)}</div>
                </div>
                <div>
                    <div class="snapshot-cell-label">GSTR-2B Tax</div>
                    <div class="snapshot-cell-val">{_esc(g_tax_str)}</div>
                </div>
                <div>
                    <div class="snapshot-cell-label">Books Date</div>
                    <div class="snapshot-cell-val">{_esc(b_date_str)}</div>
                </div>
                <div>
                    <div class="snapshot-cell-label">GSTR-2B Date</div>
                    <div class="snapshot-cell-val">{_esc(g_date_str)}</div>
                </div>
            </div>
        </div>
        """
    )

    ai_col1, ai_col2 = st.columns(2, gap="medium")

    # Left Card: Read-Only Investigation Agent
    with ai_col1:
        with st.container(border=True):
            st.markdown(
                """
                <div class="panel-header">Discrepancy Explanation & Investigation</div>
                <div class="panel-sub">
                    Read-only Gemini agent searches GSTR-2B by amount, invoice number, and vendor (max 5 steps).
                    Reports "Not sure" when evidence is weak.
                </div>
                """,
                unsafe_allow_html=True,
            )

            if not api_key:
                st.button(
                    "Investigate",
                    key=f"inv_btn_{selected_id}",
                    disabled=True,
                    help="Configure GEMINI_API_KEY in .env or Streamlit secrets to enable.",
                )
                st.info("Investigation agent disabled: add `GEMINI_API_KEY` to `.env` or Streamlit secrets to enable live GSTR-2B analysis.")
            else:
                if st.button("Investigate", key=f"inv_btn_{selected_id}", type="primary"):
                    with st.spinner("Searching GSTR-2B with read-only tools (max 5 steps)..."):
                        inv_result = agent.investigate_issue(selected_row, st.session_state["g2b_clean_df"])
                        st.session_state["investigations"][selected_id] = inv_result

            inv_result = st.session_state["investigations"].get(selected_id)
            if inv_result:
                status = inv_result["status"]
                st.write("")
                if status == "completed":
                    st.markdown(
                        f'<span class="meta-pill">Completed · {inv_result["steps_used"]} tool step(s) · {_esc(inv_result["model"])}</span>',
                        unsafe_allow_html=True,
                    )
                    st.write("")
                    with st.container(border=True):
                        st.markdown('<div class="detail-label">AI Finding</div>', unsafe_allow_html=True)
                        # Render Gemini response via native markdown so bold/bullets render cleanly
                        st.markdown(inv_result["conclusion"])
                elif status == "disabled":
                    st.info(inv_result["conclusion"])
                else:
                    st.error(inv_result["conclusion"])

                if inv_result["steps"]:
                    st.write("")
                    st.caption("Evidence trace (read-only tool calls):")
                    for step in inv_result["steps"]:
                        args_str = ", ".join(f"{k}={v!r}" for k, v in step["args"].items())
                        _html(
                            f"""
                            <div class="step-card">
                                <div class="step-title">Step {int(step["step"])}: {_esc(step["tool"])} — {int(step["result_count"])} match(es)</div>
                                <div class="step-meta">{_esc(args_str)}</div>
                            </div>
                            """
                        )
                        with st.expander(f"View Step {int(step['step'])} records ({int(step['result_count'])})", expanded=False):
                            if step["matches"]:
                                st.dataframe(pd.DataFrame(step["matches"]), width="stretch", hide_index=True)
                            else:
                                st.caption("No matching rows found in GSTR-2B.")
            else:
                _html(
                    f"""
                    <div class="detail-card" style="background:#F8FAFC; border-style:dashed; margin-top:12px;">
                        <div class="detail-label">Deterministic Rule Explanation</div>
                        <div class="detail-text">{_esc(selected_row["reason"])}</div>
                        <div style="font-size:0.78rem; color:#64748B; margin-top:8px;">
                            {"Click <strong>Investigate</strong> above to cross-search GSTR-2B for typos, GSTIN swaps, or similar amounts." if api_key else "Configure <code>GEMINI_API_KEY</code> to unlock automated GSTR-2B root-cause searches."}
                        </div>
                    </div>
                    """
                )

    # Right Card: Vendor Follow-Up Email Draft
    with ai_col2:
        with st.container(border=True):
            st.markdown(
                """
                <div class="panel-header">Vendor Follow-Up Email Draft</div>
                <div class="panel-sub">
                    Drafts a concise email using only this invoice's facts.
                    Review and edit before copying — nothing is sent automatically.
                </div>
                """,
                unsafe_allow_html=True,
            )

            if st.button("Draft Email", key=f"draft_btn_{selected_id}", type="secondary"):
                with st.spinner("Drafting vendor follow-up email..."):
                    draft = ai.draft_vendor_email(selected_row)
                    st.session_state["email_drafts"][selected_id] = draft

            draft = st.session_state["email_drafts"].get(selected_id)
            if draft:
                st.write("")
                if draft["source"] == "gemini":
                    st.markdown(
                        f'<span class="meta-pill meta-pill-good">Generated by Gemini · {_esc(draft["model"])}</span>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown('<span class="meta-pill meta-pill-neutral">Template Fallback</span>', unsafe_allow_html=True)
                    st.caption(draft["notice"])

                edited_subject = st.text_input(
                    "Subject (editable)",
                    value=draft["subject"],
                    key=f"email_subj_{selected_id}",
                )
                edited_body = st.text_area(
                    "Body (editable)",
                    value=draft["body"],
                    height=245,
                    key=f"email_body_{selected_id}",
                )
                full_email = f"Subject: {edited_subject}\n\n{edited_body}"
                d_col1, d_col2 = st.columns([1.4, 1], vertical_alignment="center")
                with d_col1:
                    with st.expander("Copy-ready text"):
                        st.code(full_email, language=None)
                with d_col2:
                    st.download_button(
                        label="Download .txt",
                        data=full_email.encode("utf-8"),
                        file_name=f"followup_{selected_id.lower()}.txt",
                        mime="text/plain",
                        width="stretch",
                    )
            else:
                _html(
                    f"""
                    <div class="detail-card" style="background:#F8FAFC; border-style:dashed; margin-top:12px;">
                        <div class="detail-label">Recommended Next Action</div>
                        <div class="detail-text">{_esc(selected_row["suggested_action"])}</div>
                        <div style="font-size:0.78rem; color:#64748B; margin-top:8px;">
                            Click <strong>Draft Email</strong> above to generate an editable vendor follow-up message.
                        </div>
                    </div>
                    """
                )

    st.write("")

    # Deterministic Vendor Observations Table (wrapped HTML, zero clipping)
    with st.container(border=True):
        _html(
            """
            <div class="panel-header">Vendor Observations & Suggested Actions</div>
            <div class="panel-sub">Computed directly from reconciliation mismatches (no AI estimates). Prioritize highest ITC at risk first.</div>
            """
        )
        top_vendors_obs = vendor_df.sort_values(["itc_at_risk", "issue_count"], ascending=[False, False]).head(10).reset_index(drop=True)
        total_risk = float(issues_df["itc_at_risk"].sum())
        obs_rows_html = []
        for _, r in top_vendors_obs.iterrows():
            v_risk = float(r["itc_at_risk"])
            v_share = f"{(v_risk / total_risk * 100):.1f}%" if total_risk > 0 else "0.0%"
            risk_cls = "num risk-pos" if v_risk > 0 else "num risk-zero"
            obs_rows_html.append(
                f"<tr>"
                f'<td class="vendor-cell">{_esc(r["vendor_name"])}</td>'
                f'<td class="num" style="font-weight:600; color:#0F172A;">{int(r["issue_count"])}</td>'
                f"<td>{_render_status_badge(str(r['top_category']))}</td>"
                f'<td class="{risk_cls}">{_esc(reco.format_inr(v_risk))}</td>'
                f'<td class="num" style="color:#475569;">{v_share}</td>'
                f'<td class="action-cell">{_esc(r["suggested_action"])}</td>'
                f"</tr>"
            )
        _html(
            '<div class="saas-table-wrap">'
            '<table class="saas-table">'
            "<thead><tr>"
            "<th>Vendor</th>"
            '<th class="num">Issues</th>'
            "<th>Primary Issue</th>"
            '<th class="num">ITC at Risk</th>'
            '<th class="num">Risk Share</th>'
            "<th>Suggested Next Action</th>"
            "</tr></thead>"
            f"<tbody>{''.join(obs_rows_html)}</tbody>"
            "</table></div>"
        )


def main() -> None:
    _init_state()
    sidebar_tolerance = _render_sidebar()

    result_df: pd.DataFrame | None = st.session_state["result_df"]
    if result_df is None:
        _render_empty_state(sidebar_tolerance)
        return

    applied_tolerance = float(st.session_state["applied_tolerance"])

    # Alert clearly if the user adjusted tolerance after the last run (and allow 1-click re-run)
    if abs(sidebar_tolerance - applied_tolerance) > 1e-9 and st.session_state["books_raw_df"] is not None:
        tb_l, tb_r = st.columns([3.5, 1], vertical_alignment="center")
        with tb_l:
            st.markdown(
                f'<div class="tolerance-banner">'
                f"Rounding tolerance updated to <strong>{_esc(reco.format_inr(sidebar_tolerance))}</strong>. "
                f"Displayed results reflect <strong>{_esc(reco.format_inr(applied_tolerance))}</strong>."
                f"</div>",
                unsafe_allow_html=True,
            )
        with tb_r:
            if st.button("Re-run now", type="primary", width="stretch", key="rerun_tolerance_btn"):
                with st.spinner("Re-running reconciliation with updated tolerance..."):
                    _run_reconciliation(
                        st.session_state["books_raw_df"],
                        st.session_state["g2b_raw_df"],
                        st.session_state["data_label"],
                        sidebar_tolerance,
                    )
                st.rerun()

    summary = reco.compute_summary(result_df)
    total_books_tax = float(result_df["books_total_tax"].fillna(0).sum())
    risk_share = (summary["total_itc_at_risk"] / total_books_tax * 100) if total_books_tax > 0 else 0.0
    issue_cats_count = int(result_df.loc[result_df["category"] != "Matched", "category"].nunique())
    period_label = _compute_date_range_label(result_df)

    # Enterprise Header Bar
    h_left, h_right = st.columns([2.5, 1.35], vertical_alignment="center")
    with h_left:
        _html(
            f"""
            <div class="brand-row">
                {BRAND_SVG}
                <h1 class="brand-title">GST Reconciliation Assistant</h1>
            </div>
            <div class="pill-row">
                <span class="meta-pill meta-pill-neutral">{_esc(st.session_state["data_label"])}</span>
                <span class="meta-pill meta-pill-neutral">Period: {_esc(period_label)}</span>
                <span class="meta-pill">Tolerance: {_esc(reco.format_inr(applied_tolerance))}</span>
            </div>
            """
        )
    with h_right:
        dl1, dl2 = st.columns(2)
        with dl1:
            excel_bytes = st.session_state["excel_bytes"] or reco.build_excel_report(result_df)
            st.download_button(
                label="Download Excel",
                data=excel_bytes,
                file_name="gst_reconciliation_report.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                width="stretch",
            )
        with dl2:
            csv_bytes = st.session_state["full_csv_bytes"] or _df_to_csv_bytes(result_df)
            st.download_button(
                label="Export CSV",
                data=csv_bytes,
                file_name="gst_reconciliation_results.csv",
                mime="text/csv",
                width="stretch",
            )

    st.write("")

    # 4 Executive KPI Cards
    k1, k2, k3, k4 = st.columns(4, gap="medium")
    with k1:
        _render_kpi_card(
            "Total Invoices",
            f"{summary['total_invoices']:,}",
            f"Booked tax: {reco.format_inr(total_books_tax)}",
            dot_color=BLUE,
        )
    with k2:
        _render_kpi_card(
            "Matched Invoices",
            f"{summary['matched_count']:,}",
            f"{summary['match_rate']:.1f}% match rate within {reco.format_inr(applied_tolerance)}",
            dot_color=EMERALD,
            value_class="kpi-value-good",
            progress_pct=summary["match_rate"],
            progress_color=EMERALD,
        )
    with k3:
        _render_kpi_card(
            "Mismatched Invoices",
            f"{summary['issue_count']:,}",
            f"Across {issue_cats_count} discrepancy categor{'y' if issue_cats_count == 1 else 'ies'}"
            if issue_cats_count
            else "Zero discrepancies detected",
            dot_color=AMBER if summary["issue_count"] > 0 else EMERALD,
            value_class="kpi-value-amber" if summary["issue_count"] > 0 else "kpi-value-good",
        )
    with k4:
        _render_kpi_card(
            "ITC at Risk",
            reco.format_inr(summary["total_itc_at_risk"]),
            f"{risk_share:.1f}% of booked tax exposure",
            dot_color=CRIMSON if summary["total_itc_at_risk"] > 0 else EMERALD,
            value_class="kpi-value-risk" if summary["total_itc_at_risk"] > 0 else "kpi-value-good",
        )

    st.write("")

    tab_overview, tab_table, tab_ai = st.tabs([
        "Executive Overview",
        "Reconciliation Table",
        "AI Insights",
    ])
    with tab_overview:
        _render_overview_tab(result_df, summary)
    with tab_table:
        _render_table_tab(result_df, applied_tolerance)
    with tab_ai:
        _render_ai_insights_tab(result_df)

    _html(
        """
        <div class="app-footer">
            <span>GST Reconciliation Assistant · Deterministic Python &amp; pandas reconciliation engine</span>
            <span>AI is strictly read-only and never alters ITC calculations · Simplified 8-column schema</span>
        </div>
        """
    )


if __name__ == "__main__":
    main()
