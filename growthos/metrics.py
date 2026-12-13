"""Pure financial calculations. Money is integer paise; rates are basis points.

Rounding policy: every money amount derived from a rate is rounded half-up to
the nearest paisa, once, at the row (day × SKU × channel) grain. Aggregates are
plain integer sums of row amounts, so totals reconcile exactly.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping, Optional

import pandas as pd

from .config import BPS_DENOM

MONEY_COLS = [
    "gross_paise", "discount_paise", "refund_paise", "cogs_paise", "fee_paise",
    "fulfillment_paise", "return_cost_paise", "ad_paise",
]


def round_half_up_div(numerator: int, denominator: int) -> int:
    """Integer division rounded half away from zero (half-up for positives)."""
    if denominator == 0:
        raise ZeroDivisionError("denominator is zero")
    sign = -1 if (numerator < 0) ^ (denominator < 0) else 1
    n, d = abs(int(numerator)), abs(int(denominator))
    return sign * ((2 * n + d) // (2 * d))


def apply_bps(amount_paise: int, bps: int) -> int:
    """amount × bps / 10 000, rounded half-up to a paisa."""
    return round_half_up_div(int(amount_paise) * int(bps), BPS_DENOM)


def discounted_unit_price(list_paise: int, discount_bps: int) -> int:
    """Rounded discounted unit price; used consistently for billing and refunds."""
    return round_half_up_div(int(list_paise) * (BPS_DENOM - int(discount_bps)), BPS_DENOM)


@dataclass(frozen=True)
class RowFinancials:
    shipped_units: int
    returned_units: int
    gross_paise: int
    discount_paise: int
    refund_paise: int
    cogs_paise: int
    fee_paise: int
    fulfillment_paise: int
    return_cost_paise: int
    ad_paise: int

    @property
    def net_units(self) -> int:
        return self.shipped_units - self.returned_units

    @property
    def net_revenue_paise(self) -> int:
        return self.gross_paise - self.discount_paise - self.refund_paise

    @property
    def pre_ad_paise(self) -> int:
        return (self.net_revenue_paise - self.cogs_paise - self.fee_paise
                - self.fulfillment_paise - self.return_cost_paise)

    @property
    def contribution_paise(self) -> int:
        return self.pre_ad_paise - self.ad_paise


def row_financials(
    *, list_paise: int, shipped: int, returned: int, discount_bps: int,
    unit_cost_paise: int, commission_bps: int, fulfillment_per_unit_paise: int,
    return_handling_paise: int, ad_paise: int,
) -> RowFinancials:
    """Compute one day × SKU × channel row from its drivers (the financial contract)."""
    if not 0 <= returned <= shipped:
        raise ValueError("require 0 <= returned <= shipped")
    if not 0 <= discount_bps <= BPS_DENOM:
        raise ValueError("discount_bps out of range")
    unit = discounted_unit_price(list_paise, discount_bps)
    gross = list_paise * shipped
    billed = unit * shipped
    refund = unit * returned
    net_rev = billed - refund
    return RowFinancials(
        shipped_units=shipped,
        returned_units=returned,
        gross_paise=gross,
        discount_paise=gross - billed,
        refund_paise=refund,
        cogs_paise=unit_cost_paise * (shipped - returned),
        fee_paise=apply_bps(net_rev, commission_bps),
        fulfillment_paise=fulfillment_per_unit_paise * shipped,
        return_cost_paise=return_handling_paise * returned,
        ad_paise=ad_paise,
    )


# ---------------------------------------------------------------- ratios ---

def safe_ratio(numerator: float, denominator: float) -> Optional[float]:
    """Return numerator/denominator or None (N/A) when the denominator is zero."""
    if denominator is None or denominator == 0 or pd.isna(denominator):
        return None
    return float(numerator) / float(denominator)


def add_derived(df: pd.DataFrame) -> pd.DataFrame:
    """Add derived integer columns to a frame holding the base sums."""
    out = df.copy()
    out["net_units"] = out["shipped_units"] - out["returned_units"]
    out["net_revenue_paise"] = out["gross_paise"] - out["discount_paise"] - out["refund_paise"]
    out["logistics_paise"] = out["fulfillment_paise"] + out["return_cost_paise"]
    out["pre_ad_paise"] = (out["net_revenue_paise"] - out["cogs_paise"] - out["fee_paise"]
                           - out["fulfillment_paise"] - out["return_cost_paise"])
    out["contribution_paise"] = out["pre_ad_paise"] - out["ad_paise"]
    return out


def add_ratios(df: pd.DataFrame) -> pd.DataFrame:
    """Weighted ratios computed from sums (never averages of row percentages)."""
    out = df.copy()
    out["margin"] = [safe_ratio(c, r) for c, r in zip(out["contribution_paise"], out["net_revenue_paise"])]
    out["contrib_per_unit_paise"] = [safe_ratio(c, u) for c, u in zip(out["contribution_paise"], out["net_units"])]
    out["pre_ad_per_unit_paise"] = [safe_ratio(c, u) for c, u in zip(out["pre_ad_paise"], out["net_units"])]
    out["discount_rate"] = [safe_ratio(d, g) for d, g in zip(out["discount_paise"], out["gross_paise"])]
    out["return_rate"] = [safe_ratio(r, s) for r, s in zip(out["returned_units"], out["shipped_units"])]
    return out


SUM_COLS = ["shipped_units", "returned_units"] + MONEY_COLS


def aggregate(df: pd.DataFrame, by: list[str] | None = None) -> pd.DataFrame:
    """Group base columns, sum them, then derive metrics and weighted ratios."""
    if by:
        g = df.groupby(by, as_index=False, observed=True)[SUM_COLS].sum()
    else:
        g = pd.DataFrame([{c: int(df[c].sum()) if len(df) else 0 for c in SUM_COLS}])
    for c in SUM_COLS:
        g[c] = g[c].astype("int64")
    return add_ratios(add_derived(g))


def totals(df: pd.DataFrame) -> dict:
    """Single-row totals as a plain dict."""
    return aggregate(df).iloc[0].to_dict()


# ------------------------------------------------------------- comparison ---

def compare_values(current: float, prior: Optional[float]) -> dict:
    """Describe a change honestly. Percent change only when the baseline is positive."""
    if prior is None or (isinstance(prior, float) and math.isnan(prior)):
        return {"abs": None, "pct": None, "label": "No comparison"}
    delta = current - prior
    if prior > 0:
        return {"abs": delta, "pct": delta / prior, "label": f"{delta / prior:+.1%}"}
    if prior == 0:
        return {"abs": delta, "pct": None, "label": "from zero"}
    # negative baseline
    if current >= 0:
        lab = "turned positive"
    elif delta > 0:
        lab = "smaller loss"
    elif delta < 0:
        lab = "larger loss"
    else:
        lab = "unchanged loss"
    return {"abs": delta, "pct": None, "label": lab}


def margin_change_pp(current: Optional[float], prior: Optional[float]) -> Optional[float]:
    """Margin change in percentage points."""
    if current is None or prior is None:
        return None
    return (current - prior) * 100


# -------------------------------------------------- illustrative example ---

ILLUSTRATION_299 = {
    "list_price": 299, "cogs": 120,
    "other_costs": {"Amazon": 99, "Blinkit": 134, "Nykaa": 79},
}


def illustrative_unit_contribution(list_price: int, cogs: int, other_costs: Mapping[str, int]) -> dict[str, int]:
    """Interview illustration only (rupees): list − COGS − other variable costs incl. ads."""
    return {ch: list_price - cogs - cost for ch, cost in other_costs.items()}
