"""GrowthOS · Profitability & inventory intelligence (Streamlit entry point).

Run from the project root:  python -m streamlit run app.py
The demo database is generated automatically on first run (seed 42, snapshot 12 Dec 2026).
New visitors are asked for a company name. Listed companies are modelled from their public FY2025-26 figures plus
assumptions; any other company is modelled on assumptions. A fictional demo and an optional CSV upload remain available.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="GrowthOS · Profitability & inventory intelligence", page_icon="📈",
                   layout="wide", initial_sidebar_state="expanded")

from growthos.views import common as C  # noqa: E402
from growthos.views import data_view, discounts_view, inventory_view, model_view, overview, profit  # noqa: E402

if not st.session_state.get("onboarded"):
    model_view.welcome()
    st.stop()

PAGES = [
    ("Overview", overview.render, "overview", "📊"),
    ("Company model", model_view.render, "company", "🏢"),
    ("Product & Channel Profit", profit.render, "profit", "💹"),
    ("Discounts", discounts_view.render, "discounts", "🏷️"),
    ("Inventory", inventory_view.render, "inventory", "📦"),
]
for title, mod_name, path, icon in (("Ask GrowthOS", "ask_view", "ask", "💬"), ("Monthly Reports", "reports_view", "reports", "🗂️")):
    if importlib.util.find_spec(f"growthos.views.{mod_name}"):
        mod = importlib.import_module(f"growthos.views.{mod_name}")
        PAGES.append((title, mod.render, path, icon))
PAGES.append(("Upload actual data (optional)", data_view.render, "data", "📤"))

pages = {t: st.Page(fn, title=t, url_path=p, icon=i, default=(t == "Overview")) for t, fn, p, i in PAGES}
st.session_state["_pages"] = pages
nav = st.navigation(list(pages.values()), position="sidebar")
if st.session_state.pop("goto_model", False):
    st.switch_page(pages["Company model"])
C.conn()  # ensure the database exists before rendering anything
if hasattr(C, "startup_tasks"):
    C.startup_tasks()
C.sidebar_filters()
C.header()
nav.run()
