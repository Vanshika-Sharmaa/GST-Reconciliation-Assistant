
# GST Reconciliation Assistant

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://gst-reconciliation-assistant-dptwyzuxhd9bwugod4xeaz.streamlit.app/)

🚀 **Live Demo:** [Click Here to Try the GST Reconciliation Assistant](https://gst-reconciliation-assistant-dptwyzuxhd9bwugod4xeaz.streamlit.app/)

---


A simple, readable tool built with **Python, pandas, Streamlit, Plotly, openpyxl, and pytest** to reconcile a company's **Purchase Register (Books)** against a **simplified GSTR-2B** file, calculate **Input Tax Credit (ITC) at risk**, draft vendor follow-up emails, and investigate discrepancies with a read-only Gemini agent.

> **Important Format Note:** This project uses a **simplified 8-column flat CSV/Excel table** (`vendor_name`, `gstin`, `invoice_no`, `invoice_date`, `taxable_value`, `igst`, `cgst`, `sgst`), **not** the official GST Portal GSTR-2B JSON/Excel file format.

---

## Problem

Under Indian GST, a company can claim Input Tax Credit (ITC) on its business purchases. To claim it safely, it must match its internal purchase register against **GSTR-2B** (what vendors reported in GSTR-1). Missing invoices, GSTIN typos, tax differences, or duplicate entries put ITC money at risk.

A finance team member needs to quickly see:
1. **What is wrong** (by mismatch category),
2. **How much ITC money is at risk** (in Indian rupee format), and
3. **What to do next** (suggested action and vendor follow-up email).

## Who Uses It

- Accounts Payable / Finance Executives doing monthly GST reconciliation.
- Chartered Accountants or GST consultants reviewing client purchase data.
- Students or engineers demonstrating deterministic reconciliation plus safe, bounded AI tool use.

---

## Screenshots

These screenshots were captured directly while clicking through the running app (`http://localhost:8501`) with the included synthetic sample dataset:

### Side-by-Side Comparison (`Missing in GSTR-2B`) & Disabled Investigation Agent
Shows all 4 columns (`Field`, `Purchase Register (Books)`, `GSTR-2B (Vendor)`, `Difference`) with missing GSTR-2B cells rendered as `—`, `One side missing` on numeric rows, full red highlighting, `Draft Email`, and the `Investigate` button safely disabled when `GEMINI_API_KEY` is not set.

![Side-by-side Missing in GSTR-2B comparison and Investigation Agent section](screenshots/side_by_side_and_agent.png)

### Filtered Issues Table (`Tax mismatch`) & Side-by-Side View (Before Dark-Mode Chart/CSS Fix)
Shows category filtering (`Tax mismatch`), invoice selector dropdown, and highlighted IGST difference on `REC-0407` (`Hooghly Fasteners Co`).

![Filtered Tax mismatch table and side-by-side IGST difference](screenshots/filtered_tax_mismatch.png)

---

## How Matching Works (Plain Code, Never AI)

All validation, normalization, matching, classification, and ITC-at-risk calculations live in `reco.py` using deterministic Python and pandas.

### 1. Validation
Uploaded `.csv`, `.xlsx`, or `.xls` files are validated for:
- Empty files / 0 data rows
- All 8 required columns (case-insensitive header trimming):
  `vendor_name`, `gstin`, `invoice_no`, `invoice_date`, `taxable_value`, `igst`, `cgst`, `sgst`
- Blank values in text, date, or numeric columns
- Unparseable dates (`invoice_date`)
- Non-numeric or negative values in `taxable_value`, `igst`, `cgst`, `sgst` (commas and `₹` are stripped before parsing)

Errors are returned with clear Excel row numbers (header = row 1, first data row = row 2).

### 2. Normalization
- **GSTIN:** uppercased, spaces/hyphens/symbols removed (`27-aabct 1234a1z5` → `27AABCT1234A1Z5`).
- **Invoice Number:** uppercased, split into letter/digit groups with leading zeros stripped (`inv/2025/0042` → `INV-2025-42`, `INV 2025 00042` → `INV-2025-42`).
- **Fallback Compact Key:** removes all separators (`inv25260001` → `INV25260001`) so invoices with omitted slashes/hyphens still match one-to-one and duplicates are still caught.

### 3. One-to-One Matching Order (₹1.00 Rounding Tolerance)
1. **Duplicate detection:** Any repeated `(norm_gstin, norm_invoice_no)` or `(norm_gstin, compact_invoice_no)` inside the Purchase Register (or inside GSTR-2B) is flagged as `Duplicate invoice` so the first entry matches cleanly one-to-one.
2. **Primary match:** `(norm_gstin, norm_invoice_no)`.
3. **Fallback match:** `(norm_gstin, compact_invoice_no)` for separator-less invoice numbers.
4. **GSTIN mismatch check:** Remaining unmatched rows sharing `norm_invoice_no` and either matching amounts (within tolerance) or matching `vendor_name`.
5. **Unmatched books rows:** `Missing in GSTR-2B`.
6. **Unmatched GSTR-2B rows:** `Missing in books`.

### 4. Categories & ITC at Risk Rules

| Category | Meaning | ITC at Risk |
|---|---|---|
| `Matched` | GSTIN, invoice number, date, taxable value, and tax match within ₹1 | ₹0.00 |
| `Missing in GSTR-2B` | In books only, not reported by vendor | Full books tax (`igst + cgst + sgst`) |
| `GSTIN mismatch` | Invoice matched, but GSTIN differs | Full books tax |
| `Duplicate invoice` | Entered more than once in books (or GSTR-2B) | Full books tax (for books duplicate) |
| `Tax mismatch` | Taxable value matches, tax differs by > ₹1 | Only excess: `max(0, books_tax - g2b_tax)` |
| `Taxable value mismatch` | Taxable value differs by > ₹1 | ₹0.00 |
| `Date mismatch` | Amounts/GSTIN match, invoice date differs | ₹0.00 |
| `Missing in books` | In GSTR-2B only, not entered in purchase register | ₹0.00 |

Every output row also includes a human-readable `reason` and a `suggested_action`.

---

## Where AI Is and Is Not Used (and Why)

| Task | Uses AI? | Why |
|---|---|---|
| File validation & normalization | **No** | Must be predictable, repeatable, and exact. |
| Matching & classification | **No** | Financial reconciliation requires deterministic, auditable rules. |
| ITC at risk & KPIs | **No** | Money calculations must never be guessed by an LLM. |
| Vendor follow-up email drafting (`ai.py`) | **Optional (Gemini)** | Sends **only the selected row's facts**. User edits before copying; never sends automatically. Falls back to a built-in template with an on-screen notice when no API key is set or the call fails. |
| Issue investigation (`agent.py`) | **Optional (Gemini)** | Gives Gemini 3 read-only search tools over GSTR-2B (amount, invoice number, vendor) in a manual loop capped at **5 steps**. Every tool call and result is shown on screen. Says `"Not sure"` if evidence is weak. Disabled without a key. |

Uses the official **`google-genai`** Python SDK (`GEMINI_API_KEY` and `GEMINI_MODEL`, defaulting to `gemini-3.5-flash-lite`).

---

## Real Test Results

### Automated `pytest` Suite
Command: `.venv/bin/pytest -v -s`
- **20 passed, 0 failed** (`tests/test_reco.py`: 13 tests, `tests/test_agent.py`: 7 tests).
- Synthetic dataset generated by `make_data.py` (`SEED = 42`):
  - `data/purchase_register.csv`: **493 rows**
  - `data/gstr2b.csv`: **475 rows**
  - `data/answer_key.csv`: **508 rows** across 25 fictional vendors
- **Answer-key accuracy:** **508 / 508 (100.00%)**
  - `Matched`: 408 (includes 45 format variants, 20 rounding differences ≤ ₹1, and 8 first occurrences of duplicates)
  - `Missing in GSTR-2B`: 25
  - `Tax mismatch`: 18 (12 books > GSTR-2B, 6 books < GSTR-2B)
  - `Missing in books`: 15
  - `Taxable value mismatch`: 14
  - `GSTIN mismatch`: 10
  - `Date mismatch`: 10
  - `Duplicate invoice`: 8
- **Sample dataset summary:** `80.3%` match rate, `100` issues, **`₹6,17,837.30`** total ITC at risk.

### Manual Browser Verification (`http://localhost:8501`)
Verified interactively with zero runtime errors:
- Landing screen, simplified format disclaimer, and sidebar controls
- `Try with sample data` loading KPIs, both Plotly charts, and 100 issue rows
- Category filter (`Tax mismatch` → 18 rows), search (`Cauvery` → 3 rows, cleared → 18 rows), and invoice selector dropdown
- Side-by-side comparison table showing all 4 columns without horizontal scrolling, red highlighting, and `—` / `One side missing` on `Missing in GSTR-2B`
- `Draft Email` template fallback notice, editable Subject/Body, and expanded `Copy-ready text`
- `Investigate` button disabled with the missing-key notice
- `Download Excel Report` (`gst_reconciliation_report.xlsx`, `101,929` bytes)

### Live Gemini API Verification (`gemini-3.5-flash-lite`)
Verified with the key configured in local `.env` (never printed or logged):
- **Connectivity check:** `RESULT: SUCCESS`, response `OK`.
- **Vendor email drafting (`ai.draft_vendor_email`):** Generated live email via `gemini-3.5-flash-lite` using only the selected row (`source: gemini`, subject `Follow-up on GST Reconciliation: Missing Invoice TAX/25-26/0401`, body length `710` chars).
- **Investigation agent (`agent.investigate_issue`):** Caught the exact bug `Role 'tool' is not supported` in `google-genai 3.12.0` during live testing, fixed it to `role="user"`, and re-tested on `TAX/25-26/0401` (`Surat Textile Machinery`):
  - `status: completed`, `steps_used: 1`
  - `Step 1: find_by_vendor({'vendor_query': 'Surat Textile'}) -> 15 match(es)`
  - Correctly identified the swapped-digit typo **`TAX/25-26/0410`** in GSTR-2B matching the exact date (`2025-10-05`), taxable value (`74,655.96`), and IGST (`13,438.07`).

### What Could Not Be Tested Live
- Live clicking of the **enabled** `Investigate` and **Gemini-mode** `Draft Email` buttons inside the browser UI (the browser session ran before the `.env` key was added, so screenshots show fallback/disabled states; live Gemini calls were verified directly from Python via `.venv/bin/python`).

---

## Limitations

- Uses a simplified 8-column CSV/Excel format — does **not** parse official GST Portal GSTR-2B JSON/Excel files (e.g., B2B/CDNR/ISD sheets or reverse-charge flags).
- No database, authentication, or multi-period tracking (everything runs in memory in the current Streamlit session).
- One-to-one matching does not combine split invoices (e.g., one purchase entry split across two vendor invoices).
- Does not check HSN codes, place-of-supply rules, ITC eligibility under Section 17(5), or 2B amendment linkages across financial years.
- Accuracy of `508/508 (100.00%)` is measured **only** against the synthetic dataset generated by `make_data.py`, not real-world messy ERP/vendor exports.

---

## Project Structure

```text
app.py              # Streamlit UI only (KPIs, charts, filters, comparison, email & agent panels)
reco.py             # Deterministic validation, normalization, matching, ITC at risk, Excel export
ai.py               # Gemini vendor email drafting with deterministic template fallback
agent.py            # Read-only Gemini function-calling investigation agent (max 5 steps)
make_data.py        # Generates ~500 dummy invoices across 25 fictional vendors + answer key
data/               # Generated purchase_register.csv, gstr2b.csv, answer_key.csv
tests/              # pytest suites (conftest.py, test_reco.py, test_agent.py)
screenshots/        # Real browser QA screenshots embedded in this README
requirements.txt    # Python dependencies (includes python-dotenv and google-genai)
.env.example        # Environment variable template (no real keys)
.gitignore          # Excludes .env, .streamlit/secrets.toml, .venv, caches
README.md           # Project documentation
```

---

## How to Run Locally

```bash
# 1. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate   # On Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. (Optional) Configure Gemini API key for live email drafting & investigation agent
cp .env.example .env
# Edit .env and set GEMINI_API_KEY=<your key> (never commit .env!)

# 4. (Optional) Regenerate sample data
python make_data.py

# 5. Run tests
pytest -v -s

# 6. Launch the Streamlit app
streamlit run app.py
```

---

## How to Deploy on Streamlit Community Cloud

1. Push this repository to GitHub (make sure `.env` and `.streamlit/secrets.toml` are **not** committed — both are listed in `.gitignore`).
2. Go to [share.streamlit.io](https://share.streamlit.io/) and click **New app**.
3. Select your repository, branch, and set the main file path to `app.py`.
4. (Optional, for Gemini features) Open **Advanced settings → Secrets** and add:
   ```toml
   GEMINI_API_KEY = "your_gemini_api_key_here"
   GEMINI_MODEL = "gemini-3.5-flash-lite"
   ```
5. Click **Deploy**.
