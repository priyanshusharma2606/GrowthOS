-- GrowthOS SQLite schema. Money in integer paise, rates in basis points (100 bps = 1 %).
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    sku             TEXT PRIMARY KEY,
    brand           TEXT NOT NULL,
    category        TEXT NOT NULL CHECK (category IN ('Face Wash','Shampoo','Sunscreen','Moisturiser')),
    product_name    TEXT NOT NULL UNIQUE,
    pack_size       TEXT NOT NULL,
    mrp_paise       INTEGER NOT NULL CHECK (mrp_paise > 0),
    unit_cost_paise INTEGER NOT NULL CHECK (unit_cost_paise >= 0),
    lead_days       INTEGER NOT NULL CHECK (lead_days BETWEEN 3 AND 14),
    case_pack       INTEGER NOT NULL CHECK (case_pack > 0),
    launch_date     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS channels (
    channel_id                          INTEGER PRIMARY KEY,
    name                                TEXT NOT NULL UNIQUE,
    commission_bps                      INTEGER NOT NULL CHECK (commission_bps BETWEEN 0 AND 10000),
    fulfillment_paise_per_shipped_unit  INTEGER NOT NULL CHECK (fulfillment_paise_per_shipped_unit >= 0),
    return_handling_paise               INTEGER NOT NULL CHECK (return_handling_paise >= 0)
);

-- Which SKU is listed on which channel (unlisted pairs still get zero rows with available_flag = 0).
CREATE TABLE IF NOT EXISTS listings (
    sku        TEXT NOT NULL REFERENCES products(sku),
    channel_id INTEGER NOT NULL REFERENCES channels(channel_id),
    PRIMARY KEY (sku, channel_id)
);

CREATE TABLE IF NOT EXISTS promotions (
    promo_id     TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    discount_bps INTEGER NOT NULL CHECK (discount_bps BETWEEN 0 AND 10000),
    start_day    TEXT NOT NULL,
    end_day      TEXT NOT NULL,
    CHECK (end_day >= start_day)
);

CREATE TABLE IF NOT EXISTS daily_sales (
    day               TEXT NOT NULL,
    sku               TEXT NOT NULL REFERENCES products(sku),
    channel_id        INTEGER NOT NULL REFERENCES channels(channel_id),
    shipped_units     INTEGER NOT NULL CHECK (shipped_units >= 0),
    returned_units    INTEGER NOT NULL CHECK (returned_units BETWEEN 0 AND shipped_units),
    discount_bps      INTEGER NOT NULL CHECK (discount_bps BETWEEN 0 AND 10000),
    gross_paise       INTEGER NOT NULL CHECK (gross_paise >= 0),
    discount_paise    INTEGER NOT NULL CHECK (discount_paise BETWEEN 0 AND gross_paise),
    refund_paise      INTEGER NOT NULL CHECK (refund_paise >= 0),
    cogs_paise        INTEGER NOT NULL CHECK (cogs_paise >= 0),
    fee_paise         INTEGER NOT NULL CHECK (fee_paise >= 0),
    fulfillment_paise INTEGER NOT NULL CHECK (fulfillment_paise >= 0),
    return_cost_paise INTEGER NOT NULL CHECK (return_cost_paise >= 0),
    ad_paise          INTEGER NOT NULL CHECK (ad_paise >= 0),
    promo_id          TEXT REFERENCES promotions(promo_id),
    available_flag    INTEGER NOT NULL CHECK (available_flag IN (0, 1)),
    PRIMARY KEY (day, sku, channel_id)
);
CREATE INDEX IF NOT EXISTS idx_sales_sku_day ON daily_sales (sku, day);
CREATE INDEX IF NOT EXISTS idx_sales_channel_day ON daily_sales (channel_id, day);

-- Pooled (all-channel) stock per SKU at the close of the snapshot date.
CREATE TABLE IF NOT EXISTS inventory_snapshot (
    as_of    TEXT NOT NULL,
    sku      TEXT NOT NULL REFERENCES products(sku),
    on_hand  INTEGER NOT NULL CHECK (on_hand >= 0),
    reserved INTEGER NOT NULL CHECK (reserved >= 0),
    PRIMARY KEY (as_of, sku)
);

CREATE TABLE IF NOT EXISTS inbound (
    shipment_id TEXT PRIMARY KEY,
    sku         TEXT NOT NULL REFERENCES products(sku),
    eta         TEXT NOT NULL,
    quantity    INTEGER NOT NULL CHECK (quantity > 0)
);
CREATE INDEX IF NOT EXISTS idx_inbound_sku ON inbound (sku, eta);

-- Derived metrics at the native grain (day × SKU × channel).
CREATE VIEW IF NOT EXISTS v_sales AS
SELECT
    s.day, s.sku, p.brand, p.category, p.product_name, s.channel_id, c.name AS channel,
    s.discount_bps, s.promo_id, s.available_flag,
    s.shipped_units, s.returned_units,
    s.shipped_units - s.returned_units                                   AS net_units,
    s.gross_paise, s.discount_paise, s.refund_paise,
    s.gross_paise - s.discount_paise - s.refund_paise                     AS net_revenue_paise,
    s.cogs_paise, s.fee_paise, s.fulfillment_paise, s.return_cost_paise, s.ad_paise,
    s.gross_paise - s.discount_paise - s.refund_paise
        - s.cogs_paise - s.fee_paise - s.fulfillment_paise - s.return_cost_paise AS pre_ad_paise,
    s.gross_paise - s.discount_paise - s.refund_paise
        - s.cogs_paise - s.fee_paise - s.fulfillment_paise - s.return_cost_paise
        - s.ad_paise                                                      AS contribution_paise
FROM daily_sales s
JOIN products p ON p.sku = s.sku
JOIN channels c ON c.channel_id = s.channel_id;
