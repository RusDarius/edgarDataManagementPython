# Patch 0006: data integrity (field substitutes, split / spike guard, data health, field discovery), field mining, store backfill and side panels, outside flow, basket lab

| | |
|---|---|
| Date | 2026-12-14 |
| Commit | (pending; base `1d82b4c`) |
| Change set | Working tree vs HEAD at the scan: 46 files, +6,036 / -130 (19 added, 27 modified, none deleted). With the review fixes, this note, the README row, the 14 Dec research write-up and the regenerated files: 49 files, 0 findings (`logs/patch_notes/20261214_1059_working-tree-vs-head/inventory.md`) |
| Scan | `logs/patch_notes/20261214_1043_working-tree-vs-head/inventory.md` (0 findings) |
| Tests | 1082 passed, 8 skipped, without the two baseline B6 files (1052 at patch 0005: 30 more, in 6 new and 3 changed test files) |

## Summary

- **Dead TradingView fields come back through live stand-ins.** The prediction scorer, the edge safety lens and the catalyst outlook now read `cash_ratio`, `debt_to_assets`, the dividend yield, forward P/E and the ex-dividend date through live substitutes. The focused export now asks for those fields, plus five debt and cash-quality fields, so they are collected daily from 13 Dec.
- **The store guards bad prices better and grows without rebuilds.**
  - A second split rule and a one-day bad-close flag keep labels from crossing a split or starting on a bad close.
  - A field added to `panel_store.json` is backfilled from each day's own run (about 2 minutes, no rebuild).
  - A side panel (`multiples`) brings the discount path from 10.5 minutes to 13 seconds.
- **The data is watched.** `data-health` (an opt-in refresh step) compares every run's fields with their own past. `field-discovery` compares TradingView's own field list with a probe of real names. Its `--augment` added 273 stock and 190 ETF fields to the catalog CSVs.
- **Edge search tools.**
  - `field-mining` tests every numeric column against the store's labels.
  - `basket-lab` tests named and mined baskets on the US $500M+ floor, industry-neutral and with a month-by-month walk-forward.
  - `outside-flow` keeps SEC filings, insider trades, FINRA short volume and TradingView headlines per store name and day. `main.py` runs it daily.
- **Numbers that change what you read.**
  - Edge safety tiers: 531 names change tier, and "Safer" goes from 57 to 31.
  - 36 of the 28-day labels on 7 names go empty or change.
  - Prediction ranks barely move: rank correlation 0.994 or more.
- **Research result** (`findings_log.md`, 13 Dec): mined baskets failed the walk-forward (−16% a year at 28 days, long side). What held was cash-backed quality and funded buybacks on the long side, and late filers, the accrual trap, small-company offerings and new 13Ds on the short side.

## What changed for the operator

### Dead fields read through substitutes (decisions (a), (b))

- **Question.** A TradingView field went empty (`cash_ratio`, `debt_to_assets`, `price_earnings_forward_fy`, `dividend_yield_recent`, `ex_dividend_date_upcoming`). Which scores quietly lost an input, and what stands in for it?
- **How.** `config/generic_utils/field_substitutes.json` maps each dead field to live stand-ins (`generic_utils/field_substitutes.py`: `chain`, `substitute_columns`, `fill_rows`, `coalesce_sql`). The original is read first, so a revived field wins again. A pair goes in only after a unit check on a day both were filled.
- **Where it applies.**
  - The move-prediction scan requests the substitutes of the fields it asks for, and `_enrich_with_peer_metrics` fills every scoring path.
  - The edge safety lens reads `cash_ratio` through its substitute and computes `short_term_cash_coverage` and `shareholder_yield` the way the prediction scorer does.
  - The catalyst outlook reads `COALESCE(original, substitutes)`.
  - The focused export adds `dividend_ex_date_upcoming` and `price_earnings_fwd`, and requests every substitute of a requested field.
- **Effect.**
  - Prediction ranks on the 11 Dec run: rank correlation 0.994–0.9999 per horizon, top-50 overlap 46–50.
  - Edge safety, same day, 4,707 names: three indicators go from 0 names to 1,130 / 3,004 / 3,514. `indicator_pass_count` now reaches 11 of 11. 531 names change tier (128 up, 403 down), and "Safer" goes from 57 to 31 (R4).

### Split and spike guard (decision (c))

- `panel_store.json` `split_guard` gains a second split rule. `split_rule` = `mcap` flags a split when the market cap is flat on the day and 3 files later, i.e. a split reported as a price move. It also gains `spike_flag`: the cap is flat and the next closes come back. Labels never cross a split, never start on a spike close, and skip it as a target. Switch: `split_guard.mcap_rule`.
- **Effect on the store:**
  - 3 new splits: NYSE:CDLR, NASDAQ:SVRE, and NYSE:DOCS on 7 Aug (borderline).
  - 4 spikes: NASDAQ:REPL, NASDAQ:PHOE, AMEX:EGG, NASDAQ:NMRA.
  - Labels changed: 8 at 1 day, 16 at 7 days, 36 at 28 days, on 7 names.
  - The old rule's 34 splits are unchanged.

### Data health (decision (d); `tv_scan_cli.py data-health`, opt-in refresh step)

- **Question.** Is any raw field we rely on dead, shifted in fill or scale, or carrying text in a number column? Are the store's labels whole?
- **Run.**
  - `data-health --line` checks on demand.
  - `run_daily_refresh.py --with data_health` adds the step, which runs `--if-due`: it does work only when a full-catalog run arrived or 7 days passed.
  - The refresh has a generic `on_demand` step flag with `--with NAMES`.
- **Writes.**
  - History: `logs/tradingview_analysis/data_health/field_history.duckdb`, kept incrementally.
  - Run folders: `data_health/runs/<stamp>/` (12 kept).
  - Flags: NEVER_FILLED / WENT_DEAD / FILL_SHIFT / NEW_FIELD / TEXT_IN_NUMBERS / SCALE_SHIFT / UNIVERSE, with who reads each dead field.
- **Cost.** 36 s → 1.8 s with nothing new (an unchanged day file is not reopened).

### Field discovery (`tv_scan_cli.py field-discovery [--augment]`)

- **Question.** Which scanner fields exist, which return data, and on which kind of company?
- **How.** It compares TradingView's `metainfo` list (america + global) with a probe of about 330 large names per US industry, sector abroad and ETF focus (about 30 s), and with the newest full-catalog run. Each field gets a status: LIVE / NEW_LIVE / NEW_EMPTY / RARE / SESSION / OTHER_KIND / WENT_DEAD / DEAD / UNLISTED_LIVE / GONE. It also re-checks every substitute pair and diffs the list against the previous run.
- `--augment` appends NEW_LIVE fields to `savedData/trading_view_stock_fields.csv` / `trading_view_etf_fields.csv` after a dated backup and removes nothing. On 13 Dec: stock 3,515 → 3,788, ETF 2,936 → 3,126.
- **Limits.** A listed field can be empty everywhere. A small-name-only field can miss the probe (the full-run history separates RARE from WENT_DEAD). Intraday fields read best on a weekday in the cash session.

### Field mining (`tv_scan_cli.py field-mining [--catalog focused|full]`)

- **Question.** Which raw all-fields columns, and the slow columns' changes over 5 files, led later returns?
- **How.**
  - It ranks per day and measures IC and industry-neutral IC with a Newey-West t, on a purged discovery / holdout split with BH q.
  - CONFIRMED needs 3+ independent holdout windows, so 28-day reads stop at REPLICATED on today's store.
  - It reports same-sign months, tail lifts, `tilt` and novelty against the store.
  - `promote` lists CONFIRMED novel features, which are candidates for `panel_store.json` and never added by the tool.
- **Writes.** `logs/tradingview_analysis/field_mining/<stamp>_<catalog>/`.

### Panel store: backfill, side panels, new fields (decisions (e), (f), (g))

- **Backfill.** `backfill_log` records which (table, column) is filled. A field or side panel added to the recipe is filled on the next `panel-store` from each logged day's own run (an UPDATE per day). Missing files are reported. A changed side-panel floor refills that panel. The CLI prints `backfilled panel=... side=... days=... missing_files=...`.
- **Side panels.**
  - `multiples` holds every market's stocks / DRs at $500M+: close, mcap, P/E, EV/revenue, EV/EBITDA, P/B, quarterly P/B and EV/FCF.
  - 1.77M rows, 13,470 symbols.
- **New fields and features** on all 174 days:
  - accruals and quality: `sloan`, `bb_yield`, `piotroski`, `gm`, `fcf_g`, `float_pct`;
  - debt and cash quality: `int_rate`, `debt_g`, `fa_turn`, `fcf_g_fy`, `sloan_fy`.
  - The debt and cash-quality fields have history from 29 Mar to 1 Sep (full-catalog days), then daily from 13 Dec.
  - The signal lab picks the new fields up automatically. The alpha model's explicit feature list is unchanged.
- **Cost.** Backfill of 11 fields plus the side panel over 174 days: 1 min 38 s; the floor-change refill: 32 s.

### Discount path from the store (decision (e))

- `run_discount_path.py` reads `multiples` from the store, plus any day file newer than the store. `--from-files` keeps the old walk, and the store is also bypassed when it is missing. The note line ends with `source=store|store + N newer day files|files (no store multiples)`.
- **Changed default:** 10.5 min → 12–13 s.
- **Check against the 12 Dec file walk:**
  - 3,117 of 3,127 names are identical, and so is the reading list (778 / 778).
  - Every path label but one is identical.
  - The 10 that differ are recent listings whose first days were under $500M or had no market cap (NASDAQ:AGLT, NYSE:MSGR, ...) (R8).

### Lane book: quality lanes (decision (f))

- `day_fields` adds one reading per store day for use in any lane. The first is `story_gap_1m`: the cash burners' median month return minus the cash makers'.
- New lanes:
  - `quality_cash`: low accruals, FCF growing, gross margin 30%+, and buybacks or F-score 7+;
  - `quality_cash_punish`: the same, but only on days when `story_gap_1m` < 0;
  - the avoid lane `accrual_trap`: top accrual fifth and burning cash.
- **Measured** on the $2B floor:
  - `quality_cash`: +1.89% per 28 days over the median name, block t 3.7, halves +1.81 / +1.95.
  - The switch to `quality_cash_punish` did not help (+1.77% vs +2.16% on the other days), so it is kept only for its visible record.
  - `accrual_trap`: −2.19%, with a 28.9% chance of a −10% move against a base of 16.6%.

### Outside flow (`tv_scan_cli.py outside-flow [--form4] [--sources ...] [--refetch ...]`; `main.py`; refresh `--with outside_flow`)

- **Question.** What happened to a name outside TradingView's fields: filings, insider buying or selling, short-sale pressure, headlines?
- **Sources:**
  - **SEC EDGAR full index** (one file per quarter, from Oct 2025). Counts per form family: 8-K, 8-K/A, Form 4 / 144 / 3, new 13D vs amendments, 13G, registrations, takedowns (424B2 excluded), late filings, M&A, proxy contests, issuer tenders, delistings.
  - **Insider trades:** the SEC insider data sets (Q4 2025 onward), then the Form 4 documents since the newest set (resumable). Each trade carries the owner role and the 10b5-1 flag.
  - **FINRA** daily short-sale volume (from 2 Jan 2026).
  - **TradingView US stock headlines,** forward only. The feed keeps about a day and a half, so a missed day is a gap.
- **Writes.** `logs/tradingview_analysis/outside_flow/outside_flow.duckdb` (about 150 MB). Its `features` table holds, per store (as_of, symbol):
  - window counts;
  - insider dollars in bp of market cap, with 10b5-1 sales kept apart;
  - the short-volume share and its z against the name's prior 60 days;
  - headline count and word tone.
- **Point in time:** a filing counts from the day after it was filed. A window the data does not cover is NULL, not zero.
- **Run and cost.**
  - Daily from `main.py` after the focused export (`run_outside_flow_update`): about 13 s plus that day's Form 4s.
  - Optional refresh step after the store (`--with outside_flow`).
  - First load: 33 s (SEC), 2 min 20 s (FINRA), and 2 h 13 min once for 25,603 Form 4 documents (Oct – 11 Dec).
- **Privacy:** a generic user agent from the recipe, no personal details. The repo's older `USER_AGENT` constant is not used.

### Basket lab (`tv_scan_cli.py basket-lab [--horizons] [--floor] [--no-mine]`; skill `signal-lab`, paste BASKET LAB)

- **Question.** Which groupings of stocks led later returns, by how much against the market and against their own industry, and is that past a 15% a year hurdle out of sample?
- **How.**
  - Equal-weight baskets on the US $500M+ store floor (every second file, labels clipped −90 to +300).
  - Named baskets: S&P 500 / 400 / 600-like eligibility, cap-line crossers, top-1000 / next-2000, factor screens and outside-flow events.
  - Mined baskets: every leg, pair and beam triple, judged on a purged holdout with BH q and `lift`, with near-copies folded.
  - `high` needs the hurdle in full, half of it in the holdout and half of it industry-neutral.
  - `walkforward` re-runs the picking month by month on what was known then; read it before any mined basket.
  - `live` lists today's names in each basket.
- **Writes.** `logs/tradingview_analysis/basket_lab/<stamp>/`: `basket_lab.duckdb` (`named`, `mined`, `months`, `walkforward`, `live`, `legs`), `highlights.log`, `named.csv`, `mined_high.csv`, `live.csv`.
- **Cost.** About 7.5 minutes for four horizons; `--no-mine` about 100 s.
- **Reference run:** `basket_lab/20261213_2043`, with the full outside data.

## Feature changes

| feature | change | parts | what a user of it must know |
|---|---|---|---|
| `field_substitutes` | added | recipe A, module A, tests A | Dead fields are read through live stand-ins, original first; a new pair needs a unit check on a day both were filled |
| `data_health` | added | recipe A, module A, tests A, cli data-health, refresh step (on demand) | Opt-in: `--with data_health`; read-only, a dead field's replacement is the operator's decision |
| `field_discovery` | added | recipe A, module A, tests A, cli field-discovery | `--augment` appends to the catalog CSVs after a backup and never removes |
| `field_mining` | added | recipe A, module A, tests A, cli field-mining | In-sample on one store; `promote` rows are candidates, never added by the tool |
| `outside_flow` | added | recipe A, module A, tests A, cli outside-flow, `main.py`, refresh step (on demand) | Runs daily from `main.py`; headlines are forward only, so a missed day is a gap |
| `basket_lab` | added | recipe A, module A, tests A, cli basket-lab | Read `walkforward` before any mined basket; baskets are candidates for the Daily's one budget, never a second one |
| `panel_store` | updated | recipe M, module M | New fields backfill on the next update; `multiples` side panel; `split_rule` = `mcap` and `spike_flag` change a few labels (above) |
| `run_discount_path` | updated | module M, tests M | **Changed default:** reads the store's `multiples`; `--from-files` for the old walk |
| `lane_book` | updated | recipe M, module M | `day_fields`; lanes `quality_cash`, `quality_cash_punish`, `accrual_trap` |
| `catalyst_outlook` | updated | module M | Ex-dividend events read through the substitute date field |
| edge safety lens (`safety_highlights.py`) | updated | module M | **Tiers change:** three indicators now filled; "Safer" 57 → 31 on 11 Dec (R4) |
| move-prediction scan / focused export | updated | module M | Requests substitutes; focused list 253 → 260 columns, still one request |
| `run_daily_refresh` | updated | recipe M, module M | Generic `on_demand` producer flag and `--with NAMES` |
| `tv_scan_cli` | updated | module M | Subcommands `data-health`, `field-discovery`, `field-mining`, `outside-flow`, `basket-lab`; `panel-store` prints the backfill line |

Nothing was renamed, moved out of the default flow, deprecated or removed. `lifecycle.json` is unchanged.

## Technical changes

| area | added | modified | deleted | lines |
|---|---|---|---|---|
| generic_utils | 6 | 3 | 0 | +3,744 / -50 |
| tests | 6 | 3 | 0 | +1,002 / -0 |
| recipes | 6 | 3 | 0 | +379 / -5 |
| documentation | 1 | 2 | 0 | +367 / -0 |
| CLI (tv_scan_cli) | 0 | 1 | 0 | +165 / -0 |
| runners | 0 | 2 | 0 | +103 / -27 |
| prompts | 0 | 2 | 0 | +115 / -0 |
| patch notes | 0 | 4 | 0 | +36 / -28 |
| edge_research_tools | 0 | 1 | 0 | +36 / -15 |
| data_analysis_scripts | 0 | 2 | 0 | +35 / -2 |
| main.py | 0 | 1 | 0 | +24 / -0 |
| skills | 0 | 1 | 0 | +14 / -1 |
| CLAUDE.md | 0 | 1 | 0 | +9 / -2 |
| data_loaders | 0 | 1 | 0 | +7 / -0 |

(At the scan, before the review fixes.)

- **generic_utils.**
  - New modules:
    - `field_substitutes` (117 lines);
    - `data_health` (585);
    - `field_discovery` (518);
    - `field_mining` (856; `bh_qvalues`, `p_from_t`, `status_of` and `holdout_split` are reused by `basket_lab`);
    - `outside_flow` (709; bulk inserts through a registered DataFrame because DuckDB's `executemany` is row by row);
    - `basket_lab` (about 745).
  - `panel_store`:
    - new `side_panels`, `side_floor_key`, `mark_filled`, `_select_list`, `_floor_rows_sql`, `_fill_side`, `backfill`;
    - `ensure_schema` returns the pending columns;
    - `ingest_day_file` was refactored onto the helpers;
    - `build_series` / `build_labels` carry the split / spike guard.
  - `lane_book.build_frame` adds the recipe's `day_fields`.
  - `catalyst_outlook.catalyst_rows` reads through `coalesce_sql`.
- **Recipes.**
  - New: `field_substitutes.json`, `data_health.json`, `field_discovery.json`, `field_mining.json`, `outside_flow.json`, `basket_lab.json`.
  - `panel_store.json`: `fields` / `features` + 11, `side_panels`, `split_guard.mcap_rule`.
  - `lane_book.json`: `day_fields`, `defs`, 3 lanes.
  - `daily_refresh.json`: producers `data_health`, `outside_flow` with `on_demand`.
- **Runners.**
  - `run_discount_path.py`: `_store_history`, `_walk_files`, `_history_span(source=)`, `--from-files`.
  - `run_daily_refresh.py`: `select_steps`, `--with`.
  - `main.py`: `run_outside_flow_update`.
- **Scans.**
  - `trading_view_export_all_tdfields.py`: the focused list gains 7 fields and requests substitutes.
  - `trading_view_move_prediction_analysis.py`: `_required_raw_backscan_fields`, `_enrich_with_peer_metrics`.
  - `api_tradingview_client.py`: the prediction scan requests substitutes.
  - `safety_highlights.py`: `_derived_safety_selects`.
- **Words.**
  - `CLAUDE.md`: a skills-table row, plus bullets for data health, field discovery, field substitutes, field mining, outside flow, basket lab, and the panel store / lane book changes.
  - Skill `signal-lab`: Basket lab, Outside flow and Field mining sections.
  - Run catalog and paste blocks (BASKET LAB and others).
  - Plan doc `documentation/improvements_plans/data_integrity_and_edge_20261212.md`.
  - `findings_log.md`: entries for 12–14 Dec.
  - Research write-up `documentation/improvements_plans/edge_and_risk_profile_20261214.md` (14 Dec, no code). It covers the Book's risk in factor terms, what paid per unit of risk on the store, long-run calibration on Fama-French data, a three-sleeve risk profile and the data roadmap with the operator's decisions. Its scratch scripts were read-only and are not in the tree.

## Review

| # | severity | where | finding | status |
|---|---|---|---|---|
| R1 | low | `basket_lab.walk_forward` | A month whose labels had not resolved yet (December at 28 days, November–December at 56 days) was written with a hit of 0 instead of empty. A picked basket with no valid day in its month counted as a miss. The annualised summary already skipped those months, so its numbers were right | Fixed in this patch: an empty mean and hit; `oos_days` counts days with a label; the highlights say "labels pending"; test assertion added |
| R2 | low | `basket_lab.run`, `outside_flow.http_fetch` | Falsy zero: `recipe.get(k) or default` turned a 0 in `hurdle_ann_pct`, `hold_min_indep`, `wf_t_min`, `pause_seconds` into the default. The code's fallback `holdout_share` (0.35) differed from the recipe (0.42) | Fixed in this patch: `_knob` (only a missing value takes the default), the fallback set to 0.42, `retries` at least 1. No number changes with today's recipes |
| R3 | low | `basket_lab._row` | `t_hold_min` was passed as the literal 1.5, so the recipe knob was ignored (both are 1.5 today) | Fixed in this patch: passed from the recipe |
| R4 | medium | `run_edge_research_tools.py` safety tiers | With three indicators filled again, the safety score's spread narrows. The fixed 0.80 / 0.68 / 0.55 cut points now bite harder: "Safer" 57 → 31, 531 names change tier on 11 Dec | Open: recalibrating the cut points is the operator's decision (plan doc section 6, follow-up 3) |
| R5 | low | `trading_view_safety_check_v1`, `financial_projection/overview_fields`, `tools/edge_opportunity_deep_dive` | They still read `debt_to_assets` directly, so they see an empty field | Open: one `fill_rows` / `coalesce_sql` call each, when next touched |
| R6 | low | `downside_risk`, `recovery_clock` | They read panel closes without skipping `spike_flag` rows (4 spikes on the store today) | Open |
| R7 | low | `outside_flow` families, named baskets | `takedown` counts every 424B, and a large company's 424B is usually a bond issue. New 13Ds at large companies are mostly control holders. TradingView's Sloan ratio subtracts investing cash flow, so the AI capex spenders rank as high accruals | Handled in the recipes: `offering_recent` and `activist` are restricted to under $10B, and `accrual_trap` requires cash burn. Documented in the skill and the plan doc |
| R8 | low | `run_discount_path` from the store | 10 of 3,127 names differ from the file walk: recent listings whose first days were under the $500M side-panel floor or had no market cap | Accepted and documented; `--from-files` for the exact old read |
| R9 | low | `outside_flow` headlines | The feed keeps about a day and a half, so a day `main.py` does not run leaves a gap. A gap inside the covered period reads as no news, not NULL | Open: record covered days per fetch and NULL the windows that span a gap, before any headline study (needs 2–3 months of collection anyway) |
| R10 | low | new modules | Each defines its own `_r` / `load_recipe` (35 and 33 modules share those names) | Baseline B2 / B9, not addressed here |
| R11 | low | `basket_lab` `mined_high.csv` | Thousands of mined baskets carry `high` (9,831 distinct at 28 days), yet the walk-forward of the same process lost 16% a year at 28 days (long). A reader of the CSV alone could take them as tradeable | Documented: highlights print the walk-forward per horizon, and the skill says to read it first. Open: consider withholding `high` on mined baskets until the walk-forward is positive |

Not reviewed in depth: the long `main` functions of `tv_scan_cli.py` and `main.py` beyond the added lines. The refresh did not run after these changes, so the panel-store step's extra cost per new day file (about 0.5 s from the backfill rate) is estimated, not measured in `refresh.json`.

## Tests and checks

- `python -m pytest src/tests -q --deselect src/tests/test_trading_view_all_fields_metric_pattern_analyzer.py --deselect src/tests/test_trading_view_move_prediction_pool_analyzer.py`: 1082 passed, 8 skipped, 42 deselected (139 s), with the review fixes R1-R3 in the tree. The deselected files are baseline B6 and fail at HEAD too.
- Per module after the fixes: `test_basket_lab.py` 1 passed (now also asserts that an unresolved month has no hit), `test_outside_flow.py` 2 passed.
- pyflakes on the 12 touched modules and 9 test files: clean. Scan (`--worktree`): 0 findings (no guard hits, no invalid JSON, nothing removed). Every new module has tests, a recipe and a CLI. `field_substitutes` has no CLI (a library); `basket_lab`, `field_discovery` and `field_mining` are on demand, not refresh steps.
- Untracked files are exactly the 19 new files of this patch. No personal details in added lines; the outside tools send the recipe's generic user agent.
- Real-data runs (not rerun for this note):
  - store backfill 1 min 38 s;
  - discount path 12-13 s against the 12 Dec walk (above);
  - outside-flow first load and the Form 4 read (2 h 13 min);
  - features rebuild 13 s;
  - basket lab `20261213_2043`: 7 min 35 s for four horizons, 120 named rows, 60,390 mined;
  - lane probe on the $2B floor.

## Follow-ups

1. **R4:** decide the safety-tier cut points, or keep them and accept the stricter tiers.
2. **R5, R6, R9** as above.
3. `fa_turn` (fixed-asset turnover) led in all 7 months it was collected. It is a candidate for the alpha model's feature list once the daily collection gives it the autumn (an additive change, the operator's decision).
4. Re-run `field-mining` once the focused list carries the forward estimate sets and the `_fwd` multiples (from 13 Dec).
5. Re-run `basket-lab` monthly. A mined basket earns trust only when the walk-forward itself turns positive.
6. A long / short basket page and a borrow / CFD check for the short candidates, if the operator wants them.
7. After the commit, put its hash in the Commit row and run `patch_scan.py regen`.
