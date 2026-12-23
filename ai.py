"""Vendor follow-up email drafting using the Gemini API (with template fallback).

Only the selected issue row's facts are sent to Gemini—never the whole dataset.
The user always reviews and edits the draft before copying; nothing is sent automatically.
"""

from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv

from reco import format_inr

load_dotenv()

DEFAULT_MODEL = "gemini-3.5-flash-lite"


def get_gemini_config() -> tuple[str | None, str]:
    """Read GEMINI_API_KEY and GEMINI_MODEL from env vars or Streamlit secrets."""
    # Re-load .env gently in case the user created/edited it after process start (does not override real env vars).
    load_dotenv(override=False)

    raw_key = os.getenv("GEMINI_API_KEY", "").strip()
    api_key = raw_key or None
    model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL

    # Also support Streamlit Community Cloud secrets when running inside Streamlit.
    try:
        import streamlit as st

        if not api_key and "GEMINI_API_KEY" in st.secrets:
            secret_key = str(st.secrets["GEMINI_API_KEY"]).strip()
            api_key = secret_key or None
        if not os.getenv("GEMINI_MODEL", "").strip() and "GEMINI_MODEL" in st.secrets:
            secret_model = str(st.secrets["GEMINI_MODEL"]).strip()
            if secret_model:
                model = secret_model
    except Exception:
        # Outside Streamlit or no secrets.toml configured — rely on environment variables.
        pass

    return api_key, model


def _build_template_email(row: dict[str, Any]) -> tuple[str, str]:
    """Deterministic fallback email template when no API key is set or Gemini fails."""
    vendor = row.get("vendor_name", "Vendor Team")
    invoice_no = row.get("invoice_ref", "N/A")
    category = row.get("category", "Mismatch")
    reason = row.get("reason", "")
    action = row.get("suggested_action", "Please review and confirm.")
    itc_risk = format_inr(row.get("itc_at_risk", 0.0))

    books_date = row.get("books_invoice_date") or "N/A"
    books_taxable = format_inr(row.get("books_taxable_value")) if row.get("books_taxable_value") is not None else "N/A"
    books_tax = format_inr(row.get("books_total_tax")) if row.get("books_total_tax") is not None else "N/A"

    g2b_date = row.get("g2b_invoice_date") or "Not found"
    g2b_taxable = format_inr(row.get("g2b_taxable_value")) if row.get("g2b_taxable_value") is not None else "Not found"
    g2b_tax = format_inr(row.get("g2b_total_tax")) if row.get("g2b_total_tax") is not None else "Not found"

    subject = f"GST Reconciliation Query: Invoice {invoice_no} ({category})"
    body = (
        f"Dear {vendor} Accounts Team,\n\n"
        f"While reconciling our purchase register with GSTR-2B, we noticed a discrepancy "
        f"for the following invoice:\n\n"
        f"- Invoice Number: {invoice_no}\n"
        f"- Issue Type: {category}\n"
        f"- Details: {reason}\n"
        f"- Purchase Register (Books): Date {books_date} | Taxable {books_taxable} | Tax {books_tax}\n"
        f"- GSTR-2B Reported: Date {g2b_date} | Taxable {g2b_taxable} | Tax {g2b_tax}\n"
        f"- ITC at Risk: {itc_risk}\n\n"
        f"Requested Action:\n{action}\n\n"
        f"Please share an update or corrected filing details at your earliest convenience "
        f"so we can close our monthly GST reconciliation smoothly.\n\n"
        f"Best regards,\n"
        f"Finance & Accounts Team"
    )
    return subject, body


def _row_facts_text(row: dict[str, Any]) -> str:
    """Serialize only the selected issue row's facts to send to Gemini."""
    return (
        f"Vendor Name: {row.get('vendor_name', '')}\n"
        f"Issue Category: {row.get('category', '')}\n"
        f"Invoice Reference: {row.get('invoice_ref', '')}\n"
        f"Books GSTIN: {row.get('books_gstin', 'N/A')}\n"
        f"GSTR-2B GSTIN: {row.get('g2b_gstin', 'N/A')}\n"
        f"Books Invoice No: {row.get('books_invoice_no', 'N/A')}\n"
        f"GSTR-2B Invoice No: {row.get('g2b_invoice_no', 'N/A')}\n"
        f"Books Invoice Date: {row.get('books_invoice_date', 'N/A')}\n"
        f"GSTR-2B Invoice Date: {row.get('g2b_invoice_date', 'N/A')}\n"
        f"Books Taxable Value: {format_inr(row.get('books_taxable_value')) if row.get('books_taxable_value') is not None else 'N/A'}\n"
        f"GSTR-2B Taxable Value: {format_inr(row.get('g2b_taxable_value')) if row.get('g2b_taxable_value') is not None else 'N/A'}\n"
        f"Books Total Tax: {format_inr(row.get('books_total_tax')) if row.get('books_total_tax') is not None else 'N/A'}\n"
        f"GSTR-2B Total Tax: {format_inr(row.get('g2b_total_tax')) if row.get('g2b_total_tax') is not None else 'N/A'}\n"
        f"ITC at Risk: {format_inr(row.get('itc_at_risk', 0.0))}\n"
        f"Reason: {row.get('reason', '')}\n"
        f"Suggested Next Action: {row.get('suggested_action', '')}"
    )


def draft_vendor_email(row: dict[str, Any]) -> dict[str, str]:
    """Draft a polite follow-up email for a single reconciliation issue row.

    Returns a dictionary with keys: subject, body, source, model, notice.
    """
    api_key, model = get_gemini_config()

    if not api_key:
        subject, body = _build_template_email(row)
        return {
            "subject": subject,
            "body": body,
            "source": "template",
            "model": "",
            "notice": "No GEMINI_API_KEY configured. Showing a template draft instead.",
        }

    prompt = (
        "You are a helpful Indian corporate finance assistant. Write a concise, polite, "
        "professional follow-up email to a vendor regarding a single GST reconciliation issue.\n"
        "Rules:\n"
        "- Use ONLY the facts provided below. Do not invent dates, amounts, or filing numbers.\n"
        "- Keep it under 180 words.\n"
        "- Format the response strictly as:\n"
        "Subject: <one line subject>\n\n"
        "<email body>\n\n"
        "Issue facts:\n"
        f"{_row_facts_text(row)}"
    )

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(model=model, contents=prompt)
        text = (response.text or "").strip()
        if not text:
            raise RuntimeError("Gemini returned an empty response.")

        if text.lower().startswith("subject:"):
            parts = text.split("\n", 1)
            subject = parts[0].split(":", 1)[1].strip()
            body = parts[1].strip() if len(parts) > 1 else ""
        else:
            subject = f"GST Reconciliation Query: Invoice {row.get('invoice_ref', '')}"
            body = text

        return {
            "subject": subject,
            "body": body,
            "source": "gemini",
            "model": model,
            "notice": f"Draft generated by Gemini ({model}) using only this invoice's facts.",
        }
    except Exception as exc:
        subject, body = _build_template_email(row)
        return {
            "subject": subject,
            "body": body,
            "source": "template",
            "model": model,
            "notice": f"Gemini API call failed ({exc}). Showing a template draft instead.",
        }
