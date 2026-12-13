"""Product & Channel Profit: SKU table, same-SKU channel comparison, quadrant, marketing test, ₹299 illustration."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from growthos import analytics as A
from growthos.config import AMBER, BRAND_COLORS, GREY, MIN_SAMPLE_UNITS, RED, TEAL
from growthos.formatting import inr, num, pct
from growthos.metrics import ILLUSTRATION_299, illustrative_unit_contribution, safe_ratio
from growthos.views import common as C

METRICS = {
    "Net units": ("net_units", False),
    "Net revenue": ("net_revenue_paise", True),
    "Total contribution": ("contribution_paise", True),
    "Contribution per unit": ("contrib_per_unit_paise", True),
}
MONEY = ["gross_paise", "net_revenue_paise", "discount_paise", "cogs_paise", "fee_paise", "logistics_paise",
         "ad_paise", "pre_ad_paise", "contribution_paise", "contrib_per_unit_paise", "refund_paise",
         "fulfillment_paise", "return_cost_paise", "pre_ad_per_unit_paise"]


def waterfall(row: pd.Series, title: str) -> go.Figure:
    steps = [(s, k, sign) for s, k, sign in A.BRIDGE_STEPS]
    fig = go.Figure(go.Waterfall(
        x=[s for s, _, _ in steps],
        measure=["absolute" if i == 0 else ("total" if sign == 0 else "relative") for i, (_, _, sign) in enumerate(steps)],
        y=[(row[k] / 100) * (1 if sign >= 0 else -1) for _, k, sign in steps],
        connector=dict(line=dict(color="#CFC6B8")),
        increasing=dict(marker=dict(color=TEAL)), decreasing=dict(marker=dict(color=AMBER)),
        totals=dict(marker=dict(color="#1F4E4B")),
        hovertemplate="%{x}<br>₹%{y:,.2f}<extra></extra>"))
    fig.update_yaxes(title_text="₹")
    return C.style_fig(fig, title, 360)


def render() -> None:
    scope = C.current_scope()
    if not C.scope_bar(scope):
        return
    t = C.sku_tbl(C.dv(), scope)
    if t.empty or int(t["shipped_units"].sum()) == 0:
        C.empty_state()
        return
    tabs = st.tabs(["SKU profitability", "Same SKU across channels", "Volume vs margin", "Marketing test",
                    "₹299 unit economics (illustration)"])

    # ---------------------------------------------------------- SKU table
    with tabs[0]:
        c1, c2 = st.columns([2, 3])
        q = c1.text_input("Search SKU, product or brand", key="sku_search", placeholder="e.g. face wash, KES, Neelam" if not C.is_uploaded() else "Type part of a SKU, product or brand")
        metric = c2.radio("Rank by", list(METRICS), horizontal=True, key="sku_metric", index=2)
        col, is_money = METRICS[metric]
        view = t.copy()
        if q:
            ql = q.lower()
            view = view[view.apply(lambda r: ql in f"{r['sku']} {r['product_name']} {r['brand']} {r['category']}".lower(), axis=1)]
        view = view.sort_values(col, ascending=False, na_position="last")
        top = view.head(15).iloc[::-1]
        colors = [RED if v is not None and v < 0 else (GREY if s else TEAL) for v, s in zip(top[col], top["small_sample"])]
        fig = go.Figure(go.Bar(y=top["product_name"], x=(top[col].astype(float) / (100 if is_money else 1)), orientation="h",
                               marker_color=colors, hovertemplate="%{y}<br>%{x:,.2f}<extra></extra>"))
        unit = "₹" if is_money else "units"
        fig.update_xaxes(title_text=unit)
        st.plotly_chart(C.style_fig(fig, f"Top 15 SKUs by {metric.lower()} ({unit}); grey = fewer than {MIN_SAMPLE_UNITS} net units, red = negative", 420),
                        width="stretch")
        show = C.rupees(view, MONEY)
        show["margin"] = show["margin"].astype(float) * 100
        show["sample"] = show["small_sample"].map({True: f"Small (<{MIN_SAMPLE_UNITS})", False: "OK"})
        cols = ["sku", "product_name", "brand", "shipped_units", "returned_units", "net_units", "net_revenue_paise",
                "discount_paise", "cogs_paise", "fee_paise", "logistics_paise", "ad_paise", "contribution_paise",
                "margin", "contrib_per_unit_paise", "sample"]
        C.table(show[cols], hide_index=True, width="stretch", height=420, column_config={
            "sku": "SKU", "product_name": "Product", "brand": "Brand", "shipped_units": "Shipped", "returned_units": "Returns",
            "net_units": "Net units", "net_revenue_paise": C.money_col("Net revenue"), "discount_paise": C.money_col("Discount"),
            "cogs_paise": C.money_col("COGS"), "fee_paise": C.money_col("Channel fees"),
            "logistics_paise": C.money_col("Logistics", "Fulfillment + return handling"), "ad_paise": C.money_col("Ads"),
            "contribution_paise": C.money_col("Contribution"), "margin": C.pct_col("Margin"),
            "contrib_per_unit_paise": st.column_config.NumberColumn("Contribution / net unit", format="₹%.2f"),
            "sample": "Sample size"})
        st.download_button("Download SKU table (CSV, ₹ with paise precision)", C.csv(show[cols]),
                           file_name=f"growthos_sku_profit_{scope.start}_{scope.end}.csv", mime="text/csv")

    # ------------------------------------------------------- channel compare
    with tabs[1]:
        labels = dict(zip(t["sku"], t["sku"] + " · " + t["product_name"]))
        opts = t.sort_values("contribution_paise", ascending=False)["sku"].tolist()
        default = "AUR-FW-01" if "AUR-FW-01" in opts else opts[0]
        if st.session_state.get("cmp_sku") not in opts:
            st.session_state["cmp_sku"] = default
        sku = st.selectbox("SKU", opts, key="cmp_sku", format_func=lambda s: labels[s])
        cc = C.channel_cmp(C.dv(), sku, scope)
        if scope.channels:
            C.note("All five channels are shown for comparison. Channels outside your channel filter are marked 'outside filter'.")
        active = cc[cc["net_units"] > 0]
        if len(active):
            best_unit = active.loc[active["contrib_per_unit_paise"].astype(float).idxmax()]
            best_total = active.loc[active["contribution_paise"].idxmax()]
            st.markdown(
                f"**Highest contribution per retained unit:** {best_unit['channel']} ({inr(best_unit['contrib_per_unit_paise'], 2)}). "
                f"**Highest total contribution:** {best_total['channel']} ({inr(best_total['contribution_paise'])}). "
                + ("Same channel leads both." if best_unit["channel"] == best_total["channel"] else
                   "They differ: per-unit economics and scale point to different channels."))
        fig = go.Figure()
        cc_plot = cc.copy()
        cc_plot["label"] = [f"{c} (not listed)" if s == "Not listed" else c for c, s in zip(cc["channel"], cc["status"])]
        fig.add_bar(x=cc_plot["label"], y=cc_plot["contrib_per_unit_paise"].astype(float).fillna(0) / 100,
                    marker_color=[TEAL if s == "Active" else GREY for s in cc["status"]],
                    hovertemplate="%{x}<br>₹%{y:,.2f} per retained unit<extra></extra>")
        fig.update_yaxes(title_text="₹ per net unit")
        st.plotly_chart(C.style_fig(fig, f"{sku}: contribution profit per retained unit by channel (₹)"), width="stretch")
        show = C.rupees(cc, MONEY)
        show["margin"] = show["margin"].astype(float) * 100
        show["status"] = [st_ + ("" if f else " · outside filter") + (" · small sample" if sm and st_ == "Active" else "")
                          for st_, f, sm in zip(cc["status"], cc["in_filter"], cc["small_sample"])]
        C.table(show[["channel", "status", "net_units", "gross_paise", "net_revenue_paise", "cogs_paise", "fee_paise",
                           "logistics_paise", "ad_paise", "contribution_paise", "margin", "contrib_per_unit_paise"]],
                     hide_index=True, width="stretch", column_config={
                         "channel": "Channel", "status": "Status", "net_units": "Net units",
                         "gross_paise": C.money_col("Gross"), "net_revenue_paise": C.money_col("Net revenue"),
                         "cogs_paise": C.money_col("COGS"), "fee_paise": C.money_col("Fees"),
                         "logistics_paise": C.money_col("Logistics"), "ad_paise": C.money_col("Ads"),
                         "contribution_paise": C.money_col("Contribution"), "margin": C.pct_col("Margin"),
                         "contrib_per_unit_paise": st.column_config.NumberColumn("Contribution / unit", format="₹%.2f")})
        listed = cc[cc["status"] != "Not listed"]["channel"].tolist()
        wf_choice = st.selectbox("Cost waterfall for", ["All channels combined"] + listed, key="wf_choice")
        row = cc[cc["channel"].isin(listed)][[k for _, k, _ in A.BRIDGE_STEPS]].sum() if wf_choice == "All channels combined" \
            else cc[cc["channel"] == wf_choice].iloc[0]
        st.plotly_chart(waterfall(row, f"{sku} · {wf_choice}: gross sales to contribution profit (₹)"), width="stretch")

    # ------------------------------------------------------------- quadrant
    with tabs[2]:
        pairs = C.pairs_tbl(C.dv(), scope)
        lvl = st.radio("Level", ["SKU", "SKU × channel"], horizontal=True, key="quad_level")
        d = t.copy() if lvl == "SKU" else pairs[pairs["net_units"] > 0].copy()
        d = d[d["net_revenue_paise"] > 0]
        d["margin_pct"] = d["margin"].astype(float) * 100
        d["label"] = d["product_name"] + ("" if lvl == "SKU" else " · " + d.get("channel", ""))
        med_units = float(d["net_units"].median()) if len(d) else 0
        overall = safe_ratio(d["contribution_paise"].sum(), d["net_revenue_paise"].sum()) or 0
        fig = go.Figure()
        for brand, g in d.groupby("brand"):
            fig.add_scatter(x=g["net_units"], y=g["margin_pct"], mode="markers", name=brand, text=g["label"],
                            marker=dict(size=10, color=BRAND_COLORS.get(brand, TEAL),
                                        symbol=["circle-open" if s else "circle" for s in g["small_sample"]]),
                            hovertemplate="%{text}<br>%{x:,} net units<br>margin %{y:.1f}%<extra></extra>")
        fig.add_vline(x=med_units, line_dash="dot", line_color=GREY)
        fig.add_hline(y=overall * 100, line_dash="dot", line_color=GREY)
        fig.update_xaxes(title_text="Net units (log scale)", type="log")
        fig.update_yaxes(title_text="Contribution margin (%)")
        st.plotly_chart(C.style_fig(fig, "Volume vs contribution margin; lines = median units and weighted average margin; hollow = small sample", 460),
                        width="stretch")
        d["quadrant"] = [("High volume" if u >= med_units else "Low volume") + " · " + ("high margin" if m >= overall * 100 else "low margin")
                         for u, m in zip(d["net_units"], d["margin_pct"])]
        C.table(d.groupby("quadrant").agg(items=("label", "count"), examples=("label", lambda x: ", ".join(list(x)[:4]))).reset_index(),
                     hide_index=True, width="stretch")

    # ------------------------------------------------------------ marketing
    with tabs[3]:
        st.markdown("#### Where should the next marketing experiment go?")
        c1, c2, c3 = st.columns(3)
        budget = c1.number_input("Incremental test budget (₹, 14 days)", min_value=1_000, max_value=10_00_000,
                                 step=1_000, key="budget_rupees")
        mult = c2.slider("Assumed cost per incremental unit = × historical spend per net unit", 1.0, 3.0, 1.5, 0.05, key="cpiu_mult")
        override = c3.number_input("Or fix cost per incremental retained unit (₹, 0 = use multiplier)", min_value=0,
                                   max_value=5_000, value=0, step=5, key="cpiu_override")
        mk = C.marketing(C.dv(), scope, int(budget) * 100, float(mult), int(override) * 100 if override else None)
        cands = mk["candidates"]
        if cands.empty:
            st.info("No listed SKU × channel pairs in scope.")
        else:
            _marketing_body(mk)

    # ----------------------------------------------------------- illustration
    with tabs[4]:
        _illustration()


def _marketing_body(mk: dict) -> None:
    if True:
        cands = mk["candidates"]
        el = mk["eligible"]
        b = mk["best"]
        if b is None:
            st.warning("**Hold the budget.** No pair passes every screen in this scope. Reasons per pair are listed below.")
        else:
            st.success(f"**Recommended pilot:** {b['product_name']} on {b['channel']}. Modeled added contribution "
                       f"{inr(b['added_base_paise'])} in the base case after spending {inr(mk['budget_paise'])}.")
            sc = pd.DataFrame([
                {"Scenario": "Downside (cost × 1.25)", "Cost per incremental unit": inr(int(-(-b['cpiu_paise'] * 1.25 // 1)), 2),
                 "Incremental retained units": num(b["inc_units_down"]), "Added contribution": inr(b["added_down_paise"])},
                {"Scenario": "Base", "Cost per incremental unit": inr(b["cpiu_paise"], 2),
                 "Incremental retained units": num(b["inc_units_base"]), "Added contribution": inr(b["added_base_paise"])},
                {"Scenario": "Upside (cost × 0.75)", "Cost per incremental unit": inr(int(-(-b['cpiu_paise'] * 0.75 // 1)), 2),
                 "Incremental retained units": num(b["inc_units_up"]), "Added contribution": inr(b["added_up_paise"])},
            ])
            C.table(sc, hide_index=True, width="stretch")
            p = mk["plan"]
            st.markdown(f"- **Break-even:** {num(b['break_even_units'])} incremental retained units "
                        f"(budget ÷ {inr(b['pre_ad_per_unit_paise'], 2)} historical pre-ad contribution per retained unit).\n"
                        f"- **Stock capacity:** {num(b['stock_capacity'])} pooled units after 14 days of baseline demand; "
                        f"the base case needs about {num(b['units_to_ship'])} shipped units.\n"
                        f"- **Pilot design:** {p['design']}\n- **Review:** {p['review']}\n- **Stop rule:** {p['stop_rule']}\n"
                        f"- **Success:** {p['success']}")
            if len(el) > 1:
                r2 = el.iloc[1]
                st.markdown(f"**Runner-up:** {r2['product_name']} on {r2['channel']}: base {inr(r2['added_base_paise'])}, "
                            f"break-even {num(r2['break_even_units'])} units, cost/incremental unit {inr(r2['cpiu_paise'], 2)}.")
        show = cands.copy()
        show = C.rupees(show, ["ad_paise", "pre_ad_paise", "contribution_paise", "pre_ad_per_unit_paise", "cpiu_paise",
                               "added_down_paise", "added_base_paise", "added_up_paise", "spend_per_unit_paise"])
        cols = ["product_name", "channel", "eligible", "reasons", "net_units", "ad_paise", "screening_ratio",
                "pre_ad_per_unit_paise", "cpiu_paise", "inc_units_base", "break_even_units", "added_down_paise",
                "added_base_paise", "added_up_paise", "stock_capacity"]
        C.table(show[cols], hide_index=True, width="stretch", height=380, column_config={
            "product_name": "Product", "channel": "Channel", "eligible": "Eligible", "reasons": "Screen result",
            "net_units": "Net units", "ad_paise": C.money_col("Ad spend"),
            "screening_ratio": st.column_config.NumberColumn("Pre-ad contribution ÷ spend", format="%.2f×",
                                                             help="Descriptive screen only, not causal ROAS"),
            "pre_ad_per_unit_paise": st.column_config.NumberColumn("Pre-ad contribution / unit", format="₹%.2f"),
            "cpiu_paise": st.column_config.NumberColumn("Assumed cost / incremental unit", format="₹%.2f"),
            "inc_units_base": "Incremental units (base)", "break_even_units": "Break-even units",
            "added_down_paise": C.money_col("Added (downside)"), "added_base_paise": C.money_col("Added (base)"),
            "added_up_paise": C.money_col("Added (upside)"), "stock_capacity": "Stock capacity (units)"})
        st.caption(f"{len(el)} eligible of {len(cands)} listed pairs. Screens: contribution after ads > 0, ≥ {MIN_SAMPLE_UNITS} retained units, "
                   "ad spend > 0, base case positive, and pooled stock covering baseline demand plus the test. "
                   "Organic sales are inside historical spend per unit, so the cost proxy may understate the true incremental cost. "
                   "Existing ads are already deducted in history and are not deducted again.")

def _illustration() -> None:
    if True:
        st.markdown("#### Illustrative unit economics exercise (not seeded data)")
        st.caption("Interview illustration only. Kept out of all production totals and rankings.")
        res = illustrative_unit_contribution(ILLUSTRATION_299["list_price"], ILLUSTRATION_299["cogs"], ILLUSTRATION_299["other_costs"])
        ill = pd.DataFrame([{"Channel": ch, "List price (₹)": ILLUSTRATION_299["list_price"], "COGS (₹)": ILLUSTRATION_299["cogs"],
                             "Other variable costs incl. ads (₹)": cost, "Unit contribution (₹)": res[ch]}
                            for ch, cost in ILLUSTRATION_299["other_costs"].items()]).sort_values("Unit contribution (₹)", ascending=False)
        C.table(ill, hide_index=True, width="stretch")
        st.markdown("Assumes no returns and no discount. Nykaa earns ₹100 per unit, Amazon ₹80 and Blinkit ₹45. "
                    "Per-unit ranking alone does not decide allocation: scale, stock and incremental demand matter too.")
