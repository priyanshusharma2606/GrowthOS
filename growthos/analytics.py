"""Single analytics layer shared by the UI, assistant, Excel, PDF reports and tests."""
from __future__ import annotations

import calendar
import math
import sqlite3
from datetime import date, timedelta
from typing import Optional

import pandas as pd

from . import actions, db, discounts, inventory
from .config import (CPIU_MULTIPLIER, DEFAULT_TEST_BUDGET_PAISE, MIN_SAMPLE_UNITS, SNAPSHOT_DATE, TEST_DAYS)
from .db import Scope
from .formatting import inr, num, pct
from .metrics import add_ratios, aggregate, compare_values, margin_change_pp, safe_ratio, totals

BRIDGE_STEPS = [
    ("Gross sales", "gross_paise", 1), ("Discounts", "discount_paise", -1), ("Refunds", "refund_paise", -1),
    ("Net revenue", "net_revenue_paise", 0), ("COGS", "cogs_paise", -1), ("Channel fees", "fee_paise", -1),
    ("Fulfillment", "fulfillment_paise", -1), ("Return handling", "return_cost_paise", -1),
    ("Pre-ad contribution", "pre_ad_paise", 0), ("Ad spend", "ad_paise", -1),
    ("Contribution profit", "contribution_paise", 0),
]


def month_scope(year: int, month: int, base: Optional[Scope] = None) -> Scope:
    last = calendar.monthrange(year, month)[1]
    base = base or Scope()
    return base.with_dates(date(year, month, 1), date(year, month, last))


def latest_complete_month(snapshot: date = SNAPSHOT_DATE) -> tuple[int, int]:
    first = snapshot.replace(day=1)
    prev = first - timedelta(days=1)
    if snapshot.day == calendar.monthrange(snapshot.year, snapshot.month)[1]:
        return snapshot.year, snapshot.month
    return prev.year, prev.month


def complete_months(conn: sqlite3.Connection, snapshot: Optional[date] = None) -> list[tuple[int, int]]:
    snapshot = snapshot or db.info(conn).snapshot
    lo = conn.execute("SELECT MIN(day) FROM daily_sales").fetchone()[0]
    y, m = int(lo[:4]), int(lo[5:7])
    ly, lm = latest_complete_month(snapshot)
    out = []
    while (y, m) <= (ly, lm):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# ----------------------------------------------------------- summaries ---

def period_summary(conn: sqlite3.Connection, scope: Scope) -> dict:
    rows = db.load_rows(conn, scope)
    cur = totals(rows)
    ps, plabel = db.prior_scope(scope, db.info(conn).history_start)
    prior = totals(db.load_rows(conn, ps)) if ps else None
    comp = {}
    for k in ("net_revenue_paise", "contribution_paise", "net_units", "ad_paise"):
        if prior is None:
            comp[k] = {"abs": None, "pct": None, "label": "No comparison"}
        else:
            comp[k] = compare_values(cur[k], prior[k])
            # daily-average change (periods may differ in length)
            comp[k]["daily_pct"] = compare_values(cur[k] / scope.days, prior[k] / ps.days)["pct"]
    comp["margin_pp"] = margin_change_pp(cur["margin"], prior["margin"] if prior else None)
    return {"scope": scope, "rows": rows, "current": cur, "prior": prior, "prior_scope": ps,
            "prior_label": plabel, "comparison": comp, "has_data": bool(len(rows)) and cur["shipped_units"] + cur["ad_paise"] > 0}


def bridge(cur: dict) -> pd.DataFrame:
    return pd.DataFrame([{"step": s, "paise": int(cur[k]) * (1 if sign >= 0 else -1), "kind": "total" if sign == 0 else ("relative")}
                         for s, k, sign in BRIDGE_STEPS])


def daily_trend(rows: pd.DataFrame) -> pd.DataFrame:
    if rows.empty:
        return pd.DataFrame(columns=["day", "net_revenue_paise", "contribution_paise"])
    return aggregate(rows, ["day"])[["day", "net_revenue_paise", "contribution_paise", "net_units"]]


def brand_table(conn: sqlite3.Connection, scope: Scope) -> pd.DataFrame:
    return db.run_sql(conn, "brand_performance", db.scope_params(conn, scope))


def channel_table(rows: pd.DataFrame) -> pd.DataFrame:
    if rows.empty:
        return pd.DataFrame()
    t = aggregate(rows, ["channel"]).sort_values("contribution_paise", ascending=False).reset_index(drop=True)
    t.insert(0, "rank", t["contribution_paise"].rank(method="dense", ascending=False).astype(int))
    return t


def sku_table(conn: sqlite3.Connection, scope: Scope, rows: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    rows = db.load_rows(conn, scope) if rows is None else rows
    if rows.empty:
        return pd.DataFrame()
    t = aggregate(rows, ["sku"]).merge(db.products(conn)[["sku", "brand", "category", "product_name"]], on="sku")
    t["small_sample"] = t["net_units"] < MIN_SAMPLE_UNITS
    return t.sort_values("contribution_paise", ascending=False).reset_index(drop=True)


def pair_table(conn: sqlite3.Connection, rows: pd.DataFrame) -> pd.DataFrame:
    if rows.empty:
        return pd.DataFrame()
    lst = db.listings(conn)
    r = rows.merge(lst, on=["sku", "channel"])  # listed pairs only
    t = aggregate(r, ["sku", "product_name", "brand", "channel"])
    t["small_sample"] = t["net_units"] < MIN_SAMPLE_UNITS
    return t


def leaders(skus: pd.DataFrame) -> dict:
    """Leaders by units, revenue and contribution; loss makers. Ties broken by SKU code."""
    if skus.empty:
        return {}
    s = skus.sort_values("sku")
    return {
        "units": s.loc[s["net_units"].idxmax()],
        "revenue": s.loc[s["net_revenue_paise"].idxmax()],
        "contribution": s.loc[s["contribution_paise"].idxmax()],
        "losers": s[s["contribution_paise"] < 0].sort_values("contribution_paise"),
    }


def channel_compare(conn: sqlite3.Connection, sku: str, scope: Scope) -> pd.DataFrame:
    t = db.run_sql(conn, "channel_comparison", {"sku": sku, "start": scope.start.isoformat(), "end": scope.end.isoformat()})
    t = add_ratios(t.assign(logistics_paise=t["fulfillment_paise"] + t["return_cost_paise"]))
    t["status"] = ["Not listed" if not l else ("No sales in period" if u == 0 else "Active")
                   for l, u in zip(t["listed"], t["shipped_units"])]
    if scope.channels:
        t["in_filter"] = t["channel"].isin(scope.channels)
    else:
        t["in_filter"] = True
    t["small_sample"] = (t["net_units"] < MIN_SAMPLE_UNITS) & (t["listed"] == 1)
    return t


# ------------------------------------------------------------ discounts ---

def discount_analysis(conn: sqlite3.Connection, scope: Scope, tier_bps: int = 2000) -> dict:
    daily = db.run_sql(conn, "promo_daily", db.scope_params(conn, scope))
    m = discounts.match_promotions(daily, tier_bps, scope.end, db.info(conn).snapshot)
    s = discounts.summarize_matches(m)
    pairs = discounts.pair_summary(m) if not m.empty else pd.DataFrame()
    return {"tier_bps": tier_bps, "matches": m, "summary": s, "pairs": pairs, "daily": daily}


def discount_tiers(conn: sqlite3.Connection) -> list[int]:
    """Exact discount levels (bps) that occur on available days in the data, ascending."""
    return [int(r[0]) for r in conn.execute(
        "SELECT DISTINCT discount_bps FROM daily_sales WHERE discount_bps > 0 AND available_flag = 1 ORDER BY 1").fetchall()]


def report_tiers(conn: sqlite3.Connection) -> list[int]:
    """Up to three tiers for reports: those closest to 20 % (the demo gives exactly 10/20/30 %)."""
    tiers = discount_tiers(conn)
    return sorted(sorted(tiers, key=lambda t: (abs(t - 2000), t))[:3]) or [2000]


def default_tier(tiers: list[int]) -> int:
    """20 % when it exists (the demo's headline tier), else the closest tier to it."""
    return min(tiers, key=lambda t: (abs(t - 2000), t)) if tiers else 2000


def tier_overview(rows: pd.DataFrame) -> pd.DataFrame:
    """Observed totals per exact discount tier (descriptive, not matched)."""
    if rows.empty:
        return pd.DataFrame()
    r = rows[rows["available_flag"] == 1]
    t = aggregate(r, ["discount_bps"])
    days = r.groupby("discount_bps").size().rename("pair_days").reset_index()
    return t.merge(days, on="discount_bps")


# ------------------------------------------------------------ inventory ---

_INV_CACHE: dict = {}


def inventory_plan(conn: sqlite3.Connection, scope: Optional[Scope] = None) -> tuple[pd.DataFrame, dict]:
    """Pooled all-channel plan at the snapshot for the products in scope (channel filter ignored)."""
    key = db.data_version(conn)
    cached = _INV_CACHE.get(key)
    if cached is None:  # one entry only; computed locally so a concurrent clear cannot lose it
        snap = db.info(conn).snapshot
        hist = db.demand_history(conn, None, snap)
        cached = inventory.plan_inventory(hist, db.products(conn), db.inventory(conn, snap), db.inbound(conn), snap)
        _INV_CACHE.clear()
        _INV_CACHE[key] = cached
    table, details = cached
    table = table.copy()
    if scope is not None:
        skus = db.resolve_skus(conn, scope)
        if skus is not None:
            table = table[table["sku"].isin(skus)].reset_index(drop=True)
    return table, details


# ------------------------------------------------------------ marketing ---

def experiment_capacity(available: int, baseline: "list[float]", receipts: dict[int, int], days: int = TEST_DAYS) -> float:
    """Largest extra units X, shipped evenly (X/days per day), with no shortage on any day of the test window.
    For each day d: available + receipts up to d − baseline demand up to d − X·d/days ≥ 0. Returns 0 if the baseline
    alone runs short inside the window (an out-of-stock or critical SKU cannot host a test)."""
    supply, demand, best = float(available), 0.0, math.inf
    for d in range(1, days + 1):
        supply += receipts.get(d, 0)
        demand += float(baseline[d - 1]) if d - 1 < len(baseline) else 0.0
        slack = supply - demand
        if slack < 0:
            return 0.0
        best = min(best, slack * days / d)
    return max(0.0, best)


def marketing(conn: sqlite3.Connection, scope: Scope, budget_paise: int = DEFAULT_TEST_BUDGET_PAISE,
              multiplier: float = CPIU_MULTIPLIER, cpiu_override_paise: Optional[int] = None) -> dict:
    rows = db.load_rows(conn, scope)
    pairs = pair_table(conn, rows)
    inv, details = inventory_plan(conn)
    ib = db.inbound(conn)
    snap = db.info(conn).snapshot
    cap = {}
    for _, r in inv.iterrows():
        sku_ib = ib[ib["sku"] == r["sku"]]
        receipts = {}
        for _, x in sku_ib.iterrows():
            off = (pd.Timestamp(x["eta"]) - pd.Timestamp(snap)).days
            if off >= 1:  # ETA on/before the snapshot is already inside on-hand stock
                receipts[off] = receipts.get(off, 0) + int(x["quantity"])
        cap[r["sku"]] = experiment_capacity(int(r["available"]), details[r["sku"]]["forecast"]["forecast"], receipts)
    cands = actions.evaluate_candidates(pairs, cap, budget_paise, multiplier, cpiu_override_paise) if not pairs.empty else pd.DataFrame()
    eligible = cands[cands["eligible"]] if not cands.empty else cands
    best = eligible.iloc[0] if len(eligible) else None
    return {"candidates": cands, "eligible": eligible, "best": best, "budget_paise": budget_paise,
            "plan": actions.pilot_plan(best, budget_paise) if best is not None else None,
            "capacity": cap, "multiplier": multiplier}


# ------------------------------------------------------- decision cards ---

def decision_cards(conn: sqlite3.Connection, scope: Scope, budget_paise: int = DEFAULT_TEST_BUDGET_PAISE) -> list[dict]:
    """Up to three computed cards ranked by the size of the money at stake (never summed)."""
    rows = db.load_rows(conn, scope)
    if rows.empty or int(rows["shipped_units"].sum()) == 0:
        return []
    cards = []
    # 1. inventory risk (snapshot, pooled)
    inv, _ = inventory_plan(conn, scope)
    risk = inv[inv["status"].isin(["Out now", "Critical"])].sort_values("contribution_at_risk_paise", ascending=False)
    if len(risk):
        r = risk.iloc[0]
        cards.append({
            "kind": "Inventory", "severity": "critical", "stake": r["contribution_at_risk_paise"],
            "title": f"{r['product_name']}: {r['status'].lower()}, runout {r['runout_label']}",
            "what": f"{len(risk)} SKU(s) in scope are critical or out of stock at the {db.info(conn).snapshot:%d %b %Y} snapshot.",
            "why": (f"{num(r['available'])} units available vs {num(r['daily_forecast'], 1)}/day forecast demand; "
                    f"lead time {r['lead_days']} days" + (f"; late receipt: {r['late_receipts']}" if r['late_receipts'] else "") + "."),
            "evidence": f"Forecast method: {r['method']} (backtest WAPE {pct(r['wape_trailing'] if r['method'].startswith('Trailing') else r['wape_weekday'])}).",
            "action": (f"Raise a purchase order for {num(r['suggested_order'])} units (case pack {r['case_pack']}) and ask the supplier to expedite."
                       if r["suggested_order"] > 0 else
                       f"Expedite the confirmed inbound ({r['late_receipts'] or 'next receipt'}); no extra order is needed once it lands."),
            "impact": f"Estimated contribution at risk over 30 days: {inr(r['contribution_at_risk_paise'])} (modeled: unfilled units × trailing pre-ad contribution per shipped unit).",
            "downside": "Over-ordering ties up cash if the forecast is high; the order is sized to lead time + 7-day review only.",
            "owner": "Supply chain lead", "horizon": "Order within 48 hours; review in 14 days",
            "metric": "No stock-out days for this SKU over the next 30 days.", "page": "Inventory", "basis": "Modeled",
        })
    # 2. loss-making SKU × channel
    pairs = pair_table(conn, rows)
    losers = pairs[(pairs["contribution_paise"] < 0)].sort_values("contribution_paise") if not pairs.empty else pairs
    if len(losers):
        l = losers.iloc[0]
        cards.append({
            "kind": "Profit leak", "severity": "watch", "stake": -l["contribution_paise"],
            "title": f"{l['product_name']} on {l['channel']} lost {inr(-l['contribution_paise'])} after ads",
            "what": f"{len(losers)} SKU × channel combination(s) had negative contribution after ads in the period (observed, simulated data).",
            "why": (f"Pre-ad contribution {inr(l['pre_ad_paise'])} on {num(l['net_units'])} retained units "
                    f"({inr(l['pre_ad_per_unit_paise'])}/unit) did not cover {inr(l['ad_paise'])} of ads."),
            "evidence": f"Margin {pct(l['margin'])}; net revenue {inr(l['net_revenue_paise'])}.",
            "action": "Cut ad spend on this combination by half for 14 days with an unchanged-spend holdout region or day-part.",
            "impact": (f"Hypothesis: if retained units held, halving ads would add up to {inr(l['ad_paise'] / 2)} per comparable period. "
                       "Organic sales may fall, so treat this as an upper bound."),
            "downside": "Units may drop if the ads were driving incremental demand.",
            "owner": "Performance marketing lead", "horizon": "14 days",
            "metric": "Contribution after ads ≥ ₹0 for the combination with < 15% unit decline vs holdout.",
            "page": "Product & Channel Profit", "basis": "Observed + hypothesis",
        })
    # 3. 20 % discount association
    da = discount_analysis(conn, scope, 2000)
    s = da["summary"]
    if s["matched_days"] >= 5 and s["label"] not in ("Insufficient data", "No material change"):
        gap = s["contribution_gap"]
        cards.append({
            "kind": "Discounts", "severity": "watch" if gap < 0 else "info", "stake": abs(gap),
            "title": f"20% off: {s['label'].lower()}",
            "what": (f"On {s['matched_days']} matched promotion days, units moved {pct(s['units_delta'], signed=True)} "
                     f"and contribution moved {inr(gap)} versus matched full-price days (association)."),
            "why": (f"Contribution/day {inr(s['obs']['contribution'])} at 20% vs {inr(s['exp']['contribution'])} expected; "
                    f"margin {pct(s['obs']['margin'])} vs {pct(s['exp']['margin'])}."),
            "evidence": f"{s['pairs']} SKU × channel pairs, {s['unique_control_days']} unique control days, {s['unmatched_days']} unmatched days.",
            "action": ("Replace blanket 20% events with SKU-specific tests where the break-even lift is reachable; use the what-if panel."
                       if gap < 0 else "Repeat the 20% mechanic only on the pairs that earned more, with a holdout."),
            "impact": f"Observed gap versus expectation: {inr(gap)} over the matched days (not a forecast).",
            "downside": "Fewer promotions may cost volume and visibility on marketplaces.",
            "owner": "Category & pricing lead", "horizon": "Next promotion calendar (30 days)",
            "metric": "Promotion contribution ≥ matched baseline on the next event.", "page": "Discounts", "basis": "Observed (association)",
        })
    # 4. marketing pilot
    mk = marketing(conn, scope, budget_paise)
    b = mk["best"]
    if b is not None:
        cards.append({
            "kind": "Marketing test", "severity": "info", "stake": b["added_base_paise"],
            "title": f"Pilot {inr(budget_paise)} on {b['product_name']} · {b['channel']}",
            "what": f"{len(mk['eligible'])} of {len(mk['candidates'])} SKU × channel pairs pass the screen (positive contribution, ≥{MIN_SAMPLE_UNITS} units, spend, stock).",
            "why": (f"Pre-ad contribution {inr(b['pre_ad_per_unit_paise'])}/retained unit; assumed cost per incremental unit "
                    f"{inr(b['cpiu_paise'])} → {num(b['inc_units_base'])} units; break-even {num(b['break_even_units'])} units."),
            "evidence": f"Historical pre-ad contribution / spend: {b['screening_ratio']:.2f}× (descriptive screen, not causal ROAS).",
            "action": f"Run a 14-day pilot with a 50% holdout; stop at day 7 below half the break-even pace.",
            "impact": (f"Modeled added contribution {inr(b['added_down_paise'])} / {inr(b['added_base_paise'])} / {inr(b['added_up_paise'])} "
                       "(downside / base / upside)."),
            "downside": "Organic sales inflate the historical proxy; the true incremental cost may be higher.",
            "owner": "Growth marketing lead", "horizon": "14 days",
            "metric": f"Measured incremental retained units ≥ {num(b['break_even_units'])} vs holdout.",
            "page": "Product & Channel Profit", "basis": "Modeled",
        })
    elif not mk["candidates"].empty:
        cards.append({
            "kind": "Marketing test", "severity": "info", "stake": 0,
            "title": "Hold the incremental marketing budget",
            "what": "No SKU × channel pair passed the screen in this scope.",
            "why": "Reasons are listed per pair on Product & Channel Profit.", "evidence": "",
            "action": "Keep the budget unallocated until a pair qualifies.", "impact": "No modeled gain.",
            "downside": "Missed growth if the screen is too strict.", "owner": "Growth marketing lead",
            "horizon": "Re-check in 14 days", "metric": "A pair qualifies under the screen.", "page": "Product & Channel Profit", "basis": "Modeled",
        })
    cards.sort(key=lambda c: c["stake"], reverse=True)
    return cards[:3]
