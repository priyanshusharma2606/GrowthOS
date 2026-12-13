"""Discount analysis: matched same-SKU/channel/weekday comparison and a what-if calculator.

The matched comparison is descriptive (an association), not a causal estimate.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Optional

import pandas as pd

from .config import (BPS_DENOM, MATCH_WINDOW_DAYS, MIN_CONTROLS_PER_DAY, MIN_MATCHED_DAYS,
                     NEUTRAL_BAND, SNAPSHOT_DATE)
from .metrics import apply_bps, discounted_unit_price, safe_ratio

OUTCOMES = {
    (True, True): "Sold more, earned more",
    (True, False): "Sold more, earned less",
    (False, True): "Sold less, earned more",
    (False, False): "Sold less, earned less",
}
LIMITATIONS = ("Association, not causation. Seasonality inside the ±28-day window, campaign timing "
               "(promotions cluster on weekends and festive dates), reuse of the same control days for "
               "several promotion days, and ad spend that rises during promotions can all bias the comparison.")


def match_promotions(daily: pd.DataFrame, tier_bps: int, window_end: date, snapshot: date = SNAPSHOT_DATE,
                     window_days: int = MATCH_WINDOW_DAYS, min_controls: int = MIN_CONTROLS_PER_DAY) -> pd.DataFrame:
    """Match each available promotion day at `tier_bps` to same SKU/channel/weekday full-price days.

    `daily` must already be restricted to the analysis window (promo_daily.sql output).
    Returns one row per treated day with observed values, control means and match status.
    """
    cols = ["sku", "channel", "day", "matched", "n_controls", "control_days",
            "obs_units", "obs_revenue", "obs_contribution", "exp_units", "exp_revenue", "exp_contribution"]
    if daily.empty:
        return pd.DataFrame(columns=cols)
    d = daily.copy()
    d["day"] = pd.to_datetime(d["day"])
    last = pd.Timestamp(min(window_end, snapshot))
    d = d[d["day"] <= last]
    out = []
    for (sku, ch), g in d.groupby(["sku", "channel"], sort=True):
        treated = g[(g["discount_bps"] == tier_bps) & (g["available_flag"] == 1)]
        if treated.empty:
            continue
        pool = g[(g["discount_bps"] == 0) & (g["available_flag"] == 1)]
        for _, t in treated.iterrows():
            c = pool[(pool["day"].dt.day_of_week == t["day"].day_of_week)
                     & ((pool["day"] - t["day"]).abs() <= pd.Timedelta(days=window_days))]
            ok = len(c) >= min_controls
            out.append({
                "sku": sku, "channel": ch, "day": t["day"].date(), "matched": ok, "n_controls": len(c),
                "control_days": tuple(x.date() for x in c["day"]),
                "obs_units": float(t["net_units"]), "obs_revenue": float(t["net_revenue_paise"]),
                "obs_contribution": float(t["contribution_paise"]),
                "exp_units": float(c["net_units"].mean()) if ok else math.nan,
                "exp_revenue": float(c["net_revenue_paise"].mean()) if ok else math.nan,
                "exp_contribution": float(c["contribution_paise"].mean()) if ok else math.nan,
            })
    return pd.DataFrame(out, columns=cols)


def outcome_label(units_delta: Optional[float], contribution_gap: float, expected_contribution: float,
                  matched_days: int, neutral: float = NEUTRAL_BAND) -> str:
    if matched_days < MIN_MATCHED_DAYS:
        return "Insufficient data"
    contrib_rel = contribution_gap / abs(expected_contribution) if expected_contribution else (
        math.copysign(math.inf, contribution_gap) if contribution_gap else 0.0)
    u = units_delta or 0.0
    if abs(u) < neutral and abs(contrib_rel) < neutral:
        return "No material change"
    return OUTCOMES[(u > 0, contribution_gap > 0)]


def summarize_matches(m: pd.DataFrame) -> dict:
    """Aggregate matched days into the comparison shown in the UI (sums, never row averages)."""
    matched = m[m["matched"]] if not m.empty else m
    n = int(len(matched))
    controls = set()
    for _, r in matched.iterrows():
        for cd in r["control_days"]:
            controls.add((r["sku"], r["channel"], cd))
    res = {
        "treated_days": int(len(m)), "matched_days": n, "unmatched_days": int(len(m) - n),
        "unique_control_days": len(controls), "pairs": int(matched[["sku", "channel"]].drop_duplicates().shape[0]) if n else 0,
    }
    if n == 0:
        res.update(label="Insufficient data", units_delta=None, contribution_delta=None, contribution_gap=0.0,
                   obs=None, exp=None)
        return res
    obs = {k: matched[f"obs_{k}"].sum() for k in ("units", "revenue", "contribution")}
    exp = {k: matched[f"exp_{k}"].sum() for k in ("units", "revenue", "contribution")}
    per_day = lambda d: {k: v / n for k, v in d.items()}  # noqa: E731
    gap = obs["contribution"] - exp["contribution"]
    units_delta = safe_ratio(obs["units"] - exp["units"], exp["units"])
    contribution_delta = safe_ratio(gap, exp["contribution"]) if exp["contribution"] > 0 else None
    res.update(
        obs=per_day(obs) | {"margin": safe_ratio(obs["contribution"], obs["revenue"])},
        exp=per_day(exp) | {"margin": safe_ratio(exp["contribution"], exp["revenue"])},
        obs_total=obs, exp_total=exp, units_delta=units_delta, contribution_delta=contribution_delta,
        contribution_gap=gap, label=outcome_label(units_delta, gap, exp["contribution"], n),
    )
    return res


def pair_summary(m: pd.DataFrame) -> pd.DataFrame:
    """Per SKU × channel results (never pooled across unrelated pairs)."""
    rows = []
    for (sku, ch), g in m.groupby(["sku", "channel"]):
        s = summarize_matches(g)
        rows.append({"sku": sku, "channel": ch, "treated_days": s["treated_days"], "matched_days": s["matched_days"],
                     "unmatched_days": s["unmatched_days"], "units_delta": s["units_delta"],
                     "contribution_gap_paise": s["contribution_gap"], "outcome": s["label"]})
    return pd.DataFrame(rows)


# ------------------------------------------------------------ what-if ---

def unit_pre_ad_contribution(list_paise: int, discount_bps: int, commission_bps: int,
                             cogs_paise: int, fulfillment_paise: int) -> int:
    """No-returns unit contribution before ads; fee proportional to the discounted price."""
    price = discounted_unit_price(list_paise, discount_bps)
    return price - apply_bps(price, commission_bps) - cogs_paise - fulfillment_paise


@dataclass(frozen=True)
class DiscountScenario:
    base_profit: int
    scenario_units: int
    scenario_profit: int
    delta: int
    units_needed: Optional[int]
    required_lift: Optional[float]
    message: str


def discount_scenario(q0: int, c0: int, c1: int, ads: int, extra: int, lift_bps: int) -> DiscountScenario:
    """Base = Q0·c0 − A; Scenario = floor(Q0·(1+lift))·c1 − A − E; Units = ceil((Q0·c0 + E)/c1)."""
    base = q0 * c0 - ads
    q1 = (q0 * (BPS_DENOM + lift_bps)) // BPS_DENOM
    scen = q1 * c1 - ads - extra
    target = q0 * c0 + extra
    if c1 <= 0:
        needed = 0 if target <= 0 else None
    else:
        needed = max(0, -(-target // c1))
    req = (needed / q0 - 1) if (needed is not None and q0 > 0) else None
    if needed is None:
        msg = "No profitable volume solution: each discounted unit loses money before ads."
    elif scen >= base:
        msg = "The assumed lift preserves or improves contribution. Test it with a holdout before scaling."
    else:
        msg = "The assumed lift does not cover the lower unit margin. Do not run this discount as planned."
    return DiscountScenario(base, q1, scen, scen - base, needed, req, msg)
