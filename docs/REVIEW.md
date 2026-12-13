# Independent review log

**Reviewer type:** Codex CLI was not installed on this machine, so no Codex review was run. Each gate instead used a
**fresh, read-only Claude subagent** (a general-purpose agent started with no prior conversation context, told not to
edit files or use the network). It read `REVIEW_REQUEST.md` and the named files only. This is an AI review, not a human audit.

## Gate 2: finance review (12 Dec 2026, ~19:05 IST)

Request: grain, duplicated spend, rounding, discount comparisons and inventory leakage (see REVIEW_REQUEST.md at that time).
Reviewer baseline: `pytest` 110 passed.

| # | Severity | Finding | Decision | Fix and verification |
|---|---|---|---|---|
| 1 | High | Marketing stock check used a 14-day total (available + all inbound − 14 × forecast), ignoring timing. The recommended pilot (NEE-MO-01 · Nykaa) was on a SKU projected to run out on day 8 with its receipt on day 12, and out-of-stock KES-FW-02 was "eligible". Inbound with ETA ≤ snapshot could double-count. | Accepted (reproduced). | `analytics.experiment_capacity`: the largest even 14-day extra demand with no shortage on any day; receipts on ETA days, ETA > snapshot only. Regression `test_review_regression_no_pilot_on_short_stock` and `test_experiment_capacity_respects_timing`. Recommendation changed to NEE-SS-01 · Nykaa. |
| 2 | Medium | The inventory cache key (data_version) ignored inbound ETA, lead_days, case_pack, availability and some cost columns, and the cached DataFrame was shared. | Accepted. | Key extended (day-weighted shipped sum, availability, inbound ETA × qty, lead/case pack, channel terms) and `table.copy()` returned. Regression `test_data_version_tracks_inventory_inputs`. |
| 3 | Low | `round()` (banker's rounding) on float in the marketing scenario and CPIU, against the half-up policy. | Accepted. | Exact `Fraction` arithmetic with half-up rounding. Regression `test_half_up_money_rounding_in_scenario` (−997, not −998). |
| 4 | Low | Brand contribution share > 100 % when brand signs are mixed. | Accepted. | Share computed on positive contribution only, NULL for loss-making brands. Regression `test_brand_share_never_exceeds_one`. |
| – | Edge | `status_for` said "Healthy" when available = 0, forecast = 0 but there were recent sales. | Accepted. | Now "Out now" whenever available = 0 and the SKU is not "No recent demand". |

Checked and confirmed fine by the reviewer: no join can duplicate rows (v_sales = 85,320 rows), existing ads are not
deducted twice, the fee is half-up on every row (0 mismatches), all ratios are Σ/Σ, the discount controls are correct,
backtests train strictly before origin, and a later receipt never erases an earlier shortage.

After the fixes: `pytest` 115 passed.


## Gate 7 — release review (12 Dec 2026, ~19:20 IST)

Reviewer: a new fresh read-only Claude subagent (no shared context). Scope: security, documentation honesty, packaging,
disclaimers, user-facing numbers. **No blockers.** The reviewer independently recomputed every headline figure in README,
FOUNDER_MEMO and DEMO from a temporary database and found them matching; 115/115 tests passed in its run.

| # | Severity | Finding | Decision | Fix and verification |
|---|---|---|---|---|
| 1 | High | `docs/QA.md` was missing from the provisional ZIP | Accepted (it was being written in parallel) | QA.md written with rehearsal evidence. Final ZIP contains it. |
| 2 | High | BUILD_STATE.md held a private absolute path, and the zipped copy was stale | Accepted | Relative path, updated state, repackaged. A ZIP scan for user names and `Users\` paths (including inside the xlsx XML) returns no hits. |
| 3 | Medium | Workbook disclaimer appeared only on "Read Me", and CSV exports had none | Accepted | Every sheet has a visible banner in row 1 and a print header/footer. Every CSV (downloads and samples) has a leading `disclaimer` column. New test `test_disclaimer_on_every_sheet_and_csv`. Live Excel recalculation re-run: all values match, 0 error cells. |
| 4 | Low | README overstated the seed time | Accepted | Now says "a few seconds". |
| 5 | Low | The "20/20 held-out" claim depends on the parametrised test, while the accuracy test only asserts ≥ 0.9 | Kept | The 20 parametrised tests each assert routing, so any regression fails the suite. |

Side effect the reviewer disclosed: its temporary-DB runs appended a few lines to the local `logs/growthos.log`. That folder is excluded from the package.
Checked fine: bound-parameter SQL only, no eval/exec/subprocess, injection strings rejected, HTML only from allowlisted values,
no secrets, PDF disclaimer on all pages, Mamaearth/Honasa "inspired by" statement, fees labelled invented.

After fixes: `pytest` **116 passed**.
