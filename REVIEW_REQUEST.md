# Review request — finance gate (GrowthOS)

Scope: review ONLY these files (read-only):
- growthos/metrics.py, growthos/seed.py (financial columns), growthos/sql/schema.sql (v_sales view), growthos/sql/*.sql
- growthos/analytics.py, growthos/discounts.py, growthos/actions.py, growthos/inventory.py
- tests/test_finance.py, tests/test_data_integrity.py, tests/test_discounts.py, tests/test_marketing.py, tests/test_inventory.py

## Precise doubts
1. Grain: daily_sales is day × SKU × channel. Are any joins (listings, products, channels, inventory) able to duplicate rows or spend?
2. Duplicated spend: ads are stored once per row, including zero-sale days. Does the marketing scenario deduct existing ads twice?
   (Added contribution = incremental units × historical PRE-AD contribution per unit − incremental budget.)
3. Rounding: money is integer paise, half-up once per row (discounted unit price, fee = commission × net revenue). Any place where
   a ratio is averaged across rows instead of sum/sum?
4. Discount comparison: each promo day matched to mean of ≥2 same SKU/channel/weekday full-price available days within ±28 days,
   inside the analysis window and ≤ snapshot. Any leakage, pooling across pairs, or wrong baseline margin (must be Σexp profit / Σexp revenue)?
5. Inventory leakage: forecasts must use only data strictly before the origin; pooled stock per SKU must never be joined to transaction
   rows and summed; channel filters must not multiply stock. Runout = first day closing stock hits 0 with demand or demand unfilled;
   later receipts must not erase an earlier shortage.

## Business invariants
- Net revenue = gross − discount − refunds; pre-ad = net revenue − COGS − fees − fulfillment − return handling; contribution = pre-ad − ads.
- Margin = Σcontribution / Σnet revenue; N/A when denominator 0.

## Tiny synthetic example (must hold)
₹100 list, 10 shipped, 2 returned, 20% off, ₹30 cost, 10% fee, ₹5 fulfilment/shipped, ₹3/return, ₹50 ads →
gross 1000, discount 200, refunds 160, net 640, COGS 240, fees 64, fulfilment 50, handling 6, pre-ad 280, contribution 230, margin 35.9375%.

## Observed test output
`python -m pytest -q` → 110 passed (26 s).

## Ask
Return up to five concrete defects with severity, evidence (file:line), smallest fix and a regression check. Do not edit files.
