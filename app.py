"""GST Reconciliation Assistant — Streamlit UI.

This file contains UI code only.
- Matching & validation logic lives in reco.py (plain Python + pandas, never AI).
- Vendor email drafting lives in ai.py (Gemini API with template fallback).
- Read-only issue investigation lives in agent.py (Gemini function calling, max 5 steps).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

import agent
import ai
import reco

DATA_DIR = Path(__file__).parent / "data"
SAMPLE_BOOKS_PATH = DATA_DIR / "purchase_register.csv"
SAMPLE_G2B_PATH = DATA_DIR / "gstr2b.csv"

CATEGORY_COLORS = {
    "Missing in GSTR-2B": "#B91C1C",
    "GSTIN mismatch": "#DC2626",
    "Duplicate invoice": "#9A3412",
    "Tax mismatch": "#D97706",
    "Taxable value mismatch": "#EA580C",
    "Date mismatch": "#2563EB",
    "Missing in books": "#475569",
    "Matched": "#047857",
}

st.set_page_config(
    page_title="GST Reconciliation Assistant",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
        .block-container { padding-top: 1.5rem; padding-bottom: 2.5rem; }
        .kpi-card {
            background: rgba(148, 163, 184, 0.10);
            border: 1px solid rgba(148, 163, 184, 0.28);
            border-radius: 10px;
            padding: 16px 18px;
            min-height: 112px;
        }
        .kpi-label {
            font-size: 0.78rem;
            font-weight: 600;
            color: inherit;
            opacity: 0.72;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            margin-bottom: 6px;
        }
        .kpi-value {
            font-size: 1.65rem;
            font-weight: 700;
            color: inherit;
            font-variant-numeric: tabular-nums;
            line-height: 1.2;
        }
        .kpi-risk { color: #EF4444; }
        .kpi-good { color: #10B981; }
        .kpi-sub {
            font-size: 0.78rem;
            color: inherit;
            opacity: 0.68;
            margin-top: 4px;
        }
        .section-title {
            font-size: 1.08rem;
            font-weight: 700;
            color: inherit;
            border-left: 3px solid #3B82F6;
            padding-left: 10px;
            margin-top: 0.6rem;
            margin-bottom: 0.6rem;
        }
        .info-pill {
            display: inline-block;
            padding: 2px 10px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            color: #FFFFFF;
            margin-bottom: 6px;
        }
        .stTextArea textarea {
            font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
            font-size: 0.88rem;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


def _init_state() -> None:
    defaults = {
        "result_df": None,
        "g2b_clean_df": None,
        "data_label": "",
        "email_drafts": {},
        "investigations": {},
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _run_reconciliation(books_raw: pd.DataFrame, g2b_raw: pd.DataFrame, label: str, tolerance: float) -> None:
    g2b_clean = reco.validate_and_prepare(g2b_raw, "GSTR-2B")
    result_df = reco.reconcile(books_raw, g2b_raw, tolerance=tolerance)
    st.session_state["result_df"] = result_df
    st.session_state["g2b_clean_df"] = g2b_clean
    st.session_state["data_label"] = label
    st.session_state["email_drafts"] = {}
    st.session_state["investigations"] = {}


def _load_sample_data(tolerance: float) -> bool:
    """Load sample CSVs safely and return True on success, False with UI error on failure."""
    try:
        books_raw = reco.load_table(SAMPLE_BOOKS_PATH)
        g2b_raw = reco.load_table(SAMPLE_G2B_PATH)
        _run_reconciliation(books_raw, g2b_raw, "Sample Dataset (FY 2025-26 dummy data)", tolerance)
        return True
    except reco.ValidationError as exc:
        st.error("Could not load sample data:\n" + "\n".join(f"- {e}" for e in exc.errors))
        return False


def _render_kpi_card(label: str, value: str, sub: str, value_class: str = "") -> None:
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value {value_class}">{value}</div>
            <div class="kpi-sub">{sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _build_comparison_df(row: dict, tolerance: float) -> tuple[pd.DataFrame, list[bool]]:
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
            diff_disp = "Differs" if has_diff else "Same"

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
        return [""] * len(s)

    return comp_df.style.apply(_row_style, axis=1)


def _render_sidebar() -> float:
    with st.sidebar:
        st.markdown("### GST Reconciliation")
        st.caption("Simplified 8-column CSV/Excel format (not the official GST Portal GSTR-2B file).")

        tolerance = st.number_input(
            "Rounding tolerance (₹)",
            min_value=0.0,
            max_value=50.0,
            value=reco.TOLERANCE,
            step=0.5,
            help="Differences within this rupee amount are treated as rounding and matched.",
        )

        st.markdown("---")
        st.markdown("#### Upload Files")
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

        if st.button("Run Reconciliation", type="primary", width="stretch", disabled=not (books_file and g2b_file)):
            try:
                books_raw = reco.load_table(books_file, filename=books_file.name)
                g2b_raw = reco.load_table(g2b_file, filename=g2b_file.name)
                _run_reconciliation(
                    books_raw,
                    g2b_raw,
                    f"Uploaded: {books_file.name} vs {g2b_file.name}",
                    tolerance,
                )
            except reco.ValidationError as exc:
                st.error("File validation failed:\n" + "\n".join(f"- {e}" for e in exc.errors))

        if st.button("Try with sample data", width="stretch"):
            _load_sample_data(tolerance)

        st.markdown("---")
        api_key, model = ai.get_gemini_config()
        if api_key:
            st.success(f"Gemini connected (`{model}`)")
        else:
            st.info("No `GEMINI_API_KEY` set. Email drafting uses a template; Investigate agent is disabled.")

        with st.expander("Required columns (8)"):
            st.code(", ".join(reco.REQUIRED_COLUMNS), language=None)
            st.caption("Accepted formats: `.csv`, `.xlsx`, `.xls`.")

    return tolerance


def _render_empty_state(tolerance: float) -> None:
    st.title("GST Reconciliation Assistant")
    st.write(
        "Match your company's **Purchase Register (Books)** against **GSTR-2B** "
        "to spot missing invoices, tax mismatches, duplicates, and **Input Tax Credit (ITC) at risk**."
    )
    st.info(
        "This tool uses a **simplified 8-column flat CSV/Excel format**, not the official GST Portal GSTR-2B JSON/Excel file."
    )

    col1, col2 = st.columns([1.2, 1])
    with col1:
        st.markdown("#### Quick Start")
        st.markdown(
            "1. Upload both CSV/Excel files in the left sidebar and click **Run Reconciliation**, or\n"
            "2. Click **Try with sample data** below to explore ~500 invoices across 25 fictional vendors."
        )
        if st.button("Try with sample data", type="primary", key="hero_sample_btn"):
            if _load_sample_data(tolerance):
                st.rerun()

    with col2:
        st.markdown("#### Required Columns")
        st.code("\n".join(reco.REQUIRED_COLUMNS), language=None)
        st.markdown("#### How Matching Works")
        st.markdown(
            "- **100% deterministic Python rules** (never AI) for matching & ITC at risk.\n"
            "- Normalizes GSTIN and invoice numbers (case, spaces, symbols, leading zeros).\n"
            "- One-to-one matching with **₹1.00 rounding tolerance**."
        )


def _render_charts(summary: dict) -> None:
    c1, c2 = st.columns(2)

    with c1:
        st.markdown('<div class="section-title">Issues by Category</div>', unsafe_allow_html=True)
        cat_df = summary["category_summary"]
        issue_cats = cat_df[cat_df["category"] != "Matched"].sort_values("count", ascending=True)
        if issue_cats.empty:
            st.success("No issues found — all invoices matched.")
        else:
            max_cat = float(issue_cats["count"].max())
            fig_cat = px.bar(
                issue_cats,
                x="count",
                y="category",
                orientation="h",
                color="category",
                color_discrete_map=CATEGORY_COLORS,
                text="count",
                labels={"count": "Number of Invoices", "category": ""},
            )
            fig_cat.update_layout(
                showlegend=False,
                height=340,
                margin=dict(l=10, r=45, t=12, b=30),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                xaxis=dict(range=[0, max_cat * 1.25], gridcolor="rgba(148,163,184,0.2)"),
                yaxis=dict(automargin=True),
            )
            fig_cat.update_traces(textposition="outside", cliponaxis=False)
            st.plotly_chart(fig_cat, width="stretch", theme="streamlit")

    with c2:
        st.markdown('<div class="section-title">Top 10 Vendors by ITC at Risk</div>', unsafe_allow_html=True)
        top_v = summary["top_vendors"].sort_values("itc_at_risk", ascending=True).copy()
        if top_v.empty:
            st.success("Zero ITC at risk across all vendors.")
        else:
            max_risk = float(top_v["itc_at_risk"].max())
            top_v["risk_label"] = top_v["itc_at_risk"].map(reco.format_inr)
            fig_v = px.bar(
                top_v,
                x="itc_at_risk",
                y="vendor_name",
                orientation="h",
                text="risk_label",
                color_discrete_sequence=["#3B82F6"],
                labels={"itc_at_risk": "ITC at Risk (₹)", "vendor_name": ""},
            )
            fig_v.update_layout(
                showlegend=False,
                height=340,
                margin=dict(l=10, r=70, t=12, b=30),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                xaxis=dict(range=[0, max_risk * 1.32], gridcolor="rgba(148,163,184,0.2)"),
                yaxis=dict(automargin=True),
            )
            fig_v.update_traces(textposition="outside", cliponaxis=False)
            st.plotly_chart(fig_v, width="stretch", theme="streamlit")


def _render_invoice_detail(selected_row: dict, tolerance: float) -> None:
    st.markdown("---")
    st.markdown('<div class="section-title">Selected Invoice — Books vs GSTR-2B</div>', unsafe_allow_html=True)

    cat = selected_row["category"]
    badge_color = CATEGORY_COLORS.get(cat, "#475569")
    st.markdown(
        f'<span class="info-pill" style="background:{badge_color};">{cat}</span> '
        f'<strong>{selected_row["id"]}</strong> · {selected_row["vendor_name"]} · '
        f'Invoice <code>{selected_row["invoice_ref"]}</code>',
        unsafe_allow_html=True,
    )

    m1, m2, m3 = st.columns([1, 2, 2])
    with m1:
        st.metric("ITC at Risk", reco.format_inr(selected_row["itc_at_risk"]))
    with m2:
        st.info(f"**Reason:** {selected_row['reason']}")
    with m3:
        st.warning(f"**Suggested Next Action:** {selected_row['suggested_action']}")

    comp_df, diff_flags = _build_comparison_df(selected_row, tolerance)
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

    st.markdown("#### Vendor Follow-Up Email Draft")
    st.caption(
        "Only this selected invoice's facts are sent to Gemini. "
        "Review and edit before copying — nothing is ever sent automatically."
    )

    row_id = selected_row["id"]
    if st.button("Draft Email", key=f"draft_btn_{row_id}"):
        with st.spinner("Drafting follow-up email..."):
            draft = ai.draft_vendor_email(selected_row)
            st.session_state["email_drafts"][row_id] = draft

    draft = st.session_state["email_drafts"].get(row_id)
    if draft:
        if draft["source"] == "gemini":
            st.success(draft["notice"])
        else:
            st.info(draft["notice"])

        edited_subject = st.text_input(
            "Subject (editable)",
            value=draft["subject"],
            key=f"email_subj_{row_id}",
        )
        edited_body = st.text_area(
            "Email Body (editable)",
            value=draft["body"],
            height=240,
            key=f"email_body_{row_id}",
        )
        with st.expander("Copy-ready text"):
            st.code(f"Subject: {edited_subject}\n\n{edited_body}", language=None)

    if cat != "Matched":
        st.markdown("#### Investigate This Issue (Read-Only AI Agent)")
        st.caption(
            "Gemini chooses which read-only GSTR-2B search tools to call (max 5 steps): "
            "search by amount, invoice number, or vendor. It never changes data or calculates amounts."
        )
        api_key, _ = ai.get_gemini_config()
        if not api_key:
            st.button(
                "Investigate",
                key=f"inv_btn_{row_id}",
                disabled=True,
                help="Add GEMINI_API_KEY to enable the investigation agent.",
            )
            st.info("Investigation agent disabled: configure `GEMINI_API_KEY` in `.env` or Streamlit secrets to enable it.")
        else:
            if st.button("Investigate", key=f"inv_btn_{row_id}", type="secondary"):
                with st.spinner("Investigating GSTR-2B with read-only tools (max 5 steps)..."):
                    inv_result = agent.investigate_issue(selected_row, st.session_state["g2b_clean_df"])
                    st.session_state["investigations"][row_id] = inv_result

        inv_result = st.session_state["investigations"].get(row_id)
        if inv_result:
            status = inv_result["status"]
            if status == "completed":
                st.success(
                    f"Investigation complete in **{inv_result['steps_used']}** tool step(s) "
                    f"using `{inv_result['model']}`."
                )
            elif status == "disabled":
                st.info(inv_result["conclusion"])
            else:
                st.error(inv_result["conclusion"])

            if inv_result["steps"]:
                st.markdown("**Tool Steps Taken**")
                for step in inv_result["steps"]:
                    args_str = ", ".join(f"{k}={v!r}" for k, v in step["args"].items())
                    label = f"Step {step['step']}: `{step['tool']}({args_str})` → {step['result_count']} match(es)"
                    with st.expander(label, expanded=False):
                        if step["matches"]:
                            st.dataframe(pd.DataFrame(step["matches"]), width="stretch", hide_index=True)
                        else:
                            st.caption("No matching rows found in GSTR-2B.")

            if status == "completed":
                st.markdown("**Suggested Cause & Evidence**")
                st.write(inv_result["conclusion"])


def main() -> None:
    _init_state()
    tolerance = _render_sidebar()

    result_df: pd.DataFrame | None = st.session_state["result_df"]
    if result_df is None:
        _render_empty_state(tolerance)
        return

    summary = reco.compute_summary(result_df)

    h1, h2 = st.columns([3.2, 1])
    with h1:
        st.title("GST Reconciliation Assistant")
        st.caption(
            f"{st.session_state['data_label']} · Tolerance: {reco.format_inr(tolerance)} · "
            "Deterministic matching (no AI used for numbers or classification)"
        )
    with h2:
        st.write("")
        excel_bytes = reco.build_excel_report(result_df)
        st.download_button(
            label="Download Excel Report",
            data=excel_bytes,
            file_name="gst_reconciliation_report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            width="stretch",
        )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        _render_kpi_card(
            "Total Invoices",
            f"{summary['total_invoices']:,}",
            f"{summary['matched_count']:,} matched cleanly",
        )
    with k2:
        rate_cls = "kpi-good" if summary["match_rate"] >= 85 else ""
        _render_kpi_card(
            "Match Rate",
            f"{summary['match_rate']:.1f}%",
            f"Within {reco.format_inr(tolerance)} rounding tolerance",
            value_class=rate_cls,
        )
    with k3:
        _render_kpi_card(
            "ITC at Risk",
            reco.format_inr(summary["total_itc_at_risk"]),
            "Missing in 2B, GSTIN, Duplicate & tax excess",
            value_class="kpi-risk" if summary["total_itc_at_risk"] > 0 else "kpi-good",
        )
    with k4:
        _render_kpi_card(
            "Issue Count",
            f"{summary['issue_count']:,}",
            "Need review or follow-up",
            value_class="kpi-risk" if summary["issue_count"] > 0 else "kpi-good",
        )

    st.write("")
    _render_charts(summary)

    st.markdown("---")
    st.markdown('<div class="section-title">Reconciliation Issues & Invoices</div>', unsafe_allow_html=True)

    f1, f2, f3 = st.columns([1.4, 1.2, 1.4])
    present_cats = [c for c in reco.CATEGORY_ORDER if c in set(result_df["category"])]
    default_cats = [c for c in present_cats if c != "Matched"]

    with f1:
        selected_cats = st.multiselect(
            "Category",
            options=present_cats,
            default=default_cats if default_cats else present_cats,
        )
    with f2:
        vendors = ["All vendors"] + sorted(result_df["vendor_name"].unique().tolist())
        selected_vendor = st.selectbox("Vendor", options=vendors)
    with f3:
        search_query = st.text_input(
            "Search invoice, vendor, GSTIN, or reason",
            placeholder="e.g. INV/25-26 or Aarav",
        )

    filtered = result_df.copy()
    if selected_cats:
        filtered = filtered[filtered["category"].isin(selected_cats)]
    else:
        filtered = filtered.iloc[0:0]

    if selected_vendor != "All vendors":
        filtered = filtered[filtered["vendor_name"] == selected_vendor]

    if search_query.strip():
        q = search_query.strip().lower()
        mask = (
            filtered["invoice_ref"].str.lower().str.contains(q, na=False)
            | filtered["vendor_name"].str.lower().str.contains(q, na=False)
            | filtered["gstin_ref"].str.lower().str.contains(q, na=False)
            | filtered["reason"].str.lower().str.contains(q, na=False)
            | filtered["id"].str.lower().str.contains(q, na=False)
        )
        filtered = filtered[mask]

    filtered = filtered.sort_values(by=["itc_at_risk", "category", "id"], ascending=[False, True, True])
    st.caption(f"Showing **{len(filtered)}** of {len(result_df)} rows.")

    if filtered.empty:
        st.info("No rows match the current filters. Try adjusting Category, Vendor, or Search.")
        return

    display_df = pd.DataFrame({
        "ID": filtered["id"],
        "Category": filtered["category"],
        "Vendor": filtered["vendor_name"],
        "Invoice No": filtered["invoice_ref"],
        "Books Date": filtered["books_invoice_date"].replace("", "—"),
        "2B Date": filtered["g2b_invoice_date"].replace("", "—"),
        "ITC at Risk": filtered["itc_at_risk"].map(reco.format_inr),
        "Reason": filtered["reason"],
    })
    st.dataframe(display_df, width="stretch", hide_index=True, height=340)

    option_ids = filtered["id"].tolist()
    row_lookup = filtered.set_index("id").to_dict(orient="index")

    def _format_option(rec_id: str) -> str:
        r = row_lookup[rec_id]
        return f"{rec_id} | {r['category']} | {r['vendor_name']} | {r['invoice_ref']} | {reco.format_inr(r['itc_at_risk'])}"

    selected_id = st.selectbox(
        "Select an invoice to inspect side-by-side",
        options=option_ids,
        format_func=_format_option,
    )
    selected_row = dict(row_lookup[selected_id])
    selected_row["id"] = selected_id
    _render_invoice_detail(selected_row, tolerance)


if __name__ == "__main__":
    main()
