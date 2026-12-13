# Founder memo · November 2026 (synthetic data · independent portfolio demo)

**The most important decision: stop running blanket 20 % promotions.** In November they sold more units and earned less
money. On 172 matched promotion days, units rose **57.5 %** per day while contribution after ads fell from an expected
**₹1,178 to ₹449 per day**. That left a gap of **−₹1,25,291** against matched full-price days (an observed association,
not a causal estimate). Only 4 of 28 SKU × channel pairs earned more.

**Context (observed, simulated):** net revenue ₹93.94 L, contribution profit ₹25.87 L, margin 27.5 % on 27,230 net
units. November had 30 days and October 31, so per-day figures are the fair comparison. Against October, revenue per day
fell 2.0 % while contribution per day rose 3.2 %, and margin rose 1.4 pp. The volume leader, Kesari Ubtan Face Wash
(4,444 units), earns only a **5.8 %** margin. The profit leader, Aurelia Neem & Tulsi Face Wash, earned ₹2,46,775.
Neelam Botanica is the most profitable brand (₹10.98 L, 44.3 % margin). Aurelia's contribution fell the most month on
month (−₹71,026).

## Three ranked actions

| # | Action | Numbers and basis | Assumptions | Owner | Validation plan |
|---|---|---|---|---|---|
| 1 | Replace blanket 20 % events with targeted tests. Next event: run 20 % only on the 4 pairs that earned more (AUR-MO-01 Amazon, NEE-FW-02 Amazon and Blinkit, NEE-FW-01 Blinkit) and keep everything else at full price. | **Observed:** −₹1,25,291 gap on matched days. **Modeled (what-if):** the ₹299 face wash on Amazon needs a **74 %** volume lift to break even at 20 % off (1,524 units vs 875). | The matched comparison is confounded by weekend timing and 1.5× promo-day ads. Seasonality inside the ±28-day window. | Category & pricing lead | 30 days: on the next event, contribution per matched day ≥ the matched baseline on the chosen pairs, with a full-price holdout pair for each. |
| 2 | Replenish and expedite: order **1,800 units** of Kesari Ubtan Face Wash (critical, runout 18 Dec, lead time 10 days, no inbound). Expedite the inbound shipments for Kesari Charcoal Face Wash (out of stock now, receipt on 16 Dec) and Neelam Barrier Repair Cream (runout 20 Dec, receipt on 24 Dec). | **Modeled:** contribution at risk over 30 days ≈ ₹99,843 for Ubtan, ₹25,805 for Charcoal and ₹23,104 for Barrier Repair (estimates, not additive with other actions). | Trailing 28-day forecast (backtest WAPE 17–26 %). Safety stock is a 1.65σ√lead heuristic. Order rounded up to a case pack of 72. | Supply chain lead | 14 days: zero stock-out days for the three SKUs. Compare actual shipments with the 14-day forecast. |
| 3 | Reallocate ad spend. Halve ads on Kesari Kesar Cold Cream × Blinkit (lost **−₹20,196**: ₹1,757 pre-ad vs ₹21,953 ads). Pilot **₹10,000 over 14 days** on Neelam Invisible Fluid Sunscreen × Nykaa with a 50 % holdout. That SKU is also overstocked at 75 days of cover. | **Observed:** cold-cream loss. **Modeled:** halving ads saves up to ₹10,976/month (upper bound). Pilot added contribution ₹30,767 / ₹41,062 / ₹58,357 (downside / base / upside); break-even 25 incremental units. | Pilot cost per incremental unit assumed at ₹80.28 (1.5× historical spend per unit). Organic sales flatter this proxy. Units are assumed not to fall when ads are cut. | Growth / performance marketing lead | 14 days: stop the pilot at day 7 if it is below 13 incremental units versus holdout. Cold cream: contribution ≥ ₹0 with < 15 % unit decline versus holdout. |

Modeled upside figures rest on different assumptions and overlap. **They are not added together.** The observed figures
are historical simulated differences, not forecasts.
