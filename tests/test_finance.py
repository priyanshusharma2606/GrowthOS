"""Financial contract fixtures from the brief (Section 7) and edge cases."""
import pandas as pd
import pytest

from growthos import metrics as M
from growthos.formatting import inr, inr_compact


def _row(**kw):
    base = dict(list_paise=10000, shipped=10, returned=2, discount_bps=2000, unit_cost_paise=3000,
                commission_bps=1000, fulfillment_per_unit_paise=500, return_handling_paise=300, ad_paise=5000)
    base.update(kw)
    return M.row_financials(**base)


def test_returns_and_spend_case():
    r = _row()
    assert r.gross_paise == 100_000 and r.discount_paise == 20_000 and r.refund_paise == 16_000
    assert r.net_revenue_paise == 64_000 and r.cogs_paise == 24_000 and r.fee_paise == 6_400
    assert r.fulfillment_paise == 5_000 and r.return_cost_paise == 600
    assert r.pre_ad_paise == 28_000 and r.contribution_paise == 23_000
    df = pd.DataFrame([{k: getattr(r, k) for k in M.SUM_COLS}])
    t = M.aggregate(df).iloc[0]
    assert t["margin"] == pytest.approx(0.359375)
    assert t["net_units"] == 8 and t["contrib_per_unit_paise"] == pytest.approx(2875)


def test_weighted_margin_not_average_of_rows():
    df = pd.DataFrame([dict(contribution_paise=10_000, net_revenue_paise=20_000), dict(contribution_paise=0, net_revenue_paise=80_000)])
    assert M.safe_ratio(df.contribution_paise.sum(), df.net_revenue_paise.sum()) == pytest.approx(0.10)


def test_zero_sales_with_spend():
    r = _row(shipped=0, returned=0, discount_bps=0)
    assert r.contribution_paise == -5_000
    t = M.aggregate(pd.DataFrame([{k: getattr(r, k) for k in M.SUM_COLS}])).iloc[0]
    assert t["margin"] is None and t["contrib_per_unit_paise"] is None


def test_all_returns_gives_zero_revenue_and_na_margin():
    r = _row(shipped=5, returned=5)
    assert r.net_units == 0 and r.net_revenue_paise == 0 and r.cogs_paise == 0 and r.fee_paise == 0
    assert r.contribution_paise == -(r.fulfillment_paise + r.return_cost_paise + r.ad_paise)


def test_negative_margin_and_ranking():
    a = _row(ad_paise=100_000)
    assert a.contribution_paise < 0
    df = pd.DataFrame([{**{k: getattr(x, k) for k in M.SUM_COLS}, "sku": s} for s, x in (("A", a), ("B", _row()))])
    t = M.aggregate(df, ["sku"]).sort_values("contribution_paise", ascending=False)
    assert list(t["sku"]) == ["B", "A"] and t.iloc[1]["margin"] < 0


def test_half_up_rounding():
    assert M.round_half_up_div(5, 10) == 1 and M.round_half_up_div(4, 10) == 0
    assert M.round_half_up_div(-5, 10) == -1
    assert M.discounted_unit_price(29900, 1500) == 25415  # 254.15 exactly
    assert M.discounted_unit_price(19900, 3333) == 13267  # 132.6733 → 132.67
    assert M.apply_bps(12345, 1800) == 2222             # 2222.1 → 2222


def test_returned_cannot_exceed_shipped():
    with pytest.raises(ValueError):
        _row(shipped=1, returned=2)


def test_comparison_labels_for_nonpositive_baselines():
    assert M.compare_values(110, 100)["pct"] == pytest.approx(0.10)
    assert M.compare_values(50, 0) == {"abs": 50, "pct": None, "label": "from zero"}
    assert M.compare_values(-20, -50)["label"] == "smaller loss"
    assert M.compare_values(-80, -50)["label"] == "larger loss"
    assert M.compare_values(10, -50)["label"] == "turned positive"
    assert M.compare_values(5, None)["label"] == "No comparison"
    assert M.margin_change_pp(0.30, 0.25) == pytest.approx(5.0)


def test_illustration_299():
    assert M.illustrative_unit_contribution(299, 120, {"Amazon": 99, "Blinkit": 134, "Nykaa": 79}) == {"Amazon": 80, "Blinkit": 45, "Nykaa": 100}


def test_indian_formatting():
    assert inr(123456789) == "₹12,34,568"
    assert inr(123456789, 2) == "₹12,34,567.89"
    assert inr(-5000) == "−₹50"
    assert inr(None) == "N/A"
    assert inr_compact(1_234_567_00) == "₹12.35 L"
    assert inr_compact(2_50_00_000_00) == "₹2.50 Cr"
