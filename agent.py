"""Read-only GST Investigation Agent powered by Gemini function calling.

Gives Gemini three read-only search tools over the uploaded GSTR-2B DataFrame:
1. search_gstr2b_by_amount
2. search_gstr2b_by_invoice_no
3. search_gstr2b_by_vendor

The model decides which tools to call (maximum 5 steps) using a manual
function-calling loop so every step is logged and displayed on screen.
The agent never modifies data and never calculates ITC at risk.
"""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

import pandas as pd

import ai
import reco

MAX_STEPS = 5

SYSTEM_INSTRUCTION = (
    "You are a read-only GST reconciliation investigator. "
    "You are given one reconciliation issue and three read-only tools to search GSTR-2B.\n"
    "Rules:\n"
    "- Never modify data and never calculate or change ITC at risk amounts.\n"
    "- Use the tools to check for possible typos, wrong GSTINs, similar amounts, or vendor filings.\n"
    "- You may take at most 5 tool-calling steps.\n"
    "- In your final answer, state the most likely cause and cite the exact evidence "
    "(invoice numbers, GSTINs, dates, and values) returned by the tools.\n"
    "- If the evidence is weak or inconclusive, explicitly say 'Not sure' and explain why."
)


def _records_from_df(df: pd.DataFrame, max_results: int) -> list[dict[str, Any]]:
    cols = [
        "vendor_name",
        "gstin",
        "invoice_no",
        "invoice_date",
        "taxable_value",
        "igst",
        "cgst",
        "sgst",
        "total_tax",
    ]
    subset = df[cols].head(max_results)
    records: list[dict[str, Any]] = []
    for _, row in subset.iterrows():
        records.append({
            "vendor_name": str(row["vendor_name"]),
            "gstin": str(row["gstin"]),
            "invoice_no": str(row["invoice_no"]),
            "invoice_date": str(row["invoice_date"]),
            "taxable_value": round(float(row["taxable_value"]), 2),
            "igst": round(float(row["igst"]), 2),
            "cgst": round(float(row["cgst"]), 2),
            "sgst": round(float(row["sgst"]), 2),
            "total_tax": round(float(row["total_tax"]), 2),
        })
    return records


def search_gstr2b_by_amount(
    gstr2b_df: pd.DataFrame,
    amount: float,
    field: str = "total_tax",
    tolerance: float = 5.0,
    max_results: int = 10,
) -> list[dict[str, Any]]:
    """Read-only search for GSTR-2B rows whose amount is close to the target value."""
    if gstr2b_df is None or gstr2b_df.empty:
        return []

    target = float(amount)
    tol = max(0.0, float(tolerance))
    field_key = (field or "total_tax").strip().lower()

    if field_key == "taxable_value":
        series = gstr2b_df["taxable_value"].astype(float)
    elif field_key == "invoice_total":
        series = gstr2b_df["taxable_value"].astype(float) + gstr2b_df["total_tax"].astype(float)
    else:
        series = gstr2b_df["total_tax"].astype(float)

    diffs = (series - target).abs()
    mask = diffs <= tol
    matched = gstr2b_df.loc[mask].copy()
    matched["_diff"] = diffs.loc[mask]
    matched = matched.sort_values("_diff", ascending=True)
    return _records_from_df(matched, max_results)


def search_gstr2b_by_invoice_no(
    gstr2b_df: pd.DataFrame,
    query: str,
    max_results: int = 10,
) -> list[dict[str, Any]]:
    """Read-only fuzzy/normalized search for GSTR-2B rows matching an invoice number."""
    if gstr2b_df is None or gstr2b_df.empty or not str(query or "").strip():
        return []

    q_norm = reco.normalize_invoice_no(query)
    q_compact = reco.compact_invoice_key(query)
    q_raw = str(query).strip().upper()
    q_digits = "".join(ch for ch in q_compact if ch.isdigit())
    q_tail = q_digits[-4:] if len(q_digits) >= 4 else q_digits

    scored_rows: list[tuple[float, int]] = []
    for idx, row in gstr2b_df.iterrows():
        inv_raw = str(row["invoice_no"]).strip().upper()
        inv_norm = str(row.get("norm_invoice_no") or reco.normalize_invoice_no(inv_raw))
        inv_compact = str(row.get("compact_invoice_no") or reco.compact_invoice_key(inv_raw))

        if q_norm and q_norm == inv_norm:
            score = 1.0
        elif q_compact and q_compact == inv_compact:
            score = 0.98
        elif q_compact and q_compact in inv_compact:
            score = 0.90
        elif q_raw in inv_raw:
            score = 0.88
        else:
            sim = SequenceMatcher(None, q_compact or q_raw, inv_compact or inv_raw).ratio()
            inv_digits = "".join(ch for ch in inv_compact if ch.isdigit())
            tail_bonus = 0.15 if (q_tail and inv_digits.endswith(q_tail)) else 0.0
            score = min(0.95, sim + tail_bonus)

        if score >= 0.65:
            scored_rows.append((score, int(idx)))

    scored_rows.sort(key=lambda item: item[0], reverse=True)
    top_indices = [idx for _, idx in scored_rows[:max_results]]
    if not top_indices:
        return []
    return _records_from_df(gstr2b_df.loc[top_indices], max_results)


def search_gstr2b_by_vendor(
    gstr2b_df: pd.DataFrame,
    vendor_query: str,
    max_results: int = 15,
) -> list[dict[str, Any]]:
    """Read-only search for GSTR-2B rows by vendor name substring or GSTIN fragment."""
    if gstr2b_df is None or gstr2b_df.empty or not str(vendor_query or "").strip():
        return []

    q_lower = str(vendor_query).strip().lower()
    q_gstin = reco.normalize_gstin(vendor_query)

    name_mask = gstr2b_df["vendor_name"].astype(str).str.lower().str.contains(q_lower, na=False, regex=False)
    gstin_series = gstr2b_df["norm_gstin"] if "norm_gstin" in gstr2b_df.columns else gstr2b_df["gstin"].map(reco.normalize_gstin)
    gstin_mask = gstin_series.astype(str).str.contains(q_gstin, na=False, regex=False) if q_gstin else False

    matched = gstr2b_df.loc[name_mask | gstin_mask].sort_values("invoice_date", ascending=False)
    return _records_from_df(matched, max_results)


def _issue_prompt(row: dict[str, Any]) -> str:
    return (
        "Investigate this GST reconciliation issue using the read-only GSTR-2B search tools:\n"
        f"- Category: {row.get('category', '')}\n"
        f"- Vendor: {row.get('vendor_name', '')}\n"
        f"- Books GSTIN: {row.get('books_gstin') or 'N/A'}\n"
        f"- GSTR-2B GSTIN: {row.get('g2b_gstin') or 'N/A'}\n"
        f"- Books Invoice No: {row.get('books_invoice_no') or 'N/A'}\n"
        f"- GSTR-2B Invoice No: {row.get('g2b_invoice_no') or 'N/A'}\n"
        f"- Books Invoice Date: {row.get('books_invoice_date') or 'N/A'}\n"
        f"- GSTR-2B Invoice Date: {row.get('g2b_invoice_date') or 'N/A'}\n"
        f"- Books Taxable Value: {row.get('books_taxable_value')}\n"
        f"- Books Total Tax: {row.get('books_total_tax')}\n"
        f"- GSTR-2B Taxable Value: {row.get('g2b_taxable_value')}\n"
        f"- GSTR-2B Total Tax: {row.get('g2b_total_tax')}\n"
        f"- Current Reason: {row.get('reason', '')}\n"
        "Check if there is a likely typo, different GSTIN, near-matching amount, or vendor filing pattern."
    )


def investigate_issue(
    row: dict[str, Any],
    gstr2b_df: pd.DataFrame,
    max_steps: int = MAX_STEPS,
    client: Any | None = None,
) -> dict[str, Any]:
    """Run a bounded (max 5 step) read-only Gemini investigation for one issue row."""
    api_key, model = ai.get_gemini_config()
    if client is None and not api_key:
        return {
            "status": "disabled",
            "conclusion": "GEMINI_API_KEY is not configured. Investigation agent is disabled.",
            "steps": [],
            "model": "",
            "steps_used": 0,
        }

    def find_by_amount(amount: float, field: str = "total_tax", tolerance: float = 5.0) -> list[dict[str, Any]]:
        """Search GSTR-2B for invoices with a similar rupee amount.

        Args:
            amount: Target amount in rupees.
            field: Which field to compare: 'total_tax', 'taxable_value', or 'invoice_total'.
            tolerance: Allowed rupee difference from the target amount (default 5.0).
        """
        return search_gstr2b_by_amount(gstr2b_df, amount=amount, field=field, tolerance=tolerance)

    def find_by_invoice_no(query: str) -> list[dict[str, Any]]:
        """Search GSTR-2B for invoices with exact, normalized, or similar invoice numbers.

        Args:
            query: Invoice number or fragment to search for.
        """
        return search_gstr2b_by_invoice_no(gstr2b_df, query=query)

    def find_by_vendor(vendor_query: str) -> list[dict[str, Any]]:
        """Search GSTR-2B for invoices belonging to a vendor name or GSTIN fragment.

        Args:
            vendor_query: Partial vendor name or GSTIN string.
        """
        return search_gstr2b_by_vendor(gstr2b_df, vendor_query=vendor_query)

    tool_map = {
        "find_by_amount": find_by_amount,
        "find_by_invoice_no": find_by_invoice_no,
        "find_by_vendor": find_by_vendor,
    }
    tools_list = [find_by_amount, find_by_invoice_no, find_by_vendor]

    steps: list[dict[str, Any]] = []
    step_limit = max(1, min(int(max_steps), MAX_STEPS))

    try:
        from google import genai
        from google.genai import types

        active_client = client if client is not None else genai.Client(api_key=api_key)
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            tools=tools_list,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        contents: list[Any] = [
            types.Content(role="user", parts=[types.Part.from_text(text=_issue_prompt(row))])
        ]

        final_text = ""
        for _ in range(step_limit):
            response = active_client.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )

            function_calls = getattr(response, "function_calls", None) or []
            if not function_calls:
                final_text = (getattr(response, "text", None) or "").strip()
                break

            candidates = getattr(response, "candidates", None) or []
            if candidates and getattr(candidates[0], "content", None) is not None:
                contents.append(candidates[0].content)

            response_parts = []
            for fc in function_calls:
                if len(steps) >= step_limit:
                    break
                name = fc.name
                args = dict(fc.args or {})
                if name in tool_map:
                    tool_output = tool_map[name](**args)
                else:
                    tool_output = {"error": f"Unknown tool '{name}'"}

                matches = tool_output if isinstance(tool_output, list) else []
                steps.append({
                    "step": len(steps) + 1,
                    "tool": name,
                    "args": args,
                    "result_count": len(matches),
                    "matches": matches,
                })
                response_parts.append(
                    types.Part.from_function_response(
                        name=name,
                        response={"result": tool_output},
                    )
                )

            contents.append(types.Content(role="user", parts=response_parts))

            if len(steps) >= step_limit:
                summary_config = types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    tools=tools_list,
                    tool_config=types.ToolConfig(
                        function_calling_config=types.FunctionCallingConfig(
                            mode=types.FunctionCallingConfigMode.NONE
                        )
                    ),
                )
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_text(
                                text="You have reached the 5-step limit. Summarize the most likely cause "
                                "using only the evidence found above, or say 'Not sure' if evidence is weak."
                            )
                        ],
                    )
                )
                final_resp = active_client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=summary_config,
                )
                final_text = (getattr(final_resp, "text", None) or "").strip()
                break

        if not final_text:
            final_text = "Not sure — the model did not return a conclusive explanation from the evidence gathered."

        return {
            "status": "completed",
            "conclusion": final_text,
            "steps": steps,
            "model": model,
            "steps_used": len(steps),
        }
    except Exception as exc:
        msg = str(exc)
        if api_key and api_key in msg:
            msg = msg.replace(api_key, "[REDACTED]")
        return {
            "status": "error",
            "conclusion": f"Investigation failed due to an API error: {msg}",
            "steps": steps,
            "model": model,
            "steps_used": len(steps),
        }
