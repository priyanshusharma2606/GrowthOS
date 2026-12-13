"""Welcome screen (company name only) and the Company model page: public figures, sources, assumptions, reconciliation."""
from __future__ import annotations

import html
import re
from dataclasses import replace

import pandas as pd
import streamlit as st

from growthos import modelled as M
from growthos.views import common as C

SECTORS = list(M.GENERIC_SKUS)
AUTO = "Detect from the name"
STATUS_LABEL = {"reported": "Reported", "calculated": "Calculated from reported", "uncertain": "Reported, sources differ",
                "assumed": "Assumption"}


@st.cache_data(show_spinner=False, max_entries=32)
def _tables(profile_json: str) -> dict:
    """Generated and validated tables for a profile (deterministic, no private data, so safe to share across sessions)."""
    from growthos import importer as I
    p = M.Profile.from_json(profile_json)
    tables, rep = I.build_tables(M.generate_files(p), p.company)
    if tables is None:
        raise RuntimeError("; ".join(rep.errors[:3]))
    return tables


def load_company(p: M.Profile) -> None:
    from growthos import importer as I
    with st.spinner(f"Building the {p.company} model…"):
        conn = I.open_dataset(_tables(p.to_json()), p.company, source="model",
                              extra_meta={"profile": p.to_json(), "model_basis": "public" if p.listed else "assumptions"})
    C.use_dataset(conn, p.company)


@st.cache_data(show_spinner=False, ttl=86400, max_entries=256)
def _web_facts(name_key: str):
    """Wikipedia facts for a name, cached for a day. Network failures raise, so they are not cached."""
    from growthos import webdata as W
    facts, reason = W.lookup(name_key)
    if facts is None and reason.startswith("Wikipedia could not"):
        raise RuntimeError(reason)
    return facts, reason


def profile_for(name: str, sector: str) -> M.Profile:
    """Built-in public profile → Wikipedia facts + assumed prices → assumptions only. Sets session 'lookup_note'."""
    name = (name or "").strip()
    chosen = None if sector == AUTO or sector not in SECTORS else sector
    listed = M.find_listed(name)
    if listed is not None:
        st.session_state["lookup_note"] = ""
        return listed
    with st.spinner(f"Searching Wikipedia for {name}…"):
        try:
            facts, reason = _web_facts(re.sub(r"\s+", " ", name.lower()))
        except Exception as e:  # noqa: BLE001  network trouble: model on assumptions and say so
            facts, reason = None, str(e)
    if facts is not None:
        st.session_state["lookup_note"] = ""
        return M.web_profile(facts, chosen)
    st.session_state["lookup_note"] = reason
    return M.assumed_profile(name, chosen or M.guess_sector(name) or "Personal care")


# ------------------------------------------------------------------ welcome ---

def welcome() -> None:
    st.markdown(C.CSS, unsafe_allow_html=True)
    st.markdown("## Welcome to GrowthOS")
    st.markdown("Type a company name. GrowthOS builds a product × channel × day model of the business and shows which products "
                "and channels make money, whether discounts pay, what may run out and where to test the next marketing rupee.")
    with st.form("welcome_form", border=True):
        name = st.text_input("Company name", key="welcome_company", max_chars=80, placeholder="e.g. Dabur, Mamaearth, Acme Foods")
        sector = st.selectbox("Sector (used only if no public data is found)", [AUTO] + SECTORS, key="welcome_sector")
        st.caption("**How the data is found:** (1) full FY2025-26 results are built in for "
                   + ", ".join(p.company for p in M.LISTED.values())
                   + "; (2) any other company is looked up on Wikipedia for revenue, profit, products and brands; "
                   "(3) if nothing is found, everything is assumed. Product prices, channels, daily sales and stock are always "
                   "assumptions calibrated to the public totals. The result is an estimate, never the company's actual data.")
        c1, c2 = st.columns(2)
        go = c1.form_submit_button("Analyse this company", type="primary", width="stretch")
        demo = c2.form_submit_button("Explore the fictional demo company", width="stretch")
    if go:
        if not (name or "").strip():
            st.error("Type a company name first.")
            return
        load_company(profile_for(name, sector))
        st.session_state["onboarded"] = True
        st.session_state["goto_model"] = True
        st.rerun()
    if demo:
        st.session_state["company"] = (name or "").strip()
        st.session_state["onboarded"] = True
        st.rerun()


# --------------------------------------------------------------- model page ---

FIELD_OF = {"revenue": "revenue_cr", "annual revenue": "revenue_cr", "gross margin": "gross_margin", "advertising": "ap_pct",
            "revenue growth": "growth_pct", "online share": "online_share", "ebitda margin": "ebitda_margin",
            "operating margin": "ebitda_margin"}


def _field(label: str) -> str | None:
    low = label.lower()
    if low.startswith("revenue growth"):
        return "growth_pct"
    return next((f for k, f in FIELD_OF.items() if low.startswith(k)), None)


def _edited(p: M.Profile, vals: dict) -> M.Profile:
    """Apply edited values: assumed figures just change; a changed public figure turns the model into a what-if."""
    figs, notes, what_if = [], list(p.notes), False
    for f in p.figures:
        fld = _field(f.label)
        new = vals.get(fld) if fld else None
        if fld and new is not None and abs((getattr(p, fld) or 0.0) - new) > 1e-9:
            if f.status == "assumed":
                f = replace(f, value=new)
            else:
                what_if = True
                notes.append(f"What-if: {f.label} changed from {getattr(p, fld):g} to {new:g} (no longer the public figure).")
        figs.append(f)
    company = p.company if not what_if or p.company.endswith("(what-if)") else f"{p.company} (what-if)"
    return replace(p, figures=figs, notes=notes, company=company, **vals)


def _cell(x: str) -> str:
    return html.escape(x).replace("|", "&#124;") or "—"


def _figures_md(p: M.Profile) -> str:
    rows = ["| Figure | Value | Status | Note | Source |", "|---|---|---|---|---|"]
    for f in p.figures:
        if f.unit == "text":
            src = f"[link]({f.source})" if f.source else "—"
            rows.append(f"| {_cell(f.label)} | {_cell(f.note)} | {STATUS_LABEL.get(f.status, f.status)} | — | {src} |")
            continue
        val = f"₹{f.value:,.1f} cr" if f.unit == "₹ cr" else f"{f.value:g}%"
        src = f"[link]({f.source})" if f.source else "—"
        rows.append(f"| {_cell(f.label)} | {val} | {STATUS_LABEL.get(f.status, f.status)} | {_cell(f.note)} | {src} |")
    return "\n".join(rows)


def _switcher(key: str) -> None:
    with st.form(f"switch_{key}", border=True):
        c1, c2, c3 = st.columns([3, 2, 1])
        name = c1.text_input("Analyse another company", key=f"sw_name_{key}", max_chars=80, placeholder="e.g. Marico")
        sector = c2.selectbox("Sector if no public data", [AUTO] + SECTORS, key=f"sw_sector_{key}")
        ok = c3.form_submit_button("Analyse", type="primary", width="stretch")
    if ok and (name or "").strip():
        load_company(profile_for(name, sector))
        st.rerun()


def render() -> None:
    di = C.dataset()
    conn = C.conn()
    p = M.profile_of(conn) if di.modelled else None
    if p is None:
        st.markdown("### Company model")
        st.info("You are viewing the fictional demo company" + (" or your uploaded data" if di.uploaded else "")
                + ". Type a company name to build a model from public data and assumptions.")
        _switcher("empty")
        return

    st.markdown(f"### {html.escape(p.company)}" + (f" · {p.exchange}" if p.exchange else ""))
    if p.source_name == "Wikipedia" and p.listed:
        st.success("**Public data found on Wikipedia.** Revenue, profit, products and brands come from the linked article. "
                   "Gross margin, ad spend, channel mix, **product prices**, daily sales and stock are **assumptions** "
                   "calibrated to the public revenue.")
    elif p.source_name == "Wikipedia":
        st.warning("**Found on Wikipedia, but no revenue is listed there.** Products and brands are public; revenue and "
                   "everything else are **assumptions** (editable below).")
    elif p.listed:
        st.success("**Public data found.** Company totals below come from published FY2025-26 results (sources linked). "
                   "Products, prices, channels, daily sales and stock are **assumptions** calibrated to those totals.")
    else:
        note = st.session_state.get("lookup_note", "")
        st.warning("**No public data used.** Every number for this company is an **assumption** (editable below). "
                   "Treat all results as a what-if model." + (f" Reason: {note}." if note else ""))
    st.caption("This is a modelled estimate, not the company's actual data. Product- and channel-level results show what the "
               "public totals could imply under the stated assumptions; they are not claims about the company's real products.")

    st.markdown("#### 1 · Public figures and assumptions used")
    st.markdown(_figures_md(p))

    st.markdown("#### 2 · Does the model match the targets?")
    rec = M.reconcile(conn, p)
    for col in ("Public / target", "Model"):
        rec[col] = [("—" if v is None or v != v else f"{v:,.1f}") for v in rec[col]]
    st.dataframe(rec, hide_index=True, width="stretch")
    prof = "EBITDA" if (p.margin_label or "EBITDA").startswith("EBITDA") else "operating profit"
    st.caption(f"The model stops at contribution (after product cost, channel fees, logistics, returns and ads). Reported {prof} "
               "also deducts salaries and other overheads, so the gap between the two is what those costs would have to be.")

    st.markdown("#### 3 · Assumptions below company level")
    with st.expander("Products and price points (assumed)", expanded=False):
        prods = pd.read_sql_query("SELECT sku, product_name, brand, category, pack_size, mrp_paise, unit_cost_paise, lead_days, case_pack "
                                  "FROM products ORDER BY sku", conn)
        prods["mrp_rupees"] = prods.pop("mrp_paise") / 100
        prods["unit_cost_rupees"] = prods.pop("unit_cost_paise") / 100
        C.table(prods, hide_index=True, width="stretch")
        st.caption("Brand and category names are public; the price points are typical shelf prices assumed by GrowthOS. "
                   "Unit costs are scaled so total product cost matches the gross margin above.")
    with st.expander("Channels: mix, fees and returns (assumed)", expanded=False):
        ch = pd.DataFrame([{"Channel": c, "Share of revenue": f"{(M.ONLINE_SPLIT.get(c, 0) * p.online_share + M.OFFLINE_SPLIT.get(c, 0) * (100 - p.online_share)):.1f}%",
                            "Fee / trade margin": f"{a['fee']:g}%", "Fulfilment (% of avg MRP)": f"{a['fulfil']:g}%",
                            "Return rate": f"{a['ret_rate'] * 100:g}%"} for c, a in M.CHANNEL_ASSUMPTIONS.items()])
        st.dataframe(ch, hide_index=True, width="stretch")
    with st.expander("Other assumptions", expanded=False):
        st.markdown("- Model year FY2025-26 (1 Apr 2025 – 31 Mar 2026); revenue trends at the reported growth rate.\n"
                    "- Online channels run 10/20/30 % weekend events about every four weeks; offline runs a 10 % scheme monthly.\n"
                    "- Discount response: mass products more price-sensitive than premium; quick commerce most, offline least.\n"
                    "- Seasonality by category (sunscreen and cooling products peak in summer, creams and lotions in winter).\n"
                    "- Stock at 31 Mar 2026: assumed days of cover per product (a few short, a few long) and three open purchase orders.\n"
                    + "\n".join(f"- {n}" for n in M.COMMON_NOTES + p.notes))

    st.markdown("#### 4 · Change the assumptions")
    with st.form("model_edit", border=True):
        c = st.columns(3)
        rev = c[0].number_input("Annual revenue (₹ cr)", 1.0, 2_000_000.0, float(p.revenue_cr), 10.0, key="me_rev")
        gm = c[1].number_input("Gross margin (%)", 5.0, 95.0, float(p.gross_margin), 0.5, key="me_gm")
        ap = c[2].number_input("Ad & promotion (% of revenue)", 0.0, 60.0, float(p.ap_pct), 0.5, key="me_ap")
        c = st.columns(3)
        gr = c[0].number_input("Revenue growth (%)", -50.0, 200.0, float(p.growth_pct), 1.0, key="me_gr")
        on = c[1].number_input("Online share of revenue (%)", 0.0, 100.0, float(p.online_share), 1.0, key="me_on")
        eb = c[2].number_input(f"{p.margin_label or 'EBITDA margin'} (%) for the overheads check", -80.0, 80.0,
                               float(p.ebitda_margin or 0.0), 0.5, key="me_eb")
        cur_sector = next((f.note for f in p.figures if f.label.startswith("Sector")), SECTORS[0])
        sector = None if p.key != "assumed" else st.selectbox("Sector (product list)", SECTORS, index=SECTORS.index(cur_sector)
                                                    if cur_sector in SECTORS else 0, key="me_sector")
        ok = st.form_submit_button("Rebuild the model with these assumptions", type="primary")
    if ok:
        ebv = None if (p.ebitda_margin is None and eb == 0) else eb
        if p.key == "assumed":
            q = M.assumed_profile(p.company, sector or SECTORS[0], rev, gm, ap, gr, on, ebv)
        else:
            q = _edited(p, {"revenue_cr": rev, "gross_margin": gm, "ap_pct": ap, "growth_pct": gr, "online_share": on,
                            "ebitda_margin": ebv})
        load_company(q)
        st.rerun()

    st.markdown("#### Analyse another company")
    _switcher("main")
