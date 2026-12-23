"""Generate realistic dummy Purchase Register, GSTR-2B, and Answer Key CSVs.

Creates ~500 invoices across 25 fictional Indian vendors with a fixed random
seed and a known count of errors in every reconciliation category so we can
test and measure the accuracy of reco.py honestly.

Note: This uses a simplified 8-column flat table format, NOT the official
GST Portal GSTR-2B JSON/Excel schema.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

SEED = 42
DATA_DIR = Path(__file__).parent / "data"
BUYER_STATE_CODE = "27"

CATEGORY_COUNTS = {
    "Matched": 400,
    "Missing in GSTR-2B": 25,
    "Missing in books": 15,
    "Tax mismatch": 18,
    "Taxable value mismatch": 14,
    "GSTIN mismatch": 10,
    "Date mismatch": 10,
    "Duplicate invoice": 8,  # Creates 8 original (Matched) + 8 duplicate rows in books
}

VENDORS = [
    ("Aarav Industrial Supplies Pvt Ltd", "27AABCA1021A1Z5", "27"),
    ("Sahyadri Steel Traders", "27AABCS2042B1Z3", "27"),
    ("Kaveri Packaging Solutions", "29AABCK3063C1Z1", "29"),
    ("Deccan Logistics & Freight", "27AABCD4084D1Z9", "27"),
    ("Narmada Polymers LLP", "24AABCN5105E1Z7", "24"),
    ("Vindhya Electricals Pvt Ltd", "27AABCV6126F1Z5", "27"),
    ("Malabar Hardware Exports", "32AABCM7147G1Z3", "32"),
    ("Godavari Chemical Works", "36AABCG8168H1Z1", "36"),
    ("Indraprastha Office Tech", "07AABCI9189J1Z9", "07"),
    ("Cauvery Precision Tools", "33AABCC1210K1Z7", "33"),
    ("Konkan Marine Components", "27AABCK2231L1Z5", "27"),
    ("Satpura Paper Mills", "23AABCS3252M1Z3", "23"),
    ("Thar Solar Systems Pvt Ltd", "08AABCT4273N1Z1", "08"),
    ("Hooghly Fasteners Co", "19AABCH5294P1Z9", "19"),
    ("Pune Automation Labs", "27AABCP6315Q1Z7", "27"),
    ("Noida Cloud & IT Services", "09AABCN7336R1Z5", "09"),
    ("Surat Textile Machinery", "24AABCS8357S1Z3", "24"),
    ("Bengaluru Sensor Systems", "29AABCB9378T1Z1", "29"),
    ("Chennai Bearings House", "33AABCC1399U1Z9", "33"),
    ("Nagpur Agro Equipment", "27AABCN2410V1Z7", "27"),
    ("Hyderabad Lab Instruments", "36AABCH3431W1Z5", "36"),
    ("Kochi Safety Gear LLP", "32AABCK4452X1Z3", "32"),
    ("Jaipur Stone & Tiles", "08AABCJ5473Y1Z1", "08"),
    ("Mumbai Print & Media", "27AABCM6494Z1Z9", "27"),
    ("Ahmedabad Valves India", "24AABCA7515A1Z7", "24"),
]

GST_RATES = [0.05, 0.12, 0.18, 0.28]
START_DATE = date(2025, 4, 1)


def compute_tax(taxable_value: float, state_code: str, gst_rate: float) -> tuple[float, float, float]:
    total_tax = round(taxable_value * gst_rate, 2)
    if state_code == BUYER_STATE_CODE:
        half = round(total_tax / 2, 2)
        other_half = round(total_tax - half, 2)
        return 0.0, half, other_half
    return total_tax, 0.0, 0.0


def random_invoice_date(rng: random.Random) -> date:
    return START_DATE + timedelta(days=rng.randint(0, 260))


def make_invoice_no(prefix_idx: int, seq: int) -> str:
    prefixes = ["INV", "TAX", "GST", "BL", "SI"]
    prefix = prefixes[prefix_idx % len(prefixes)]
    return f"{prefix}/25-26/{seq:04d}"


def distort_invoice_format(inv_no: str, rng: random.Random) -> str:
    style = rng.choice(["lower_dash", "spaces", "extra_zeros", "no_sep_lower", "strip_zeros"])
    parts = inv_no.split("/")
    if len(parts) != 3:
        return inv_no.lower()
    prefix, fy, num = parts
    num_int = int(num)
    if style == "lower_dash":
        return f"{prefix.lower()}-{fy}-{num_int}"
    if style == "spaces":
        return f"  {prefix} {fy} {num_int:05d}  "
    if style == "extra_zeros":
        return f"{prefix}/{fy}/{num_int:06d}"
    if style == "no_sep_lower":
        return f"{prefix.lower()}{fy.replace('-', '')}{num}"
    return f"{prefix}/{fy}/{num_int}"


def distort_gstin_format(gstin: str, rng: random.Random) -> str:
    style = rng.choice(["lower", "spaces", "hyphen"])
    if style == "lower":
        return gstin.lower()
    if style == "spaces":
        return f" {gstin[:2]} {gstin[2:7]} {gstin[7:]} "
    return f"{gstin[:2]}-{gstin[2:12]}-{gstin[12:]}"


def mutate_gstin_one_char(gstin: str) -> str:
    chars = list(gstin)
    old_char = chars[9]
    chars[9] = str((int(old_char) + 1) % 10) if old_char.isdigit() else "9"
    return "".join(chars)


def generate_dataset(seed: int = SEED) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rng = random.Random(seed)
    books_rows: list[dict] = []
    gstr2b_rows: list[dict] = []
    answer_rows: list[dict] = []
    seq = 1

    def next_base_invoice(vendor_idx: int | None = None) -> dict:
        nonlocal seq
        idx = vendor_idx if vendor_idx is not None else rng.randrange(len(VENDORS))
        vendor_name, gstin, state_code = VENDORS[idx]
        inv_no = make_invoice_no(idx, seq)
        seq += 1
        inv_date = random_invoice_date(rng)
        taxable = round(rng.uniform(5_000, 180_000), 2)
        gst_rate = rng.choice(GST_RATES)
        igst, cgst, sgst = compute_tax(taxable, state_code, gst_rate)
        return {
            "vendor_name": vendor_name,
            "gstin": gstin,
            "state_code": state_code,
            "gst_rate": gst_rate,
            "invoice_no": inv_no,
            "invoice_date": inv_date.isoformat(),
            "taxable_value": taxable,
            "igst": igst,
            "cgst": cgst,
            "sgst": sgst,
        }

    def to_row(inv: dict, overrides: dict | None = None) -> dict:
        row = {
            "vendor_name": inv["vendor_name"],
            "gstin": inv["gstin"],
            "invoice_no": inv["invoice_no"],
            "invoice_date": inv["invoice_date"],
            "taxable_value": inv["taxable_value"],
            "igst": inv["igst"],
            "cgst": inv["cgst"],
            "sgst": inv["sgst"],
        }
        if overrides:
            row.update(overrides)
        return row

    # 1. Matched (400 invoices, including 45 format variants & 20 rounding <= Rs 1)
    for i in range(CATEGORY_COUNTS["Matched"]):
        inv = next_base_invoice()
        b_row = to_row(inv)
        g_overrides: dict = {}

        if i < 45:
            g_overrides["invoice_no"] = distort_invoice_format(inv["invoice_no"], rng)
            if i < 20:
                g_overrides["gstin"] = distort_gstin_format(inv["gstin"], rng)
        elif 45 <= i < 65:
            delta = rng.choice([-0.85, -0.50, -0.25, 0.20, 0.45, 0.90])
            g_overrides["taxable_value"] = round(inv["taxable_value"] + delta, 2)
            if inv["igst"] > 0:
                g_overrides["igst"] = round(inv["igst"] + (delta if abs(delta) <= 0.5 else 0.40), 2)
            else:
                g_overrides["cgst"] = round(inv["cgst"] + 0.25, 2)
                g_overrides["sgst"] = round(inv["sgst"] + 0.25, 2)

        g_row = to_row(inv, g_overrides)
        books_rows.append(b_row)
        gstr2b_rows.append(g_row)
        answer_rows.append({
            "expected_category": "Matched",
            "invoice_no_books": b_row["invoice_no"],
            "invoice_no_gstr2b": g_row["invoice_no"],
            "gstin_books": b_row["gstin"],
            "vendor_name": b_row["vendor_name"],
            "notes": "Format/rounding variation" if i < 65 else "Exact match",
        })

    # 2. Missing in GSTR-2B (25) + 3. Missing in books (15) with 3 typo pairs for agent discovery
    typo_pairs: list[tuple[dict, str]] = []
    for i in range(CATEGORY_COUNTS["Missing in GSTR-2B"]):
        inv = next_base_invoice()
        b_row = to_row(inv)
        books_rows.append(b_row)
        note = "Vendor has not reported invoice in GSTR-2B"
        if i < 3:
            parts = inv["invoice_no"].split("/")
            num_str = parts[2]
            if i == 0:
                typo_inv = f"{parts[0]}/{parts[1]}/{num_str[:-2]}{num_str[-1]}{num_str[-2]}"
                if typo_inv == inv["invoice_no"]:
                    typo_inv = f"{parts[0]}/{parts[1]}/{int(num_str) + 1:04d}"
            elif i == 1:
                typo_inv = f"BILL/{parts[1]}/{num_str}"
            else:
                typo_inv = f"{parts[0]}/{parts[1]}/{num_str}A"
            typo_pairs.append((inv, typo_inv))
            note = f"In books only; GSTR-2B has possible typo invoice {typo_inv}"
        answer_rows.append({
            "expected_category": "Missing in GSTR-2B",
            "invoice_no_books": b_row["invoice_no"],
            "invoice_no_gstr2b": "",
            "gstin_books": b_row["gstin"],
            "vendor_name": b_row["vendor_name"],
            "notes": note,
        })

    for i in range(CATEGORY_COUNTS["Missing in books"]):
        if i < len(typo_pairs):
            orig_inv, typo_inv = typo_pairs[i]
            g_row = to_row(orig_inv, {"invoice_no": typo_inv})
            note = f"GSTR-2B only; possible typo match for books invoice {orig_inv['invoice_no']}"
        else:
            inv = next_base_invoice()
            g_row = to_row(inv)
            note = "Reported in GSTR-2B but not yet recorded in purchase register"
        gstr2b_rows.append(g_row)
        answer_rows.append({
            "expected_category": "Missing in books",
            "invoice_no_books": "",
            "invoice_no_gstr2b": g_row["invoice_no"],
            "gstin_books": g_row["gstin"],
            "vendor_name": g_row["vendor_name"],
            "notes": note,
        })

    # 4. Tax mismatch (18: 12 books > GSTR-2B, 6 books < GSTR-2B)
    for i in range(CATEGORY_COUNTS["Tax mismatch"]):
        inv = next_base_invoice()
        b_row = to_row(inv)
        diff_amount = round(rng.uniform(120, 4500), 2)
        sign = -1.0 if i < 12 else 1.0
        note = "Books tax > GSTR-2B tax" if i < 12 else "Books tax < GSTR-2B tax"

        if inv["igst"] > 0:
            new_igst = max(0.0, round(inv["igst"] + sign * diff_amount, 2))
            if abs(new_igst - inv["igst"]) <= 1.0:
                new_igst = round(inv["igst"] + diff_amount, 2)
                note = "Books tax < GSTR-2B tax"
            g_overrides = {"igst": new_igst}
        else:
            half_diff = round(diff_amount / 2, 2)
            new_cgst = max(0.0, round(inv["cgst"] + sign * half_diff, 2))
            new_sgst = max(0.0, round(inv["sgst"] + sign * half_diff, 2))
            if abs((new_cgst + new_sgst) - (inv["cgst"] + inv["sgst"])) <= 1.0:
                new_cgst = round(inv["cgst"] + half_diff, 2)
                new_sgst = round(inv["sgst"] + half_diff, 2)
                note = "Books tax < GSTR-2B tax"
            g_overrides = {"cgst": new_cgst, "sgst": new_sgst}

        g_row = to_row(inv, g_overrides)
        books_rows.append(b_row)
        gstr2b_rows.append(g_row)
        answer_rows.append({
            "expected_category": "Tax mismatch",
            "invoice_no_books": b_row["invoice_no"],
            "invoice_no_gstr2b": g_row["invoice_no"],
            "gstin_books": b_row["gstin"],
            "vendor_name": b_row["vendor_name"],
            "notes": note,
        })

    # 5. Taxable value mismatch (14)
    for _ in range(CATEGORY_COUNTS["Taxable value mismatch"]):
        inv = next_base_invoice()
        b_row = to_row(inv)
        delta = round(rng.choice([-1, 1]) * rng.uniform(500, 12000), 2)
        new_taxable = max(100.0, round(inv["taxable_value"] + delta, 2))
        if abs(new_taxable - inv["taxable_value"]) <= 1.0:
            new_taxable = round(inv["taxable_value"] + 1500.0, 2)
        new_igst, new_cgst, new_sgst = compute_tax(new_taxable, inv["state_code"], inv["gst_rate"])
        g_row = to_row(inv, {
            "taxable_value": new_taxable,
            "igst": new_igst,
            "cgst": new_cgst,
            "sgst": new_sgst,
        })
        books_rows.append(b_row)
        gstr2b_rows.append(g_row)
        answer_rows.append({
            "expected_category": "Taxable value mismatch",
            "invoice_no_books": b_row["invoice_no"],
            "invoice_no_gstr2b": g_row["invoice_no"],
            "gstin_books": b_row["gstin"],
            "vendor_name": b_row["vendor_name"],
            "notes": "Taxable value differs by more than Rs 1",
        })

    # 6. GSTIN mismatch (10)
    for _ in range(CATEGORY_COUNTS["GSTIN mismatch"]):
        inv = next_base_invoice()
        b_row = to_row(inv)
        wrong_gstin = mutate_gstin_one_char(inv["gstin"])
        g_row = to_row(inv, {"gstin": wrong_gstin})
        books_rows.append(b_row)
        gstr2b_rows.append(g_row)
        answer_rows.append({
            "expected_category": "GSTIN mismatch",
            "invoice_no_books": b_row["invoice_no"],
            "invoice_no_gstr2b": g_row["invoice_no"],
            "gstin_books": b_row["gstin"],
            "vendor_name": b_row["vendor_name"],
            "notes": f"GSTIN in GSTR-2B ({wrong_gstin}) differs from books ({b_row['gstin']})",
        })

    # 7. Date mismatch (10)
    for _ in range(CATEGORY_COUNTS["Date mismatch"]):
        inv = next_base_invoice()
        b_row = to_row(inv)
        orig_date = date.fromisoformat(inv["invoice_date"])
        shifted = orig_date + timedelta(days=rng.choice([-15, -7, -3, 3, 7, 14, 21]))
        g_row = to_row(inv, {"invoice_date": shifted.isoformat()})
        books_rows.append(b_row)
        gstr2b_rows.append(g_row)
        answer_rows.append({
            "expected_category": "Date mismatch",
            "invoice_no_books": b_row["invoice_no"],
            "invoice_no_gstr2b": g_row["invoice_no"],
            "gstin_books": b_row["gstin"],
            "vendor_name": b_row["vendor_name"],
            "notes": f"Invoice date differs: books {b_row['invoice_date']} vs GSTR-2B {g_row['invoice_date']}",
        })

    # 8. Duplicate invoice (8)
    for _ in range(CATEGORY_COUNTS["Duplicate invoice"]):
        inv = next_base_invoice()
        original = to_row(inv)
        duplicate = to_row(inv, {"invoice_no": distort_invoice_format(inv["invoice_no"], rng)})
        books_rows.append(original)
        books_rows.append(duplicate)
        gstr2b_rows.append(to_row(inv))
        answer_rows.append({
            "expected_category": "Matched",
            "invoice_no_books": original["invoice_no"],
            "invoice_no_gstr2b": original["invoice_no"],
            "gstin_books": original["gstin"],
            "vendor_name": original["vendor_name"],
            "notes": "First occurrence of duplicated invoice",
        })
        answer_rows.append({
            "expected_category": "Duplicate invoice",
            "invoice_no_books": duplicate["invoice_no"],
            "invoice_no_gstr2b": "",
            "gstin_books": duplicate["gstin"],
            "vendor_name": duplicate["vendor_name"],
            "notes": f"Duplicate of {original['invoice_no']} in purchase register",
        })

    gstr2b_rng = random.Random(seed + 1)
    gstr2b_rng.shuffle(gstr2b_rows)

    columns = [
        "vendor_name",
        "gstin",
        "invoice_no",
        "invoice_date",
        "taxable_value",
        "igst",
        "cgst",
        "sgst",
    ]
    return pd.DataFrame(books_rows, columns=columns), pd.DataFrame(gstr2b_rows, columns=columns), pd.DataFrame(answer_rows)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    books_df, gstr2b_df, answer_df = generate_dataset(SEED)

    books_path = DATA_DIR / "purchase_register.csv"
    gstr2b_path = DATA_DIR / "gstr2b.csv"
    answer_path = DATA_DIR / "answer_key.csv"

    books_df.to_csv(books_path, index=False)
    gstr2b_df.to_csv(gstr2b_path, index=False)
    answer_df.to_csv(answer_path, index=False)

    print(f"Wrote {len(books_df)} rows to {books_path}")
    print(f"Wrote {len(gstr2b_df)} rows to {gstr2b_path}")
    print(f"Wrote {len(answer_df)} rows to {answer_path}")
    print("\nAnswer key counts:")
    print(answer_df["expected_category"].value_counts().to_string())


if __name__ == "__main__":
    main()
