"""Streamlit AppTest smoke tests for all six destinations and key interactions."""
import os
from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

PAGES = ["overview", "profit", "discounts_view", "inventory_view", "ask_view", "reports_view", "data_view"]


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
    monkeypatch.setattr("growthos.config.OUTPUT_DIR", tmp_path)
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


# ------------------------------------------------------- uploaded company data ---

def _uploaded_app(page: str, folder: str) -> None:
    import importlib
    from pathlib import Path
    import streamlit as st
    from growthos import importer as I
    from growthos.views import common as C
    if not st.session_state.get("_test_loaded"):
        st.session_state["_test_loaded"] = True
        files = {p.stem: p.read_bytes() for p in Path(folder).glob("*.csv")}
        conn, rep = I.load(files, "Crunchy Foods Pvt Ltd")
        assert rep.ok, rep.errors
        C.use_dataset(conn, "Crunchy Foods Pvt Ltd")
    mod = importlib.import_module(f"growthos.views.{page}")
    C.sidebar_filters()
    C.header()
    mod.render()


@pytest.fixture()
def snack_folder(tmp_path):
    from test_importer import snack_company
    for name, data in snack_company().items():
        (tmp_path / f"{name}.csv").write_bytes(data)
    return str(tmp_path)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_on_uploaded_data(page, snack_folder):
    at = AppTest.from_function(_uploaded_app, args=(page, snack_folder), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    md = "".join(m.value for m in at.markdown)
    assert "Crunchy Foods Pvt Ltd · Uploaded data" in md and "Synthetic data · Independent" not in md
    assert at.session_state["f_preset"] == "April 2026 (last complete month)"
    assert at.session_state["f_start"] == date(2026, 4, 1)


def test_uploaded_discount_tiers_and_back_to_demo(snack_folder):
    at = AppTest.from_function(_uploaded_app, args=("discounts_view", snack_folder), default_timeout=180).run()
    assert [r.options for r in at.radio if r.key == "disc_tier"][0] == ["15% off"]
    at = AppTest.from_function(_uploaded_app, args=("data_view", snack_folder), default_timeout=180).run()
    back = [b for b in at.button if b.label == "Switch back to demo data"][0]
    back.click().run()
    assert at.session_state["f_start"] == date(2026, 11, 1)
    assert "user_conn" not in at.session_state or at.session_state["user_conn"] is None


def test_welcome_gate_asks_for_company(db_path, monkeypatch):
    at = AppTest.from_file("../app.py", default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    assert [t.label for t in at.text_input] == ["Company name"] and not at.metric and not at.get("file_uploader")
    at.text_input(key="welcome_company").set_value("Acme Naturals")
    [b for b in at.button if b.label == "Explore the fictional demo company"][0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["onboarded"] and at.session_state["company"] == "Acme Naturals"
    assert [m.label for m in at.metric][:2] == ["Net revenue", "Contribution profit"]


def test_welcome_listed_company_builds_model_without_upload(db_path):
    at = AppTest.from_file("../app.py", default_timeout=180).run()
    at.text_input(key="welcome_company").set_value("dabur india")
    [b for b in at.button if b.label == "Analyse this company"][0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    md = "".join(m.value for m in at.markdown)
    assert "Dabur India Ltd" in md and "Modelled estimate from public data" in md and "Public data found" in "".join(s.value for s in at.success)
    assert "13,192.6" in md  # reported revenue shown with its source


def _model_app(page: str, name: str) -> None:
    import importlib
    import streamlit as st
    from growthos.views import common as C
    from growthos.views import model_view as MV
    if not st.session_state.get("_test_loaded"):
        st.session_state["_test_loaded"] = True
        MV.load_company(MV.profile_for(name, "Food & beverages"))
    mod = importlib.import_module(f"growthos.views.{page}")
    C.sidebar_filters()
    C.header()
    mod.render()


@pytest.mark.parametrize("page", PAGES + ["model_view"])
def test_every_page_renders_on_a_modelled_company(page):
    at = AppTest.from_function(_model_app, args=(page, "Honasa Consumer"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    md = "".join(m.value for m in at.markdown)
    assert "Honasa Consumer Ltd (Mamaearth) · Modelled estimate" in md and "Synthetic data · Independent" not in md
    assert at.session_state["f_preset"] == "March 2026 (last complete month)"


def test_unlisted_company_is_all_assumptions_and_rebuilds():
    at = AppTest.from_function(_model_app, args=("model_view", "Crunchy Bites"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("No public data used" in w.value for w in at.warning)
    at.number_input(key="me_rev").set_value(80.0)
    [b for b in at.button if b.label == "Rebuild the model with these assumptions"][0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    from growthos import db, modelled as M
    from growthos.views import common as C  # noqa: F401
    conn = at.session_state["user_conn"]
    assert M.profile_of(conn).revenue_cr == 80.0
