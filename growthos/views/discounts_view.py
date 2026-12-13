"""Discounts: matched comparison by exact tier, plus a transparent what-if calculator."""
from __future__ import annotations

from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from growthos import db
from growthos import analytics as A
from growthos.config import AMBER, MIN_MATCHED_DAYS, TEAL
from growthos.discounts import LIMITATIONS, discount_scenario, unit_pre_ad_contribution
from growthos.formatting import inr, num, pct
from growthos.views import common as C



def render() -> None:
    scope = C.current_scope()
    if not C.scope_bar(scope, "Matching uses only days inside the selected window (and no later than the snapshot). "
                              "Each promotion day is compared with full-price days of the same SKU, channel and weekday within ±28 days."):
        return
    st.markdown("### When we offered a discount, did we earn more or merely sell more?")
    tiers = {f"{t / 100:g}% off": t for t in A.discount_tiers(C.conn())}
    if not tiers:
        st.info("There are no discounted sales in this data, so there is nothing to compare. "
                "The what-if calculator below still works.")
        _what_if(scope)
        return
    labels = list(tiers)
    default = labels.index(f"{A.default_tier(list(tiers.values())) / 100:g}% off")
    if st.session_state.get("disc_tier") not in labels:
        st.session_state.pop("disc_tier", None)
    tier_label = st.radio("Discount tier", labels, index=default, horizontal=True, key="disc_tier")
    tier = tiers[tier_label]
    da = C.discount(C.dv(), scope, tier)
    s = da["summary"]
    c = st.columns(4)
    c[0].metric("Matched promotion days", num(s["matched_days"]), help="SKU × channel days at this tier with ≥ 2 controls")
    c[1].metric("Unique control days", num(s["unique_control_days"]))
    c[2].metric("Unmatched promotion days", num(s["unmatched_days"]), help="Fewer than 2 same-weekday full-price controls")
    c[3].metric("SKU × channel pairs", num(s["pairs"]))

    if s["matched_days"] < MIN_MATCHED_DAYS:
        st.warning(f"**Insufficient data** for a directional summary: {s['matched_days']} matched days "
                   f"(need {MIN_MATCHED_DAYS}); {s['treated_days']} promotion days at {tier_label} in scope.")
        if st.button("Widen to last 90 days to snapshot", key="widen"):
            lo, snap = C.dataset().bounds
            C.set_dates(max(lo, snap - timedelta(days=89)), snap)
            st.rerun()
    else:
        o, e = s["obs"], s["exp"]
        tone = st.error if "earned less" in s["label"] else st.success if "earned more" in s["label"] else st.info
        gap_txt = inr(s["contribution_gap"])
        contrib_pct = pct(s["contribution_delta"], signed=True) if s["contribution_delta"] is not None else "N/A (baseline ≤ 0)"
        tone(f"**{s['label']}** (association). Units {pct(s['units_delta'], signed=True)}, contribution {contrib_pct} "
             f"per matched day; total gap vs matched expectation {gap_txt} over {s['matched_days']} days.")
        comp = pd.DataFrame([
            {"Measure": "Net units / day", "At " + tier_label: f"{o['units']:.2f}", "Matched full price": f"{e['units']:.2f}"},
            {"Measure": "Net revenue / day", "At " + tier_label: inr(o["revenue"], 2), "Matched full price": inr(e["revenue"], 2)},
            {"Measure": "Contribution / day", "At " + tier_label: inr(o["contribution"], 2), "Matched full price": inr(e["contribution"], 2)},
            {"Measure": "Contribution margin", "At " + tier_label: pct(o["margin"]), "Matched full price": pct(e["margin"])},
            {"Measure": "Total contribution (matched days)", "At " + tier_label: inr(s["obs_total"]["contribution"]),
             "Matched full price": inr(s["exp_total"]["contribution"])},
        ])
        left, right = st.columns([3, 2])
        left.dataframe(comp, hide_index=True, width="stretch")
        fig = go.Figure()
        fig.add_bar(x=["Units / day", "Contribution / day (₹)"], y=[e["units"], e["contribution"] / 100], name="Matched full price", marker_color="#C9DAD7")
        fig.add_bar(x=["Units / day", "Contribution / day (₹)"], y=[o["units"], o["contribution"] / 100], name=tier_label, marker_color=TEAL)
        fig.update_layout(barmode="group")
        right.plotly_chart(C.style_fig(fig, "Promotion day vs matched baseline (units and ₹ per day)", 300), width="stretch")
        st.caption("Baseline margin = Σ expected contribution ÷ Σ expected revenue. " + LIMITATIONS)

    pairs = da["pairs"]
    if not pairs.empty:
        with st.expander(f"Per SKU × channel results at {tier_label} (never pooled across pairs for matching)", expanded=False):
            p = pairs.copy()
            p["units_delta"] = p["units_delta"].astype(float) * 100
            p["contribution_gap_paise"] = p["contribution_gap_paise"] / 100
            C.table(p, hide_index=True, width="stretch", column_config={
                "sku": "SKU", "channel": "Channel", "treated_days": "Promo days", "matched_days": "Matched",
                "unmatched_days": "Unmatched", "units_delta": C.pct_col("Units vs baseline"),
                "contribution_gap_paise": C.money_col("Contribution gap (total)"), "outcome": "Outcome"})
            st.caption("Pairs with fewer than 5 matched days are labelled 'Insufficient data'.")
            st.download_button("Download matched days (CSV)", _matches_csv(da["matches"]), "growthos_matched_days.csv", "text/csv")

    st.divider()
    _what_if(scope)


def _matches_csv(m: pd.DataFrame) -> bytes:
    out = m.copy()
    out["control_days"] = out["control_days"].map(lambda t: " ".join(str(d) for d in t))
    for c in ("obs_revenue", "obs_contribution", "exp_revenue", "exp_contribution"):
        out[c.replace("_", "_") + "_rupees"] = out[c] / 100
        out = out.drop(columns=c)
    return C.csv(out)


def _what_if(scope) -> None:
    st.markdown("### What-if: proposed discount for one SKU on one channel")
    st.caption("Scenario model, separate from the historical analysis above. Simplified: no returns, fee proportional to "
               "the discounted price, COGS and fulfillment per unit, ads fixed for the period.")
    conn = C.conn()
    prods = C.products(C.dv())
    lst = db.listings(conn)
    skus = db.resolve_skus(conn, scope) or prods["sku"].tolist()
    lst = lst[lst["sku"].isin(skus)]
    if scope.channels:
        lst = lst[lst["channel"].isin(scope.channels)]
    if lst.empty:
        st.info("No listed SKU × channel pair in the current filters.")
        return
    labels = dict(zip(prods["sku"], prods["sku"] + " · " + prods["product_name"]))
    c1, c2 = st.columns(2)
    sku_opts = sorted(lst["sku"].unique())
    if st.session_state.get("wi_sku") not in sku_opts:
        st.session_state["wi_sku"] = "AUR-FW-01" if "AUR-FW-01" in sku_opts else sku_opts[0]
    sku = c1.selectbox("SKU", sku_opts, key="wi_sku", format_func=lambda s: labels[s])
    ch_opts = lst[lst["sku"] == sku]["channel"].tolist()
    if st.session_state.get("wi_ch") not in ch_opts:
        st.session_state["wi_ch"] = ch_opts[0]
    channel = c2.selectbox("Channel", ch_opts, key="wi_ch")
    p = prods[prods["sku"] == sku].iloc[0]
    ch = db.channels(conn).set_index("name").loc[channel]
    rows = db.load_rows(conn, db.Scope(scope.start, scope.end, skus=(sku,), channels=(channel,)))
    q0_hist = int(rows.loc[rows["discount_bps"] == 0, "shipped_units"].sum())
    ads_hist = int(rows["ad_paise"].sum())
    c1, c2, c3, c4 = st.columns(4)
    disc = c1.slider("Proposed discount (%)", 0, 40, 20, 1, key="wi_disc")
    lift = c2.slider("Expected volume lift (%)", 0, 300, 30, 5, key="wi_lift")
    extra = c3.number_input("Incremental campaign cost E (₹)", 0, 10_00_000, 0, 500, key="wi_extra")
    q0 = c4.number_input("Baseline units Q0 (full-price units in period)", 0, 1_000_000, q0_hist, 1, key=f"wi_q0_{sku}_{channel}_{scope.start}_{scope.end}")
    c0 = unit_pre_ad_contribution(int(p["mrp_paise"]), 0, int(ch["commission_bps"]), int(p["unit_cost_paise"]), int(ch["fulfillment_paise_per_shipped_unit"]))
    c1v = unit_pre_ad_contribution(int(p["mrp_paise"]), disc * 100, int(ch["commission_bps"]), int(p["unit_cost_paise"]), int(ch["fulfillment_paise_per_shipped_unit"]))
    r = discount_scenario(int(q0), c0, c1v, ads_hist, int(extra) * 100, lift * 100)
    st.markdown("**Assumptions**")
    C.table(pd.DataFrame([
        {"Input": "List price", "Value": inr(p["mrp_paise"], 2)}, {"Input": "Commission", "Value": f"{ch['commission_bps'] / 100:.2f}%"},
        {"Input": "Landed unit cost", "Value": inr(p["unit_cost_paise"], 2)},
        {"Input": "Fulfillment per unit", "Value": inr(ch["fulfillment_paise_per_shipped_unit"], 2)},
        {"Input": "Fixed period ads A", "Value": inr(ads_hist, 2) + f" (actual, {scope.start:%d %b} – {scope.end:%d %b})"},
        {"Input": "c0 = pre-ad contribution per unit at list price", "Value": inr(c0, 2)},
        {"Input": f"c1 = pre-ad contribution per unit at {disc}% off", "Value": inr(c1v, 2)},
    ]), hide_index=True, width="stretch")
    m = st.columns(4)
    m[0].metric("Base profit (Q0·c0 − A)", inr(r.base_profit))
    m[1].metric("Scenario profit", inr(r.scenario_profit), f"{inr(r.delta)} vs base".replace("−", "-"), delta_color="normal")
    m[2].metric("Units to preserve base profit", num(r.units_needed) if r.units_needed is not None else "No profitable volume solution")
    m[3].metric("Required lift", pct(r.required_lift) if r.required_lift is not None else ("Undefined (Q0 = 0)" if q0 == 0 else "N/A"))
    (st.success if r.delta >= 0 and r.units_needed is not None else st.warning)(r.message)
    st.caption("Scenario units = floor(Q0 × (1 + lift)); units needed = ceil((Q0·c0 + E) ÷ c1). "
               "The Excel Pricing Lab uses the same formulas (ROUND to paise, INT for floor, ROUNDUP for ceil).")
