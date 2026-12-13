"""Inventory: pooled all-channel stock at the snapshot, forecasts, backtests and order suggestions."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from growthos.config import AMBER, GREY, RED, TEAL
from growthos.formatting import inr, num, pct
from growthos.inventory import TRAILING
from growthos.views import common as C

STATUS_ICON = {"Out now": "⛔ Out now", "Critical": "🔴 Critical", "Watch": "🟠 Watch", "Healthy": "🟢 Healthy",
               "No recent demand": "⚪ No recent demand"}


def render() -> None:
    scope = C.current_scope()
    C.scope_bar(scope, f"<b>Inventory always uses the {C.dataset().snapshot:%d %b %Y} closing snapshot and pooled all-channel demand.</b> "
                       "The date and channel filters do not apply here; brand, category and SKU filters do. "
                       + ("Stock levels and forecasts are modelled assumptions, not the company's actual stock." if C.dataset().modelled
                          else "Forecasts are statistical estimates from your sales history." if C.is_uploaded()
                          else "Forecasts are simulations on synthetic data."))
    inv, details = C.inventory(C.dv(), scope)
    if inv.empty:
        C.empty_state("No products match the brand/category/SKU filters.")
        return
    counts = inv["status"].value_counts()
    k = st.columns(6)
    for i, s in enumerate(["Out now", "Critical", "Watch", "Healthy", "No recent demand"]):
        k[i].metric(STATUS_ICON[s], int(counts.get(s, 0)))
    k[5].metric("📦 Overstock", int(inv["overstock"].sum()), help="More than 60 days of cover, or stock with no recent demand")
    st.caption("Critical = runout within lead time · Watch = within lead time + 7-day review · Overstock is a separate flag. "
               f"Forecast origin: {C.dataset().snapshot:%d %b %Y} + 1 day, using only data available by the snapshot.")

    show = inv.copy()
    show["status"] = show["status"].map(STATUS_ICON)
    show["flags"] = [", ".join(f for f in (("Expedite" if e else ""), ("Late receipt" if l else ""), ("Overstock" if o else ""),
                                            ("Low confidence" if lc else "")) if f)
                     for e, l, o, lc in zip(inv["expedite"], inv["late_receipts"], inv["overstock"], inv["low_confidence"])]
    show["contribution_at_risk"] = show["contribution_at_risk_paise"] / 100
    show["days_cover"] = show["days_cover"].astype(float)
    cols = ["status", "sku", "product_name", "available", "inbound_units", "forecast_14", "days_cover", "runout_label",
            "lead_days", "safety_stock", "reorder_point", "suggested_order", "contribution_at_risk", "flags", "method"]
    C.table(show[cols], hide_index=True, width="stretch", height=430, column_config={
        "status": "Status", "sku": "SKU", "product_name": "Product", "available": st.column_config.NumberColumn("Available", help="max(0, on hand − reserved)"),
        "inbound_units": "Confirmed inbound (30 d)", "forecast_14": st.column_config.NumberColumn("Forecast next 14 d", format="%.0f"),
        "days_cover": st.column_config.NumberColumn("Days of cover (excl. inbound)", format="%.1f"), "runout_label": "Estimated runout",
        "lead_days": "Lead days", "safety_stock": "Safety stock", "reorder_point": st.column_config.NumberColumn("Reorder point", format="%.0f"),
        "suggested_order": st.column_config.NumberColumn("Suggested order (units)", help="Rounded up to case pack"),
        "contribution_at_risk": st.column_config.NumberColumn("Contribution at risk (est.)", format="₹%.0f",
                                                              help="Projected unfilled units (30 d) × trailing pre-ad contribution per shipped unit"),
        "flags": "Flags", "method": "Forecast method"})
    st.download_button("Download inventory plan (CSV)", C.csv(inv),
                       f"growthos_inventory_{C.dataset().snapshot}.csv", "text/csv")
    st.caption("Safety stock = ceil(1.65 × std of recent daily demand × √lead days), a heuristic. Suggested order = forecast over "
               "lead time + 7-day review + safety stock − available − inbound due in that window, rounded up to the case pack.")

    st.divider()
    labels = dict(zip(inv["sku"], inv["sku"] + " · " + inv["product_name"] + " (" + inv["status"] + ")"))
    sku = st.selectbox("SKU detail", inv["sku"].tolist(), key="inv_sku", format_func=lambda s: labels[s])
    r = inv[inv["sku"] == sku].iloc[0]
    d = details[sku]
    f, series, plan = d["forecast"], d["series"], d["plan"]
    c = st.columns(5)
    c[0].metric("Next 7 days", num(r["forecast_7"]))
    c[1].metric("Next 14 days", num(r["forecast_14"]), f"{num(r['forecast_14'] - r['prior_14_actual'])} vs prior 14 actual".replace("−", "-"))
    c[2].metric("Next 30 days", num(r["forecast_30"]))
    c[3].metric("Estimated runout", r["runout_label"])
    c[4].metric("Suggested order", f"{num(r['suggested_order'])} units", help=f"Case pack {r['case_pack']}; raw shortfall {r['raw_shortfall']:.1f}")
    if r["late_receipts"]:
        st.error(f"Late receipt: {r['late_receipts']} arrives after the estimated first shortage. Recommend expediting.")
    elif r["expedite"]:
        st.warning("First shortage falls within the supplier lead time: a normal order cannot arrive in time. Recommend expediting.")
    if r["low_confidence"]:
        st.info(f"Low confidence: only {r['history_days']} available days of history. Forecast uses the available-history mean.")

    hist = series[series["day"] > pd.Timestamp(C.dataset().snapshot) - pd.Timedelta(days=90)]
    fut = pd.date_range(pd.Timestamp(C.dataset().snapshot) + pd.Timedelta(days=1), periods=len(f["forecast"]))
    fig = go.Figure()
    fig.add_bar(x=hist["day"], y=hist["shipped"], name="Actual shipped (all channels)",
                marker_color=[TEAL if a else "#E8B4AE" for a in hist["available"]],
                hovertemplate="%{x|%d %b}<br>%{y:.0f} units<extra></extra>")
    fig.add_scatter(x=fut, y=f["forecast"], name=f"Forecast · {f['method']}", line=dict(color=AMBER, width=2, dash="dash"))
    fig.add_vline(x=pd.Timestamp(C.dataset().snapshot), line_dash="dot", line_color=GREY)
    fig.update_yaxes(title_text="Units per day", rangemode="tozero")
    st.plotly_chart(C.style_fig(fig, f"{sku}: daily shipped units, last 90 days and 30-day forecast (pink = stock-out, censored)", 320),
                    width="stretch")
    fig2 = go.Figure()
    fig2.add_scatter(x=fut, y=plan.closing, mode="lines+markers", line=dict(color=TEAL), name="Projected closing stock",
                     hovertemplate="%{x|%d %b}<br>%{y:.0f} units<extra></extra>")
    fig2.update_yaxes(title_text="Units", rangemode="tozero")
    st.plotly_chart(C.style_fig(fig2, f"{sku}: projected closing stock with confirmed inbound (units)", 260), width="stretch")
    bt = f["backtest"]
    rows = []
    for m, v in bt.items():
        rows.append({"Method": m + (" ✓ chosen" if m == f["method"] else ""), "WAPE": pct(v["wape"]),
                     "MAE (units/day)": f"{v['mae']:.2f}" if v["mae"] is not None else "N/A", "Holdout days scored": v["n"],
                     "Folds": len(v["folds"])})
    C.table(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("Backtest: four non-overlapping 14-day holdouts ending at the snapshot; each fold trains strictly before its origin; "
               "stock-out days are excluded from scoring. Ties go to the simpler trailing average (weekday must win by > 0.5 pp WAPE). "
               "These are past validation scores, not a measured accuracy for the future.")
