# Patch 0008: dip lab, execution ledger, intraday lab, region radar; pack digest, judgment merge and same-day reuse; fiscal-year roll guard; ETF listing marks fixed; grid column lock

| | |
|---|---|
| Date | 2026-12-23 |
| Commit | (pending; base `c3be560`; committed together with patch 0007, whose change set is the first 28 of these files) |
| Change set | Working tree vs HEAD: 111 files, +17,425 / -388 (40 added, 71 modified, none deleted), of which 83 files are new since 0007's final scan and the rest were edited again. With this review's fixes, this note, the README row and the regenerated files: 112 files, 0 findings (`logs/patch_notes/20261222_2335_working-tree-vs-head/inventory.md`) |
| Scan | `logs/patch_notes/20261222_2323_working-tree-vs-head/inventory.md` (0 findings) |
| Tests | 1130 passed, 8 skipped, without the two baseline B6 files (1124 at patch 0007's scan), with this review's fixes in the tree |

## Summary

- **Fix that changed numbers you read (22 Dec, on the operator's request):** the holdings scorer marked `XETR:VUAA` from another listing when the session scan held no Xetra row: 169.19 GBP from the London line on the 19:41 UTC run, so NAV read about $6.3k high; the 15:22 run had taken `EURONEXT:VUAA` (same currency, unseen). Both ETF price queries now take the exact `EXCHANGE:TICKER` first and another exchange only for a bare id with exactly one such listing (R1).
- **New reads:**
  - **Dip lab:** what buying on the way down paid, by depth under the 60-file high, AI vs the rest and estimate direction; ladders, the knife vs the bounce, sell-and-rebuy, and the day state.
  - **Execution ledger:** your own fills from the Book history, scored against what followed and against the call in force.
  - **Intraday lab:** the session path run by run, and what each intraday state did next.
  - **Region radar:** every market and region against the US industry.
- **Faster, lighter agent runs:**
  - The **pack digest** is one first read instead of a highlights file per suite.
  - **judgment-merge** edits the day judgment by small patches.
  - The signal lab **reuses** its same-day output: 96.5 s → under 1 s.
  - Ticket odds read first hits off cached running extremes.
  - The judgment skeleton **carries** only the scans today's templates read: 1 replayed scan instead of 38 on an UPDATE.
- **Estimate revisions without the fiscal-year roll:** the store's `eps_rev_*` / `rev_rev_*` leave out the step where TradingView moves the next-FY forecast to the following year. This had read a year of growth as a revision, e.g. NASDAQ:MU +141.9% where the real revision was +2.7%.
- **Grids:**
  - A right-click column menu locks a column at the left.
  - Empty cells (`—`) no longer stop a numeric column from getting Heat or a Stats median.
  - The focus book's Ledger gives `lens`, `role`, `t1`, `regime` and `Kill` their own meaning on that page, and its Guide tab has the reading checks.

## What changed for the operator

### Dip lab (`tv_scan_cli.py dip-lab --pack PACK --ids A,B --line`; refresh suite `dip_lab`; page `dip_lab`; skill deterioration)

- **Question.** Add, wait or trim here? What did the same state pay on the store?
- **How it groups.**
  - Depth: the close against the 60-file high, within one `split_seq`.
  - Cluster: AI (ai_buildout, hyperscalers, chips_semicap) vs the rest.
  - Estimates: `eps_rev_3m` up or down.
- **What it measures.**
  - `cells`: 7 / 28 / 56-day raw and excess returns, hit rate, q10 / q90, odds of ±20%, block t, months and halves.
  - `plans`: one buy vs a 20 / 30 / 40% ladder vs the knife at −40% vs the confirmed bounce.
  - `rebuy`: sell-and-rebuy vs holding, at a loser trigger and a bounce trigger.
  - `names`: rung prices and today's trigger, with the record of its bucket and plan.
  - Day state: each store day classed (`ai_rotation`, `mkt_down` ...) with what the names that fell most did next.
- **Measured 22 Dec 2026** (21 ai_rotation days): the AI names that fell most led the next 7 days by +5.0 pp (t 3.4) with no 28-day edge. After market-down days, the AI names that fell most on heavy volume lost 12.1 pp at 28 days.
- **Cost.** 21–22 s in the refresh.

### Execution ledger (`tv_scan_cli.py execution-ledger --pack PACK --line`; refresh suite `execution_ledger`; the dip-lab page's Execution tab; skill journal)

- **Question.** How did my own fills do, and were they on the plan?
- **How fills are rebuilt** from the holdings-scoring runs:
  - BUY = added cost / added shares, falling back to the close when that comes out non-positive;
  - SELL = the run's close;
  - OPEN / CLOSE for new and gone lines;
  - renames are paired, not counted as trades.
- **How each fill is scored.** Its depth under the high, the journal call in force (`on_plan`, `above_band`, `off_plan`, `against`, `no_call`), and raw / excess returns at 7 / 28 days and to now, signed by side.
- **Measured 22 Dec, since 1 Sep** (157 fills):
  - Buys 35%+ under the high made +4.1% at 28 days; every shallower bucket lost 5.6–10.2%.
  - On-plan buys were 21% of the dollars.
  - Buys against the call lost 9.3%.
- **Limits.** A sale has no recorded price, so it is scored at the run's close. Cost about 3 s.

### Intraday lab (`tv_scan_cli.py intraday-lab --pack PACK --ids A,B --line`; refresh suite `intraday_lab`; page `intraday_lab`; skill intraday-lab)

- **What it reads.** Every all-fields run of every day file (premarket, session, after-hours) on the US floor, annotated once into a cache.
- **What it gives.**
  - The session's path run by run.
  - What each state did next (gap, move since the open, VWAP, volume pace, stretch, premarket / after-hours move): to the open, to the close, overnight, the next day and 5 sessions, in excess of the floor.
  - Arrows only where t on days, both halves and the hit rate agree.
- **Findings 17 Dec.** After-hours and premarket extremes overshoot; session effects are small; nothing holds at 5 sessions.
- **Cost.** 37–43 s in the refresh.
- **Half days.** The session clock ends 13:00 ET closes at the early close (recipe `early_close`, R2).

### Region radar (`tv_scan_cli.py region-radar --pack PACK --line`; on demand; page `region_radar`; skill region-radar)

- **What it gives.** Every listed stock in the all-fields day files, by region, market, region × industry and sector:
  - returns in local currency and breadth;
  - cells against their own region and the same US industry, and which cells are building;
  - the regional-leadership record;
  - every non-US name at $2B+ with its cell, P/E, US line and band / kill;
  - a coverage table of which project layer sees which region.
- **Measured Apr–Dec 2026.** No regional leadership signal was an edge (|t| < 1.7).

### Agent and refresh mechanics

- **Pack digest.**
  - Command: `tv_scan_cli.py digest --pack PACK [--ids A,B] [--extra RUN_DIR/update.md::70] [--print]`; refresh suite `digest`, last.
  - It writes `PACK/digest/digest.md`: per suite, the head of its highlights.log, every later line naming a Book or named id, the recipe patterns, and a footer with what was left out and the file's age.
  - 22 Dec: 48 KB kept of 161 KB.
- **Judgment merge.** `tv_scan_cli.py judgment-merge --judgment J --patch P.json [--dry-run]` applies RFC 7396: objects merge, `null` deletes, lists replace whole. It keeps `<name>.premerge.json` and validates nothing; the strict render and `capital-plan` do.
- **Same-day reuse.** `signal-lab --reuse-day`, now the refresh default, copies an earlier pack's `signal_lab` when the key matches. The key covers:
  - the store's completed days with their runs;
  - the store's derived-recipe key;
  - the lab recipe;
  - the code digests.
  
  A copy is never the source of another copy. Measured drift left out (18 Dec): IC moved by at most 0.0022 and no verdict changed.
- **Scan carry.** `judgment-skeleton` carries a recorded scan only when today's templates read its output, or when it is marked `keep`; `--carry-all-scans` restores the old behaviour.
- **Ticket odds.** The first-hit read runs off cached running extremes; it falls back to the mask read when a window is not a leading block of its row (tested against it).
- **New refresh suites** (all returned 0 on 22 Dec 19:43 and 20:41 UTC): `global_tape` 3 s, `intraday_lab` 37–43 s, `call_audit` 9–10 s, `evidence_scan` 4 s, `dip_lab` 21 s, `execution_ledger` 3 s, `digest` 0.5 s. `signal_lab` took 1 s on a same-day reuse. `focus_book` stays the slowest step at 348–377 s (R12).
- **CLAUDE.md slimmed** (18 Dec): 51.6 KB → 24 KB. The tool paragraphs moved verbatim to `.claude/reference/tools.md` (Grep its `## <Tool>` heading), and CLAUDE.md keeps a one-line tool map. This review added the missing map rows and sections (R11).

### Panel store: the fiscal-year roll guard and the derived-recipe key

- **What the guard does.** TradingView's next-FY forecasts move to the following year when a company reports its year. A file is flagged from the print (the `earnings_release_date` change) to the annual revenue booking (`rev_fy` = `total_revenue` change), padded by one file each side. The revisions are `exp(chain_b - chain_a) - 1` over log steps, with any step into a flagged file counted as 0.
- **Effect** (efficiency audit, P6 precision record):
  - 2,285 of 568,551 files flagged (0.40%).
  - `eps_rev_3m` changed on 5.4% of rows; non-null counts are unchanged.
  - Rows with no flagged file in their window are unchanged (exact identity).
  - The unguarded values stay as `*_raw` audit columns, which are not study features.
  - New base fields: `rev_fy`, `ni_fy`, `fy_end`.
- **Derived-recipe key.** `derived_meta` stores a hash of the recipe parts the derived tables come from, and a change rebuilds them on the next update.

### Other updates

- **Lane book.**
  - New lanes: `peer_catchup`, `peer_catchup_cheap`, `estimate_turn`, `dip_rising_estimates`, `ai_deep_dip_rev`, `ai_mid_dip`, `ai_bounce_zone`.
  - New avoid lanes: `ai_dead_cat_cut`, `catchup_cash_burn`, `rich_cut_rally`.
  - `industry_frame` and the recipe's `window_fields` / `row_fields` / `industry`.
- **Downside.** A `neocloud` basket (theme `neocloud`, 9 names on the store): per line `bk_neocloud_beta` with the cap step held, its correlation, and the worst-window dollars. 22 Dec: the Book's median on the basket's worst 5-file windows was −$7,032 (−4.69% of NAV).
- **Catalyst outlook / brief.** `week_summaries` gives one row per week W0–W2: open sessions, early closes, print counts, the largest prints, Book prints, events and lock-ups. The brief's Next 3 weeks tab leads with it.
- **Earnings week, beat bar.** The week window runs W0–W2 (was W0–W1).
- **Week plays.** On a reaction morning before the US open, the premarket change stands in as the reaction (`before_us_open`).
- **Focus book.**
  - Right-tail legs (`tickets.tail_legs`: +20% before a −12% stop, at the mark or at support) in the view as `tail_*`.
  - Page-only Ledger meanings for `lens`, `role`, `t1`, `regime`, `Kill` (16 Dec), and the Guide section "Reading a name".
- **Opportunity board.** Joins `dip_lab` and `cycle`.
- **Grids (renderer only, `canvas_page.py`; 16 Dec; pushed to 506 pages and 3 dossiers with `page-assets`).**
  - The right-click column menu: lock at the left, unlock / unlock all, sort, filter, move, natural width, hide. Locks are remembered with the order, and Reset clears them.
  - Empty cells (`—`) count as empty for column typing, sort, Stats, Heat and the `=` / `!` filters. Before this, a numeric column with 25%+ empty cells was typed as text and got no Heat or Stats.
- **Storage prune.** Both tools keep each day's first and last run on top of the picks (`keep_ends`, the operator's rule of 18 Dec). The flow prune checks the reader picks against every run on disk, not only the planned month.
- **Compile.** The MTP avoid list in the pack md is capped at 15 ids with a count.

## Feature changes

| feature | change | parts | what a user of it must know |
|---|---|---|---|
| `dip_lab` | added | recipe, page, module, tests, cli dip-lab, refresh suite | Depth × cluster × estimates record, ladders, rebuy, day state; candidates, not the budget |
| `execution_ledger` | added | recipe, module, tests, cli execution-ledger, refresh suite | Sales are scored at the run's close (no fill price in the Book file) |
| `intraday_lab` | added | recipe, page, module, tests, cli intraday-lab, refresh suite, skill | Half days not in the clock (R2) |
| `region_radar` | added | recipe, page, module, tests, cli region-radar, skill | On demand, not in the refresh; local-currency returns |
| `pack_digest` | added | recipe, module, tests, cli digest, refresh suite | The first read of a Daily / UPDATE; open a full highlights.log only for what it cut |
| `json_merge` | added | module, tests, cli judgment-merge | Lists replace whole: a patch carries the full list |
| `suite_reuse` | added | module, tests; `signal-lab --reuse-day` | **Changed default:** the refresh reuses a same-day signal lab when the key matches |
| `call_audit`, `evidence_scan`, `global_tape` | added in patch 0007 (same commit) | - | Later edits: zero-valued knob defaults (R3); CLAUDE.md map rows (R11) |
| `panel_store` | updated | recipe, module | **Changed values:** `eps_rev_*` / `rev_rev_*` are roll-guarded; `*_raw` keep the old ones; the derived tables rebuild on a recipe change |
| holdings scorer (`trading_view_holdings_scoring_analysis.py`) | updated | module, tests | ETF marks never come from a sibling listing (R1) |
| `ticket_odds` | updated | module, tests | Same states, faster |
| `judgment_tools` | updated | module | **Changed default:** the skeleton carries only scans today's templates read (`--carry-all-scans` for all) |
| `lane_book` | updated | recipe, module, tests | 7 new long lanes, 3 avoid lanes, industry frame |
| `downside_risk` | updated | recipe, module, tests | `neocloud` basket reads |
| `catalyst_outlook`, `(page) brief` | updated | recipe, module, tests, page | Week summaries; Next 3 weeks tab |
| `earnings_week`, `beat_bar` | updated | recipes, module | Window W0–W2 |
| `week_plays` | updated | module, tests | Premarket as the reaction before the open |
| `focus_book` | updated | recipe, page, module | Tail legs; page Ledger meanings; Guide checks |
| `opportunity_board` | updated | recipe, page, module | Dip-lab and cycle joins |
| `canvas_page` | updated | module, tests | Column menu and lock; empty-cell typing |
| prune tools, `run_storage_prune` | updated | modules, tests | **Changed default:** `keep_ends` keeps each day's first and last run |
| `compile`, `winners_anatomy`, `name_dossier`, `patch_scan` | updated | modules | Pack md avoid cap; anatomy highlights top 6; dossier peer lens renamed `peer_lens`; patch scan reads CLAUDE.md + tools.md mentions |

Nothing was renamed (other than the dossier column alias), moved out of the default flow, deprecated or removed. `lifecycle.json` is unchanged.

## Technical changes

| area | added | modified | lines |
|---|---|---|---|
| generic_utils | 10 | 13 | +6,000 / -59 |
| page templates | 5 | 3 | +5,433 / -10 |
| recipes | 8 | 14 | +1,999 / -77 |
| tests | 10 | 12 | +1,629 / -35 |
| documentation, patch notes | 3 | 6 | +889 / -81 |
| Ledger | 0 | 1 | +417 / -2 |
| CLI (tv_scan_cli) | 0 | 1 | +385 / -5 |
| skills | 3 | 10 | +288 / -11 |
| CLAUDE.md, tools reference | 1 | 1 | +190 / -31 |
| data_analysis_scripts | 0 | 3 | +71 / -28 |
| page renderer | 0 | 1 | +75 / -23 |
| Book config, prompts, runners, main.py | 0 | 5 | +49 / -26 |

(At the scan, before the review fixes; 0007's 28 files included.)

- **New modules.**
  - `dip_lab` (803 lines);
  - `execution_ledger` (458);
  - `intraday_lab` (990; cache of annotated runs, session clock from the recipe);
  - `region_radar` (730);
  - `pack_digest` (208);
  - `json_merge` (79);
  - `suite_reuse` (113);
  - plus 0007's `call_audit`, `evidence_scan`, `global_tape`.
- **Changed functions.**
  - `panel_store`: `build_fy_rolls`, `derived_recipe_key`, `build_features` (audit features), `update_store` (`derived_meta`).
  - `ticket_odds`: `_side_cache`, `_window_cache`, `_first_cross`, `_evaluate_masks`, `_states`, `_n_distinct`.
  - `judgment_tools`: `carry_scans`, `_scan_outputs`.
  - `week_plays`: `scan_at_of`, `before_us_open`, `post_event`.
  - `downside_risk`: `ols_two`, `basket_reads`, `basket_members`.
  - `lane_book.industry_frame`; `catalyst_outlook.week_summaries`.
  - holdings scorer: `_listing_match_sql`, `_best_listing_sql`.
  - prune `choose_runs` (`keep_ends`); `flow_runs_prune.prune_flow_runs` (picks from every run on disk).
- **Refresh graph** (`daily_refresh.json`): suites `global_tape`, `intraday_lab`, `call_audit`, `evidence_scan`, `dip_lab`, `execution_ledger`, `digest`; `signal_lab` with `--reuse-day`; `board` joins.
- **Main data flows** (`main.py`: the ETF suite, the daily prediction suite, the focused all-fields export, the outside-flow update; the refresh runner):
  - The ETF, prediction and export scripts are unchanged in this set.
  - The holdings producer (R1) and the panel-store producer (fy_roll) changed and were reviewed.
  - `main.py` only loses a commented example.

## Review

| # | severity | where | finding | status |
|---|---|---|---|---|
| R1 | high | holdings scorer `_fetch_etf_book_rows` / `_fetch_etf_raw_close_rows` | An ETF line could take a sibling listing's close (`XETR:VUAA` at 169.19 GBP from London; NAV +$6.3k on the 22 Dec 19:41 run). Reviewed: exact id first (rank 0), bare row next (1); another exchange (2) only for a bare id and only when unique; an unmatched line keeps its empty row; the caller treats a missing key as not found (resolver path) | Fixed in this change set (22 Dec, the operator's request; test `TestEtfListingMatch`; unstaged at the review) |
| R2 | medium | `intraday_lab.phase_of` | Half days (13:00 ET close: 27 Nov 2026, 24 Dec 2026) are not in the session clock: runs between the early close and the normal close are labelled session, with a fraction and a volume pace measured on a full day. The catalyst calendar knows them ("US early close") | Fixed 23 Dec: recipe `early_close` (2026-11-27, 2026-12-24, 2027-11-26, from the NYSE calendar; no July half day in 2026 / 2027, 24 Dec 2027 is a holiday) and `early_close_utc` (dst 17.0 / std 18.0); `phase_of` ends those sessions at 13:00 ET, so frac, phases and pace run on the short session and later runs are settle / post (test `test_phase_of_half_day_ends_at_13_et`). The cache stores no phases (`annotate_runs` derives them from `at_utc` on every build), so a plain run re-labels without `--rebuild`: 1 of 412 cached runs changed phase (27 Nov 10:22 ET open1h → morning), 2 took a new frac / pace (10:22 0.134 → 0.249, 10:42 0.186 → 0.346); no cached run fell after an early close. Unstaged |
| R3 | low | `evidence_scan` (`floor_mcap`, `quality.min_analysts`, `quality.min_dollar_vol`), `execution_ledger` (`band_tol_pct`), `call_audit` (`bench_floor_mcap`, `missed.floor_mcap`) | `recipe.get(k) or default` turned a 0 (no floor, no minimum, the band exactly) into the default | Fixed in this review (only a missing value takes the default). No number changes: every recipe sets them non-zero. Unstaged |
| R4 | low | `tv_scan_cli._cmd_signal_lab` reuse key | The code digest left out `print_pointers.py`, whose `surprise_mix` feeds a study feature: a same-day edit there could reuse a stale lab | Fixed in this review (added to the digest; only more cache misses). Unstaged |
| R5 | low | `trading_view_all_fields_prune_runs.choose_runs` | With `max_full` 1 and a full first run, `keep_ends` keeps two full runs (no `full_*` slot to swap), against the docstring's "max_full still holds". The newest full run (the readers' pick) is never the one swapped | Open (errs to keeping data; default `max_full` is 2) |
| R6 | low | `panel_store.update_store` | With `derived` off and no stored key, `derived_meta` records the new key without a rebuild, so a later recipe change is detected against a key that never built the tables | Open (no caller runs with `derived` off in the refresh) |
| R7 | low | `call_audit._coverage`, outside-flow attach (line 749) | Broad `except` returns no coverage / no outside fields silently; the docstring documents the empty journal case | Open (narrowing would change behaviour on other errors) |
| R8 | low | `focus_book.build_view` | Only the first recipe tail leg is joined into the view (`tail_*`); a second leg is priced in `tickets` but not shown | Open |
| R9 | low | `week_plays.before_us_open` | A second US clock beside `session_marks.us_phase` (this one without `tzdata`); the summer-time rule is right | Open (quality) |
| R10 | medium | holdings marks (efficiency audit F1) | Book marks are the newest prediction run's close. With producers in every refresh they are current (22 Dec 20:41 pack: NASDAQ:MU 771.12 vs the tape's 771.55); a `--no-producers` UPDATE before the session can still mark the prior close | Open, carried |
| R11 | low | `CLAUDE.md`, `.claude/reference/tools.md` | The slim CLAUDE.md had no map row for call audit, evidence scan, global tape, intraday lab or the hedge engine, and no skill-table row for `intraday-lab`, `opportunity-scan`, `hedge`; tools.md had no sections for them | Fixed in this review (rows and sections added from each tool's help and outputs). Unstaged: the operator's file |
| R12 | medium | refresh `focus_book` | 348–377 s on 22 Dec, still the slowest step (0004 F7, 0005 R9) | Open, carried |
| R13 | low | new modules | More `_f` (46 modules), `_r` (39), `load_recipe` (41), `_lit` (15) copies | Baseline B2 / B9 |
| R14 | low | `gmv_lens`, `earnings_week` | Compute their own revisions from day files with a 25% step guard, not the store's `fy_roll` | Open (efficiency audit follow-up; a decision) |

Not reviewed in depth: the bodies of `dip_lab`, `region_radar` and `intraday_lab` beyond the checklist greps (falsy zeros, broad `except`, SQL values, the clock), the 5 new page templates (5,433 lines of JSON) beyond their strict renders in the refresh, the 417 new Ledger entries, `call_audit` / `evidence_scan` / `global_tape` internals (reviewed in 0007).

## Tests and checks

- `python -m pytest src/tests -q --deselect src/tests/test_trading_view_all_fields_metric_pattern_analyzer.py --deselect src/tests/test_trading_view_move_prediction_pool_analyzer.py`: 1130 passed, 8 skipped, 42 deselected (194 s), with fixes R3 and R4 in the tree. The deselected files are baseline B6 (they fail at HEAD too).
- Per module after the fixes: `test_evidence_scan`, `test_execution_ledger`, `test_call_audit`, `test_suite_reuse`, `test_signal_alpha`: 26 passed. `test_trading_view_holdings_scoring_analysis`: 31 passed (R1).
- pyflakes on the edited modules: clean. Scan (`--worktree`): 0 findings; nothing removed; every new module has tests and a recipe (`json_merge` and `suite_reuse` are libraries without one).
- Real data (read-only, nothing rerun):
  - refresh timings from `refresh_20261222_1943_utc` and `refresh_20261222_2041_utc` (above);
  - the neocloud basket found all 9 members on the store;
  - the Book's NASDAQ:MU mark against the tape on the 22 Dec 20:41 pack (R10).
- Not rerun: producers, the panel-store rebuild (P6's effect is the efficiency audit's measure), the page renders (the refresh renders them with `--strict`).

## Follow-ups

1. **R2:** done 23 Dec. Add each new year's NYSE half days to `intraday_lab.json` `early_close` with the holidays.
2. **R10:** mark Book lines from the pack's all-fields run, or flag `close_source` when the prediction run predates the session.
3. **R12:** focus-book runtime.
4. **R14:** move the `gmv_lens` / `earnings_week` revisions to the store's roll flags, or keep their guard (decision).
5. Efficiency audit P2 rest: split `alpha_model` and `anatomy` into history and live parts before any reuse; P3–P5, P7, P8 open.
6. **R5–R9** as above.
7. After the commit, put its hash in this file's and 0007's Commit rows and run `patch_scan.py regen`.
