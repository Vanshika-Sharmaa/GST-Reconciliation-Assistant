"""Deterministic GST reconciliation engine (plain Python + pandas, never AI).

Compares a company's Purchase Register ("books") against a simplified GSTR-2B
file one-to-one using normalized GSTIN and invoice numbers with a Rs 1.00
rounding tolerance.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import BinaryIO

import openpyxl
import pandas as pd
from openpyxl.styles import Font, PatternFill

REQUIRED_COLUMNS = [
    "vendor_name",
    "gstin",
    "invoice_no",
    "invoice_date",
    "taxable_value",
    "igst",
    "cgst",
    "sgst",
]
TEXT_COLUMNS = ["vendor_name", "gstin", "invoice_no"]
NUMERIC_COLUMNS = ["taxable_value", "igst", "cgst", "sgst"]
TOLERANCE = 1.0

CATEGORY_ORDER = [
    "Missing in GSTR-2B",
    "GSTIN mismatch",
    "Duplicate invoice",
    "Tax mismatch",
    "Taxable value mismatch",
    "Date mismatch",
    "Missing in books",
    "Matched",
]

SUGGESTED_ACTIONS = {
    "Matched": "No action needed. Safe to claim ITC.",
    "Missing in GSTR-2B": "Follow up with vendor to upload invoice in GSTR-1 so it appears in GSTR-2B; hold ITC claim until reflected.",
    "Missing in books": "Verify goods/services receipt and record invoice in the purchase register before claiming ITC.",
    "Tax mismatch": "Compare tax invoice with vendor's GSTR-1 filing and request amendment or debit/credit note; claim only lower eligible tax for now.",
    "Taxable value mismatch": "Confirm invoice taxable value against purchase order and tax invoice; ask vendor to amend GSTR-1 if incorrect.",
    "GSTIN mismatch": "Ask vendor to amend the buyer/supplier GSTIN in GSTR-1; hold ITC claim until GSTIN matches.",
    "Date mismatch": "Verify invoice date on the original bill and align books or ask vendor to confirm filing period.",
    "Duplicate invoice": "Verify if entered twice in purchase register and reverse/delete the duplicate entry to avoid double ITC claim.",
}


class ValidationError(Exception):
    """Raised when an uploaded Purchase Register or GSTR-2B file fails validation."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


def normalize_gstin(value: object) -> str:
    """Uppercase GSTIN and remove spaces, hyphens, and other symbols."""
    if value is None or pd.isna(value):
        return ""
    return re.sub(r"[^A-Z0-9]", "", str(value).strip().upper())


def normalize_invoice_no(value: object) -> str:
    """Normalize invoice number by uppercasing, dropping symbols, and stripping leading zeros.

    Example:
        'INV/2025/0042' -> 'INV-2025-42'
        'inv-2025-42'   -> 'INV-2025-42'
        'INV 00042'     -> 'INV-42'
        '0042'          -> '42'
    """
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip().upper()
    parts = re.findall(r"[A-Z]+|\d+", text)
    normalized_parts = []
    for part in parts:
        if part.isdigit():
            stripped = part.lstrip("0") or "0"
            normalized_parts.append(stripped)
        else:
            normalized_parts.append(part)
    return "-".join(normalized_parts)


def compact_invoice_key(value: object) -> str:
    """Fallback invoice key with all separators removed and leading zeros dropped."""
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip().upper()
    return re.sub(r"[^A-Z0-9]", "", text).lstrip("0") or "0"


def _clean_text(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value).strip()


def format_inr(amount: float | int | None) -> str:
    """Format a number in Indian currency notation, e.g. ₹12,34,567.89."""
    if amount is None or pd.isna(amount):
        return "₹0.00"
    value = float(amount)
    negative = value < 0
    abs_val = abs(value)
    integer_part, decimal_part = f"{abs_val:.2f}".split(".")

    if len(integer_part) <= 3:
        grouped = integer_part
    else:
        last_three = integer_part[-3:]
        rest = integer_part[:-3]
        chunks = []
        while len(rest) > 2:
            chunks.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            chunks.append(rest)
        chunks.reverse()
        grouped = ",".join(chunks) + "," + last_three

    prefix = "-₹" if negative else "₹"
    return f"{prefix}{grouped}.{decimal_part}"


def load_table(file_or_path: str | Path | BinaryIO, filename: str | None = None) -> pd.DataFrame:
    """Read a CSV or Excel file into a pandas DataFrame with clear errors."""
    name = filename
    if name is None and isinstance(file_or_path, (str, Path)):
        name = Path(file_or_path).name
    suffix = Path(name or "").suffix.lower()

    try:
        if suffix == ".csv":
            df = pd.read_csv(file_or_path, dtype=str, keep_default_na=False)
        elif suffix in {".xlsx", ".xls"}:
            df = pd.read_excel(file_or_path, dtype=str, keep_default_na=False)
        else:
            raise ValidationError([f"Unsupported file format '{suffix or 'unknown'}'. Upload a .csv or .xlsx file."])
    except ValidationError:
        raise
    except pd.errors.EmptyDataError as exc:
        raise ValidationError(["The uploaded file is empty."]) from exc
    except Exception as exc:
        raise ValidationError([f"Could not read file '{name or 'upload'}': {exc}"]) from exc

    return df


def validate_and_prepare(df: pd.DataFrame, label: str) -> pd.DataFrame:
    """Validate required columns, blanks, numbers, and dates, then return a clean copy."""
    errors: list[str] = []

    if df is None or df.empty:
        raise ValidationError([f"{label}: File is empty (0 data rows)."])

    cleaned_cols = [str(c).strip().lower() for c in df.columns]
    clean = df.copy()
    clean.columns = cleaned_cols

    missing_cols = [col for col in REQUIRED_COLUMNS if col not in clean.columns]
    if missing_cols:
        raise ValidationError([
            f"{label}: Missing required column(s): {', '.join(missing_cols)}. "
            f"Expected columns: {', '.join(REQUIRED_COLUMNS)}."
        ])

    clean = clean[REQUIRED_COLUMNS].copy().reset_index(drop=True)
    for col in TEXT_COLUMNS:
        clean[col] = clean[col].map(_clean_text)
        blank_rows = [int(i) + 2 for i in clean.index[clean[col] == ""]]
        if blank_rows:
            sample = ", ".join(map(str, blank_rows[:5]))
            more = f" (and {len(blank_rows) - 5} more)" if len(blank_rows) > 5 else ""
            errors.append(f"{label}: Blank values in '{col}' at row(s) {sample}{more}.")

    raw_dates = clean["invoice_date"].map(_clean_text)
    blank_date_rows = [int(i) + 2 for i in raw_dates.index[raw_dates == ""]]
    if blank_date_rows:
        sample = ", ".join(map(str, blank_date_rows[:5]))
        more = f" (and {len(blank_date_rows) - 5} more)" if len(blank_date_rows) > 5 else ""
        errors.append(f"{label}: Blank values in 'invoice_date' at row(s) {sample}{more}.")

    parsed_dates = pd.to_datetime(raw_dates, errors="coerce", format="mixed")
    bad_date_rows = [
        int(i) + 2
        for i in parsed_dates.index[parsed_dates.isna() & (raw_dates != "")]
    ]
    if bad_date_rows:
        sample = ", ".join(map(str, bad_date_rows[:5]))
        more = f" (and {len(bad_date_rows) - 5} more)" if len(bad_date_rows) > 5 else ""
        errors.append(f"{label}: Invalid date(s) in 'invoice_date' at row(s) {sample}{more}.")
    clean["invoice_date"] = parsed_dates.dt.strftime("%Y-%m-%d").fillna("")

    for col in NUMERIC_COLUMNS:
        raw_vals = clean[col].map(_clean_text)
        blank_num_rows = [int(i) + 2 for i in raw_vals.index[raw_vals == ""]]
        if blank_num_rows:
            sample = ", ".join(map(str, blank_num_rows[:5]))
            more = f" (and {len(blank_num_rows) - 5} more)" if len(blank_num_rows) > 5 else ""
            errors.append(f"{label}: Blank values in '{col}' at row(s) {sample}{more}.")

        sanitized = raw_vals.str.replace(",", "", regex=False).str.replace("₹", "", regex=False).str.strip()
        numeric_series = pd.to_numeric(sanitized, errors="coerce")
        bad_num_rows = [
            int(i) + 2
            for i in numeric_series.index[numeric_series.isna() & (raw_vals != "")]
        ]
        if bad_num_rows:
            sample = ", ".join(map(str, bad_num_rows[:5]))
            more = f" (and {len(bad_num_rows) - 5} more)" if len(bad_num_rows) > 5 else ""
            errors.append(f"{label}: Non-numeric value(s) in '{col}' at row(s) {sample}{more}.")

        neg_rows = [int(i) + 2 for i in numeric_series.index[numeric_series < 0]]
        if neg_rows:
            sample = ", ".join(map(str, neg_rows[:5]))
            more = f" (and {len(neg_rows) - 5} more)" if len(neg_rows) > 5 else ""
            errors.append(f"{label}: Negative value(s) in '{col}' at row(s) {sample}{more}.")

        clean[col] = numeric_series.fillna(0.0).round(2)

    if errors:
        raise ValidationError(errors)

    clean["total_tax"] = (clean["igst"] + clean["cgst"] + clean["sgst"]).round(2)
    clean["norm_gstin"] = clean["gstin"].map(normalize_gstin)
    clean["norm_invoice_no"] = clean["invoice_no"].map(normalize_invoice_no)
    clean["compact_invoice_no"] = clean["invoice_no"].map(compact_invoice_key)
    clean["source_row"] = clean.index + 2
    return clean


def _build_result_row(
    category: str,
    reason: str,
    books_row: pd.Series | None,
    g2b_row: pd.Series | None,
) -> dict:
    """Create a single standardized output row combining books and GSTR-2B fields."""
    has_b = books_row is not None
    has_g = g2b_row is not None

    b_taxable = float(books_row["taxable_value"]) if has_b else 0.0
    b_igst = float(books_row["igst"]) if has_b else 0.0
    b_cgst = float(books_row["cgst"]) if has_b else 0.0
    b_sgst = float(books_row["sgst"]) if has_b else 0.0
    b_total_tax = float(books_row["total_tax"]) if has_b else 0.0

    g_taxable = float(g2b_row["taxable_value"]) if has_g else 0.0
    g_igst = float(g2b_row["igst"]) if has_g else 0.0
    g_cgst = float(g2b_row["cgst"]) if has_g else 0.0
    g_sgst = float(g2b_row["sgst"]) if has_g else 0.0
    g_total_tax = float(g2b_row["total_tax"]) if has_g else 0.0

    if category in {"Missing in GSTR-2B", "GSTIN mismatch", "Duplicate invoice"}:
        itc_at_risk = round(b_total_tax, 2) if has_b else 0.0
    elif category == "Tax mismatch":
        itc_at_risk = round(max(0.0, b_total_tax - g_total_tax), 2)
    else:
        itc_at_risk = 0.0

    vendor_name = books_row["vendor_name"] if has_b else g2b_row["vendor_name"]
    invoice_ref = books_row["invoice_no"] if has_b else g2b_row["invoice_no"]
    gstin_ref = books_row["gstin"] if has_b else g2b_row["gstin"]

    return {
        "category": category,
        "vendor_name": vendor_name,
        "invoice_ref": invoice_ref,
        "gstin_ref": gstin_ref,
        "itc_at_risk": itc_at_risk,
        "reason": reason,
        "suggested_action": SUGGESTED_ACTIONS[category],
        "books_vendor_name": books_row["vendor_name"] if has_b else "",
        "books_gstin": books_row["gstin"] if has_b else "",
        "books_invoice_no": books_row["invoice_no"] if has_b else "",
        "books_invoice_date": books_row["invoice_date"] if has_b else "",
        "books_taxable_value": round(b_taxable, 2) if has_b else None,
        "books_igst": round(b_igst, 2) if has_b else None,
        "books_cgst": round(b_cgst, 2) if has_b else None,
        "books_sgst": round(b_sgst, 2) if has_b else None,
        "books_total_tax": round(b_total_tax, 2) if has_b else None,
        "g2b_vendor_name": g2b_row["vendor_name"] if has_g else "",
        "g2b_gstin": g2b_row["gstin"] if has_g else "",
        "g2b_invoice_no": g2b_row["invoice_no"] if has_g else "",
        "g2b_invoice_date": g2b_row["invoice_date"] if has_g else "",
        "g2b_taxable_value": round(g_taxable, 2) if has_g else None,
        "g2b_igst": round(g_igst, 2) if has_g else None,
        "g2b_cgst": round(g_cgst, 2) if has_g else None,
        "g2b_sgst": round(g_sgst, 2) if has_g else None,
        "g2b_total_tax": round(g_total_tax, 2) if has_g else None,
        "diff_taxable": round(b_taxable - g_taxable, 2),
        "diff_igst": round(b_igst - g_igst, 2),
        "diff_cgst": round(b_cgst - g_cgst, 2),
        "diff_sgst": round(b_sgst - g_sgst, 2),
        "diff_total_tax": round(b_total_tax - g_total_tax, 2),
    }


def _classify_pair(b_row: pd.Series, g_row: pd.Series, tolerance: float) -> tuple[str, str]:
    """Classify a matched (books, GSTR-2B) invoice pair."""
    if b_row["norm_gstin"] != g_row["norm_gstin"]:
        return (
            "GSTIN mismatch",
            f"GSTIN differs: books has {b_row['gstin']} vs GSTR-2B has {g_row['gstin']}.",
        )

    taxable_diff = round(float(b_row["taxable_value"]) - float(g_row["taxable_value"]), 2)
    if abs(taxable_diff) > tolerance:
        return (
            "Taxable value mismatch",
            f"Taxable value differs by {format_inr(taxable_diff)} (books {format_inr(b_row['taxable_value'])} vs GSTR-2B {format_inr(g_row['taxable_value'])}).",
        )

    total_tax_diff = round(float(b_row["total_tax"]) - float(g_row["total_tax"]), 2)
    igst_diff = round(float(b_row["igst"]) - float(g_row["igst"]), 2)
    cgst_diff = round(float(b_row["cgst"]) - float(g_row["cgst"]), 2)
    sgst_diff = round(float(b_row["sgst"]) - float(g_row["sgst"]), 2)
    if (
        abs(total_tax_diff) > tolerance
        or abs(igst_diff) > tolerance
        or abs(cgst_diff) > tolerance
        or abs(sgst_diff) > tolerance
    ):
        return (
            "Tax mismatch",
            f"Tax differs by {format_inr(total_tax_diff)} (books {format_inr(b_row['total_tax'])} vs GSTR-2B {format_inr(g_row['total_tax'])}).",
        )

    if b_row["invoice_date"] != g_row["invoice_date"]:
        return (
            "Date mismatch",
            f"Invoice date differs: books {b_row['invoice_date']} vs GSTR-2B {g_row['invoice_date']}.",
        )

    return ("Matched", "GSTIN, invoice number, date, taxable value, and tax match within Rs 1 tolerance.")


def reconcile(
    books_df: pd.DataFrame,
    gstr2b_df: pd.DataFrame,
    tolerance: float = TOLERANCE,
) -> pd.DataFrame:
    """Reconcile validated Purchase Register and GSTR-2B DataFrames one-to-one."""
    books = validate_and_prepare(books_df, "Purchase Register")
    g2b = validate_and_prepare(gstr2b_df, "GSTR-2B")

    results: list[dict] = []
    used_books: set[int] = set()
    used_g2b: set[int] = set()

    # Step 1: Flag duplicate invoices within Purchase Register (same GSTIN + normalized invoice_no
    # or same GSTIN + compact invoice key when separators were omitted on one copy).
    seen_books_norm: dict[tuple[str, str], str] = {}
    seen_books_compact: dict[tuple[str, str], str] = {}
    for b_idx, b_row in books.iterrows():
        norm_key = (b_row["norm_gstin"], b_row["norm_invoice_no"])
        compact_key = (b_row["norm_gstin"], b_row["compact_invoice_no"])
        if norm_key in seen_books_norm:
            used_books.add(int(b_idx))
            results.append(_build_result_row(
                "Duplicate invoice",
                f"Duplicate entry in purchase register matching earlier invoice {seen_books_norm[norm_key]}.",
                b_row,
                None,
            ))
        elif compact_key in seen_books_compact:
            used_books.add(int(b_idx))
            results.append(_build_result_row(
                "Duplicate invoice",
                f"Duplicate entry in purchase register matching earlier invoice {seen_books_compact[compact_key]}.",
                b_row,
                None,
            ))
        else:
            seen_books_norm[norm_key] = b_row["invoice_no"]
            seen_books_compact[compact_key] = b_row["invoice_no"]

    # Also detect duplicate rows inside GSTR-2B itself to preserve strict 1-to-1 matching.
    seen_g2b_norm: dict[tuple[str, str], str] = {}
    seen_g2b_compact: dict[tuple[str, str], str] = {}
    for g_idx, g_row in g2b.iterrows():
        norm_key = (g_row["norm_gstin"], g_row["norm_invoice_no"])
        compact_key = (g_row["norm_gstin"], g_row["compact_invoice_no"])
        if norm_key in seen_g2b_norm:
            used_g2b.add(int(g_idx))
            results.append(_build_result_row(
                "Duplicate invoice",
                f"Duplicate entry in GSTR-2B matching earlier invoice {seen_g2b_norm[norm_key]}.",
                None,
                g_row,
            ))
        elif compact_key in seen_g2b_compact:
            used_g2b.add(int(g_idx))
            results.append(_build_result_row(
                "Duplicate invoice",
                f"Duplicate entry in GSTR-2B matching earlier invoice {seen_g2b_compact[compact_key]}.",
                None,
                g_row,
            ))
        else:
            seen_g2b_norm[norm_key] = g_row["invoice_no"]
            seen_g2b_compact[compact_key] = g_row["invoice_no"]

    # Step 2: Primary one-to-one match on (norm_gstin, norm_invoice_no).
    g2b_by_key: dict[tuple[str, str], list[int]] = {}
    for g_idx, g_row in g2b.iterrows():
        if int(g_idx) in used_g2b:
            continue
        key = (g_row["norm_gstin"], g_row["norm_invoice_no"])
        g2b_by_key.setdefault(key, []).append(int(g_idx))

    for b_idx, b_row in books.iterrows():
        if int(b_idx) in used_books:
            continue
        key = (b_row["norm_gstin"], b_row["norm_invoice_no"])
        candidates = g2b_by_key.get(key)
        if candidates:
            g_idx = candidates.pop(0)
            used_books.add(int(b_idx))
            used_g2b.add(g_idx)
            category, reason = _classify_pair(b_row, g2b.loc[g_idx], tolerance)
            results.append(_build_result_row(category, reason, b_row, g2b.loc[g_idx]))

    # Step 3: Fallback one-to-one match on (norm_gstin, compact_invoice_no).
    g2b_by_compact: dict[tuple[str, str], list[int]] = {}
    for g_idx, g_row in g2b.iterrows():
        if int(g_idx) in used_g2b:
            continue
        key = (g_row["norm_gstin"], g_row["compact_invoice_no"])
        g2b_by_compact.setdefault(key, []).append(int(g_idx))

    for b_idx, b_row in books.iterrows():
        if int(b_idx) in used_books:
            continue
        key = (b_row["norm_gstin"], b_row["compact_invoice_no"])
        candidates = g2b_by_compact.get(key)
        if candidates:
            g_idx = candidates.pop(0)
            used_books.add(int(b_idx))
            used_g2b.add(g_idx)
            category, reason = _classify_pair(b_row, g2b.loc[g_idx], tolerance)
            results.append(_build_result_row(category, reason, b_row, g2b.loc[g_idx]))

    # Step 4: Detect GSTIN mismatch among remaining unmatched rows.
    g2b_by_inv: dict[str, list[int]] = {}
    for g_idx, g_row in g2b.iterrows():
        if int(g_idx) in used_g2b:
            continue
        g2b_by_inv.setdefault(g_row["norm_invoice_no"], []).append(int(g_idx))

    for b_idx, b_row in books.iterrows():
        if int(b_idx) in used_books:
            continue
        candidates = g2b_by_inv.get(b_row["norm_invoice_no"], [])
        match_pos = None
        for pos, g_idx in enumerate(candidates):
            if g_idx in used_g2b:
                continue
            g_row = g2b.loc[g_idx]
            amounts_match = (
                abs(float(b_row["taxable_value"]) - float(g_row["taxable_value"])) <= tolerance
                and abs(float(b_row["total_tax"]) - float(g_row["total_tax"])) <= tolerance
            )
            same_vendor = b_row["vendor_name"].lower() == g_row["vendor_name"].lower()
            if amounts_match or same_vendor:
                match_pos = pos
                break
        if match_pos is not None:
            g_idx = candidates.pop(match_pos)
            used_books.add(int(b_idx))
            used_g2b.add(g_idx)
            category, reason = _classify_pair(b_row, g2b.loc[g_idx], tolerance)
            results.append(_build_result_row(category, reason, b_row, g2b.loc[g_idx]))

    # Step 5: Unmatched in Purchase Register -> Missing in GSTR-2B
    for b_idx, b_row in books.iterrows():
        if int(b_idx) in used_books:
            continue
        results.append(_build_result_row(
            "Missing in GSTR-2B",
            "Invoice exists in purchase register but was not found in GSTR-2B.",
            b_row,
            None,
        ))

    # Step 6: Unmatched in GSTR-2B -> Missing in books
    for g_idx, g_row in g2b.iterrows():
        if int(g_idx) in used_g2b:
            continue
        results.append(_build_result_row(
            "Missing in books",
            "Invoice was reported in GSTR-2B but is missing from the purchase register.",
            None,
            g_row,
        ))

    result_df = pd.DataFrame(results)
    result_df.insert(0, "id", [f"REC-{i + 1:04d}" for i in range(len(result_df))])
    return result_df


def compute_summary(result_df: pd.DataFrame) -> dict:
    """Compute high-level KPIs, category breakdown, and top 10 vendors by ITC at risk."""
    total_invoices = len(result_df)
    matched_count = int((result_df["category"] == "Matched").sum()) if total_invoices else 0
    issue_count = total_invoices - matched_count
    match_rate = round((matched_count / total_invoices) * 100, 1) if total_invoices else 0.0
    total_itc_at_risk = round(float(result_df["itc_at_risk"].sum()), 2) if total_invoices else 0.0

    cat_summary = (
        result_df.groupby("category", as_index=False)
        .agg(count=("id", "count"), itc_at_risk=("itc_at_risk", "sum"))
    )
    cat_summary["itc_at_risk"] = cat_summary["itc_at_risk"].round(2)

    vendor_summary = (
        result_df[result_df["itc_at_risk"] > 0]
        .groupby("vendor_name", as_index=False)
        .agg(issue_count=("id", "count"), itc_at_risk=("itc_at_risk", "sum"))
        .sort_values("itc_at_risk", ascending=False)
        .head(10)
    )
    vendor_summary["itc_at_risk"] = vendor_summary["itc_at_risk"].round(2)

    return {
        "total_invoices": total_invoices,
        "matched_count": matched_count,
        "issue_count": issue_count,
        "match_rate": match_rate,
        "total_itc_at_risk": total_itc_at_risk,
        "category_summary": cat_summary,
        "top_vendors": vendor_summary,
    }


def _style_header_row(ws: openpyxl.worksheet.worksheet.Worksheet, row_idx: int = 1) -> None:
    fill = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
    font = Font(color="FFFFFF", bold=True)
    for cell in ws[row_idx]:
        cell.fill = fill
        cell.font = font


def _auto_fit_columns(ws: openpyxl.worksheet.worksheet.Worksheet, max_width: int = 42) -> None:
    for col_cells in ws.columns:
        max_len = 0
        col_letter = col_cells[0].column_letter
        for cell in col_cells:
            val = "" if cell.value is None else str(cell.value)
            if len(val) > max_len:
                max_len = len(val)
        ws.column_dimensions[col_letter].width = min(max(max_len + 2, 12), max_width)


def build_excel_report(result_df: pd.DataFrame) -> bytes:
    """Generate an Excel workbook (.xlsx) with Summary, All Results, and Issues Only sheets."""
    summary = compute_summary(result_df)
    buffer = io.BytesIO()

    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        kpi_df = pd.DataFrame([
            {"Metric": "Total Invoices", "Value": summary["total_invoices"]},
            {"Metric": "Matched Invoices", "Value": summary["matched_count"]},
            {"Metric": "Issue Count", "Value": summary["issue_count"]},
            {"Metric": "Match Rate (%)", "Value": summary["match_rate"]},
            {"Metric": "Total ITC at Risk (INR)", "Value": summary["total_itc_at_risk"]},
        ])
        kpi_df.to_excel(writer, sheet_name="Summary", index=False, startrow=0)

        cat_start = len(kpi_df) + 3
        summary["category_summary"].to_excel(writer, sheet_name="Summary", index=False, startrow=cat_start)

        vendor_start = cat_start + len(summary["category_summary"]) + 3
        summary["top_vendors"].to_excel(writer, sheet_name="Summary", index=False, startrow=vendor_start)

        result_df.to_excel(writer, sheet_name="All Results", index=False)

        issues_df = result_df[result_df["category"] != "Matched"].copy()
        issues_df.to_excel(writer, sheet_name="Issues Only", index=False)

        wb = writer.book
        ws_sum = wb["Summary"]
        _style_header_row(ws_sum, 1)
        _style_header_row(ws_sum, cat_start + 1)
        _style_header_row(ws_sum, vendor_start + 1)
        _auto_fit_columns(ws_sum)

        for sheet_name in ("All Results", "Issues Only"):
            ws = wb[sheet_name]
            _style_header_row(ws, 1)
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            _auto_fit_columns(ws)

    buffer.seek(0)
    return buffer.getvalue()
