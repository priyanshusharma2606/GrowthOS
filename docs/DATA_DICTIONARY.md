# Data dictionary

All data are **synthetic** (seed 42, generator 1.0.0). Business dates are Asia/Kolkata and the demo snapshot is fixed at
**12 Dec 2026**. Money is stored as **integer paise** (₹1 = 100 paise) and rates as **basis points** (100 bps = 1 %).

## Tables

| Table | Grain / key | Columns (units) |
|---|---|---|
| `products` | one row per SKU (`sku`) | brand, category (Face Wash / Shampoo / Sunscreen / Moisturiser), product_name, pack_size, `mrp_paise` (tax-exclusive list price), `unit_cost_paise` (landed), `lead_days` (3–14), `case_pack`, launch_date |
| `channels` | one row per channel (`channel_id`) | name, `commission_bps` (applied to net revenue), `fulfillment_paise_per_shipped_unit`, `return_handling_paise` (per returned unit) |
| `listings` | (sku, channel_id) | which SKU is sold on which channel |
| `promotions` | `promo_id` | name, `discount_bps`, start_day, end_day |
| `daily_sales` | **(day, sku, channel_id)**, one row per calendar day × SKU × channel including zero-sale and unlisted rows | shipped_units, returned_units (0 ≤ returned ≤ shipped), discount_bps, gross_paise, discount_paise, refund_paise, cogs_paise, fee_paise, fulfillment_paise, return_cost_paise, ad_paise, promo_id (nullable), available_flag (0 = unlisted or out of stock, so demand is censored) |
| `inventory_snapshot` | (as_of, sku) | on_hand, reserved, as **pooled stock across all channels** at the close of 12 Dec 2026 |
| `inbound` | `shipment_id` | sku, eta, quantity (confirmed, received at the start of the ETA day) |
| `meta` | key | seed, generator_version, snapshot_date, content_hash, generated_at_utc, row_counts |
| view `v_sales` | same grain as daily_sales | adds brand, category, product_name, channel, net_units, net_revenue_paise, pre_ad_paise, contribution_paise |

Row count: 711 days × 24 SKUs × 5 channels = **85,320** rows in `daily_sales`. Constraints enforce non-negative
amounts, valid rates and foreign keys. Indexes exist on (sku, day) and (channel_id, day).

## Derived metrics

| Metric | Formula |
|---|---|
| Net units | shipped − returned |
| Gross sales | list price × shipped |
| Discount | gross − rounded discounted unit price × shipped |
| Refunds | rounded discounted unit price × returned |
| Net revenue | gross − discount − refunds |
| COGS | landed unit cost × net units (returns assumed resalable) |
| Channel fee | commission_bps × net revenue ÷ 10,000, rounded half-up per row |
| Logistics | fulfillment (per shipped unit) + return handling (per return) |
| Pre-ad contribution | net revenue − COGS − fees − fulfillment − return handling |
| Contribution profit | pre-ad contribution − ad spend |
| Margin | Σ contribution ÷ Σ net revenue (N/A if 0) |
| Contribution per unit | Σ contribution ÷ Σ net units (N/A if 0) |
| Realised discount rate | Σ discount ÷ Σ gross |

Never join `inventory_snapshot` to `daily_sales` and sum it: stock is pooled per SKU. Inventory views read the
snapshot once per SKU.

## Intentional simulation patterns

- **Demand:** base rate per SKU × channel share × seasonality (sunscreen peaks mid-May, moisturiser around the new year,
  plus mild shampoo and face-wash cycles) × brand trend (Neelam +28 %/yr, Aurelia +15 %/yr, Kesari −8 %/yr) × weekday
  factor (quick commerce and offline sell more at weekends) × festive bump (Oct–Nov) × bounded daily shock (lognormal
  σ 0.12, clipped to 0.75–1.30) × promotion lift ((1−d)^−elasticity). Units are drawn from a Poisson distribution and returns from a binomial.
- **Promotions:** repeated 10 / 20 / 30 % events (Republic Day, mid-year mega sale, festive sale, Black Friday, winter
  care, twice-monthly weekend flash sales). The November 2026 events are "Payday Ten" (10 %, Neelam), "Glow Weekend" ×2
  plus "Hero Face Wash Days" (20 %) and "Black Friday" (30 %, Kesari). Ads are 1.5× on promotion days, a disclosed confounder.
- **Economics:** invented channel fees (Amazon 18 %, Nykaa 22 %, Blinkit 26 %, D2C 2.5 % gateway, Offline 28 %
  distributor/retailer margin) and per-unit logistics. These are **not** real marketplace terms.
- **Designed cases:** the ₹299 Aurelia Neem & Tulsi Face Wash is listed on all five channels. Kesari Ubtan Face Wash is
  high-volume and low-margin. Neelam Barrier Repair Cream is lower-volume with high contribution. Kesari Kesar Cold Cream
  loses money after ads on Blinkit and D2C (ad over-spend multipliers). Kesari Kids Sunscreen is phased out from Sep 2026
  (genuine zeros plus overstock). Neelam Scalp Repair Shampoo launched on 24 Nov 2026 (sparse history). SKU-wide stock-outs
  are marked unavailable.
- **Inventory snapshot:** generated separately from sales. On-hand stock is set to a designed number of days of cover on
  trailing 28-day demand. KES-FW-02 is out of stock with a late receipt. KES-FW-01 is critical with no inbound. NEE-MO-01 is
  critical with an inbound that lands after the runout. AUR-FW-01 has a receipt that lands before its first shortage.
  AUR-SS-01 and NEE-SS-01 are overstocked. Reserved = 3 % of on-hand.

## Assumptions and limitations

Prices are tax-exclusive and list prices are constant over time. Overheads, tax and financing are ignored. Returns are
fully refunded and resalable. Ads affect cost but are not modelled as driving demand, so any ROAS-like ratio is
descriptive only. There is one inventory snapshot and no historical stock positions. Forecasts and backtests run on
simulated data.
