"""Shared UI plumbing: connection, cached analytics, global filters, header, styling."""
from __future__ import annotations

import html
from datetime import date, timedelta
from typing import Optional

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from growthos import analytics as A
from growthos import db
from growthos.config import APP_NAME, APP_SUBTITLE, DB_PATH, INK, TEAL
from growthos.db import DatasetInfo, Scope

FILTER_KEYS = ("f_preset", "f_start", "f_end", "f_brands", "f_cats", "f_skus", "f_channels")


def presets_for(di: DatasetInfo) -> dict[str, Optional[tuple[date, date]]]:
    """Date presets derived from the open dataset (for the demo: November 2026, October 2026, last 90 days, YTD 2026)."""
    lo, snap = di.bounds
    y, m = A.latest_complete_month(snap)
    last = A.month_scope(y, m)
    prev = A.month_scope(*(((y - 1, 12) if m == 1 else (y, m - 1))))
    out: dict[str, Optional[tuple[date, date]]] = {}
    if last.start >= lo:
        out[f"{last.start:%B %Y} (last complete month)"] = (last.start, last.end)
    if prev.start >= lo:
        out[f"{prev.start:%B %Y}"] = (prev.start, prev.end)
    out["Last 90 days to snapshot"] = (max(lo, snap - timedelta(days=89)), snap)
    out[f"Year to date {snap.year}"] = (max(lo, date(snap.year, 1, 1)), snap)
    out["Custom"] = None
    return out


def presets() -> dict[str, Optional[tuple[date, date]]]:
    return presets_for(dataset())


def default_range() -> tuple[str, date, date]:
    p = presets()
    name = next(iter(p))
    return name, p[name][0], p[name][1]

CSS = """
<style>
:root { --gos-ink:#1F2328; --gos-teal:#0F5F5C; --gos-amber:#B7791F; --gos-red:#B42318; --gos-line:#E4DDD2; }
a:focus-visible, button:focus-visible, [tabindex]:focus-visible, input:focus-visible, select:focus-visible,
textarea:focus-visible { outline: 3px solid #0F5F5C !important; outline-offset: 2px !important; }
.gos-head { display:flex; flex-wrap:wrap; align-items:baseline; gap:.6rem 1rem; margin:-.5rem 0 .25rem 0; }
.gos-head h1 { font-size:1.55rem; margin:0; padding:0; color:var(--gos-ink); letter-spacing:-.01em; }
.gos-sub { color:#5B6169; font-size:.95rem; }
.gos-badge { display:inline-block; font-size:.78rem; padding:.15rem .55rem; border-radius:999px;
             background:#EAF2F1; color:var(--gos-teal); border:1px solid #CFE2DF; }
.gos-scope { font-size:.85rem; color:#3D434A; background:#FFFFFF; border:1px solid var(--gos-line);
             border-radius:8px; padding:.45rem .7rem; margin:.25rem 0 .75rem 0; }
.gos-note { font-size:.85rem; border-left:4px solid var(--gos-amber); background:#FFF8EC; padding:.5rem .75rem;
            border-radius:4px; margin:.25rem 0 .75rem 0; }
.gos-card { background:#FFFFFF; border:1px solid var(--gos-line); border-radius:10px; padding:.85rem 1rem; height:100%; }
.gos-card h4 { margin:.1rem 0 .4rem 0; font-size:1rem; color:var(--gos-ink); }
.gos-card p { margin:.2rem 0; font-size:.86rem; line-height:1.35; }
.gos-tag { font-size:.72rem; font-weight:600; letter-spacing:.03em; text-transform:uppercase; }
.gos-critical { color:var(--gos-red); } .gos-watch { color:var(--gos-amber); } .gos-info { color:var(--gos-teal); }
.gos-small { font-size:.8rem; color:#5B6169; }
</style>
"""


# ------------------------------------------------------------- data access ---

@st.cache_resource(show_spinner="Preparing the GrowthOS database (first run only)…")
def _conn(path: str):
    db.ensure_database(path)
    return db.connect(path)


def conn():
    """The session's uploaded company data if any, else the shared demo database."""
    uc = st.session_state.get("user_conn")
    if uc is not None:
        return uc
    c = _conn(str(DB_PATH))
    try:
        c.execute("SELECT 1 FROM meta LIMIT 1")
    except Exception:  # database was reset underneath us
        _conn.clear()
        c = _conn(str(DB_PATH))
    return c


def dv() -> str:
    """Dataset id + data version: part of every cache key, so a reset never serves stale numbers and one
    session's uploaded data can never be served to another session."""
    return f"{st.session_state.get('user_ds_id', 'demo')}|{db.data_version(conn())}"


def dataset() -> DatasetInfo:
    return db.info(conn())


def is_uploaded() -> bool:
    return st.session_state.get("user_conn") is not None


def disclaimer() -> str:
    return dataset().disclaimer


def csv(df: pd.DataFrame) -> bytes:
    """CSV download carrying the active dataset's disclaimer on every row."""
    from growthos.formatting import csv_bytes
    return csv_bytes(df, disclaimer())


def use_dataset(new_conn, company: str) -> None:
    """Switch this session to uploaded data (or back to the demo with new_conn=None)."""
    import uuid
    old = st.session_state.pop("user_conn", None)
    if old is not None:
        try:
            old.close()
        except Exception:
            pass
    st.session_state.pop("user_ds_id", None)
    if new_conn is not None:
        st.session_state["user_conn"] = new_conn
        st.session_state["user_ds_id"] = uuid.uuid4().hex
    st.session_state["company"] = company
    for k in ("user_reports", "import_report", "ask_history", "disc_tier", "wi_sku", "wi_ch", "inv_sku", "cmp_sku", "wf_choice", "sku_search"):
        st.session_state.pop(k, None)
    reset_filters()




@st.cache_data(show_spinner=False, max_entries=64)
def summary(dv_key: str, scope: Scope) -> dict:
    return A.period_summary(conn(), scope)


@st.cache_data(show_spinner=False, max_entries=64)
def sku_tbl(dv_key: str, scope: Scope) -> pd.DataFrame:
    return A.sku_table(conn(), scope)


@st.cache_data(show_spinner=False, max_entries=64)
def brand_tbl(dv_key: str, scope: Scope) -> pd.DataFrame:
    return A.brand_table(conn(), scope)


@st.cache_data(show_spinner=False, max_entries=64)
def pairs_tbl(dv_key: str, scope: Scope) -> pd.DataFrame:
    return A.pair_table(conn(), db.load_rows(conn(), scope))


@st.cache_data(show_spinner=False, max_entries=64)
def cards(dv_key: str, scope: Scope, budget_paise: int) -> list[dict]:
    return A.decision_cards(conn(), scope, budget_paise)


@st.cache_data(show_spinner=False, max_entries=64)
def marketing(dv_key: str, scope: Scope, budget_paise: int, multiplier: float, override: Optional[int]) -> dict:
    return A.marketing(conn(), scope, budget_paise, multiplier, override)


@st.cache_data(show_spinner=False, max_entries=64)
def discount(dv_key: str, scope: Scope, tier: int) -> dict:
    return A.discount_analysis(conn(), scope, tier)


@st.cache_data(show_spinner=False, max_entries=8)
def inventory(dv_key: str, scope: Scope):
    return A.inventory_plan(conn(), scope)


@st.cache_data(show_spinner=False, max_entries=64)
def channel_cmp(dv_key: str, sku: str, scope: Scope) -> pd.DataFrame:
    return A.channel_compare(conn(), sku, scope)


@st.cache_data(show_spinner=False)
def products(dv_key: str) -> pd.DataFrame:
    return db.products(conn())


@st.cache_data(show_spinner=False)
def channel_names(dv_key: str) -> list[str]:
    return db.channels(conn())["name"].tolist()


# ----------------------------------------------------------------- filters ---

def _init_state() -> None:
    ss = st.session_state
    name, start, end = default_range()
    ss.setdefault("f_preset", name)
    ss.setdefault("f_start", start)
    ss.setdefault("f_end", end)
    lo, hi = dataset().bounds
    if not (lo <= ss["f_start"] <= hi and lo <= ss["f_end"] <= hi) or ss["f_preset"] not in presets():
        ss["f_preset"], ss["f_start"], ss["f_end"] = name, start, end
    for k in ("f_brands", "f_cats", "f_skus", "f_channels"):
        ss.setdefault(k, [])
    ss.setdefault("budget_rupees", 10_000)


def reset_filters() -> None:
    for k in FILTER_KEYS:
        st.session_state.pop(k, None)
    _init_state()


def set_dates(start: date, end: date) -> None:
    st.session_state["f_start"], st.session_state["f_end"] = start, end
    st.session_state["f_preset"] = next((k for k, v in presets().items() if v == (start, end)), "Custom")


def _on_preset() -> None:
    rng = presets().get(st.session_state["f_preset"])
    if rng:
        st.session_state["f_start"], st.session_state["f_end"] = rng


def _on_date() -> None:
    st.session_state["f_preset"] = next(
        (k for k, v in presets().items() if v == (st.session_state["f_start"], st.session_state["f_end"])), "Custom")


def sidebar_filters() -> None:
    _init_state()
    ss = st.session_state
    prods = products(dv())
    di = dataset()
    lo, hi = di.bounds
    with st.sidebar:
        if di.modelled:
            st.markdown(f"**{di.company}** · modelled estimate")
        elif di.uploaded:
            st.markdown(f"**{di.company}** · your uploaded data")
        st.markdown("**Filters**")
        st.selectbox("Period", list(presets()), key="f_preset", on_change=_on_preset)
        c1, c2 = st.columns(2)
        c1.date_input("From", key="f_start", min_value=lo, max_value=hi, format="DD/MM/YYYY", on_change=_on_date)
        c2.date_input("To", key="f_end", min_value=lo, max_value=hi, format="DD/MM/YYYY", on_change=_on_date)
        brands = sorted(prods["brand"].unique())
        cats = sorted(prods["category"].unique()) if di.uploaded else ["Face Wash", "Shampoo", "Sunscreen", "Moisturiser"]
        ss["f_brands"] = [b for b in ss["f_brands"] if b in brands]
        st.multiselect("Brand", brands, key="f_brands", placeholder="All brands")
        ss["f_cats"] = [c for c in ss["f_cats"] if c in cats]
        st.multiselect("Category", cats, key="f_cats", placeholder="All categories")
        valid = prods
        if ss["f_brands"]:
            valid = valid[valid["brand"].isin(ss["f_brands"])]
        if ss["f_cats"]:
            valid = valid[valid["category"].isin(ss["f_cats"])]
        sku_opts = valid["sku"].tolist()
        labels = dict(zip(prods["sku"], prods["sku"] + " · " + prods["product_name"]))
        ss["f_skus"] = [s for s in ss["f_skus"] if s in sku_opts]  # drop children invalidated by a parent change
        st.multiselect("SKU", sku_opts, key="f_skus", format_func=lambda s: labels.get(s, s), placeholder="All SKUs in brand/category")
        chans = channel_names(dv())
        ss["f_channels"] = [c for c in ss["f_channels"] if c in chans]
        st.multiselect("Channel", chans, key="f_channels", placeholder="All channels")
        st.button("Reset filters", on_click=reset_filters, width="stretch", type="secondary")
        if di.modelled:
            st.caption(f"Model year: FY2025-26 ({lo:%d %b %Y} – {hi:%d %b %Y}). Snapshot = {hi:%d %b %Y}.")
        elif di.uploaded:
            st.caption(f"Snapshot = last date in your sales file: {hi:%d %b %Y}. History from {lo:%d %b %Y}.")
        else:
            st.caption(f"Demo snapshot: {hi:%d %b %Y} (fixed). History from {lo:%d %b %Y}.")


def current_scope() -> Scope:
    ss = st.session_state
    _, d_start, d_end = default_range()
    start, end = ss.get("f_start", d_start), ss.get("f_end", d_end)
    return Scope(start=start, end=end, brands=tuple(ss.get("f_brands", [])), categories=tuple(ss.get("f_cats", [])),
                 skus=tuple(ss.get("f_skus", [])), channels=tuple(ss.get("f_channels", [])))


# ------------------------------------------------------------------ chrome ---

def header() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(
        f'<div class="gos-head"><h1>{APP_NAME}</h1><span class="gos-sub">{APP_SUBTITLE}</span>'
        f'<span class="gos-badge">{html.escape(disclaimer())}</span></div>', unsafe_allow_html=True)


def scope_bar(scope: Scope, note: Optional[str] = None) -> bool:
    """Show the active scope. Returns False (and offers recovery) if the scope is invalid."""
    err = scope.validate(dataset().bounds)
    st.markdown(f'<div class="gos-scope"><b>Active scope</b> · {scope.describe()}</div>', unsafe_allow_html=True)
    if note:
        st.markdown(f'<div class="gos-note">{note}</div>', unsafe_allow_html=True)
    if err:
        st.error(f"Invalid date range: {err}")
        st.button("Reset filters", on_click=reset_filters, key=f"reset_err_{id(scope)}")
        return False
    return True


def empty_state(msg: str = "No sales rows match these filters.") -> None:
    st.warning(msg + " Widen the date range or clear a filter.")
    c1, c2 = st.columns([1, 4])
    c1.button("Reset filters", on_click=reset_filters, key="reset_empty")


def note(text: str) -> None:
    st.markdown(f'<div class="gos-note">{text}</div>', unsafe_allow_html=True)


def card_html(c: dict) -> str:
    sev = {"critical": "gos-critical", "watch": "gos-watch"}.get(c["severity"], "gos-info")
    label = {"critical": "Critical", "watch": "Watch"}.get(c["severity"], "Opportunity")
    return (f'<div class="gos-card"><span class="gos-tag {sev}">{label} · {c["kind"]} · {c["basis"]}</span>'
            f'<h4>{c["title"]}</h4>'
            f'<p><b>What happened:</b> {c["what"]}</p><p><b>Why (arithmetic):</b> {c["why"]}</p>'
            f'<p><b>Evidence:</b> {c["evidence"]}</p><p><b>Action to test:</b> {c["action"]}</p>'
            f'<p><b>Potential impact:</b> {c["impact"]}</p><p><b>Downside:</b> {c["downside"]}</p>'
            f'<p class="gos-small">Owner: {c["owner"]} · Horizon: {c["horizon"]} · Success: {c["metric"]}</p></div>')


def style_fig(fig: go.Figure, title: str, height: int = 320) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=14, color=INK), x=0, xanchor="left"),
        height=height, margin=dict(l=10, r=10, t=45, b=40), paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        font=dict(family="system-ui, -apple-system, Segoe UI, Roboto, sans-serif", size=12, color=INK),
        legend=dict(orientation="h", yanchor="top", y=-0.18, xanchor="left", x=0),
        hoverlabel=dict(font_size=12),
    )
    fig.update_xaxes(gridcolor="#EEE8DF", zerolinecolor="#CFC6B8")
    fig.update_yaxes(gridcolor="#EEE8DF", zerolinecolor="#CFC6B8")
    return fig


def rupees(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Convert paise columns to rupees (float, 2 dp) for tables and CSV downloads."""
    out = df.copy()
    for c in cols:
        if c in out:
            out[c] = (out[c].astype(float) / 100).round(2)
    return out


def money_col(label: str, help: Optional[str] = None):
    return st.column_config.NumberColumn(label, format="₹%.0f", help=help)


def pct_col(label: str, help: Optional[str] = None):
    return st.column_config.NumberColumn(label, format="%.1f%%", help=help)


def go_to(page_title: str) -> None:
    pages = st.session_state.get("_pages", {})
    if page_title in pages:
        st.switch_page(pages[page_title])


@st.cache_resource(show_spinner="Checking the latest monthly report…")
def _startup_report(dv_key: str) -> dict:
    """Once per data version per server process: render the latest complete month if missing or stale."""
    from growthos import reports as R
    try:
        r = R.ensure_latest(conn())
        return {"month": r["month"], "status": r["status"]}
    except Exception as exc:  # never block the UI on report generation
        db.log.exception("startup report failed")
        return {"month": "latest", "status": f"failed ({type(exc).__name__}); use Generate on Monthly Reports"}


def startup_tasks() -> None:
    if is_uploaded():  # uploaded data is never written to the shared output folder
        st.session_state.pop("startup_report", None)
        return
    st.session_state["startup_report"] = _startup_report(dv())


def table(df: pd.DataFrame, column_config: Optional[dict] = None, **kw) -> None:
    """st.dataframe with Indian-grouped ₹ display via a Styler; underlying values stay numeric so sorting works."""
    from growthos.formatting import inr as _inr, num as _num
    if isinstance(df, pd.DataFrame) is False:
        st.dataframe(df, column_config=column_config, **kw)
        return
    cc = dict(column_config or {})
    fm = {}
    for col in df.columns:
        cfg = cc.get(col)
        fmt = (cfg.get("type_config") or {}).get("format") if isinstance(cfg, dict) else None
        if fmt in ("₹%.0f", "₹%.2f"):
            d = 0 if fmt == "₹%.0f" else 2
            fm[col] = (lambda d: lambda v: _inr(v * 100, d) if pd.notna(v) else "N/A")(d)
            cc[col] = {**cfg, "type_config": {k: v for k, v in cfg["type_config"].items() if k != "format"}}
        elif fmt == "%.1f%%":
            fm[col] = lambda v: f"{v:.1f}%" if pd.notna(v) else "N/A"
            cc[col] = {**cfg, "type_config": {k: v for k, v in cfg["type_config"].items() if k != "format"}}
        elif fmt is None and str(col).endswith("_rupees") and pd.api.types.is_numeric_dtype(df[col]):
            fm[col] = lambda v: _inr(v * 100, 2) if pd.notna(v) else "N/A"
        elif fmt is None and pd.api.types.is_integer_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            fm[col] = lambda v: _num(v) if pd.notna(v) else "N/A"
    st.dataframe(df.style.format(fm) if fm else df, column_config=cc, **kw)
