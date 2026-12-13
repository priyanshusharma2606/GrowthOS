# Demo script

## 90-second pitch

"Founders of a multi-channel D2C brand usually see revenue first and profit last. GrowthOS reverses that. It's a
working decision tool for the Founder's Office of a fictional Indian personal-care group, with three invented brands,
24 SKUs and five channels, and nearly two years of simulated daily data. Every figure is synthetic.

It answers six questions in two clicks: what sold versus what earned, which SKU and channel make money after ads,
whether discounts earn or just sell, what runs out before replenishment, and where the next ₹10,000 of marketing should
go and when to stop it.

One counterintuitive result: our best seller, Kesari Ubtan Face Wash, makes only a 5.8 % margin, and the 20 % promotions
sold 57 % more units per day while earning ₹1.25 lakh less than matched full-price days. Every number reconciles to the
paisa through one analytics layer that feeds the UI, an offline question-answering assistant, a formula-driven Excel
workbook and a monthly PDF. There are 164 automated tests. Type any company name: six listed companies are modelled from their public FY26 results, any other from assumptions."

## Five-minute click-by-click (default filters: Nov 2026, all brands and channels)

1. **Overview (0:00–1:00).** The KPI row shows net revenue ₹93.94 L, contribution ₹25.87 L, margin 27.5 %, and 3 urgent
   SKUs. Point out "per day" deltas: October has 31 days. Under *What sold most*, Kesari Ubtan sold 4,444 units at 5.8 %
   margin, while Aurelia Neem & Tulsi led both revenue (₹9.34 L) and contribution (₹2.47 L). Open *How we calculate this*
   for the gross-to-contribution bridge.
2. **Decision cards (1:00–1:30).** Three cards are ranked by money at stake: 20 % discounts, the Kesari Ubtan stock-out
   and the marketing pilot. Each shows evidence, action, downside, owner and a success metric. Click **Open Discounts →**.
   The filters are preserved.
3. **Discounts (1:30–2:30).** At 20 % off: 172 matched days, 207 unique control days. Units +57.5 %; contribution per day
   ₹449 versus ₹1,178; gap −₹1,25,291. **Sold more, earned less.** Switch to 10 % (sold more, *earned* more) and 30 %.
   Scroll to the what-if: the ₹299 face wash on Amazon at 20 % off with a 30 % lift gives scenario profit ₹40,631 versus
   base ₹66,212. Preserving profit needs 1,524 units (74.2 % lift). Drag the lift slider to 80 % and the delta turns positive.
4. **Product & Channel Profit (2:30–3:30).** In *Same SKU across channels*, choose AUR-FW-01. Offline Retail earns the most
   per retained unit, while Amazon leads total contribution: per-unit and scale point to different channels. Show the cost
   waterfall. Open the *₹299 illustration* tab (₹80 / ₹45 / ₹100, kept out of the production totals). In *Marketing test*
   the default ₹10,000 recommends Neelam Invisible Fluid Sunscreen on Nykaa (base +₹41,062, break-even 25 units). Raise the
   budget to ₹2,00,000 and fewer pairs qualify as stock capacity binds.
5. **Inventory (3:30–4:15).** 1 out now, 2 critical, 2 watch. KES-FW-02's receipt on 16 Dec arrives after its shortage,
   so it is flagged late and to expedite. KES-FW-01: order 1,800 units (case pack 72). Open the SKU detail for the history,
   forecast, backtest WAPE and the method that was chosen.
6. **Ask GrowthOS (4:15–4:45).** Click "Did 20% discounts increase contribution or just volume?" and the answer matches the
   Discounts page exactly. Type "which kesari products burn money after ads on blinkit?" to show the brand and channel
   overrides. Type "tell me a joke" to show the polite rejection with suggestions.
7. **Monthly Reports (4:45–5:00).** Generate / Download the 3-page PDF and the 7-sheet workbook. In Excel, change the
   Pricing Lab discount and the results recalculate.

Filter demo (optional): Brand = Kesari Labs, Channel = Blinkit. Contribution drops to ₹10.3 K at a 2.2 % margin, and the
marketing card changes to Kesari Tea Tree Shampoo on Blinkit. Click Reset filters.

## Likely questions

- **Contribution vs net profit?** Contribution profit is after variable costs (COGS, channel fees, fulfillment, returns)
  and ads. Net profit would also subtract salaries, rent, tech, depreciation, interest and tax. Contribution is the right
  lens for SKU and channel decisions because those overheads don't move with one more unit.
- **Isn't the discount comparison confounded?** Yes, and the app says so. It matches each promotion day to the same SKU,
  channel and weekday at full price within ±28 days, which removes mix and weekday effects. It cannot remove seasonality
  inside the window, campaign timing, control reuse or the higher promo-day ad spend. It is an association, and the proper
  next step is a randomised holdout.
- **Forecast leakage?** Each backtest fold trains strictly before its origin. A test changes every future observation and
  shows that earlier forecasts are identical. Stock-out days are treated as missing, not as zero demand.
- **Stock pooling?** Inventory is one pool per SKU across channels. It is never joined to sales rows, and a test proves
  that a channel filter cannot change available stock.
- **How reliable is the AI?** It is not an LLM. A small TF-IDF + logistic-regression classifier routes the question to one
  of ten deterministic functions. Entities are matched against allowlists, and anything else is rejected. 20/20 held-out
  paraphrases route correctly. It cannot hallucinate numbers because it never generates them.
- **SQL grain?** One row per day × SKU × channel, including zero-sale rows (85,320 rows). Named SQL files use CTEs,
  DENSE_RANK and bound parameters only. A test recomputes a brand group in pandas and matches SQL to the paisa.
- **Excel formulas?** Sales Detail rows hold the formulas for net units, net revenue and contribution. SKU and Channel
  sheets roll them up with SUMIFS. The Pricing Lab has validated inputs. Cached values were checked with openpyxl, and a
  live Excel recalculation matched every checked cell with zero error cells.
- **Synthetic data?** Yes, generated from seed 42 with documented patterns (DATA_DICTIONARY.md). No real company data, fees or logos.
- **What would production need?** Real order, returns, settlement and ad feeds (marketplace reports, D2C platform, ad
  APIs), historical inventory snapshots, GST-inclusive pricing, a warehouse (e.g. Postgres or BigQuery), auth and
  row-level access, scheduled jobs, and randomised holdouts for promotion and ad experiments.
- **How was it built?** With an AI coding assistant (Claude Code) acting as implementer under a written brief. It made the
  design decisions in DECISIONS.md, wrote the code and tests, and used an independent Claude reviewer for the finance and
  release gates. Every figure in this script was produced by running the app.
