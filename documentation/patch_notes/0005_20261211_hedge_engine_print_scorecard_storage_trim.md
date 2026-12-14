# Patch 0005: hedge engine, swing hedge, print scorecard, brief cap and research trim; lane-book raw mean fixed

| | |
|---|---|
| Date | 2026-12-11 |
| Commit | `1d82b4c` (base `440a251`) |
| Change set | Staged vs HEAD: 49 files, +10,256 / -29 (24 added, 25 modified, none deleted) at review; with the review fixes, this note, the README row, 0004's commit row and the regenerated files: 57 files |
| Scan | `logs/patch_notes/20261211_2119_staged-vs-head/inventory.md` (0 findings) |
| Tests | 1052 passed, 8 skipped without the two baseline B6 files (990 at HEAD, patch 0004: 59 new test methods, 3 more with the review fixes R2 / R3 / R4) |

## Summary

- **Hedge engine.** Each held line gets a daily plan label with the order to type in, sized at XTB and IBKR with its ratio error, cost, cash and a hedged bad case. The labels are HEDGE / INSURE / ARM / HOLD_HEDGE / TAKE / LIFT / ROLL / NONE.
  - Open hedges are recorded, marked each refresh against their stop, cover and time stop, and lifted with their P&L.
  - Every hedge rule carries its path record on the store, both as a trade and as insurance.
- **Swing hedge.** Measures when a few sessions of short CFD on a held stock beat their cost.
- **Print scorecard.** Shows how the published pre-print reads did once the prints landed, and which season / bar / run-up cell each coming reporter sits in.
- **Storage.**
  - **Brief cap:** a `packs` flow caps briefing packs at 3 per scan day, keeping every pack a reader still opens.
  - **Research trim:** keeps the findings of one-time research runs and deletes their datastores. On 9 Dec it freed 31.6 GB from the backtests and the horizon path study.
- **Fix that changes numbers you read:** the lane book's raw forward mean (`fwd_<h>`) had counted every name-day without a label yet as +300%. On the US $2B+ floor it read +13.7% / +25.8% / +45.5% at 7 / 14 / 28 days, where the truth is +0.25% / +0.47% / +0.52%. The excess, median, hit and odds columns were right (R1).

## What changed for the operator

### Hedge engine (`tv_scan_cli.py hedge`, `hedge-calc`, `hedge-open`, `hedge-close`, `hedge-plan`; skill `hedge`; paste HEDGE)

- **Question.** How do I protect a held line without selling it? With what, how many units, at what cost and cash? What did a rule like this pay before? What do I do today with the hedges I have on?
- **Run.**
  - `hedge --pack PACK --line` builds the sheet: every held line, plus `--ids` at `--usd`.
  - `hedge-calc --id X --usd N` covers one decision at the screen.
  - `hedge-open --id X --instrument XTB:SAME --units U --px P [--stop --rule]` records a hedge you placed, with a journal note.
  - `hedge-close --id X --px P [--units]` lifts one, moves its P&L to `closed` and prints the break-even after banked hedges.
  - `hedge-plan --pack PACK` prints today's labels and the open hedges.
- **Writes.**
  - `PACK/hedge/hedge.duckdb`:
    - `sheet`: per line, its plan label and text;
    - per instrument: units / lots, ratio with SE, cost, cash at the close-out level;
    - the 5-session bad case unhedged vs hedged, with a bootstrap band;
    - the open hedges and the path record.
  - The positions file is `config/generic_utils/hedge_positions.json`.
  - The terms you override are in `hedge_terms.json` (swap, spread, margin per broker / instrument; yours win).
  - The knobs are in `hedge_engine.json`.
- **Daily flow.**
  - The refresh suite `hedge` runs after `swing_hedge`, `event_risk`, `week_plays` and `outlook` (18–20 s on 10–11 Dec).
  - The brief gains **Hedge** and **Hedge detail** tabs.
  - UPDATE flags a held line whose plan label changed (`page_update.hedge_changes`).
- **Limits.**
  - RECOMMENDED only on held lines with a live trigger; COULD on the rest.
  - The path record is in-sample on one store. No rule paid as a trade; the rules are insurance (`documentation/market_insights/hedging_design_notes.md`).
  - Puts are an estimate (Black-Scholes on realised volatility x a knob); a broker quote wins.

### Swing hedge (`tv_scan_cli.py swing-hedge`)

- **What it measures.** A few sessions of short share CFD against a long line kept for the long term. Each hedge state is one SQL condition on the store, with:
  - its raw move per horizon after the state;
  - `p_win`, the share of moves past the cost;
  - a block t and both halves;
  - `hedge_ev_pct` / `hedge_ev_blk_pct` after the CFD cost.
- **Per line.** The live and armed states (the premarket overlay), stop / cover levels, and tickets split into base drift and state edge.
- **Daily flow.** The refresh suite `swing_hedge` runs after `board`, `downside` and `premarket_book` (4–7 s). The hedge engine reads its states as triggers.

### Print scorecard (`tv_scan_cli.py print-scorecard`)

- **Scorecard.** The latest pre-print read each pack published (print-night pointer counts, beat-bar reads, the day judgment's course) is joined to what the print did: the reaction vs the market and the 7 / 28-day hold. Each read is binned on its own, with mean, median, hit, tail odds, t and halves.
- **Context.** Each coming reporter is placed in its cell (season state x industry group x bar tercile x run-up tercile) with that cell's record.
- **Daily flow.** The refresh suite `print_scorecard` runs after `beat_bar` and `print_night` (5–7 s). The skill is catalyst-outlook.
- **Limits.** Added evidence, never a gate or a size; no read is summed with another.

### Brief cap (`flow_runs_prune.py --flows packs`, `run_storage_prune.py --flows packs`; paste STORAGE PRUNE)

- **Rule.** At most 3 `briefing_pack_*` folders per all-fields scan day. A pack whose compile did not finish (no `briefing_pack.json`) is reported and never removed.
- **Kept past the cap:**
  - the newest pack overall (`brief_history.latest_pack_dir`);
  - the newest per scan day (`signal_lab.pack_days`) and per stamp day (`decision_review.latest_pack_dirs`);
  - the newest capture;
  - every pack a day judgment names (`pack` / `reviewed_pack`: play review and UPDATE reopen it);
  - every pack a priors file names (brief history).
- **Not protected:** the run folders' judgment copies and the journal name packs too, but nothing reopens those.
- **Effect.** 22 packs on 8 days, 1.88 GB; every day ends at 3 or fewer. Not applied: the operator approved only the research trim on 9 Dec.
- **Opt-in.** Runs only with `--flows packs`; a default STORAGE PRUNE never caps packs (R3).

### Research trim (`src/data_analysis_scripts/research_trim.py`; recipe `config/generic_utils/research_trim.json`; paste RESEARCH TRIM)

- **Kinds.** Backtests, backwards prediction, the June run pool, history aggregations, horizon path panels, price-driven weeks. Daily flows are not kinds.
- **Per run:**
  1. Reports and small files stay in place.
  2. `_findings/findings.duckdb` gets the small tables of each trimmed DuckDB and `focus__<name>` tables. These are the aggregates the study was run for: the backtests' signals and outcomes per month and each signal's return vs the same day's universe; the backwards runs' anchor score vs the move since.
  3. A column `profile` of each datastore, the `items` list and `FINDINGS.md` are written.
  4. The datastores go: raw row CSVs, Parquet copies, big DuckDB tables, temp folders.
  5. A catalog across runs is kept in `logs/tradingview_analysis/research_findings/` (`catalog.duckdb`, `catalog.md`).
- **Mode.** Estimate by default. `--apply` checks the findings, deletes, then checks again: datastores gone, kept files unchanged, `dataset_lock.latest_family_metrics` resolves the same file.
- **Applied 9 Dec.** Backtests (6 runs) and horizon path (2 runs): 31.63 GB freed and 88 MB of findings kept.
  - An independent check passed 283 of 283.
  - The focus tables account for every raw row (the 31 Aug run's 51,542,534 signal rows and 15,426,470 outcome rows).
- **Bad quotes.** The outcome focus leaves out entry closes under $0.01. These are OTC quotes of $0.000001 with moves up to +35,000,000%.
- **Known caveat.** The 9 Sep run was trimmed before that filter. Its `FINDINGS.md` carries a caveat: read its medians.

### Smaller changes

- **Outlook page.** The four print-night tabs are `optional`: a pack without print_night renders them as a note, not a warning.
- **Symbol ids with `&`.** `symbol_identity` keeps an ampersand inside a ticker (NSE:M&M, NSE:M&MFIN) as one id.
- **Operator records.** Catalyst calendar rows (+81), outside sentiment readings (+270), findings log (+141), earnings playbook (+8), the Book config.
- **Design notes.** `documentation/improvements_plans/hedge_engine_plan.md` and `documentation/market_insights/hedging_design_notes.md`.

## Feature changes

| feature | change | parts | what a user of it must know |
|---|---|---|---|
| `hedge_book` (+ `hedge_instruments`, `hedge_sizing`, `hedge_path`) | added | 4 modules, recipes `hedge_engine.json` / `hedge_terms.json`, CLI `hedge` / `hedge-calc` / `hedge-plan`, refresh suite `hedge`, tests, skill `hedge`, brief tabs Hedge / Hedge detail, Ledger keys | Labels are a review trigger with the order to type in; terms you set win over the recipe |
| `hedge_positions` | added | module, `hedge_positions.json`, CLI `hedge-open` / `hedge-close`, tests | The positions file is the record of hedges on; edit by hand or through the CLI |
| `swing_hedge` | added | module, recipe, CLI `swing-hedge`, refresh suite, tests | States are SQL on the store; in-sample, one regime |
| `print_scorecard` | added | module, recipe, CLI `print-scorecard`, refresh suite, tests | Evidence beside print night / beat bar; never a gate |
| `page_update` | updated | `hedge_changes` | UPDATE flags a held line's hedge plan label change |
| `(page) brief` | updated | tabs Hedge, Hedge detail | Read from PACK/hedge; skipped as a note on a pack without it |
| `(page) outlook` | updated | print-night tables `optional` | No warning on a pack without print_night |
| `lane_book` | updated | `stats_rows` | **Numbers changed:** `fwd_<h>` (raw mean) no longer counts unlabelled name-days as +300% (R1). Lane-book `fwd_*` in packs before this patch is wrong; `xs_*`, `med_*`, `hit_*`, `p_up_*` / `p_dn_*`, `q10_*` / `q90_*` were right |
| `flow_runs_prune` / `run_storage_prune` | updated | flow `packs`, `pack_reader_picks`, `DEFAULT_FLOWS`, roots a caller names limit the flows | `packs` is opt-in (`--flows packs`); the default flows are unchanged (R3) |
| `research_trim` | added | module, recipe, test file, run catalog, paste block, CLAUDE.md | Not reversible; estimate first, apply on the user's word |
| `symbol_identity` | updated | `_QUALIFIED_TOKEN` | `&` inside a ticker stays in the id |

Nothing was deprecated or removed. No `lifecycle.json` entry.

## Technical changes

| area | added | modified | lines |
|---|---|---|---|
| generic_utils | 7 | 3 | +3,571 / -4 |
| Ledger | 0 | 1 | +1,951 / -1 |
| recipes | 6 | 3 | +1,256 / -0 |
| tests | 7 | 1 | +990 / -0 |
| documentation | 2 | 3 | +861 / -0 |
| data_analysis_scripts | 1 | 1 | +838 / -5 |
| CLI (tv_scan_cli) | 0 | 1 | +356 / -0 |
| page templates | 0 | 2 | +206 / -0 |
| skills | 1 | 4 | +154 / -1 |
| Book config, prompts, runners, CLAUDE.md, main.py | 0 | 6 | +73 / -18 |

- **Hedge modules.**
  - `hedge_instruments.py` holds the per-unit arithmetic:
    - lot rounding with a BELOW_MIN_LOT flag;
    - carry for the short by model (basis / swap / financing / borrow);
    - spread + commission + carry + dividend debit;
    - a Black-Scholes put;
    - cash at the broker's close-out level after an adverse move.
  - `hedge_sizing.py` does the fitting and tails:
    - OLS on non-overlapping H-step windows (honest SE and `n_indep`), shrunk to a prior;
    - HE out of sample (first half's slope on the second half);
    - a moving-block bootstrap of the hedged q05 / mean / worst;
    - the coverage solver.
  - `hedge_path.py` runs each rule along the store's closes like a trader: entry, stop, cover, time stop, cost.
  - `hedge_book.py` builds the context, ratios, instrument rows, line status and the plan per line.
  - `hedge_positions.py` covers open / close / mark / break-even.
- **CLI.** `_cmd_swing_hedge`, `_cmd_hedge`, `_cmd_hedge_calc`, `_cmd_hedge_open`, `_cmd_hedge_close`, `_cmd_hedge_plan`, `_cmd_print_scorecard`, plus `_hedge_rows` and `_hedge_journal`. A journal failure never blocks recording a hedge.
- **Refresh.** Suites `print_scorecard`, `swing_hedge` and `hedge`. All returned 0 on every refresh from 8 to 11 Dec.
- **`flow_runs_prune.py`.**
  - `FLOW_NAMES` gains `packs`; `default_roots` gains the packs root.
  - `discover_runs` takes the pack day from `sources.all_fields_day_label`.
  - `reader_picks` calls `pack_reader_picks`, which uses the readers' own functions. `PACK_REF_ROOTS` points at the canvases and priors folders, so tests can patch it.
  - `prune_flow_runs` skips a flow whose root the caller did not pass.
- **`research_trim.py`.** `plan_run` / `discover` (classification), `build_findings` (staging, kept tables, focus, profile, items, views, run), `profile_rows` (falls back per column when SUMMARIZE overflows), `check_findings`, `trim_run`, `delete_datastores`, `check_after`, `_catalog_append`, `write_catalog_md`.
- **`lane_book.stats_rows`.** `fwd_<h>` = `avg(CASE WHEN fwd IS NOT NULL THEN greatest(least(fwd, hi), lo) END)`.

## Review

| # | severity | where | finding | status |
|---|---|---|---|---|
| R1 | high | `lane_book.stats_rows` (since the lane book arrived, 0001) | DuckDB's `least` / `greatest` skip NULLs, so `greatest(least(NULL, 300), -90)` is 300. Every name-day without a forward label (the last h days of the store, names that left it) counted as +300% in `fwd_<h>`. Measured on the store's US $2B+ floor: the old mean read +13.74 / +25.80 / +45.45 at 7 / 14 / 28 days against +0.25 / +0.47 / +0.52. Lanes heavy in recent days read highest. `xs_*`, medians, hit, tail odds and quantiles skip NULLs and were right | Fixed in this patch (staged) |
| R2 | medium | `signal_lab.build_study` (`signal_lab.py:128`, not in the staged set) | Same pattern on the winsorized excess: a row without a label on a day where others have one got `fx = lo - median`. Measured on the store: 232 rows at 1d (0.06%), 899 at 7d (0.24%), 2,634 at 28d (0.77%), 4,245 at 56d (1.45%), with an fx mean of -8.1 / -17.7 / -33.0 / -44.2 pp. That biases ICs and list records slightly against names that drop out (small, fading). IC change not measured (it needs a signal-lab run in a pack) | Fixed in this patch: `CASE WHEN fwd IS NOT NULL`, plus test `test_unlabelled_rows_get_no_excess`. Signal lab's ICs change slightly on the next run |
| R3 | medium | `flow_runs_prune.FLOW_NAMES`, `run_storage_prune.ALL_FLOWS` | Adding `packs` to the flow list also made it a default. A STORAGE PRUNE `--apply` without `--flows` now caps briefing packs too, which the operator had not approved (9 Dec) | Fixed in this patch (the operator's choice, 12 Dec): `DEFAULT_FLOWS` without `packs` in both tools, `--flows packs` to run it; test `test_packs_are_opt_in` |
| R4 | low | `hedge_positions.close_position` | A stated `--pnl` was copied onto every row a lift spans (two open rows -> twice the P&L in `closed` and in the break-even) | Fixed in this patch: split by units, plus test `test_a_stated_pnl_is_split_across_the_rows_by_units` |
| R5 | low | `hedge_positions.close_position` / `_cmd_hedge_close` | A same-name hedge on a non-USD line books `pnl_usd` in the quote currency. `mark_row` converts with `fx`, the close does not | Open: today's hedges are USD lines |
| R6 | low | `swing_hedge.store_scan_open` (`swing_hedge.py:297`) | A broad `except` reads any error in a state's `where` as "not live". A typo in a recipe state never fires, silently | Open: narrow to the type-mismatch case or log the state key |
| R7 | low | `research_trim.json` focus for `backwards` / `run_pool` | `corr(...)` on raw moves overflowed on bad quotes in the backtests (`STDDEV_POP out of range`). The same can happen on those kinds; the run stops before deleting (checked behaviour) | Open: use the median / quintile focus before applying those kinds |
| R8 | low | research trim, backtests 9 Sep 2026 run | Trimmed before the sub-cent filter: its outcome means are skewed (universe 24.2% vs median 0.0%) and cannot be redone | Recorded in its `FINDINGS.md` |
| R9 | medium | refresh suite `focus_book` (0004 F7) | Still the slowest step: 248-574 s on 8-11 Dec | Open (0004 follow-up 4) |

Not reviewed line by line:
- `hedge_book.py` (1,286 lines): read were the context, `ratio_row`, `instrument_price` and the plan entry points;
- `hedge_path.py`'s rule engine and `print_scorecard.py`'s statistics: their tests were read;
- the 213 new Ledger entries' wording;
- the design notes and the operator records.

## Tests and checks

- pyflakes on the 13 touched modules: clean. Scan: 0 findings (no guard hits, no invalid JSON, nothing removed).
- **Staged set:** `python -m pytest src/tests -q --ignore=...pool_analyzer.py --ignore=...metric_pattern_analyzer.py` gives 1049 passed, 8 skipped (190 s). With the review fixes (R2, R3, R4) staged on 12 Dec: 1052 passed, 8 skipped (135 s); scan of the final set: 57 files, 0 findings.
- **Pages.**
  - The brief rendered with the Hedge / Hedge detail tabs on 11 Dec (`logs/canvases/20261211/1832_update/brief-20261211.html`).
  - The outlook rendered data-only with `--strict` on the 11 Dec pack: 0 warnings, the print-night tabs present.
- **Refresh timings** (`refresh_*.json`, 8-11 Dec): `hedge` 10.6-20.4 s, `swing_hedge` 3.6-6.7 s, `print_scorecard` 4.9-6.8 s, all rc 0.
- **Storage.**
  - Brief cap estimate (`storage_prune/20261209_151619_estimate`): 22 packs, 1.88 GB.
  - Research trim apply (`research_findings/_runs/20261209_193148_apply` and the earlier stopped runs): 8 runs, 31.63 GB. Each stopped attempt deleted nothing.

## Follow-ups

1. **R2:** after the next signal-lab run, note the IC change from the fix in `findings_log.md`.
2. **R7:** replace `corr()` in the backwards / run_pool focus queries before trimming those kinds (29 GB, not approved yet).
3. **R5, R6** as above. **R9** (focus book runtime) carries over from 0004.
4. After the commit, put its hash in the Commit row and run `patch_scan.py regen`.
