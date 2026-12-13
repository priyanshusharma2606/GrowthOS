"""Forecasting, backtesting and replenishment rules."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from growthos import inventory as I


def test_inventory_timing_fixture():
    plan = I.simulate(20, [5.0] * 30, {})
    assert plan.runout_day == 4
    assert I.status_for(plan.runout_day, 7, 20, True, False) == "Critical"
    raw, order = I.suggested_order(window_demand=5.0 * 14, safety=0, available=20, inbound_in_window=0, case_pack=12)
    assert raw == pytest.approx(50) and order == 60


def test_case_pack_boundary():
    assert I.suggested_order(48, 0, 0, 0, 12) == (48, 48)
    assert I.suggested_order(48.01, 0, 0, 0, 12)[1] == 60
    assert I.suggested_order(10, 0, 20, 0, 12) == (-10, 0)


def test_forecast_score_fixture():
    s = I.score([10, 0, 20], [8, 1, 17])
    assert s["wape"] == pytest.approx(0.20) and s["mae"] == pytest.approx(2.0)
    z = I.score([0, 0], [1, 1])
    assert z["wape"] is None and z["mae"] == pytest.approx(1.0)


def test_receipt_before_shortage_prevents_runout():
    plan = I.simulate(10, [5.0] * 10, {2: 100})
    assert plan.runout_day is None and plan.unfilled_units == 0


def test_late_receipt_does_not_erase_shortage():
    plan = I.simulate(10, [5.0] * 10, {5: 100}, {5: ["IB-1"]})
    assert plan.runout_day == 2 and plan.unfilled_units == pytest.approx(10)  # days 3-4 short
    assert plan.late_receipts == ["IB-1"]
    assert plan.closing[-1] > 0  # stock recovered later, shortage still recorded


def test_stock_already_zero_is_out_now():
    plan = I.simulate(0, [3.0] * 5, {})
    assert plan.runout_day == 1
    assert I.status_for(plan.runout_day, 5, 0, True, False) == "Out now"


def test_no_demand():
    plan = I.simulate(500, [0.0] * 30, {})
    assert plan.runout_day is None
    assert I.status_for(None, 7, 500, False, True) == "No recent demand"


def test_cumulative_stock_and_watch_band():
    plan = I.simulate(100, [10.0] * 30, {})
    assert plan.runout_day == 10
    assert I.status_for(10, 5, 100, True, False) == "Watch"
    assert I.status_for(13, 5, 100, True, False) == "Healthy"


def test_safety_stock_heuristic():
    assert I.safety_stock([10, 10, 10], 9) == 0
    assert I.safety_stock([8, 12], 4) == int(np.ceil(1.65 * np.std([8, 12], ddof=1) * 2))


def _series(n=120, seed=0, start=date(2026, 6, 1)):
    rng = np.random.default_rng(seed)
    days = pd.date_range(start, periods=n)
    return pd.DataFrame({"day": days, "shipped": rng.poisson(20, n).astype(float), "available": True})


def test_forecast_uses_only_past_data():
    s = _series()
    origin = date(2026, 8, 15)
    before = {name: fn(s, origin, 14)[0] for name, fn in I.METHODS.items()}
    bt_before = I.backtest(s, date(2026, 9, 28))
    s2 = s.copy()
    s2.loc[s2["day"] >= pd.Timestamp(origin), "shipped"] = 999.0  # change every future observation
    after = {name: fn(s2, origin, 14)[0] for name, fn in I.METHODS.items()}
    for k in before:
        assert np.array_equal(before[k], after[k])
    # earliest backtest fold (origin before the change) is unaffected when only post-origin data change
    s3 = s.copy()
    last_origin = pd.Timestamp(date(2026, 9, 28)) - pd.Timedelta(days=13)
    s3.loc[s3["day"] >= last_origin, "shipped"] = 0.0
    bt_after = I.backtest(s3, date(2026, 9, 28))
    f_b = [f for f in bt_before[I.TRAILING]["folds"] if f["origin"] < last_origin.date()]
    f_a = [f for f in bt_after[I.TRAILING]["folds"] if f["origin"] < last_origin.date()]
    assert f_b == f_a


def test_unavailable_days_excluded_from_training():
    s = _series()
    s.loc[s.index[-10:], "available"] = False
    s.loc[s.index[-10:], "shipped"] = 0.0
    fc, _ = I.forecast_trailing(s, (s["day"].max() + pd.Timedelta(days=1)).date(), 7)
    assert fc[0] > 10  # censored zeros are not treated as demand


def test_sparse_history_low_confidence():
    s = _series(n=5)
    fc, low = I.forecast_trailing(s, (s["day"].max() + pd.Timedelta(days=1)).date(), 7)
    assert low and fc[0] == pytest.approx(s["shipped"].mean())


def test_backtest_has_four_nonoverlapping_folds():
    s = _series(n=200)
    bt = I.backtest(s, date(2026, 12, 12) if s["day"].max().date() >= date(2026, 12, 12) else s["day"].max().date())
    origins = [f["origin"] for f in bt[I.TRAILING]["folds"]]
    assert len(origins) == 4 and all((a - b).days == 14 for a, b in zip(origins, origins[1:]))


def test_method_choice_tie_goes_to_trailing():
    bt = {I.TRAILING: {"wape": 0.20, "mae": 2, "n": 50}, I.WEEKDAY: {"wape": 0.198, "mae": 2, "n": 50}}
    assert I.choose_method(bt) == I.TRAILING
    bt[I.WEEKDAY]["wape"] = 0.15
    assert I.choose_method(bt) == I.WEEKDAY


def test_seeded_inventory_cases(conn):
    from growthos import analytics as A
    inv = A.inventory_plan(conn)[0].set_index("sku")
    assert inv.loc["KES-FW-02", "status"] == "Out now" and inv.loc["KES-FW-02", "late_receipts"]
    assert inv.loc["NEE-MO-01", "status"] == "Critical" and inv.loc["NEE-MO-01", "late_receipts"]
    assert inv.loc["AUR-FW-01", "runout_day"] > 2   # receipt on day 2 lands before the first shortage
    assert inv.loc["KES-SS-02", "status"] == "No recent demand" and inv.loc["KES-SS-02", "overstock"]
    assert inv.loc["NEE-SH-02", "low_confidence"]
    assert (inv["suggested_order"] % inv["case_pack"] == 0).all()
