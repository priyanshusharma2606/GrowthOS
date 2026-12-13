"""Demand forecasting, backtesting and replenishment on pooled (all-channel) SKU stock."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional, Sequence

import numpy as np
import pandas as pd

from .config import (BACKTEST_DAYS, BACKTEST_FOLDS, FORECAST_HORIZON, MIN_HISTORY_DAYS,
                     OVERSTOCK_COVER_DAYS, REVIEW_CYCLE_DAYS, SERVICE_Z, SNAPSHOT_DATE, TRAILING_DAYS)

TRAILING = "Trailing 28-day average"
WEEKDAY = "Weekday seasonal (last 4 same weekdays)"
TIE_WAPE = 0.005   # weekday method must beat trailing by > 0.5 pp WAPE ...
TIE_MAE = 0.05     # ... or > 0.05 units/day MAE when WAPE is N/A


def continuous_series(hist: pd.DataFrame, end: date) -> pd.DataFrame:
    """Continuous calendar for one SKU: day, shipped (float), available (bool). Missing days = unavailable."""
    if hist.empty:
        return pd.DataFrame(columns=["day", "shipped", "available"])
    h = hist.copy()
    h["day"] = pd.to_datetime(h["day"])
    idx = pd.date_range(h["day"].min(), pd.Timestamp(end), freq="D")
    s = h.set_index("day").reindex(idx)
    return pd.DataFrame({"day": idx, "shipped": s["shipped_units"].fillna(0.0).astype(float).to_numpy(),
                         "available": s["available_flag"].fillna(0).astype(int).to_numpy() == 1})


def _past(series: pd.DataFrame, origin: pd.Timestamp) -> pd.DataFrame:
    """Only observations strictly before the forecast origin, and only available days."""
    p = series[series["day"] < origin]
    return p[p["available"]]


def forecast_trailing(series: pd.DataFrame, origin: date, horizon: int) -> tuple[np.ndarray, bool]:
    """Mean of available days in the 28 calendar days before origin.
    Fallback (past-only): mean of all available history if fewer than 7 such days. Returns (forecast, low_conf)."""
    o = pd.Timestamp(origin)
    past = _past(series, o)
    window = past[past["day"] >= o - pd.Timedelta(days=TRAILING_DAYS)]
    low = len(past) < MIN_HISTORY_DAYS
    if len(window) >= 7:
        level = float(window["shipped"].mean())
    elif len(past):
        level, low = float(past["shipped"].mean()), True
    else:
        level, low = 0.0, True
    return np.full(horizon, level), low


def forecast_weekday(series: pd.DataFrame, origin: date, horizon: int) -> tuple[np.ndarray, bool]:
    """For each future day, mean of the previous four available same-weekday days before origin."""
    o = pd.Timestamp(origin)
    past = _past(series, o)
    fallback, low = forecast_trailing(series, origin, horizon)
    recent = past[past["day"] >= o - pd.Timedelta(weeks=12)]
    by_wd = {wd: g.sort_values("day")["shipped"].tail(4) for wd, g in recent.groupby(recent["day"].dt.day_of_week)}
    out = np.empty(horizon)
    for h in range(horizon):
        wd = (o + pd.Timedelta(days=h)).day_of_week
        vals = by_wd.get(wd)
        out[h] = float(vals.mean()) if vals is not None and len(vals) >= 2 else fallback[h]
    return out, low


METHODS = {TRAILING: forecast_trailing, WEEKDAY: forecast_weekday}


def score(actual: Sequence[float], predicted: Sequence[float]) -> dict:
    """WAPE = Σ|a−p| / Σa (N/A if Σa = 0); MAE in units/day."""
    a, p = np.asarray(actual, float), np.asarray(predicted, float)
    if len(a) == 0:
        return {"wape": None, "mae": None, "n": 0}
    err = np.abs(a - p).sum()
    return {"wape": (err / a.sum()) if a.sum() > 0 else None, "mae": err / len(a), "n": int(len(a))}


def backtest(series: pd.DataFrame, snapshot: date = SNAPSHOT_DATE, folds: int = BACKTEST_FOLDS,
             days: int = BACKTEST_DAYS) -> dict:
    """Non-overlapping 14-day holdouts ending at the snapshot; training strictly before each origin."""
    res = {}
    for name, fn in METHODS.items():
        actual_all, pred_all, fold_rows = [], [], []
        for k in range(folds):
            hold_end = pd.Timestamp(snapshot) - pd.Timedelta(days=days * k)
            origin = hold_end - pd.Timedelta(days=days - 1)
            if series.empty or origin <= series["day"].min():
                continue
            if _past(series, origin).empty:
                continue
            pred, _ = fn(series, origin.date(), days)
            hold = series[(series["day"] >= origin) & (series["day"] <= hold_end)].reset_index(drop=True)
            offs = (hold["day"] - origin).dt.days.to_numpy()
            mask = hold["available"].to_numpy()
            a, p = hold["shipped"].to_numpy()[mask], pred[offs[mask]]
            actual_all.extend(a)
            pred_all.extend(p)
            fold_rows.append({"origin": origin.date(), **score(a, p)})
        res[name] = {**score(actual_all, pred_all), "folds": fold_rows}
    return res


def choose_method(bt: dict) -> str:
    """Lower error wins; the simpler trailing average wins ties (see TIE_WAPE / TIE_MAE)."""
    t, w = bt[TRAILING], bt[WEEKDAY]
    if w["n"] == 0:
        return TRAILING
    if t["wape"] is not None and w["wape"] is not None:
        return WEEKDAY if w["wape"] < t["wape"] - TIE_WAPE else TRAILING
    if t["mae"] is not None and w["mae"] is not None:
        return WEEKDAY if w["mae"] < t["mae"] - TIE_MAE else TRAILING
    return TRAILING


def forecast_sku(series: pd.DataFrame, snapshot: date = SNAPSHOT_DATE, horizon: int = FORECAST_HORIZON) -> dict:
    bt = backtest(series, snapshot)
    method = choose_method(bt)
    origin = snapshot + timedelta(days=1)
    fc, low = METHODS[method](series, origin, horizon)
    hist_days = int(_past(series, pd.Timestamp(origin)).shape[0])
    return {"method": method, "backtest": bt, "forecast": fc, "origin": origin,
            "low_confidence": low or hist_days < TRAILING_DAYS, "history_days": hist_days}


# --------------------------------------------------------- stock simulation ---

@dataclass
class StockPlan:
    available: int
    runout_day: Optional[int]           # 1-based day offset from the snapshot
    unfilled_units: float
    closing: list[float] = field(default_factory=list)
    late_receipts: list[str] = field(default_factory=list)


def simulate(available: int, demand: Sequence[float], receipts: dict[int, int],
             receipt_ids: Optional[dict[int, list[str]]] = None) -> StockPlan:
    """Receipts land at the start of their ETA day. Runout = first day closing stock hits 0 with demand,
    or demand cannot be filled. A later receipt never erases an earlier shortage."""
    stock = float(max(0, available))
    runout, unfilled, closing = None, 0.0, []
    for i, d in enumerate(demand, start=1):
        stock += receipts.get(i, 0)
        filled = min(stock, d)
        short = d - filled
        stock -= filled
        unfilled += short
        closing.append(stock)
        if runout is None and d > 0 and (short > 1e-9 or stock <= 1e-9):
            runout = i
    late = []
    if runout is not None and receipt_ids:
        for day, ids in receipt_ids.items():
            if day > runout:
                late.extend(ids)
    return StockPlan(int(available), runout, unfilled, closing, late)


def safety_stock(recent: Sequence[float], lead_days: int, z: float = SERVICE_Z) -> int:
    r = np.asarray(recent, float)
    if len(r) < 2:
        return 0
    return int(math.ceil(z * float(np.std(r, ddof=1)) * math.sqrt(lead_days) - 1e-9))


def suggested_order(window_demand: float, safety: int, available: int, inbound_in_window: int,
                    case_pack: int) -> tuple[float, int]:
    """Raw shortfall against forecast over lead + review plus safety stock, rounded up to a case pack."""
    raw = window_demand + safety - available - inbound_in_window
    if raw <= 1e-9:
        return raw, 0
    return raw, int(math.ceil(raw / case_pack - 1e-9)) * case_pack


def status_for(runout: Optional[int], lead: int, available: int, demand_positive: bool, no_demand: bool) -> str:
    if no_demand:
        return "No recent demand"
    if available <= 0:
        return "Out now"  # demand is positive or there were recent sales (no_demand is False)
    if runout is None:
        return "Healthy"
    if runout <= lead:
        return "Critical"
    if runout <= lead + REVIEW_CYCLE_DAYS:
        return "Watch"
    return "Healthy"


def plan_inventory(history: pd.DataFrame, products: pd.DataFrame, snapshot_df: pd.DataFrame,
                   inbound_df: pd.DataFrame, snapshot: date = SNAPSHOT_DATE) -> tuple[pd.DataFrame, dict]:
    """One row per SKU with forecast, status and order suggestion. Returns (table, per-SKU details)."""
    rows, details = [], {}
    snap_ts = pd.Timestamp(snapshot)
    for _, p in products.iterrows():
        sku = p["sku"]
        series = continuous_series(history[history["sku"] == sku], snapshot)
        f = forecast_sku(series, snapshot)
        fc = f["forecast"]
        inv = snapshot_df[snapshot_df["sku"] == sku]
        on_hand = int(inv["on_hand"].iloc[0]) if len(inv) else 0
        reserved = int(inv["reserved"].iloc[0]) if len(inv) else 0
        available = max(0, on_hand - reserved)
        ib = inbound_df[inbound_df["sku"] == sku]
        receipts: dict[int, int] = {}
        rids: dict[int, list[str]] = {}
        for _, r in ib.iterrows():
            off = (pd.Timestamp(r["eta"]) - snap_ts).days
            if off >= 1:
                receipts[off] = receipts.get(off, 0) + int(r["quantity"])
                rids.setdefault(off, []).append(f"{r['shipment_id']} ({r['eta']}, {int(r['quantity'])} u)")
        plan = simulate(available, fc, receipts, rids)
        lead = int(p["lead_days"])
        recent = series[(series["day"] > snap_ts - pd.Timedelta(days=TRAILING_DAYS))]
        recent_av = recent[recent["available"]]
        recent_units = float(recent["shipped"].sum())
        daily_fc = float(np.mean(fc)) if len(fc) else 0.0
        no_demand = daily_fc <= 0 and recent_units <= 0
        status = status_for(plan.runout_day, lead, available, daily_fc > 0, no_demand)
        ss = safety_stock(recent_av["shipped"].to_numpy(), lead)
        window = lead + REVIEW_CYCLE_DAYS
        inbound_window = sum(q for d, q in receipts.items() if d <= window)
        raw, order = suggested_order(float(fc[:window].sum()), ss, available, inbound_window, int(p["case_pack"]))
        hist28 = history[(history["sku"] == sku) & (pd.to_datetime(history["day"]) > snap_ts - pd.Timedelta(days=TRAILING_DAYS))]
        shipped28 = float(hist28["shipped_units"].sum())
        unit_pre_ad = float(hist28["pre_ad_paise"].sum()) / shipped28 if shipped28 > 0 else 0.0
        at_risk = plan.unfilled_units * max(0.0, unit_pre_ad)
        cover = (available / daily_fc) if daily_fc > 0 else None
        prior14 = float(series[series["day"] > snap_ts - pd.Timedelta(days=14)]["shipped"].sum())
        rows.append({
            "sku": sku, "product_name": p["product_name"], "brand": p["brand"], "category": p["category"],
            "status": status, "on_hand": on_hand, "reserved": reserved, "available": available,
            "inbound_units": int(sum(receipts.values())),
            "forecast_7": float(fc[:7].sum()), "forecast_14": float(fc[:14].sum()), "forecast_30": float(fc.sum()),
            "prior_14_actual": prior14, "daily_forecast": daily_fc,
            "days_cover": cover, "runout_day": plan.runout_day,
            "runout_date": (snapshot + timedelta(days=plan.runout_day)) if plan.runout_day else None,
            "runout_label": ("No recent demand" if no_demand else
                             f"{snapshot + timedelta(days=plan.runout_day):%d %b}" if plan.runout_day else "Beyond 30 days"),
            "lead_days": lead, "case_pack": int(p["case_pack"]), "safety_stock": ss,
            "reorder_point": float(fc[:lead].sum()) + ss, "raw_shortfall": raw, "suggested_order": order,
            "late_receipts": "; ".join(plan.late_receipts),
            "expedite": status in ("Critical", "Out now"),
            "overstock": (cover is not None and cover > OVERSTOCK_COVER_DAYS) or (no_demand and available > 0),
            "unfilled_30": plan.unfilled_units, "contribution_at_risk_paise": at_risk,
            "method": f["method"], "low_confidence": f["low_confidence"], "history_days": f["history_days"],
            "wape_trailing": f["backtest"][TRAILING]["wape"], "wape_weekday": f["backtest"][WEEKDAY]["wape"],
            "mae_trailing": f["backtest"][TRAILING]["mae"], "mae_weekday": f["backtest"][WEEKDAY]["mae"],
            "backtest_n": f["backtest"][TRAILING]["n"],
        })
        details[sku] = {"series": series, "forecast": f, "plan": plan}
    order = {"Out now": 0, "Critical": 1, "Watch": 2, "Healthy": 3, "No recent demand": 4}
    table = pd.DataFrame(rows)
    table["_o"] = table["status"].map(order)
    table = table.sort_values(["_o", "runout_day", "sku"], na_position="last").drop(columns="_o").reset_index(drop=True)
    return table, details
