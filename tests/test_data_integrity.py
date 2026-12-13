"""Gate 2: integrity and reconciliation of the generated database."""
import json
from datetime import date

import pandas as pd
import pytest

from growthos import analytics as A
from growthos import db, metrics as M, seed
from growthos.config import HISTORY_START, SNAPSHOT_DATE


def test_row_count_and_uniqueness(conn):
    days = (SNAPSHOT_DATE - HISTORY_START).days + 1
    n_sku = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    n_ch = conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0]
    assert n_sku >= 24 and n_ch == 5
    assert conn.execute("SELECT COUNT(*) FROM daily_sales").fetchone()[0] == days * n_sku * n_ch
    assert conn.execute("SELECT COUNT(*) FROM (SELECT 1 FROM daily_sales GROUP BY day, sku, channel_id HAVING COUNT(*) > 1)").fetchone()[0] == 0


def test_dates_continuous_and_bounded(conn):
    lo, hi, nd = conn.execute("SELECT MIN(day), MAX(day), COUNT(DISTINCT day) FROM daily_sales").fetchone()
    assert lo == HISTORY_START.isoformat() and hi == SNAPSHOT_DATE.isoformat()
    assert nd == (SNAPSHOT_DATE - HISTORY_START).days + 1


def test_foreign_keys_and_constraints(conn):
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    bad = conn.execute("""SELECT COUNT(*) FROM daily_sales WHERE returned_units > shipped_units OR returned_units < 0
        OR cogs_paise < 0 OR fee_paise < 0 OR ad_paise < 0 OR fulfillment_paise < 0 OR discount_paise > gross_paise""").fetchone()[0]
    assert bad == 0
    assert conn.execute("SELECT COUNT(*) FROM products WHERE unit_cost_paise < 0 OR mrp_paise <= unit_cost_paise").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM products WHERE lead_days NOT BETWEEN 3 AND 14").fetchone()[0] == 0


def test_rows_obey_financial_contract(conn):
    df = pd.read_sql_query("""SELECT s.*, p.mrp_paise, p.unit_cost_paise, c.commission_bps, c.fulfillment_paise_per_shipped_unit AS f,
        c.return_handling_paise AS rh FROM daily_sales s JOIN products p USING (sku) JOIN channels c USING (channel_id)
        WHERE s.shipped_units > 0 ORDER BY RANDOM() LIMIT 3000""", conn)
    for r in df.itertuples():
        x = M.row_financials(list_paise=r.mrp_paise, shipped=r.shipped_units, returned=r.returned_units, discount_bps=r.discount_bps,
                             unit_cost_paise=r.unit_cost_paise, commission_bps=r.commission_bps, fulfillment_per_unit_paise=r.f,
                             return_handling_paise=r.rh, ad_paise=r.ad_paise)
        assert (x.gross_paise, x.discount_paise, x.refund_paise, x.cogs_paise, x.fee_paise, x.fulfillment_paise, x.return_cost_paise) == \
               (r.gross_paise, r.discount_paise, r.refund_paise, r.cogs_paise, r.fee_paise, r.fulfillment_paise, r.return_cost_paise)


def test_unavailable_rows_have_no_sales_or_ads(conn):
    assert conn.execute("SELECT COUNT(*) FROM daily_sales WHERE available_flag = 0 AND (shipped_units > 0 OR ad_paise > 0)").fetchone()[0] == 0


def test_zero_sale_days_exist_with_spend(conn):
    assert conn.execute("SELECT COUNT(*) FROM daily_sales WHERE available_flag = 1 AND shipped_units = 0 AND ad_paise > 0").fetchone()[0] > 0


def test_sql_matches_independent_python(conn):
    scope = db.Scope()
    sql = A.brand_table(conn, scope).set_index("brand")
    raw = pd.read_sql_query("""SELECT p.brand, s.* FROM daily_sales s JOIN products p USING (sku)
                               WHERE day BETWEEN '2026-11-01' AND '2026-11-30'""", conn)
    py = M.aggregate(raw, ["brand"]).set_index("brand")
    for col in ("net_revenue_paise", "contribution_paise", "net_units", "ad_paise", "pre_ad_paise"):
        assert (sql[col].astype(int) == py.loc[sql.index, col].astype(int)).all(), col
    assert sql["contribution_paise"].sum() == A.period_summary(conn, scope)["current"]["contribution_paise"]


def test_sku_ranks_dense_rank_and_reconciliation(conn):
    p = db.scope_params(conn, db.Scope())
    r = db.run_sql(conn, "sku_ranks", p)
    assert r["contribution_rank"].min() == 1
    top = r.sort_values("contribution_paise", ascending=False).iloc[0]
    assert top["contribution_rank"] == 1
    assert r["contribution_paise"].sum() == A.period_summary(conn, db.Scope())["current"]["contribution_paise"]


def test_channel_comparison_sums_to_sku_total(conn):
    s = db.Scope()
    cc = A.channel_compare(conn, "AUR-FW-01", s)
    assert len(cc) == 5 and (cc["listed"] == 1).all()
    sku = A.sku_table(conn, s).set_index("sku").loc["AUR-FW-01"]
    assert cc["contribution_paise"].sum() == sku["contribution_paise"]
    cc2 = A.channel_compare(conn, "NEE-MO-01", s)
    assert set(cc2.loc[cc2["status"] == "Not listed", "channel"]) == {"Blinkit", "Offline Retail"}


def test_channel_filter_cannot_multiply_inventory(conn):
    all_ = A.inventory_plan(conn, db.Scope())[0].set_index("sku")["available"]
    one = A.inventory_plan(conn, db.Scope(channels=("Amazon", "Nykaa", "Blinkit")))[0].set_index("sku")["available"]
    inv = db.inventory(conn)
    assert (one == all_).all()
    assert int(all_.sum()) == int((inv["on_hand"] - inv["reserved"]).clip(lower=0).sum())


def test_filters_reconcile(conn):
    s = db.Scope()
    total = A.period_summary(conn, s)["current"]["contribution_paise"]
    parts = sum(A.period_summary(conn, db.Scope(brands=(b,)))["current"]["contribution_paise"]
                for b in ("Aurelia Naturals", "Kesari Labs", "Neelam Botanica"))
    assert parts == total
    ch = sum(A.period_summary(conn, db.Scope(channels=(c,)))["current"]["contribution_paise"]
             for c in ("Amazon", "Nykaa", "Blinkit", "D2C Website", "Offline Retail"))
    assert ch == total


def test_required_simulation_patterns(conn):
    s = db.Scope()
    t = A.sku_table(conn, s)
    L = A.leaders(t)
    assert L["units"]["sku"] != L["contribution"]["sku"]          # volume leader ≠ profit leader
    pairs = A.pair_table(conn, db.load_rows(conn, s))
    assert (pairs["contribution_paise"] < 0).any()                 # loss-making combination
    assert set(db.listings(conn).query("sku == 'AUR-FW-01'")["channel"]) == {"Amazon", "Nykaa", "Blinkit", "D2C Website", "Offline Retail"}
    assert db.products(conn).set_index("sku").loc["AUR-FW-01", "mrp_paise"] == 29900
    tiers = set(r[0] for r in conn.execute("SELECT DISTINCT discount_bps FROM daily_sales"))
    assert {0, 1000, 2000, 3000} <= tiers
    inv, _ = A.inventory_plan(conn)
    assert {"Out now", "Critical", "No recent demand"} <= set(inv["status"]) and inv["overstock"].any()


def test_prior_scope_rules():
    ps, label = db.prior_scope(db.Scope())
    assert (ps.start, ps.end) == (date(2026, 10, 1), date(2026, 10, 31)) and "calendar month" in label
    ps, _ = db.prior_scope(db.Scope(date(2026, 11, 10), date(2026, 11, 19)))
    assert (ps.start, ps.end) == (date(2026, 10, 31), date(2026, 11, 9))
    ps, label = db.prior_scope(db.Scope(date(2025, 1, 1), date(2025, 1, 31)))
    assert ps is None and "No comparison" in label


def test_invalid_dates_rejected():
    assert db.Scope(date(2026, 11, 30), date(2026, 11, 1)).validate()
    assert db.Scope(date(2024, 12, 1), date(2025, 1, 5)).validate()
    assert db.Scope(date(2026, 12, 1), date(2026, 12, 31)).validate()
    assert db.Scope().validate() is None


def test_no_prior_period_summary(conn):
    s = A.period_summary(conn, db.Scope(date(2025, 1, 1), date(2025, 1, 31)))
    assert s["prior"] is None and s["comparison"]["net_revenue_paise"]["label"] == "No comparison"


def test_generator_is_deterministic():
    a = seed.build_promotions(__import__("numpy").random.default_rng(42), [p[0] for p in seed.PRODUCTS])
    b = seed.build_promotions(__import__("numpy").random.default_rng(42), [p[0] for p in seed.PRODUCTS])
    assert a == b


def test_meta_and_initialisation_idempotent(db_path, conn):
    m = db.meta(conn)
    assert m["seed"] == "42" and json.loads(m["row_counts"])["daily_sales"] > 0
    before = db_path.stat().st_mtime
    db.ensure_database(db_path)  # existing complete database is left untouched
    assert db_path.stat().st_mtime == before


def test_data_version_changes_with_data(mutable_db):
    v1 = db.data_version(mutable_db)
    mutable_db.execute("UPDATE daily_sales SET ad_paise = ad_paise + 100 WHERE day = '2026-11-05' AND sku = 'AUR-FW-01' AND channel_id = 1")
    mutable_db.commit()
    assert db.data_version(mutable_db) != v1


def test_data_version_tracks_inventory_inputs(mutable_db):
    from growthos import analytics as A2
    v0 = db.data_version(mutable_db)
    plan0 = A2.inventory_plan(mutable_db)[0].set_index("sku")
    mutable_db.execute("UPDATE inbound SET eta = '2026-12-13' WHERE sku = 'NEE-MO-01'")
    mutable_db.commit()
    v1 = db.data_version(mutable_db)
    assert v1 != v0
    plan1 = A2.inventory_plan(mutable_db)[0].set_index("sku")
    assert plan1.loc["NEE-MO-01", "status"] != plan0.loc["NEE-MO-01", "status"]
    mutable_db.execute("UPDATE products SET lead_days = 3 WHERE sku = 'KES-FW-01'")
    mutable_db.commit()
    assert db.data_version(mutable_db) != v1


def test_brand_share_never_exceeds_one(conn):
    b = A.brand_table(conn, db.Scope())
    s = b["contribution_share"].dropna()
    assert (s <= 1).all() and s.sum() == pytest.approx(1.0)
