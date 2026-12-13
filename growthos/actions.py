"""Marketing test allocation (scenario planning, not causal ROAS)."""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Optional

import pandas as pd

from .config import (CPIU_FLOOR_PAISE, CPIU_MULTIPLIER, MIN_SAMPLE_UNITS, SCENARIO_FACTORS, TEST_DAYS)
from .metrics import round_half_up_div, safe_ratio


@dataclass(frozen=True)
class MarketingScenario:
    cpiu_paise: int
    incremental_units: int
    added_contribution_paise: int
    break_even_units: Optional[int]


def _half_up(x: Fraction) -> int:
    """Exact half-up (away from zero) rounding of a rational number of paise."""
    sign = -1 if x < 0 else 1
    return sign * math.floor(abs(x) + Fraction(1, 2))


def marketing_scenario(budget_paise: int, cpiu_paise: int, pre_ad_per_unit_paise) -> MarketingScenario:
    """Incremental retained units = floor(budget / CPIU); added = units × pre-ad/unit − budget (half-up to a paisa).
    Break-even units = ceil(budget / pre-ad per unit). Existing ads are already inside pre-ad history.
    `pre_ad_per_unit_paise` may be a Fraction (exact) or a number."""
    cpiu = max(1, int(cpiu_paise))
    ppu = pre_ad_per_unit_paise if isinstance(pre_ad_per_unit_paise, Fraction) else Fraction(str(pre_ad_per_unit_paise))
    units = budget_paise // cpiu
    added = _half_up(units * ppu) - budget_paise
    be = math.ceil(Fraction(budget_paise) / ppu) if ppu > 0 else None
    return MarketingScenario(cpiu, int(units), added, be)


def assumed_cpiu(spend_paise: int, net_units: int, multiplier: float = CPIU_MULTIPLIER) -> int:
    """Starting assumption: multiplier × historical spend per net unit, floored at ₹1 (100 paise)."""
    if net_units <= 0:
        return CPIU_FLOOR_PAISE
    m = Fraction(str(multiplier))
    raw = round_half_up_div(spend_paise * m.numerator, net_units * m.denominator)
    return max(CPIU_FLOOR_PAISE, raw)


def evaluate_candidates(pairs: pd.DataFrame, capacity: dict[str, float], budget_paise: int,
                        multiplier: float = CPIU_MULTIPLIER, cpiu_override_paise: Optional[int] = None,
                        min_units: int = MIN_SAMPLE_UNITS) -> pd.DataFrame:
    """Screen SKU × channel pairs. `pairs` = aggregated metrics per (sku, channel) for the period.
    `capacity` = largest extra pooled units per SKU that can be shipped evenly over TEST_DAYS without any day of
    shortage, after baseline demand and confirmed receipts on their ETA days (see analytics.experiment_capacity)."""
    rows = []
    for _, r in pairs.iterrows():
        units, spend = int(r["net_units"]), int(r["ad_paise"])
        pre_ad, contrib = int(r["pre_ad_paise"]), int(r["contribution_paise"])
        reasons = []
        if contrib <= 0:
            reasons.append("Contribution after ads ≤ 0")
        if units < min_units:
            reasons.append(f"Sample < {min_units} retained units")
        if spend <= 0:
            reasons.append("No ad spend in period (spend ratios undefined)")
        ppu_exact = Fraction(pre_ad, units) if units > 0 else Fraction(0)
        ppu = float(ppu_exact)
        cpiu = cpiu_override_paise or assumed_cpiu(spend, units, multiplier)
        sc = {k: marketing_scenario(budget_paise, math.ceil(cpiu * Fraction(str(f))), ppu_exact) for k, f in SCENARIO_FACTORS.items()}
        rr = safe_ratio(r["returned_units"], r["shipped_units"]) or 0.0
        need_ship = math.ceil(sc["Base"].incremental_units / max(1e-9, 1 - rr) - 1e-9)
        cap = capacity.get(r["sku"], 0.0)
        cap_units = int(math.floor(max(0.0, cap)))
        if not reasons:
            if ppu <= 0:
                reasons.append("Pre-ad contribution per unit ≤ 0")
            elif sc["Base"].added_contribution_paise <= 0:
                reasons.append("Base case does not recover the budget")
            if need_ship > cap_units:
                reasons.append(f"Would oversell pooled stock (needs {need_ship}, capacity {cap_units})")
        rows.append({
            "sku": r["sku"], "product_name": r.get("product_name", r["sku"]), "channel": r["channel"],
            "net_units": units, "ad_paise": spend, "pre_ad_paise": pre_ad, "contribution_paise": contrib,
            "screening_ratio": safe_ratio(pre_ad, spend) if spend > 0 else None,
            "spend_per_unit_paise": safe_ratio(spend, units) if spend > 0 else None,
            "pre_ad_per_unit_paise": ppu, "cpiu_paise": cpiu,
            "inc_units_down": sc["Downside"].incremental_units, "inc_units_base": sc["Base"].incremental_units,
            "inc_units_up": sc["Upside"].incremental_units,
            "added_down_paise": sc["Downside"].added_contribution_paise,
            "added_base_paise": sc["Base"].added_contribution_paise,
            "added_up_paise": sc["Upside"].added_contribution_paise,
            "break_even_units": sc["Base"].break_even_units,
            "units_to_ship": need_ship, "stock_capacity": cap_units,
            "eligible": not reasons, "reasons": "; ".join(reasons) if reasons else "Eligible",
        })
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    return out.sort_values(["eligible", "added_base_paise"], ascending=[False, False]).reset_index(drop=True)


def pilot_plan(best: pd.Series, budget_paise: int) -> dict:
    """Plain-language pilot design with holdout, review date and stop rule."""
    return {
        "design": (f"Run a {TEST_DAYS}-day controlled pilot for {best['product_name']} on {best['channel']}: "
                   f"spend the incremental budget in half the targetable audience or geographies and hold out the other half."),
        "review": f"Review on day 7 and day {TEST_DAYS}.",
        "stop_rule": (f"Stop on day 7 if measured incremental retained units are below half the break-even pace "
                      f"({math.ceil((best['break_even_units'] or 0) / 2)} units by day 7), or if measured incremental "
                      f"contribution (test − holdout, after the extra spend) is negative at day {TEST_DAYS}."),
        "success": f"Incremental retained units ≥ {best['break_even_units']} over {TEST_DAYS} days versus holdout.",
    }
