"""Overview: KPIs with honest comparisons, trend, brands, channels, leaders and decision cards."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from growthos import analytics as A
from growthos.config import BRAND_COLORS, TEAL, AMBER, RED
from growthos.formatting import inr, inr_compact, num, pct, pp
from growthos.views import common as C


def _delta(comp: dict) -> str | None:
    if comp.get("label") == "No comparison":
        return None
    if comp.get("pct") is not None:
        d = comp.get("daily_pct")
        return f"{d:+.1%} per day" if d is not None else f"{comp['pct']:+.1%}"
    return f"{comp['label']} ({inr_compact(comp['abs']) if comp['abs'] is not None else ''})".replace("−", "-")


def render() -> None:
    scope = C.current_scope()
    if not C.scope_bar(scope):
        return
    s = C.summary(C.dv(), scope)
    if not s["has_data"]:
        C.empty_state()
        return  # never show the previous selection's cards
    cur, comp = s["current"], s["comparison"]
    if C.dataset().modelled:
        C.note("<b>Modelled estimate, not actual company data.</b> Net revenue here is at consumer prices after discounts and "
               "returns, before channel fees and trade margins. Reported revenue (see Company model) is net revenue minus those fees.")
    inv, _ = C.inventory(C.dv(), scope)
    urgent = inv[inv["status"].isin(["Out now", "Critical"])]

    st.caption(f"Comparison {s['prior_label']}. Current period {scope.days} days"
               + (f", prior {s['prior_scope'].days} days. '/day' compares daily averages." if s["prior_scope"] else "."))
    k = st.columns(5)
    k[0].metric("Net revenue", inr_compact(cur["net_revenue_paise"]), _delta(comp["net_revenue_paise"]),
                help=f"Exact: {inr(cur['net_revenue_paise'], 2)}. Gross − discounts − refunds. Total change {comp['net_revenue_paise']['label']}; delta shown is the daily-average change.")
    k[1].metric("Contribution profit", inr_compact(cur["contribution_paise"]), _delta(comp["contribution_paise"]),
                help=f"Exact: {inr(cur['contribution_paise'], 2)}. After COGS, fees, logistics and ads; before overheads and tax. Total change {comp['contribution_paise']['label']}; delta shown is the daily-average change.")
    k[2].metric("Contribution margin", pct(cur["margin"]), pp(comp["margin_pp"]) if comp["margin_pp"] is not None else None,
                help="Σ contribution ÷ Σ net revenue (weighted). Change in percentage points.")
    k[3].metric("Net units", num(cur["net_units"]), _delta(comp["net_units"]), help="Shipped − returned units.")
    k[4].metric("Urgent SKUs", f"{urgent['sku'].nunique()}", None,
                help=f"Distinct SKUs critical or out of stock at the {C.dataset().snapshot:%d %b %Y} snapshot (pooled stock, independent of the date filter).")

    left, right = st.columns([3, 2])
    with left:
        tr = A.daily_trend(s["rows"])
        fig = go.Figure()
        fig.add_scatter(x=tr["day"], y=tr["net_revenue_paise"] / 100, name="Net revenue", line=dict(color=TEAL, width=2),
                        hovertemplate="%{x}<br>Net revenue ₹%{y:,.2f}<extra></extra>")
        fig.add_scatter(x=tr["day"], y=tr["contribution_paise"] / 100, name="Contribution profit",
                        line=dict(color=AMBER, width=2), hovertemplate="%{x}<br>Contribution ₹%{y:,.2f}<extra></extra>")
        fig.update_yaxes(title_text="₹ per day", rangemode="tozero")
        st.plotly_chart(C.style_fig(fig, "Daily net revenue and contribution profit (₹/day)"), width="stretch")
    with right:
        b = C.brand_tbl(C.dv(), scope)
        fig = go.Figure()
        fig.add_bar(y=b["brand"], x=b["net_revenue_paise"] / 100, name="Net revenue", orientation="h",
                    marker_color="#C9DAD7", hovertemplate="%{y}<br>Net revenue ₹%{x:,.0f}<extra></extra>")
        fig.add_bar(y=b["brand"], x=b["contribution_paise"] / 100, name="Contribution", orientation="h",
                    marker_color=TEAL, hovertemplate="%{y}<br>Contribution ₹%{x:,.0f}<extra></extra>")
        fig.update_layout(barmode="group")
        fig.update_xaxes(title_text="₹ in period")
        st.plotly_chart(C.style_fig(fig, "Brand net revenue vs contribution (₹)"), width="stretch")
        st.caption(" · ".join(f"{r.brand}: margin {pct(r.margin)}" for r in b.itertuples()))

    # leaders
    skus = C.sku_tbl(C.dv(), scope)
    L = A.leaders(skus)
    st.subheader("What sold most, and what earned most")
    c1, c2, c3 = st.columns(3)
    c1.markdown(f"**Most net units**  \n{L['units']['product_name']}  \n{num(L['units']['net_units'])} units · margin {pct(L['units']['margin'])}")
    c2.markdown(f"**Highest net revenue**  \n{L['revenue']['product_name']}  \n{inr(L['revenue']['net_revenue_paise'])}")
    c3.markdown(f"**Highest contribution profit**  \n{L['contribution']['product_name']}  \n{inr(L['contribution']['contribution_paise'])} · {inr(L['contribution']['contrib_per_unit_paise'], 2)}/unit")
    same = L["units"]["sku"] == L["contribution"]["sku"]
    losers = L["losers"]
    st.markdown(("The volume leader is also the contribution leader." if same else
                 f"**The volume leader is not the profit leader.** {L['units']['product_name']} sold the most units at a "
                 f"{pct(L['units']['margin'])} margin, while {L['contribution']['product_name']} earned the most contribution.")
                + (f" {len(losers)} SKU(s) lost money after ads: " + ", ".join(
                    f"{r.product_name} ({inr(r.contribution_paise)})" for r in losers.itertuples()) + "."
                   if len(losers) else " No SKU lost money after ads at the SKU level."))

    # channels
    ch = A.channel_table(s["rows"])
    st.subheader("Channels ranked by contribution profit")
    show = C.rupees(ch, ["net_revenue_paise", "contribution_paise", "ad_paise"])
    show["margin"] = show["margin"].astype(float) * 100
    C.table(show[["rank", "channel", "net_units", "net_revenue_paise", "ad_paise", "contribution_paise", "margin"]],
                 hide_index=True, width="stretch",
                 column_config={"rank": "Rank", "channel": "Channel", "net_units": st.column_config.NumberColumn("Net units"),
                                "net_revenue_paise": C.money_col("Net revenue"), "ad_paise": C.money_col("Ad spend"),
                                "contribution_paise": C.money_col("Contribution profit"),
                                "margin": C.pct_col("Contribution margin")})

    # decision cards
    st.subheader("Decisions to consider")
    budget = int(st.session_state.get("budget_rupees", 10_000)) * 100
    cs = C.cards(C.dv(), scope, budget)
    if not cs:
        st.info("No decision cards for this scope.")
    cols = st.columns(max(1, len(cs)))
    for i, (col, c) in enumerate(zip(cols, cs)):
        with col:
            st.markdown(C.card_html(c), unsafe_allow_html=True)
            if st.button(f"Open {c['page']} →", key=f"card_{i}", help="Keeps the current filters"):
                C.go_to(c["page"])
    st.caption("Impacts are shown separately and are not additive: they overlap and rest on different assumptions.")

    mk = C.marketing(C.dv(), scope, budget, 1.5, None)
    b = mk["best"]
    with st.container(border=True):
        if b is not None:
            st.markdown(f"**Best eligible marketing test ({inr(budget)} over 14 days):** {b['product_name']} on {b['channel']} · "
                        f"modeled added contribution {inr(b['added_down_paise'])} / **{inr(b['added_base_paise'])}** / {inr(b['added_up_paise'])} "
                        f"(downside / base / upside) · break-even {num(b['break_even_units'])} incremental units. "
                        f"Modeled, not observed.")
        else:
            st.markdown("**Marketing test:** no SKU × channel pair is eligible in this scope, so hold the budget.")
        if st.button("Open marketing analysis →", key="mk_drill"):
            C.go_to("Product & Channel Profit")

    with st.expander("How we calculate this: revenue-to-contribution bridge"):
        br = A.bridge(cur)
        t = br.assign(amount=br["paise"].map(lambda p: inr(p, 2)))[["step", "amount"]]
        C.table(t, hide_index=True, width="stretch", column_config={"step": "Step", "amount": "Amount (₹)"})
        st.markdown(
            "- **Net revenue** = gross sales (list price × shipped) − discounts − refunds of returned units at the discounted price.\n"
            "- **Pre-ad contribution** = net revenue − COGS (net units × landed cost) − channel fees (commission × net revenue) "
            "− fulfillment (per shipped unit) − return handling (per return).\n"
            "- **Contribution profit** = pre-ad contribution − ad spend. It excludes overheads, salaries, tax, depreciation "
            "and financing, so it is **not** statutory net profit.\n"
            "- Margins are weighted: Σ contribution ÷ Σ net revenue. Prices are simplified and tax-exclusive. All money is stored in integer paise.")
