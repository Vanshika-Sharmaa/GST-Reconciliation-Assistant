"""Pytest suite for deterministic reconciliation, validation, email fallback, and answer key."""

from __future__ import annotations

import io
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

import ai
import reco

DATA_DIR = Path(__file__).parent.parent / "data"


def _row(
    vendor: str = "Test Vendor",
    gstin: str = "27AABCT1234A1Z5",
    invoice_no: str = "INV/25-26/0001",
    invoice_date: str = "2025-05-10",
    taxable_value: float = 10000.0,
    igst: float = 0.0,
    cgst: float = 900.0,
    sgst: float = 900.0,
) -> dict:
    return {
        "vendor_name": vendor,
        "gstin": gstin,
        "invoice_no": invoice_no,
        "invoice_date": invoice_date,
        "taxable_value": taxable_value,
        "igst": igst,
        "cgst": cgst,
        "sgst": sgst,
    }


def test_normalization_helpers() -> None:
    assert reco.normalize_gstin(" 27-aabct 1234a1z5 ") == "27AABCT1234A1Z5"
    assert reco.normalize_invoice_no("inv/2025/0042") == "INV-2025-42"
    assert reco.normalize_invoice_no("INV 2025 00042") == "INV-2025-42"
    assert reco.normalize_invoice_no("  0042  ") == "42"
    assert reco.compact_invoice_key("inv/25-26/0001") == "INV25260001"
    assert reco.compact_invoice_key("INV25260001") == "INV25260001"


def test_format_inr() -> None:
    assert reco.format_inr(0) == "₹0.00"
    assert reco.format_inr(999.5) == "₹999.50"
    assert reco.format_inr(1234.56) == "₹1,234.56"
    assert reco.format_inr(123456.78) == "₹1,23,456.78"
    assert reco.format_inr(12345678.9) == "₹1,23,45,678.90"
    assert reco.format_inr(-4500.0) == "-₹4,500.00"


def test_matched_and_rounding_tolerance() -> None:
    books = pd.DataFrame([_row(invoice_no="INV/25-26/0005", taxable_value=10000.0, cgst=900.0, sgst=900.0)])
    g2b = pd.DataFrame([_row(
        gstin="27-aabct1234a1z5",
        invoice_no=" inv 25-26 00005 ",
        taxable_value=10000.80,
        cgst=900.40,
        sgst=900.40,
    )])
    res = reco.reconcile(books, g2b)
    assert len(res) == 1
    assert res.loc[0, "category"] == "Matched"
    assert res.loc[0, "itc_at_risk"] == 0.0


def test_missing_in_gstr2b_itc_at_risk() -> None:
    books = pd.DataFrame([_row(igst=1800.0, cgst=0.0, sgst=0.0)])
    g2b = pd.DataFrame([_row(invoice_no="INV/25-26/9999")])
    res = reco.reconcile(books, g2b)
    miss_2b = res[res["category"] == "Missing in GSTR-2B"].iloc[0]
    miss_books = res[res["category"] == "Missing in books"].iloc[0]
    assert miss_2b["itc_at_risk"] == 1800.0
    assert miss_books["itc_at_risk"] == 0.0


def test_tax_mismatch_excess_only() -> None:
    books = pd.DataFrame([
        _row(invoice_no="INV/1", cgst=1000.0, sgst=1000.0),
        _row(invoice_no="INV/2", cgst=800.0, sgst=800.0),
    ])
    g2b = pd.DataFrame([
        _row(invoice_no="INV/1", cgst=750.0, sgst=750.0),
        _row(invoice_no="INV/2", cgst=950.0, sgst=950.0),
    ])
    res = reco.reconcile(books, g2b).set_index("invoice_ref")
    assert res.loc["INV/1", "category"] == "Tax mismatch"
    assert res.loc["INV/1", "itc_at_risk"] == 500.0
    assert res.loc["INV/2", "category"] == "Tax mismatch"
    assert res.loc["INV/2", "itc_at_risk"] == 0.0


def test_taxable_value_mismatch() -> None:
    books = pd.DataFrame([_row(taxable_value=10000.0)])
    g2b = pd.DataFrame([_row(taxable_value=11500.0)])
    res = reco.reconcile(books, g2b)
    assert res.loc[0, "category"] == "Taxable value mismatch"
    assert res.loc[0, "itc_at_risk"] == 0.0


def test_gstin_mismatch() -> None:
    books = pd.DataFrame([_row(gstin="27AABCT1234A1Z5", cgst=900.0, sgst=900.0)])
    g2b = pd.DataFrame([_row(gstin="27AABCT1294A1Z5", cgst=900.0, sgst=900.0)])
    res = reco.reconcile(books, g2b)
    assert len(res) == 1
    assert res.loc[0, "category"] == "GSTIN mismatch"
    assert res.loc[0, "itc_at_risk"] == 1800.0


def test_date_mismatch() -> None:
    books = pd.DataFrame([_row(invoice_date="2025-05-10")])
    g2b = pd.DataFrame([_row(invoice_date="2025-05-18")])
    res = reco.reconcile(books, g2b)
    assert res.loc[0, "category"] == "Date mismatch"
    assert res.loc[0, "itc_at_risk"] == 0.0


def test_duplicate_invoice_including_separator_variants() -> None:
    books = pd.DataFrame([
        _row(invoice_no="INV/25-26/0010", cgst=500.0, sgst=500.0),
        _row(invoice_no="inv-25-26-10", cgst=500.0, sgst=500.0),
        _row(invoice_no="inv25260010", cgst=500.0, sgst=500.0),
    ])
    g2b = pd.DataFrame([_row(invoice_no="INV/25-26/0010", cgst=500.0, sgst=500.0)])
    res = reco.reconcile(books, g2b)
    counts = res["category"].value_counts().to_dict()
    assert counts["Matched"] == 1
    assert counts["Duplicate invoice"] == 2
    assert res[res["category"] == "Duplicate invoice"]["itc_at_risk"].sum() == 2000.0


def test_validation_errors_edge_cases() -> None:
    with pytest.raises(reco.ValidationError, match="empty"):
        reco.validate_and_prepare(pd.DataFrame(), "Books")

    bad_cols = pd.DataFrame([{"vendor_name": "A", "invoice_no": "1"}])
    with pytest.raises(reco.ValidationError, match="Missing required column"):
        reco.validate_and_prepare(bad_cols, "Books")

    bad_data = pd.DataFrame([
        _row(vendor="", invoice_date="not-a-date", taxable_value="abc", igst="-50"),
    ])
    with pytest.raises(reco.ValidationError) as exc_info:
        reco.validate_and_prepare(bad_data, "Books")
    msg = " ".join(exc_info.value.errors)
    assert "Blank values in 'vendor_name'" in msg
    assert "Invalid date(s)" in msg
    assert "Non-numeric value(s)" in msg
    assert "Negative value(s)" in msg


def test_excel_report_sheets_and_load_xlsx() -> None:
    books = pd.DataFrame([_row(invoice_no="INV/1"), _row(invoice_no="INV/2")])
    g2b = pd.DataFrame([_row(invoice_no="INV/1")])
    res = reco.reconcile(books, g2b)
    xlsx_bytes = reco.build_excel_report(res)

    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert wb.sheetnames == ["Summary", "All Results", "Issues Only"]
    assert wb["All Results"].max_row == 3
    assert wb["Issues Only"].max_row == 2

    buf = io.BytesIO()
    books.to_excel(buf, index=False)
    buf.seek(0)
    loaded = reco.load_table(buf, filename="books.xlsx")
    assert len(loaded) == 2


def test_email_template_fallback_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(ai, "get_gemini_config", lambda: (None, "gemini-3.5-flash-lite"))
    sample_row = {
        "vendor_name": "Test Vendor",
        "invoice_ref": "INV/25-26/001",
        "category": "Missing in GSTR-2B",
        "reason": "Not found in GSTR-2B.",
        "suggested_action": "Please upload invoice.",
        "itc_at_risk": 1800.0,
        "books_invoice_date": "2025-05-10",
        "books_taxable_value": 10000.0,
        "books_total_tax": 1800.0,
        "g2b_invoice_date": "",
        "g2b_taxable_value": None,
        "g2b_total_tax": None,
    }
    draft = ai.draft_vendor_email(sample_row)
    assert draft["source"] == "template"
    assert "No GEMINI_API_KEY configured" in draft["notice"]
    assert "INV/25-26/001" in draft["subject"]
    assert "₹1,800.00" in draft["body"]


def test_accuracy_against_answer_key() -> None:
    books = reco.load_table(DATA_DIR / "purchase_register.csv")
    g2b = reco.load_table(DATA_DIR / "gstr2b.csv")
    answer_key = pd.read_csv(DATA_DIR / "answer_key.csv", dtype=str, keep_default_na=False)

    res = reco.reconcile(books, g2b)
    assert len(res) == len(answer_key)

    expected_counts = answer_key["expected_category"].value_counts().to_dict()
    actual_counts = res["category"].value_counts().to_dict()

    def _record_sig(vendor: str, gstin: str, inv_b: str, inv_g: str) -> tuple[str, str, str, str]:
        return (
            vendor.strip().lower(),
            reco.normalize_gstin(gstin),
            reco.normalize_invoice_no(inv_b) if inv_b else "",
            reco.normalize_invoice_no(inv_g) if inv_g else "",
        )

    expected_map: dict[tuple[str, str, str, str], list[str]] = {}
    for _, r in answer_key.iterrows():
        sig = _record_sig(r["vendor_name"], r["gstin_books"], r["invoice_no_books"], r["invoice_no_gstr2b"])
        expected_map.setdefault(sig, []).append(r["expected_category"])

    correct = 0
    mismatches = []
    for _, r in res.iterrows():
        gstin = r["books_gstin"] or r["g2b_gstin"]
        sig = _record_sig(r["vendor_name"], gstin, r["books_invoice_no"], r["g2b_invoice_no"])
        exp_list = expected_map.get(sig, [])
        if r["category"] in exp_list:
            exp_list.remove(r["category"])
            correct += 1
        else:
            mismatches.append((r["id"], r["category"], r["invoice_ref"], sig))

    accuracy = (correct / len(answer_key)) * 100
    print(f"\nAnswer-key accuracy: {correct}/{len(answer_key)} ({accuracy:.2f}%)")
    print(f"Expected counts: {expected_counts}")
    print(f"Actual counts:   {actual_counts}")
    if mismatches:
        print(f"Mismatches: {mismatches[:5]}")

    assert accuracy == 100.0
    assert actual_counts == expected_counts
