"""Marketing scenario rules."""
import pandas as pd
import pytest

from growthos import actions, analytics as A, db


def test_marketing_fixture():
    r = actions.marketing_scenario(10_000_00, 80_00, 100_00)
    assert r.incremental_units == 125 and r.added_contribution_paise == 2_500_00 and r.break_even_units == 100


def test_cpiu_assumption_and_floor():
    assert actions.assumed_cpiu(1_000_00, 100) == 15_00
    assert actions.assumed_cpiu(10, 1000) == 100  # floored at ₹1
    assert actions.assumed_cpiu(5_000, 0) == 100


def _pairs(**kw):
    base = dict(sku="X", product_name="X", channel="Amazon", net_units=200, ad_paise=20_000_00, pre_ad_paise=60_000_00,
                contribution_paise=40_000_00, returned_units=0, shipped_units=200)
    base.update(kw)
    return pd.DataFrame([base])


def test_exclusion_reasons():
    cap = {"X": 10_000}
    r = actions.evaluate_candidates(_pairs(net_units=20, shipped_units=20), cap, 10_000_00).iloc[0]
    assert not r["eligible"] and "Sample" in r["reasons"]
    r = actions.evaluate_candidates(_pairs(ad_paise=0), cap, 10_000_00).iloc[0]
    assert not r["eligible"] and "No ad spend" in r["reasons"] and r["screening_ratio"] is None
    r = actions.evaluate_candidates(_pairs(contribution_paise=-1), cap, 10_000_00).iloc[0]
    assert not r["eligible"]
    r = actions.evaluate_candidates(_pairs(), {"X": 5}, 10_000_00).iloc[0]
    assert not r["eligible"] and "oversell" in r["reasons"]
    r = actions.evaluate_candidates(_pairs(), cap, 10_000_00).iloc[0]
    assert r["eligible"]


def test_rounding_directions():
    r = actions.marketing_scenario(10_000_00, 7_000, 9_999)  # 142.86 achievable → 142; break-even 100.01 → 101
    assert r.incremental_units == 142 and r.break_even_units == 101


def test_recommendation_responds_to_budget(conn):
    s = db.Scope()
    small = A.marketing(conn, s, 10_000_00)
    big = A.marketing(conn, s, 2_00_000_00)
    assert small["best"] is not None
    b_small = small["candidates"].set_index(["sku", "channel"])
    b_big = big["candidates"].set_index(["sku", "channel"])
    key = (small["best"]["sku"], small["best"]["channel"])
    assert b_big.loc[key, "inc_units_base"] > b_small.loc[key, "inc_units_base"]
    assert len(big["eligible"]) < len(small["eligible"])  # stock capacity binds at larger budgets
    huge = A.marketing(conn, s, 10_00_00_000_00)
    assert huge["best"] is None  # nothing can absorb ₹10 crore → hold the budget


def test_half_up_money_rounding_in_scenario():
    from fractions import Fraction
    assert actions.marketing_scenario(1000, 1000, Fraction(5, 2)).added_contribution_paise == -997
    assert actions.marketing_scenario(1000, 1000, 2.5).added_contribution_paise == -997


def test_experiment_capacity_respects_timing():
    # receipt after the shortage day does not create capacity
    assert A.experiment_capacity(20, [5.0] * 14, {12: 1000}) == 0
    # ample stock: limited by the tightest day
    assert A.experiment_capacity(140, [5.0] * 14, {}) == pytest.approx(70)
    # receipt early in the window adds capacity
    assert A.experiment_capacity(10, [5.0] * 14, {1: 100}) > 0


def test_review_regression_no_pilot_on_short_stock(conn):
    mk = A.marketing(conn, db.Scope())
    inv = A.inventory_plan(conn)[0].set_index("sku")
    el = mk["eligible"]
    assert not el.empty
    assert not el["sku"].map(inv["status"]).isin(["Out now", "Critical"]).any()
    assert mk["best"]["sku"] not in ("NEE-MO-01", "KES-FW-02")
