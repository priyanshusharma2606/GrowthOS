"""Matched discount comparison and what-if calculator."""
from datetime import date, timedelta

import pandas as pd
import pytest

from growthos import analytics as A
from growthos import db
from growthos.discounts import (discount_scenario, match_promotions, outcome_label, summarize_matches,
                                unit_pre_ad_contribution)


def _frame(promo_days, ctrl_days, promo=(15, 1500_00, 450_00), ctrl=(10, 1000_00, 500_00), unavailable=(), sku="S", ch="Amazon"):
    rows = []
    for d in promo_days:
        rows.append(dict(sku=sku, channel=ch, day=d.isoformat(), discount_bps=2000, available_flag=0 if d in unavailable else 1,
                         net_units=promo[0], net_revenue_paise=promo[1], contribution_paise=promo[2]))
    for d in ctrl_days:
        rows.append(dict(sku=sku, channel=ch, day=d.isoformat(), discount_bps=0, available_flag=0 if d in unavailable else 1,
                         net_units=ctrl[0], net_revenue_paise=ctrl[1], contribution_paise=ctrl[2]))
    return pd.DataFrame(rows)


def test_matched_comparison_fixture():
    # 5 promo Fridays-equivalent: each promo day has two same-weekday controls one and two weeks earlier
    base = date(2026, 6, 1)
    promo = [base + timedelta(days=14 + i) for i in range(5)]
    ctrl = [d - timedelta(days=7) for d in promo] + [d - timedelta(days=14) for d in promo]
    m = match_promotions(_frame(promo, ctrl), 2000, date(2026, 7, 31), snapshot=date(2026, 12, 12))
    s = summarize_matches(m)
    assert s["matched_days"] == 5 and s["unmatched_days"] == 0
    assert s["units_delta"] == pytest.approx(0.5)
    assert s["contribution_delta"] == pytest.approx(-0.10)
    assert s["contribution_gap"] == pytest.approx(-250_00)
    assert s["label"] == "Sold more, earned less"
    assert s["exp"]["margin"] == pytest.approx(0.5)


def test_insufficient_and_missing_controls():
    base = date(2026, 6, 1)
    promo = [base + timedelta(days=14 + i) for i in range(5)]
    ctrl = [d - timedelta(days=7) for d in promo]  # only one control each
    s = summarize_matches(match_promotions(_frame(promo, ctrl), 2000, date(2026, 7, 31)))
    assert s["matched_days"] == 0 and s["unmatched_days"] == 5 and s["label"] == "Insufficient data"


def test_unavailable_controls_excluded_and_zero_sales_kept():
    base = date(2026, 6, 1)
    promo = [base + timedelta(days=14 + i) for i in range(5)]
    c1 = [d - timedelta(days=7) for d in promo]
    c2 = [d - timedelta(days=14) for d in promo]
    s = summarize_matches(match_promotions(_frame(promo, c1 + c2, unavailable=set(c2)), 2000, date(2026, 7, 31)))
    assert s["matched_days"] == 0  # second control unavailable → only one usable control
    s0 = summarize_matches(match_promotions(_frame(promo, c1 + c2, ctrl=(0, 0, -10_00)), 2000, date(2026, 7, 31)))
    assert s0["matched_days"] == 5 and s0["exp"]["units"] == 0  # genuine zero-sales days are valid controls


def test_controls_respect_window_end_and_snapshot():
    base = date(2026, 6, 1)
    promo = [base + timedelta(days=i) for i in range(5)]
    ctrl = [d + timedelta(days=7) for d in promo] + [d + timedelta(days=14) for d in promo]
    s = summarize_matches(match_promotions(_frame(promo, ctrl), 2000, window_end=base + timedelta(days=8)))
    assert s["matched_days"] == 0


def test_outcome_labels():
    assert outcome_label(0.3, 100, 1000, 6) == "Sold more, earned more"
    assert outcome_label(-0.3, 100, 1000, 6) == "Sold less, earned more"
    assert outcome_label(-0.3, -100, 1000, 6) == "Sold less, earned less"
    assert outcome_label(0.01, 5, 1000, 6) == "No material change"
    assert outcome_label(0.5, -100, 1000, 4) == "Insufficient data"


def test_default_scope_20pct_is_sales_up_profit_down(conn):
    s = A.discount_analysis(conn, db.Scope(), 2000)["summary"]
    assert s["matched_days"] >= 5
    assert s["units_delta"] > 0 and s["contribution_gap"] < 0
    assert s["label"] == "Sold more, earned less"


def test_insufficient_match_on_narrow_window(conn):
    s = A.discount_analysis(conn, db.Scope(date(2026, 11, 13), date(2026, 11, 15)), 2000)["summary"]
    assert s["matched_days"] < 5 and s["label"] == "Insufficient data"


def test_discount_hurdle_fixture():
    r = discount_scenario(q0=100, c0=80_00, c1=50_00, ads=500_00, extra=200_00, lift_bps=3000)
    assert r.base_profit == 7_500_00 and r.scenario_units == 130 and r.scenario_profit == 5_800_00
    assert r.delta == -1_700_00 and r.units_needed == 164 and r.required_lift == pytest.approx(0.64)


def test_no_profitable_volume_and_zero_q0():
    r = discount_scenario(100, 80_00, -5_00, 0, 0, 3000)
    assert r.units_needed is None and "No profitable volume solution" in r.message
    r0 = discount_scenario(0, 80_00, 50_00, 0, 0, 3000)
    assert r0.required_lift is None


def test_unit_contribution_formula():
    # ₹299 list, 20 % off → 239.20; 18 % fee → 43.06 (43.056 half-up); COGS 78; fulfilment 52
    assert unit_pre_ad_contribution(29900, 2000, 1800, 7800, 5200) == 23920 - 4306 - 7800 - 5200
