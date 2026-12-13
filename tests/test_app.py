"""Streamlit AppTest smoke tests for all six destinations and key interactions."""
import os
from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

PAGES = ["overview", "profit", "discounts_view", "inventory_view", "ask_view", "reports_view"]


def _page_app(page: str) -> None:
    import importlib
    from growthos.views import common as C
    mod = importlib.import_module(f"growthos.views.{page}")
    C.sidebar_filters()
    C.header()
    mod.render()


@pytest.fixture(autouse=True)
def _env(db_path, tmp_path, monkeypatch):
    from growthos import config
    from growthos.views import common
    monkeypatch.setattr(common, "DB_PATH", db_path)
    monkeypatch.setattr("growthos.views.reports_view.OUTPUT_DIR", tmp_path)
    common._conn.clear()


def run(page: str) -> AppTest:
    at = AppTest.from_function(_page_app, args=(page,), default_timeout=180)
    return at.run()


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_exceptions(page):
    at = run(page)
    assert not at.exception, [e.value for e in at.exception]
    assert any("Synthetic data" in m.value for m in at.markdown)


def test_overview_kpis_and_cards():
    at = run("overview")
    labels = [m.label for m in at.metric]
    assert labels[:5] == ["Net revenue", "Contribution profit", "Contribution margin", "Net units", "Urgent SKUs"]
    assert any("Decisions to consider" in s.value for s in at.subheader)


def test_multi_filter_reset_and_child_invalidation():
    at = run("overview")
    at.multiselect(key="f_brands").set_value(["Kesari Labs"]).run()
    at.multiselect(key="f_skus").set_value(["KES-FW-01"]).run()
    at.multiselect(key="f_channels").set_value(["Amazon", "Blinkit"]).run()
    assert not at.exception
    assert "Brand: Kesari Labs" in "".join(m.value for m in at.markdown)
    at.multiselect(key="f_brands").set_value(["Neelam Botanica"]).run()  # parent change invalidates the Kesari SKU
    assert at.session_state["f_skus"] == []
    reset = [b for b in at.button if b.label == "Reset filters"][0]
    reset.click().run()
    assert at.session_state["f_brands"] == [] and at.session_state["f_channels"] == []
    assert at.session_state["f_start"] == date(2026, 11, 1)


def test_invalid_dates_show_recovery():
    at = run("overview")
    at.date_input(key="f_start").set_value(date(2026, 11, 30)).run()
    at.date_input(key="f_end").set_value(date(2026, 11, 1)).run()
    assert any("Invalid date range" in e.value for e in at.error)
    assert not at.metric  # no stale KPIs


def test_empty_state_does_not_show_cards():
    at = run("overview")
    at.multiselect(key="f_skus").set_value(["NEE-SH-02"]).run()
    at.date_input(key="f_start").set_value(date(2026, 10, 1)).run()
    at.date_input(key="f_end").set_value(date(2026, 10, 31)).run()  # SKU launched 24 Nov → no October data
    assert any("No sales rows" in w.value for w in at.warning)
    assert not any("Decisions to consider" in s.value for s in at.subheader)


def test_discount_what_if_reacts():
    at = run("discounts_view")
    first = [m.value for m in at.metric if m.label.startswith("Scenario profit")][0]
    at.slider(key="wi_lift").set_value(150).run()
    second = [m.value for m in at.metric if m.label.startswith("Scenario profit")][0]
    assert first != second and not at.exception


def test_marketing_changes_with_budget():
    at = run("profit")
    before = [s.value for s in at.success]
    at.number_input(key="budget_rupees").set_value(50_000).run()
    after = [s.value for s in at.success]
    assert before != after and not at.exception


def test_assistant_click_question():
    at = run("ask_view")
    [b for b in at.button if b.label.startswith("Which product generated")][0].click().run()
    assert not at.exception
    assert any("generated the highest contribution profit" in m.value for m in at.markdown)


def test_report_generate_button(tmp_path):
    at = run("reports_view")
    [b for b in at.button if b.label == "Generate / refresh"][0].click().run()
    assert not at.exception
    assert any("generated" in s.value or "up to date" in s.value for s in at.success)
