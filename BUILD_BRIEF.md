# GrowthOS | Autonomous build brief for Claude Code

You are the lead engineer responsible for delivering GrowthOS, a working browser-based decision tool for the Founder's Office of a fictional Indian personal-care group. Execute this entire brief in the current coding workspace. Start building immediately. Reading this file is the kickoff for every phase. Do not stop after a plan, a design, a code sample, the first passing test or a phase summary. Write the files, run the application, exercise the workflows, fix defects, package the result and provide evidence. Use English throughout the product, code documentation and handoff.

## 0. Operating agreement and delivery clock

Hard presentation deadline is Sunday, 13 December 2026 at 15:00 Asia/Kolkata (09:30 UTC). Target a tested handoff by 13:30 IST (08:00 UTC), leaving 90 minutes for contingencies. Use the actual clock in Asia/Kolkata at startup and each checkpoint. Finish as soon as ready. Never sleep until a milestone. This is one continuous assignment. No separate phase prompts will arrive.

- Work independently. I delegate routine choices about architecture, visual design, sample data, assumptions, statistical methods, fallbacks and bug fixes. Use the defaults below. Resolve ambiguity with a small reversible choice, document the reason and continue. Do not ask me to choose a stack, provide data, run tests, generate assets, supply API keys or approve phase transitions.
- Use a dedicated project folder or the provided project repository. Inspect existing files, instructions and available runtimes before editing. Preserve unrelated work. Use project-local dependencies and isolated test paths. Stay within granted permissions. Never circumvent an approval, change account settings, buy services, read unrelated secrets, publish publicly or overwrite an existing deployment. No live Mamaearth data, scraping, company logos or claims of affiliation. A workspace preview is sufficient. If an existing authorized private preview is available, use it and verify it. Do not assume that a localhost URL is accessible to me from a cloud runner.
- Default deliverable is a complete runnable web application with source, sample database or automatic seed, actual Excel and PDF files, test evidence, demo materials and a portable ZIP. Preserve deliverables via the environment's normal private file or connected task-branch handoff. A ZIP left on a temporary machine alone is insufficient. Do not merge, push to the default branch or create a public link.
- Keep a compact BUILD_STATE.md with start time, time left, working command, phase, files changed, last passing checks, decisions, known gaps and next exact action. Update after each gate and before context compaction. Save this brief as BUILD_BRIEF.md if it is not already a file. On continuation read both, inspect actual files and resume the first incomplete gate. Never regenerate a working project just because context changed.
- Use timeboxes as upper planning budgets, not waiting periods. Calculate B = positive minutes until 13:30 IST. If that target has passed, use remaining time until 15:00 minus 10 minutes. Allocate at most 5% to setup, 15% to data and finance, 20% to the initial website, 20% to analysis, 15% to assistant and exports, 15% to testing and polish and 10% to packaging. Front-load a clickable product. If a gate overruns, freeze optional work immediately. Check usage limits if visible. Minimize repeated tool output and keep the last working build intact.
- If less than 120 minutes remain, use one Streamlit app with six views, SQLite, pandas, native charts, XlsxWriter, ReportLab and the local assistant below. Skip alternate models, elaborate styling, remote integrations and deployment experiments. If less than 30 minutes remain, first secure a runnable seed, all six basic workflows and a checked sample report. Preserve useful output even if interrupted. If the deadline passes, accurately report lateness and complete the nearest usable handoff. Never fake completion.
- Repair a failed approach twice at most before switching to a simpler implementation. If a dependency is blocked, use installed equivalents. If no package installation works, use the Python standard library with SQLite, a local HTTP server and plain HTML/CSS/JS, and available export tools. Accurately label any reduced functionality. Do not introduce infrastructure just to satisfy an architectural preference.

### How to resolve questions with a reviewer

Claude remains the sole implementer. At the finance gate and the final release gate, seek a short independent critique if already supported. Use a preauthorized read-only Codex integration if available. Alternatively, if Codex CLI is already authenticated, permitted for this project and available without additional purchase or setup, verify local help and use the following pattern in a dedicated trusted project containing only this prototype. Do not send personal files, credentials, private business data or unrelated code. Limit each review to 120 seconds. Skip if fewer than 30 minutes remain.

    codex exec --ephemeral --sandbox read-only "Review only the GrowthOS project files named in REVIEW_REQUEST.md. Read that request first. Return up to five concrete defects with severity, evidence, smallest fix and a regression check. Do not edit files or use external services."

Write REVIEW_REQUEST.md yourself with the precise doubt, relevant file paths, candidate answers, business invariant, a tiny synthetic example and observed test output. For finance ask about grain, duplicated spend, rounding, discount comparisons and inventory leakage. For release ask about broken user paths, mismatched figures, unsupported claims and missing files. If feedback conflicts, reproduce the issue and settle it with the business definition and a test. Allow one concise follow-up for a genuine unresolved blocker. Record actual reviewer type, finding, decision and verification in docs/REVIEW.md. Never imply this is a conversation with an existing ChatGPT thread.

If unavailable, use a fresh read-only Claude reviewer if supported, otherwise perform a separate self-review pass against the fixtures below. Mark it honestly. Do not install another agent, wait for a reply, or let this optional step block delivery. The app's own assistant must work independently of this engineering review.

## 1. Definition of success

A founder opens GrowthOS and can answer each of these in under two clicks from the overview or a clearly named navigation entry.

1. What sold the most by net units, and what led by net revenue? Are they different?
2. Which SKU contributed the most rupees after variable costs and advertising? Which lost money?
3. Where does the same SKU earn the most per retained unit? Does that channel also lead in total contribution?
4. During 20% discount periods, did units and contribution move in opposite directions? What volume would break even?
5. What might run out before the next replenishment, and what quantity should operations consider ordering?
6. Where should the next marketing experiment go, what might it earn and what would make us stop?

Every major recommendation must answer five questions in plain English. What happened? What explains it arithmetically? What evidence supports it? What action should we test? What is the potential financial impact under stated assumptions? Distinguish observed simulated results, hypotheses and modeled outcomes. Include an owner, time horizon and measurable success criterion. Avoid unsupported causal language and never add overlapping opportunities into a single savings figure.

Use the visible name "GrowthOS" and subtitle "Profitability & inventory intelligence". Keep "Synthetic data · Independent portfolio demo" visible on every page and export. Use a fictional group with three invented brands. State in the README that the case is inspired by businesses like Mamaearth/Honasa and all figures are simulated. No statement about actual marketplace fees, margins or performance.

## 2. Foundation and first working build

Default to Python 3.11+ where available, Streamlit, SQLite via sqlite3, pandas, NumPy, Plotly, XlsxWriter, openpyxl for workbook checks, ReportLab and pytest. Prefer compatible installed versions. Record tested versions, pin runtime requirements and provide a reproducible setup. No separate frontend build, Docker requirement, hosted database, login wall or mandatory external API. Use a single analytics layer for UI, assistant, Excel, reports and tests.

Suggested layout, adapt only when useful:

    app.py
    growthos/
      config.py  db.py  seed.py  metrics.py  discounts.py
      inventory.py  actions.py  assistant.py  excel.py  reports.py
      views/  sql/
    data/  samples/  docs/  tests/  scripts/
    README.md  requirements.txt  requirements-dev.txt  BUILD_STATE.md

Separate pure calculations from rendering. Use type hints on public functions, named constants, small modules and readable SQL. Handle missing values explicitly. Log diagnostic details locally without credentials. Use parameter binding for values and allowlisted sort columns. Do not construct SQL from chat text. Cache by data version, as-of date and filter tuple. Make initialization idempotent and safe under reruns. Avoid stale caches after a reset.

Create a launch command that initializes missing data automatically and starts the site. Add a smoke check early. First render an overview with a real query, then extend the same build. Never spend the first half of the run designing a landing page.

**Gate 1** — Launch from the repository root, verify a query reaches the browser and record the command. Continue immediately.

## 3. Generate believable, reproducible data and reconcile it

Use fixed seed 42, Asia/Kolkata business dates and a fixed demo snapshot of 12 December 2026. Generate daily history from 1 January 2025 through the snapshot inclusive. Default the main analysis to 1–30 November 2026, the last complete month. Compare against October 2026 with clearly labeled period lengths and daily averages where relevant. For custom ranges use the immediately preceding equal-length period. Mark partial history or missing comparisons. Do not let the computer's current date silently shift the demo.

Create at least 24 SKUs across three fictional brands and four categories (face wash, shampoo, sunscreen, moisturiser), with distinct names, pack sizes, sensible synthetic MRP and landed unit costs. Include Amazon, Nykaa, Blinkit, D2C Website and Offline Retail. Use one row per calendar day × SKU × channel including zero-sale dates. Use separate pooled inventory per SKU. Never join a pooled quantity to transaction rows and sum it.

Recommended SQLite contract:

- products(sku PK, brand, category, product_name, pack_size, mrp_paise, unit_cost_paise, lead_days, case_pack)
- channels(channel_id PK, name UNIQUE, commission_bps, fulfillment_paise_per_shipped_unit)
- daily_sales(day, sku, channel_id, shipped_units, returned_units, discount_bps, gross_paise, discount_paise, refund_paise, cogs_paise, fee_paise, fulfillment_paise, return_cost_paise, ad_paise, promo_id nullable, available_flag, PRIMARY KEY(day,sku,channel_id))
- inventory_snapshot(as_of, sku, on_hand, reserved, PRIMARY KEY(as_of,sku)) and inbound(sku, eta, quantity, shipment_id PK). Use a snapshot at the close of the demo date. Optionally keep daily snapshots if fully reconciled.
- Add foreign keys, useful date and SKU indexes, constraints on quantities and rates, and a SQL view exposing derived metrics. Store generation metadata and seed version. Avoid committing a second inconsistent source of truth.

Model different base demand, weekend variation, summer sunscreen demand, winter moisturiser demand, trends, promotion windows, ad spend, return rates and per-channel economics. Use bounded random noise. Include full-price controls, repeated 10%, 20% and 30% promotions, both profitable and unprofitable promotions, a high-volume low-margin SKU, a lower-volume high-contribution SKU, a loss-making combination, zero-demand history, at least one urgent replenishment and one overstock case. Include a ₹299 face wash listed across all five channels. Tune generator inputs until the default period yields meaningful comparisons. Never hardcode winners into the UI. Document intentional simulation patterns. Treat stock-constrained days as censored where marked. Inventory snapshot may be generated separately from sales history if this simplification is documented.

### Financial contract

Use integer paise and basis points (100 bps = 1%). Apply an explicit consistent half-up rounding policy for money. Prices are modeled on a simplified tax-exclusive basis. Ignore corporate overhead, taxes and financing. Label the profit metric "Contribution profit" or "Contribution after ads", and explain why it differs from statutory net profit.

- Net units = shipped units − returned units. Returns are attributed to the original sale date, fully refunded at the discounted price and assumed resalable. Keep 0 ≤ returned ≤ shipped. Use the rounded discounted unit price consistently for refunds and billed sales.
- Gross sales = list price × shipped. Discount = gross − discounted billed amount. Net revenue = gross − discount − refunds. Do not subtract discounts twice.
- COGS = landed unit cost × net units. Channel fee = commission rate × net revenue. Fulfillment is incurred on shipped units. Return handling is incremental per return. Ads belong once to each day/SKU/channel, even with zero sales.
- Pre-ad contribution = net revenue − COGS − fees − fulfillment − return handling. Contribution profit = pre-ad contribution − ad spend.
- Margin = sum(contribution) / sum(net revenue). Contribution per unit = sum(contribution) / sum(net units). Realized discount rate = sum(discount) / sum(gross). Never average row percentages. Use N/A when the denominator is zero. Rank negative results correctly. For negative or zero comparison baselines show absolute change and a descriptive label instead of misleading growth percentages. Use percentage points for margin changes.
- Format INR in Indian grouping with full precision in downloads and tooltips. Permit compact lakh/crore labels on cards. Totals must reconcile to the paise before display rounding.

Write actual SQL files for brand performance, SKU ranks, same-SKU channel comparison, daily promotion results and demand history. Use grouped totals, joins, a CTE and a meaningful window function such as DENSE_RANK. Add a data dictionary with grain, units, formulas, assumptions and limitations.

**Gate 2** — Run integrity tests for uniqueness, dates, row count, foreign keys, returns, fees, nonnegative cost inputs, missing dates and reconciliation. Independently calculate one group in Python and compare with SQL. Run the finance review. Continue with the tested version.

## 4. Build the decision interface

Design a polished internal analytics product for a founder on a laptop. Open directly on Overview. Use a compact left navigation, warm off-white canvas, dark ink, restrained deep teal, amber for watch and red for critical. Use system fonts, clear spacing, consistent chart scales, visible keyboard focus and text alongside risk colors. No stock photography, decorative splash screen, gratuitous animation or blank placeholder components. Avoid brittle CSS tied to generated framework class names. Use useful chart titles that describe the metric and unit. Check 1366×768 and a narrow phone width if browser tooling permits. Stack controls on narrow screens. Tables may scroll within their own region.

Build six destinations named Overview, Product & Channel Profit, Discounts, Inventory, Ask GrowthOS and Monthly Reports. Put the marketing allocation analysis inside Product & Channel Profit and surface its best eligible test on Overview.

Provide date, brand, category, SKU and channel filters, a visible active-scope summary, reset and clear empty-state recovery. Keep compatible filter state across views. Reset invalid child selections when a parent changes. Inventory always uses the snapshot date and pooled all-channel demand for selected products. Reports use one explicit calendar month and all company data by default. Show these exceptions prominently. Never silently present an all-company result as a filtered result. Where useful provide filtered CSV downloads with clear column names.

### Overview

Show net revenue, contribution profit, contribution margin, net units and distinct urgent SKUs with comparison labels. Use a daily revenue/profit trend, a brand comparison and a ranked channel table. Follow with up to three computed decision cards, each with evidence, action, downside and a working drill-through preserving scope. Show both the highest-selling SKU and the highest-contribution SKU. A small "How we calculate this" panel must expose the revenue-to-contribution bridge. In a no-data state, do not reuse the last valid selection's cards.

### Product & Channel Profit

Create a searchable sortable SKU table containing brand, shipped, returns, net units, net revenue, discount, COGS, fees, logistics, ads, contribution, margin and contribution per net unit. Include a metric switch for net units, revenue, total contribution and per-unit performance. Expose sample size. A selected SKU opens a five-channel comparison with inactive channels labeled and a cost waterfall from gross sales to contribution. Provide a volume versus margin scatter or an equivalent readable quadrant table. Use weighted calculations and an explicit minimum-volume flag for small samples.

For interview illustration only, embed a separate tested example with list price ₹299, no returns or discount and COGS ₹120. Other variable costs including ads are ₹99 on Amazon, ₹134 on Blinkit and ₹79 on Nykaa. Expected unit contributions are ₹80, ₹45 and ₹100 respectively. Label this as an illustrative unit economics exercise. Keep it out of the seeded production totals and rankings.

### Marketing decision

Use a configurable incremental test budget, default ₹10,000 over 14 days. Identify candidates using positive contribution, sufficient sample (default 50 retained units in the selected period), positive spend and adequate pooled stock after baseline demand and the proposed experiment. Exclude zero-spend rows from spend ratios. Show reasons for exclusions. Compare at least two candidates when eligible. If none qualifies, recommend holding the budget.

Use historical pre-ad contribution divided by spend as a descriptive screening ratio only. For scenario planning estimate incremental retained units from an explicit, editable assumed cost per incremental retained unit. A possible starting assumption is 1.5 × historical spend per net unit, floored at ₹1. Clearly disclose that organic sales distort this proxy. Estimate added contribution = incremental retained units × historical pre-ad contribution per retained unit − incremental spend. Never deduct existing ads twice. Show break-even incremental units, downside/base/upside with acquisition cost at 1.25×, 1× and 0.75× the assumption, and available stock capacity. Round achievable units down and required units up. Reject a base case that oversells inventory or has no positive projected contribution. Recommend a controlled pilot with a holdout, a review date and a stop rule tied to measured incremental contribution. No claim of causal ROAS or guaranteed gain.

**Gate 3** — Exercise filter → ranking → SKU → channel → reset. Check that cards and tables reconcile, that channel selection cannot multiply inventory, and that a marketing recommendation changes with budget or clearly explains why it remains ineligible.

## 5. Discounts and inventory

### Discounts

Answer "When we offered 20% off, did we earn more or merely sell more?" Use exact discount tiers including a 0% baseline. Compare within the same SKU, channel and weekday. For each eligible promotion day use available full-price days within ±28 days, in the selected analysis window and no later than the snapshot. Exclude unavailable days and include genuine zero-sales days. Match each promotion day to the mean of its controls. Require at least two controls per treated day and at least five matched promotion days for a directional summary. If sparse, show counts and offer a visible wider date preset. Never silently pool unrelated SKUs or channels. Seed repeated events so the 20% comparison works on the default overview scope.

Display matched days, unique control days, unmatched days, average units/day, net revenue/day, contribution/day and margin under both conditions. Compare total observed promotion contribution against the sum of matched daily expectations. For matched baseline margin divide summed expected profit by summed expected revenue. Include a four-outcome label based on units and contribution deltas, plus neutral and insufficient-data states. Call the result an association. Mention seasonality, campaign timing, control reuse and ad spend as limitations.

Build a what-if panel for a selected SKU and channel. Let the user vary proposed discount from 0–40%, expected volume lift and incremental campaign cost. Use a transparent simplified no-returns scenario with one fixed baseline period, fee proportional to discounted price, COGS and fulfillment per unit and fixed period ads. Show assumptions separately from the historical analysis. Let c0 and c1 be pre-ad unit contribution before and after the proposed discount, Q0 be baseline units, A be unchanged fixed ads and E be extra campaign cost.

    Base profit = Q0 × c0 − A
    Scenario profit = floor(Q0 × (1 + lift)) × c1 − A − E
    Units to preserve base profit = ceil((Q0 × c0 + E) / c1)

For c1 ≤ 0 and a positive target show "No profitable volume solution". Hide undefined lift when Q0 = 0. Display required lift, expected profit delta and a recommendation. Use the same calculator in Excel and Python. Explain any spreadsheet rounding.

### Inventory

Predict physical demand from daily shipped units summed across channels by SKU. Returns do not reduce the immediate need to ship. Use a continuous calendar, distinguishing genuine zero demand from unavailable days. Treat unavailable dates as missing for estimation, with a documented past-only fallback. Show the forecast origin and whether it is a simulation. Only use data available by that origin.

Compare a trailing 28-day average with a weekday seasonal forecast using the previous four matching weekdays. Backtest on at least four nonoverlapping 14-day holdouts ending by the snapshot, training strictly before each origin. Use WAPE = sum(abs(actual − predicted)) / sum(actual) and MAE in units/day. Exclude unavailable actuals. When total actual is zero, show WAPE as N/A and use MAE. Select the lower-error method per SKU with a documented tie-break favoring the simpler baseline. Refit through the snapshot. Show validation scores, sample size, chosen method, next 7/14/30 days, expected next 14 versus prior 14 days and a short history plot. Do not claim measured out-of-sample accuracy for the future. If history is sparse, use an available-history mean and label low confidence.

Define available stock = max(0, on hand − reserved). Simulate daily depletion, receiving confirmed inbound at the start of its ETA day. Use the first day when projected closing stock reaches zero or demand cannot be filled as the estimated runout. Do not let a later delivery erase an earlier shortage. Mark current zero stock with positive demand as out now. With zero forecast and no observed recent sales show "No recent demand" and avoid division by zero. If no runout in the horizon show "Beyond 30 days". Show days of cover excluding inbound separately.

Use a 7-day review cycle and synthetic lead times of 3–14 days. Estimate safety stock as ceil(1.65 × recent daily demand standard deviation × sqrt(lead days)). Explain this is a heuristic. Reorder point = forecast lead-time demand + safety stock. Suggested order = positive shortfall against forecast over lead time + review cycle plus safety stock, after available stock and confirmed inbound due within that window, rounded up to a case pack. Flag late receipts and recommend expedite if the first shortage precedes normal replenishment. Show critical for runout by lead time, watch through lead time + 7, otherwise healthy, with a separate overstock flag above 60 days of cover. Show projected unfilled units × positive trailing per-shipped-unit pre-ad contribution as potential contribution at risk, clearly labeled as an estimate.

**Gate 4** — Test one sales-up/profit-down discount, one insufficient match, no demand, stock already zero, a receipt before shortage, one arriving too late, a case-pack rounding boundary and a forecast with all future observations changed. Earlier forecasts must stay identical.

## 6. Ask GrowthOS, Excel and reporting

### Ask GrowthOS

Make the assistant functional offline. Implement a local natural-language intent router using a small trained classifier if available (e.g. TF-IDF with logistic regression trained on authored question variations) or a transparent phrase/synonym matcher with entity extraction. Use deterministic functions for answers. If using only rules, label it "Guided analytics · Rule-based", never claim a trained AI model. Prefer the lightweight classifier if feasible. Include held-out paraphrase tests and an out-of-scope rejection threshold. A permitted preconfigured language model may paraphrase verified facts only if already available, with a short timeout and immediate local fallback. No new credentials or paid API dependency.

Support at minimum the following live questions and paraphrases. Make these clickable.

- Which product generated the highest contribution profit?
- Which SKU sold the most units? Which led by revenue?
- Compare the ₹299 face wash on Amazon, Nykaa and Blinkit.
- Why is the lowest-margin channel underperforming?
- Did 20% discounts increase contribution or just volume?
- Which products could run out in the next 14 days?
- Where should we test another ₹10,000 in marketing?
- How did November 2026 compare with October 2026?
- Which brand had the largest contribution decline?
- Which products are losing money after ads?

Resolve known names, categories, dates, discount percentages, budgets and channels against allowlisted entities. Honor global filters by default. Explicit question parameters override corresponding filters for that answer only and must be displayed. For ambiguous names show selectable choices, for unknown entities say no match, and for unsupported questions suggest valid questions. Never invent values or execute free-form SQL, Python or shell commands from chat. Return a concise conclusion, supporting figures, date and filter scope, recommended next step, caveat and expandable evidence table. Keep session history with a clear button. Invalidate or label old answers after filter changes. Test consistency with the source view for the same scope.

### Real Excel deliverable

Generate samples/GrowthOS_Nov_2026.xlsx and provide an in-app download. Include Read Me, Sales Detail, SKU Profit, Channel Profit, Discount Analysis, Inventory and Pricing Lab. Detail rows must match the stated month. Use Excel tables or filters, frozen headers, appropriate widths, INR and percent formats, conditional warnings and highlighted editable cells. Include actual linked SUMIFS or equivalent rollups, formulas for margin and contribution, and editable scenarios with validation for price, discount, commission, cost, volume, campaign spend and expected lift. Provide baseline, 10%, 20% and 30% cases and break-even units. Avoid circular formulas, external links, macros and errors. Use precomputed cached formula results where supported so previewers display correct values. Read the workbook back with openpyxl in formula and data-only modes. Verify representative formulas, cached totals and scenario results against Python. Recalculate with an available spreadsheet engine if present. Distinguish cached-value verification from live recalculation in the test log.

### Automatic monthly reporting

Create a reusable idempotent command such as python -m growthos.reports --month 2026-11 and a "Generate / Download" control. Automatically render the latest completed month on first startup if missing. On subsequent launches check for a new complete data month or changed data version. Support a batch command for all complete months. Provide an example monthly scheduler configuration in the README without modifying system schedules. Do not describe startup generation as an always-running cloud schedule.

Produce samples/GrowthOS_Nov_2026.pdf and an accessible in-app summary. Aim for two or three clean pages. Page 1 contains executive summary, period comparison, revenue-to-contribution bridge, best brand, leading SKU and channel. Page 2 covers discount findings, marketing experiment and three prioritized actions with owner, impact assumption, risk and success metric. Add an inventory page if needed. Never use December stock as if it were November closing stock. If historical snapshots are absent, label the snapshot as a separate dated current-risk appendix and keep it outside historical totals. Use embedded local fonts supporting ₹ or use INR. Include period, data status, generation date and page numbers. Test text extraction and check rendered pages for clipping where tools allow.

**Gate 5** — Generate both files from real functions. Verify downloads are nonempty and valid, compare report and workbook totals with the same SQL scope and test repeated generation. Confirm an offline assistant answer matches the dashboard.

## 7. Release tests and repair loop

Implement executable tests, not a checklist alone. Use a temporary database for fixtures. The following independent examples define required behavior.

| Case | Inputs | Expected |
|---|---|---|
| Returns and spend | ₹100 list, 10 shipped, 2 returned, 20% off, ₹30 unit cost, 10% fee, ₹5 fulfillment per shipment unit, ₹3 handling per returned unit, ₹50 ads | Gross ₹1,000, discount ₹200, refunds ₹160, net ₹640, COGS ₹240, fees ₹64, fulfillment ₹50, handling ₹6, pre-ad ₹280, contribution ₹230, margin 35.9375%, 8 retained, ₹28.75 each |
| Weighted margin | ₹100 contribution on ₹200 revenue and ₹0 on ₹800 | Combined 10% |
| Zero sales | No shipments, ₹50 spend | Contribution −₹50, margin and unit profit N/A |
| Discount hurdle | Q0 100, c0 ₹80, c1 ₹50, A ₹500, E ₹200, lift 30% | Base ₹7,500, scenario ₹5,800, delta −₹1,700, 164 units needed, 64% lift |
| Matched comparison | 5 promo days at 15 units and ₹450 daily contribution versus matched controls at 10 units and ₹500 daily | Units +50%, contribution −10%, total gap −₹250 |
| Marketing | Budget ₹10,000, assumed acquisition cost ₹80, pre-ad unit contribution ₹100, ample stock | 125 incremental units, ₹2,500 estimated gain, 100 units to break even |
| Inventory timing | 20 available, 5 daily demand, 7-day lead, no receipts, safety stock 0, review 7, case pack 12 | Runout on day 4, critical, raw shortfall 50, suggested 60 |
| Forecast score | Actual [10, 0, 20], prediction [8, 1, 17] | WAPE 20%, MAE 2 |

Also test the ₹299 illustration, duplicate joins, all returns, no prior period, negative margin, missing controls, filter resets, invalid dates, cumulative stock and unsupported assistant requests. Check that changing one fixture changes the displayed answer. No hardcoded dashboard outcomes or screenshots standing in for live UI.

Run pytest, then a framework smoke test (Streamlit AppTest if appropriate) and a browser walkthrough when available. Navigate all six pages, apply a multi-filter combination, change a scenario, check a chart, click an assistant question, generate a report, download both formats and reset. Check for exceptions, dead buttons, unreadable axes, currency glyph issues and clipped content. Capture real screenshots of overview, discount scenario and inventory if tooling allows. A successful HTTP response alone does not verify UI interactions. State explicitly which checks actually ran.

Run a clean-start rehearsal from an extracted copy of the final package in a temporary directory. Verify dependency instructions and first-run seed behavior, run the tests and open the default view. If installation cannot be repeated offline, use the tested existing environment and disclose that limitation. Record actual test count, command, runtime, observed results, failures and fixes in docs/QA.md. Conduct the final reviewer pass and rerun affected checks.

## 8. Delivery and interview readiness

Produce the following before ending the run.

1. Working source, schema, SQL queries, generator, tests and tested dependencies. Supply one simple launch script for macOS/Linux plus equivalent Windows instructions. Resolve paths relative to the project. Startup must not require manual CSV editing, database creation or API configuration.
2. README.md with a one-minute quick start, actual preview instructions, screenshot links where available, design choices, architecture diagram, data flow, formulas, synthetic assumptions, forecast evaluation, AI implementation and known limitations. Include safe reset and troubleshooting instructions.
3. docs/DECISIONS.md, docs/DATA_DICTIONARY.md, docs/REVIEW.md and docs/QA.md. Keep them concise and evidence-based.
4. docs/FOUNDER_MEMO.md, one page based on actual default results. Open with the most important decision. Give three ranked actions, each with numbers, assumptions, accountable function and a 14- or 30-day validation plan. Separate modeled upside from observed historical differences.
5. docs/DEMO.md with a 90-second interview pitch and a five-minute click-by-click demo using actual seeded winners, amounts, filter settings and one counterintuitive result. Include answers to likely questions about contribution versus net profit, discount confounding, forecast leakage, stock pooling, AI reliability, SQL grain, Excel formulas, synthetic data and what production adoption would require. Describe AI-assisted implementation honestly.
6. The working .xlsx and .pdf samples, plus a small inspectable CSV extract. Include the full deterministic generator even if a prebuilt database is excluded.
7. A portable GrowthOS.zip with a single top-level GrowthOS folder. Exclude secrets, .env files, virtual environments, caches, logs containing private paths, .git, nested archives and unnecessary binaries. Verify archive integrity and manifest. Preserve the archive outside its own source directory. If the only durable delivery channel is a connected task branch, ensure the project and samples are present there and provide a reproducible packaging command.

### Final response contract

Return a compact handoff in English. Lead with actual readiness and the verified private preview or accessible source location. Give the exact launch command, direct artifact paths, three actual business findings from the default month and the test summary. Name the assistant type, reviewer actually used, delivery time in IST and every material limitation. Mark each feature verified, partial or blocked based on evidence. Do not report deployment, independent review, live AI, successful tests or financial results that did not occur.

Start Phase 0 now. Continue through Phase 8 without requesting routine input.
