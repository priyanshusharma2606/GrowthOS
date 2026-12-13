# GrowthOS · Profitability & inventory intelligence

**Synthetic data · Independent portfolio demo.**
GrowthOS is a browser-based decision tool for the Founder's Office of *Saffron Lane Consumer Co.*, a **fictional** Indian
personal-care group with three invented brands (Aurelia Naturals, Kesari Labs, Neelam Botanica). The case is *inspired by*
digital-first personal-care businesses such as Mamaearth/Honasa, but **every figure is simulated**. Nothing here describes
any real company's fees, margins or performance. There are no logos, no scraped data and no claim of affiliation.

![Overview](docs/screenshots/overview.jpg)

## One-minute quick start

```bash
# macOS / Linux
./run.sh                      # creates .venv, installs requirements.txt, starts the app
# Windows
run.bat                       # same, using the py launcher
# or manually (any OS)
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip
python -m streamlit run app.py
```

Open **http://localhost:8501**. The first launch generates `data/growthos.db` (seed 42, a few seconds) and renders the
latest complete month's PDF and Excel files into `output/`. You don't need to edit CSVs, create a database or supply API keys.

Tests: `pip install -r requirements-dev.txt && python -m pytest -q` (139 tests, about 45 s).

## Use it for your own company

New visitors are asked for their **company name**, then choose the demo company or **Analyse my company's data**.
GrowthOS cannot fetch any company's sales: product-level sales, costs, fees and stock are private, so the company
supplies them. On the **Use your data** page:

1. Download the blank templates (or the demo data in the same format, as a worked example).
2. Fill five CSV files: `products.csv` (SKU, name, brand, any category, MRP, unit cost, lead time, case pack),
   `channels.csv` (your commission %, fulfilment and return cost per unit), `sales.csv` (one row per day × SKU × channel:
   units shipped and returned, discount %, ad spend, optional promotion name and in-stock flag), `inventory.csv`
   (stock on hand at the last sales date) and optional `inbound.csv` (open purchase orders). Money is in rupees.
3. Upload them (or one ZIP). Every row is checked; problems are listed by file and row number and nothing loads until
   they are fixed. Duplicate rows for the same day, SKU, channel and discount are added together.

Every page, the assistant, the PDF and the Excel pack then run on that data: dates, filters, discount tiers (any %),
categories, channels and example questions all come from the upload, and the badge reads
"*Company* · Uploaded data · Private to this session". Money is derived with the same rules as the demo
(selling price = MRP × (1 − discount), rounded half-up to the paisa once per row). Exporting the demo data to the
templates and importing it back reproduces every table and figure exactly (tested).

**Privacy.** Uploaded data lives in memory for that browser session only (a temporary file used while loading or
building a report is deleted straight away). It is never written to `data/`, never shared with other visitors and is
gone after *Switch back to demo data* or closing the tab. The public demo runs on shared free hosting, so for
confidential data run GrowthOS locally. Limit: 600,000 day × SKU × channel rows per upload.

## What it answers (each within two clicks of Overview)

| Question | Where |
|---|---|
| What sold most by net units vs net revenue? | Overview → "What sold most, and what earned most" |
| Which SKU earned the most after ads, and which lost money? | Overview leaders · Product & Channel Profit → SKU profitability |
| Where does the same SKU earn most per retained unit, and does that channel also lead in total? | Product & Channel Profit → Same SKU across channels |
| Did 20 % off move units and contribution in opposite directions? What volume breaks even? | Discounts (matched comparison + what-if) |
| What might run out before replenishment, and what should we order? | Inventory |
| Where should the next marketing test go, what might it earn and what would make us stop? | Overview card → Product & Channel Profit → Marketing test |

The destinations are **Overview, Product & Channel Profit, Discounts, Inventory, Ask GrowthOS, Monthly Reports and Use your data**.
Global filters (period, brand, category, SKU, channel) persist across pages. A changed parent filter drops any invalid
child selection. Exceptions are stated on the page itself: Inventory always uses the 12 Dec 2026 snapshot with pooled
all-channel demand, and Reports always cover one calendar month of all company data.

Screenshots: [Overview](docs/screenshots/overview.jpg) · [Discount scenario](docs/screenshots/discount_scenario.jpg) · [Inventory](docs/screenshots/inventory.jpg)

## Architecture

```
            ┌──────────────── growthos/seed.py (seed 42) ───────────────┐
            │ products · channels · listings · promotions · daily_sales │
            │ inventory_snapshot · inbound · meta                        │
            └──────────────────────────┬────────────────────────────────┘
                                       ▼
                    SQLite data/growthos.db  (+ view v_sales, sql/*.sql)
                                       ▼
   growthos/db.py ── Scope, bound parameters, data_version cache key
                                       ▼
   ┌──────────── single analytics layer (pure Python) ─────────────┐
   │ metrics.py   discounts.py   inventory.py   actions.py          │
   │ analytics.py (period summary, leaders, cards, marketing, plan) │
   └───────┬──────────────┬───────────────┬────────────────┬───────┘
           ▼              ▼               ▼                ▼
   views/*.py (UI)   assistant.py    excel.py (XLSX)   reports.py (PDF + CLI)
```

Data flow: the generator writes integer-paise rows at day × SKU × channel grain. Named SQL files (`brand_performance`,
`sku_ranks` with DENSE_RANK, `channel_comparison`, `promo_daily`, `demand_history`, `scoped_rows`) take bound parameters
only (`:start`, `:end`, and JSON arrays for SKUs and channels). The UI, assistant, workbook, PDF and tests all call the
same functions, and Streamlit caches are keyed by `(data_version, scope)` so a reset never serves stale numbers.

## Formulas (financial contract)

- Money is stored as **integer paise** and rates as **basis points**. Rounding is half-up, once per row.
- Net units = shipped − returned. Returns are refunded at the rounded discounted price and attributed to the sale date.
- Gross = list × shipped. Discount = gross − billed. **Net revenue = gross − discount − refunds.**
- COGS = landed cost × net units. Fee = commission × net revenue. Fulfillment is charged per shipped unit and return handling per return.
- **Pre-ad contribution** = net revenue − COGS − fees − fulfillment − return handling. **Contribution profit** = pre-ad − ads.
- Margin = Σcontribution ÷ Σnet revenue (weighted, never an average of row percentages). N/A when the denominator is 0.
- Comparisons use the previous calendar month for full months and otherwise the preceding equal-length period. They show
  daily averages when lengths differ. When the baseline is zero or negative, the change is shown as an absolute amount with a label.
- Contribution profit is **not** statutory net profit. It excludes overheads, salaries, tax, depreciation and financing.

## Synthetic assumptions (documented in [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md))

- 24 SKUs × 5 channels × 711 days (1 Jan 2025 – 12 Dec 2026), which gives 85,320 rows including zero-sale and unlisted rows.
- Seasonality: sunscreen peaks in summer and moisturiser in winter. Brand trends differ. Promotions recur at 10, 20 and 30 % off, and ad spend rises during them.
- Designed cases: a ₹299 face wash on all five channels, a high-volume low-margin SKU, a lower-volume high-contribution SKU,
  loss-making SKU × channel pairs, a phased-out SKU with zero demand, a new launch with sparse history, stock-outs, an
  out-of-stock SKU, urgent replenishment, a late inbound shipment and overstock.
- The inventory snapshot was generated separately from sales history (designed days of cover), as the brief allows.

## Forecast evaluation

Demand is the pooled number of shipped units per SKU per day. Stock-out days count as missing data, not as zero demand.
Two methods are compared: a trailing 28-day average and a weekday-seasonal method (the mean of the previous four
same-weekday days). Each SKU is backtested on four non-overlapping 14-day holdouts ending at the snapshot, and each fold
trains strictly before its origin. Scores are WAPE and MAE. The weekday method is chosen only if its WAPE is more than
0.5 pp lower (the tie-break favours the simpler method). The chosen method is then refit through the snapshot. These scores
describe past validation, not future accuracy. SKUs with sparse history fall back to their available-history mean and are
labelled low confidence.

## AI implementation (Ask GrowthOS)

Ask GrowthOS works fully offline. It is **a local TF-IDF (word and character n-gram) + logistic-regression intent
classifier** trained on authored question variations. It has an out-of-scope class and a 0.30 probability rejection
threshold, and is checked by held-out paraphrase tests (20/20 held-out paraphrases route correctly). Entities such as
products, ₹ prices, brands, categories, channels, discount tiers, budgets, months and horizons are resolved against
allowlists. Every number comes from the same deterministic analytics functions. Nothing typed in chat is executed as SQL,
Python or shell. It does **not** use an LLM. If scikit-learn is missing, it falls back to a keyword matcher labelled
"Guided analytics · Rule-based".

## Monthly reporting

```bash
python -m growthos.reports --month 2026-11          # idempotent: skips if files exist and data are unchanged
python -m growthos.reports --all                    # every complete month
python -m growthos.reports --latest --force         # regenerate latest complete month
```

On startup the app renders the latest complete month if it is missing or the data version has changed. This is a startup
check, **not** an always-running scheduler. An example monthly schedule that is *not* installed by this project:

```cron
# crontab -e  (05:00 on the 1st of every month)
0 5 1 * *  cd /path/to/GrowthOS && .venv/bin/python -m growthos.reports --latest >> logs/reports.log 2>&1
```
Windows equivalent: `schtasks /Create /SC MONTHLY /D 1 /ST 05:00 /TN GrowthOSReports /TR "C:\path\GrowthOS\.venv\Scripts\python.exe -m growthos.reports --latest"`.

**All final results in one place: [results/](results/)** · Samples: [samples/GrowthOS_Nov_2026.pdf](samples/GrowthOS_Nov_2026.pdf) · [samples/GrowthOS_Nov_2026.xlsx](samples/GrowthOS_Nov_2026.xlsx) ·
[CSV extract](samples/GrowthOS_Nov_2026_AUR-FW-01_extract.csv) · [SKU summary CSV](samples/GrowthOS_Nov_2026_sku_summary.csv)

## Safe reset and troubleshooting

- **Reset data:** `python scripts/reset_data.py` deletes only `data/growthos.db` and `output/`, then regenerates them. Restart the app afterwards.
- **Rebuild samples:** `python scripts/build_samples.py`.
- **Port in use:** `python -m streamlit run app.py --server.port 8502`.
- **"Python was not found" on Windows:** use the `py` launcher (`py -3 -m venv .venv`) as `run.bat` does.
- **Blank page or stale numbers after a reset:** restart the Streamlit process so cached resources reload.
- **Excel live recalculation (Windows + Excel only):** `powershell -File scripts/excel_recalc_check.ps1 <copy-of-xlsx>`.
- Diagnostic logs are written to `logs/growthos.log`. They contain no credentials.

## Known limitations

- The demo data are simulated and its fees are invented. Uploaded data is used as given (not audited), and a missing
  sales row is read as zero sales while in stock. Discount results are associations, not causal effects, and the marketing
  proxy (cost per incremental unit) is biased by organic sales.
- No historical inventory snapshots exist, so inventory is a current-risk view only, separate from historical periods.
- Prices are tax-exclusive with constant list prices, and returns are assumed resalable.
- The workbook uses Indian digit grouping up to ₹99,99,999.99. Larger values use standard grouping.
- The PDF uses the "INR" prefix with Helvetica so that no font file has to be embedded.
- Tested on Windows 11 with Python 3.14.2. Python 3.11+ is expected to work, but only 3.14 was exercised here.

More: [DECISIONS](docs/DECISIONS.md) · [DATA_DICTIONARY](docs/DATA_DICTIONARY.md) · [QA](docs/QA.md) · [REVIEW](docs/REVIEW.md) ·
[FOUNDER_MEMO](docs/FOUNDER_MEMO.md) · [DEMO](docs/DEMO.md)
