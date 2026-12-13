# QA log

Environment: Windows 11, Python 3.14.2, Streamlit 1.68.0, Chrome. Dates are 12 Dec 2026 (IST).
Everything below was actually run. Anything not verified is listed under "Not verified".

## Automated tests

`python -m pytest -q` → **178 passed** (about 65 s; 116 before the upload feature, 139 before company modelling, 164 before the Wikipedia lookup, 13 Dec 2026). Tests run offline (`GROWTHOS_OFFLINE=1`) on recorded wikitext.

| File | Covers |
|---|---|
| test_finance.py | Section 7 fixtures (100-unit 20 %-off example, bps rounding at .5 paise, zero-revenue N/A, negative-baseline labels, unlisted channel ≠ zero sales), per-row half-up, Σ/Σ ratios |
| test_data_integrity.py | determinism (seed 42 content hash), 85,320-row grain, no duplicate keys, returns ≤ shipped, constraints and FKs, SQL vs pandas reconciliation to the paisa, DENSE_RANK ties, bound parameters, data_version sensitivity, brand share ≤ 100 % |
| test_discounts.py | matched controls (same SKU, channel and weekday; ±28 days; inside the window), insufficient-data rules, outcome labels, what-if formulas, 50-unit minimum |
| test_inventory.py | no forecast leakage (future changes leave earlier forecasts unchanged), stock-out days excluded, case-pack rounding, receipt timing (a late receipt does not erase an earlier shortage), status rules, channel filter cannot change stock |
| test_marketing.py | CPIU, scenarios, exclusion reasons, half-up regression, `experiment_capacity` timing, no pilot on short stock |
| test_assistant.py | 20 held-out paraphrases (all route correctly), out-of-scope and injection strings rejected, allowlisted entities, answers equal dashboard functions |
| test_exports.py | disclaimer on every sheet and CSV, workbook sheets, formulas and cached values (openpyxl), PDF page count and text, CLI idempotence and invalid month exit code 2 |
| test_importer.py | templates, row-numbered validation errors (missing column, unknown SKU, returns > shipped, bad number/date, out-of-range %, duplicate SKU), duplicate rows summed, mixed discounts rejected, half-up money, size limit, exact demo round trip, a non-beauty company (snacks/drinks, 15 % tier, own channels) through every analysis, assistant vocabulary, reports and exports labelled with the company |
| test_modelled.py | all six listed profiles reproduce public revenue, gross margin and A&P; every reported figure has a source and status; name/brand lookup; unlisted company fully assumed and deterministic; reports labelled as modelled |
| test_app.py | Welcome gate (company name → model, no upload), every page on a modelled company, unlisted rebuild, (company name → demo), every page on uploaded data with the company badge and data-driven presets, 15 % tier radio, switch back to demo; Streamlit AppTest for all pages with no exceptions; filters, reset, invalid date range, empty state, what-if, budget change, assistant click, report generation |

## Browser checks (Chrome, 1280–1366 px wide, against `streamlit run app.py`)

- Overview: KPIs, charts, leaders, cards and drill-through. Brand = Kesari Labs + Channel = Blinkit changed every figure
  (₹4.65 L revenue, ₹10.3 K contribution, 2.2 %). The decision card "Open Product & Channel Profit →" kept the filters, and Reset restored "All".
- Product & Channel Profit: the SKU, cross-channel, quadrant, marketing and ₹299 tabs all render. The marketing pilot under the Kesari/Blinkit filter = Kesari Tea Tree Shampoo on Blinkit.
- Discounts: matched comparison and what-if (₹66,212 base, ₹40,631 scenario, 1,524 units, 74.2 %).
  **Bug found and fixed:** the scenario delta showed a green "up" arrow for −₹25,581 because Streamlit does not parse the
  Unicode minus sign. Deltas now use an ASCII "-" (also on Overview and Inventory). Re-checked: red down arrow.
- Inventory: 1 out now / 2 critical / 2 watch / 18 healthy / 1 no recent demand / 3 overstock. Table and detail render.
- Ask GrowthOS: an example button and the typed question "which kesari products burn money after ads on blinkit?" gave
  correct brand and channel overrides and matched figures (Cold Cream × Blinkit −₹20,196). "tell me a joke" → rejected with suggestions.
- Monthly Reports: Generate / refresh, then both downloads in the browser. The downloaded PDF has 3 pages and the downloaded
  XLSX has 7 sheets (checked with pypdf / openpyxl).
- Screenshots: docs/screenshots/overview.jpg, discount_scenario.jpg, inventory.jpg.

## Exports

- PDF: 3 pages, rendered to images with pypdfium2 and inspected (no overlaps or missing glyphs after fixes). Text extraction contains the headline figures.
- Excel live recalculation: `scripts/excel_recalc_check.ps1` opened a **copy** in Microsoft Excel 16 via COM and ran
  CalculateFull. Every checked cached value equalled the recalculated value (SKU total revenue 9,394,122.80; contribution
  2,586,558.39; channel totals; Pricing Lab c0 115.18, c1 66.14, base 66,212.5, scenario 40,631.18, units 1,137, needed 1,524). **0 error cells.**

## Clean-start rehearsal (from the ZIP)

1. Extracted `GrowthOS.zip` into an empty temp folder. It has one top-level `GrowthOS/` folder and no database or venv.
2. `py -3 -m venv .venv` and `pip install -r requirements.txt -r requirements-dev.txt` from PyPI: **55 s**.
3. `pytest -q`: **115 passed in 37 s**.
4. Deleted the test-created `data/` and `output/`, then ran `streamlit run app.py --server.port 8502`. Health was ok within
   about 4 s. The first page load generated `data/growthos.db` (12.4 MB, within about 12 s of launch) and the November PDF and XLSX.
   Overview showed figures identical to the development copy (₹93.94 L / ₹25.87 L / 27.5 % / 27,230 / 3).
   Total from extraction to a working Overview: under 3 minutes on this machine.

## Not verified

- Narrow phone width: a browser resize to 400 px did not take effect in the automation session, so the mobile layout was not checked visually.
- macOS/Linux: `run.sh` was written but not executed (Windows-only machine).
- LibreOffice recalculation (not installed). Excel recalculation was verified instead.
- Python versions other than 3.14.2.

## Bring-your-own-data browser check (13 Dec 2026)

Local app on port 8503, Chrome. Welcome screen asked for the company name → "Analyse my company's data" opened *Use your
data*. Uploaded five CSVs for an invented snacks company (4 SKUs, 2 brands, 2 channels, 150 days). Loaded summary:
11,140 units, net revenue ₹6,14,102. Overview showed the badge "Crunchy Foods Pvt Ltd · Uploaded data · Private to this
session", preset "April 2026 (last complete month)" and KPIs; Discounts offered only the 15 % tier; Inventory used the
30 May 2026 snapshot; Product & Channel Profit rendered; Monthly Reports generated an 8 KB PDF and 47 KB workbook kept in
session memory. Reloading the URL started a new session with no uploaded data, as intended.

## Company-model browser check (13 Dec 2026)

Local app on port 8504. Typing "Mamaearth" opened Company model for Honasa Consumer Ltd with the public-figures table
(status, notes, source links) and the reconciliation; Overview showed the "Modelled estimate from public data +
assumptions · Not actual company data" badge and the revenue-basis note. Typing "Sharma Snacks Pvt Ltd" detected the
food sector, labelled the model "assumptions only" and listed every figure as an assumption.

## Wikipedia lookup check (13 Dec 2026)

Live lookups from a script: HUL, Britannia, Nestlé India, Godrej Consumer, ITC, Tata Consumer, Marico, Asian Paints,
Nykaa, Patanjali and Haldiram's were all found with the correct revenue. "boAt", "Bikaji" and "Sharma Snacks" had no
matching article and fell back to assumptions. Models for HUL (₹69,400 cr) and ITC (₹89,913 cr) reproduce revenue to
within 0.01%. In the browser (port 8505), "Britannia" and "Haldiram's" opened the Company model page with the Wikipedia
figures and links, and Overview ran on the model.
