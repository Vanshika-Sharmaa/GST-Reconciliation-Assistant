"""Pytest suite for Phase 2 read-only investigation agent and tools."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import agent
import ai
import reco

DATA_DIR = Path(__file__).parent.parent / "data"


@pytest.fixture()
def sample_g2b() -> pd.DataFrame:
    raw = reco.load_table(DATA_DIR / "gstr2b.csv")
    return reco.validate_and_prepare(raw, "GSTR-2B")


def test_search_gstr2b_by_amount(sample_g2b: pd.DataFrame) -> None:
    first = sample_g2b.iloc[0]
    matches = agent.search_gstr2b_by_amount(sample_g2b, amount=float(first["total_tax"]), field="total_tax", tolerance=2.0)
    assert len(matches) >= 1
    assert any(m["invoice_no"] == first["invoice_no"] for m in matches)

    taxable_matches = agent.search_gstr2b_by_amount(
        sample_g2b, amount=float(first["taxable_value"]), field="taxable_value", tolerance=2.0
    )
    assert any(m["invoice_no"] == first["invoice_no"] for m in taxable_matches)


def test_search_gstr2b_by_invoice_no_fuzzy_and_typo(sample_g2b: pd.DataFrame) -> None:
    answer_key = pd.read_csv(DATA_DIR / "answer_key.csv", dtype=str, keep_default_na=False)
    typo_row = answer_key[answer_key["notes"].str.contains("possible typo invoice", na=False)].iloc[0]
    books_inv = typo_row["invoice_no_books"]
    matches = agent.search_gstr2b_by_invoice_no(sample_g2b, books_inv)
    assert len(matches) >= 1
    assert any(m["vendor_name"] == typo_row["vendor_name"] for m in matches)


def test_search_gstr2b_by_vendor_and_gstin(sample_g2b: pd.DataFrame) -> None:
    first = sample_g2b.iloc[0]
    by_name = agent.search_gstr2b_by_vendor(sample_g2b, first["vendor_name"].split()[0])
    assert len(by_name) >= 1
    assert all(first["vendor_name"].split()[0].lower() in m["vendor_name"].lower() for m in by_name)

    by_gstin = agent.search_gstr2b_by_vendor(sample_g2b, first["gstin"][:8])
    assert len(by_gstin) >= 1


def test_tools_are_read_only(sample_g2b: pd.DataFrame) -> None:
    before = sample_g2b.copy(deep=True)
    agent.search_gstr2b_by_amount(sample_g2b, 5000.0)
    agent.search_gstr2b_by_invoice_no(sample_g2b, "INV/25-26/0001")
    agent.search_gstr2b_by_vendor(sample_g2b, "Aarav")
    pd.testing.assert_frame_equal(sample_g2b, before)


def test_investigate_disabled_without_key(monkeypatch: pytest.MonkeyPatch, sample_g2b: pd.DataFrame) -> None:
    monkeypatch.setattr(ai, "get_gemini_config", lambda: (None, "gemini-3.5-flash-lite"))
    result = agent.investigate_issue({"category": "Missing in GSTR-2B"}, sample_g2b)
    assert result["status"] == "disabled"
    assert result["steps"] == []
    assert result["steps_used"] == 0


def test_investigate_manual_loop_and_max_5_steps(monkeypatch: pytest.MonkeyPatch, sample_g2b: pd.DataFrame) -> None:
    monkeypatch.setattr(ai, "get_gemini_config", lambda: ("fake-key", "gemini-3.5-flash-lite"))
    first = sample_g2b.iloc[0]

    class FakeModels:
        def __init__(self) -> None:
            self.calls = 0

        def generate_content(self, model: str, contents: list, config: object = None):
            self.calls += 1
            if self.calls == 1:
                fc = SimpleNamespace(name="find_by_invoice_no", args={"query": first["invoice_no"]})
                return SimpleNamespace(
                    function_calls=[fc],
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    text="",
                )
            if self.calls == 2:
                fc = SimpleNamespace(
                    name="find_by_amount",
                    args={"amount": float(first["total_tax"]), "field": "total_tax", "tolerance": 5.0},
                )
                return SimpleNamespace(
                    function_calls=[fc],
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    text="",
                )
            return SimpleNamespace(
                function_calls=[],
                candidates=[],
                text=f"Likely invoice match found: {first['invoice_no']} for {first['vendor_name']}.",
            )

    fake_client = SimpleNamespace(models=FakeModels())
    result = agent.investigate_issue(
        {
            "category": "Missing in GSTR-2B",
            "vendor_name": first["vendor_name"],
            "books_invoice_no": first["invoice_no"],
            "books_total_tax": float(first["total_tax"]),
        },
        sample_g2b,
        client=fake_client,
    )
    assert result["status"] == "completed"
    assert result["steps_used"] == 2
    assert result["steps"][0]["tool"] == "find_by_invoice_no"
    assert result["steps"][0]["result_count"] >= 1
    assert result["steps"][1]["tool"] == "find_by_amount"
    assert first["invoice_no"] in result["conclusion"]


def test_investigate_enforces_5_step_cap(monkeypatch: pytest.MonkeyPatch, sample_g2b: pd.DataFrame) -> None:
    monkeypatch.setattr(ai, "get_gemini_config", lambda: ("fake-key", "gemini-3.5-flash-lite"))

    class LoopingModels:
        def __init__(self) -> None:
            self.calls = 0

        def generate_content(self, model: str, contents: list, config: object = None):
            self.calls += 1
            if self.calls <= 5:
                fc = SimpleNamespace(name="find_by_vendor", args={"vendor_query": "NoSuchVendorXYZ"})
                return SimpleNamespace(
                    function_calls=[fc],
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    text="",
                )
            return SimpleNamespace(
                function_calls=[],
                candidates=[],
                text="Not sure — no matching vendor records were found in GSTR-2B.",
            )

    fake_client = SimpleNamespace(models=LoopingModels())
    result = agent.investigate_issue(
        {"category": "Missing in GSTR-2B", "vendor_name": "NoSuchVendorXYZ"},
        sample_g2b,
        max_steps=10,
        client=fake_client,
    )
    assert result["status"] == "completed"
    assert result["steps_used"] == 5
    assert "Not sure" in result["conclusion"]
