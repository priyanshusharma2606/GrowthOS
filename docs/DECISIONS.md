# Decisions

Small, reversible choices made autonomously, each with its reason.

| # | Decision | Reason |
|---|---|---|
| 1 | Streamlit + SQLite + pandas in one process, launched with `streamlit run app.py` | Fastest route to a clickable, testable product. No build step, no hosted services. |
| 2 | Project-local `.venv` on Python 3.14.2 (the only interpreter installed) | The brief asks for project-local dependencies. Versions are pinned in requirements*.txt. |
| 3 | Integer paise, half-up rounding once per row; aggregates are sums of rows | Totals reconcile exactly. Ratios are always Σ/Σ. |
| 4 | Added a `listings` table and a `return_handling_paise` column on channels | Distinguishes "not listed" from "no sales" and keeps return handling explicit. |
| 5 | A SKU-day counts as available if any listed channel was in stock; stock-outs are SKU-wide in the simulation | Pooled-stock demand is censored only when the SKU truly could not ship. |
| 6 | Discount matching uses net units, net revenue and **contribution after ads** | Answers "did we earn more". Higher promo-day ads are disclosed as a confounder. |
| 7 | The headline matched summary adds up days across SKU × channel pairs, but each day is matched only to its own pair's controls; per-pair results are shown separately | Gives a scope-level answer without pooling unrelated controls. |
| 8 | Forecast tie-break: weekday method only if it beats trailing by > 0.5 pp WAPE (or 0.05 u/day MAE) | Favours the simpler baseline, as the brief requires. |
| 9 | Marketing capacity = largest extra units shippable evenly over 14 days with no shortage on any day (receipts on ETA days) | Fix after the finance review. The earlier 14-day total ignored timing and approved a pilot on a SKU about to run out. |
| 10 | Assumed cost per incremental unit = 1.5 × historical spend per net unit (editable multiplier or fixed override), floored at ₹1; down/base/up = 1.25× / 1× / 0.75× | Brief default. Exact rational arithmetic with half-up rounding. |
| 11 | Decision cards are ranked by money at stake; at most 3 are shown and impacts are never summed | Avoids presenting overlapping opportunities as one total. |
| 12 | Full calendar month → compare with the previous calendar month, plus daily averages; any other range → preceding equal-length period | Oct (31 days) vs Nov (30 days) would mislead on totals alone. |
| 13 | Assistant = TF-IDF (word + char n-gram) + logistic regression with an out-of-scope class and a 0.30 threshold | Lightweight trained classifier, offline. Labelled honestly as not an LLM. |
| 14 | PDF uses Helvetica with an "INR" prefix; glyphs outside WinAnsi are mapped to ASCII | No dependency on font files, and clean text extraction. |
| 15 | Workbook stores cached formula results; Pricing Lab uses ROUND / INT / ROUNDUP to mirror Python | Previewers show values, and Excel's live recalculation matched (see QA). |
| 16 | Reports render into `output/`; `scripts/build_samples.py` copies November into `samples/` | Keeps committed samples stable while the CLI runs for any month. |
| 17 | Data-version cache key covers content sums, a day-weighted shipped sum, availability, inbound ETAs, lead times and case packs | Fix after the finance review, so caches never serve stale inventory plans. |
| 18 | Metric deltas use an ASCII minus sign | Streamlit infers arrow direction from the sign; a Unicode minus showed a green "up" arrow for a loss. |
| 19 | Disclaimer as a visible row-1 banner on every sheet + print header/footer; leading `disclaimer` column on every CSV | Release review: the disclaimer must travel with every export. |
| 20 | Bring-your-own-data via five CSV templates (rupees and %), validated row by row, loaded into an in-memory SQLite per browser session | Real product-level sales are private and cannot be looked up by company name; the company must supply them. In-memory per session keeps one visitor's data away from others on shared hosting. |
| 21 | Snapshot, history start, presets, discount tiers, categories, channels and assistant vocabulary come from the open dataset (`db.info`) instead of constants | The same analytics then serve the demo and any uploaded company unchanged; the demo still yields exactly the original figures. |
| 22 | Streamlit cache keys carry a per-session dataset id and are hashed (`dv_key`, not `_dv`) | A leading underscore makes Streamlit skip an argument when hashing; with uploads that would have let cached results cross sessions. |
| 23 | Uploaded money is derived with the demo generator's rules and checked by an export → import round trip | Proves the importer is exact: every table and KPI of the demo is reproduced. |
| 24 | Company-name entry builds a **modelled** dataset: public FY2025-26 totals for six listed companies, assumptions for everything below and for any other company | Product-level data is private, and scraping is ruled out; calibrating assumed products to public totals gives a useful, honest what-if, labelled as an estimate everywhere. |
| 25 | Every public figure carries a status (reported / calculated / sources differ / assumed), a note and a source link | Sources disagreed on several margins; the value used and the range are shown rather than hidden. |
| 26 | Model revenue = consumer net revenue − channel fees and trade margins; COGS and ads calibrated on that base; overheads implied as contribution − EBITDA | Makes the model comparable with reported revenue from operations without inventing salary or overhead lines. |
| 27 | Companies not built in are looked up through the Wikipedia (MediaWiki) API only | It is free, has no key and allows automated use, and its infobox gives revenue, profit and products for many Indian companies. Scraping finance sites is against their terms, and paid APIs are excluded. A strict name and India check avoids wrong matches (for example "boAt" was matching "Paper Boat"). |
| 28 | Product prices are always assumed from a keyword table; public brands are never mapped to products | Wikipedia does not say which brand sells which product, so a pairing would be an invented claim. |
