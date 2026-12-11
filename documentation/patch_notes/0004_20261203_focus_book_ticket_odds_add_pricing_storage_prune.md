# Patch 0004: focus book, ticket odds, add pricing, turnover in the beat bar, grid column resizing, storage prune runner

| | |
|---|---|
| Date | 2026-11-24 to 2026-12-03 |
| Commit | `440a251` (base `8f760cb`) |
| Change set | Staged vs HEAD before this pass: 54 files, +14,493 / -1,078 (21 added, 33 modified, none deleted), including the first version of this note and the regenerated files. The storage prune part (12 files, +733 / -45) was written up on 24 Nov; everything else was added on 25 Nov to 3 Dec |
| Scan | `logs/patch_notes/20261203_0802_staged-vs-head/inventory.md` (0 findings); the storage prune part was scanned earlier in `logs/patch_notes/20261124_1633_working-tree-vs-head/inventory.md` |
| Tests | 990 passed, 8 skipped without the two baseline B6 files (954 at HEAD: 36 new tests) |

## Summary

- **Focus book.** `tv_scan_cli.py focus-book` builds the operator's working page for the next two weeks and the month in one command, and the refresh runs it as an optional suite. It writes:
  - a wide table of every US $3B+ name plus the Book, with segment, lens and stretch letters, and progression;
  - lanes found in the data: AI in its own tab beside everything outside it, industries the market prices up and why, estimates the tape has not paid, the lane book's measured lanes, and custom lanes;
  - a focus set with levels, and house / swing tickets priced by their measured odds;
  - the judgment's plan joined to those odds.

  The `focus_book` template is rebuilt around it: one tab per lane, catalysts first, key levels, swing lab, quality upside, shorts, wide ranking, progression and outside. The one-off scan tabs that had piled onto the page moved to the on-demand template `focus_book_scans`.
- **Ticket odds.** `tv_scan_cli.py ticket-odds` lays a ticket's own limit, target and kill (scaled to its volatility) on the panel store's analog price paths. It gives:
  - the odds of a fill, a win and a loss;
  - the win missed by waiting;
  - the dollars over brokerage cash, per reading frame.
- **Add pricing.** `tv_scan_cli.py add-pricing` answers how much to add to a line, at the close or at the band, for it to break even, beat cash or make +10% at the street, fair-value or first target, with risk caps at the kill. It runs as a refresh suite, and the holdings scan now adds an ADD PRICING section.
- **Turnover in the beat bar.** The panel store gains `turnover`; print night gains three Liquidity pointers. A beat-bar variant puts turnover in the positioning cell: the bar sets a print's direction, turnover its size (findings log, 28 Nov).
- **Grid columns resize.** Every grid's columns can be resized; narrowing a column past its own left edge hides it. `tv_scan_cli.py page-assets` gave the 328 grid pages already rendered the new page script without a re-render.
- **Storage prune runner.** `python src/run_storage_prune.py` estimates and applies the storage prune month by month. Both prune tools now give the free slots to US open-hours runs first. This part is unchanged from 24 Nov and is described below.

## What changed for the operator

### Focus book (`tv_scan_cli.py focus-book`, skill `focus-book`, refresh suite `focus_book`)

- **Question.** Where is the opportunity now, in AI and outside it? Why is the market pricing it? At what level do I act? What did tickets like that pay against cash?
- **Run.**
  - `focus-book --pack PACK --line` runs all steps (`data, lanes, set, levels, odds, view, plan`).
  - `--steps plan --page --run-dir RUN_DIR --strict` re-joins an edited judgment and renders the page.
  - `--lane 'key|label|SQL on wide'` (repeatable), `--ids`, `--theme` and the judgment's `pages.focus_book.lanes` add custom lanes and names.
- **Writes.** `PACK/focus_book/focus_book.duckdb` and CSVs:
  - `wide`: 1,760 names on 2 Dec;
  - `lanes` and `screens`;
  - `set` (227 names), `view` and `plan`;
  - `tickets` (917) and `odds` (21,936 rows);
  - `swing_lab`, `swing_names` and `short_lab` (SQL in `config/generic_utils/focus_book_sql/`);
  - `highlights.log` (about 2 KB): read this first.
- **Lanes.** Lane kinds:
  - SEGMENT: the AI tab (chips, data centers, hyperscalers) and the outside tab, always shown;
  - PRICED_UP: an industry whose month beats the floor, with most names over the 50-day, plus a supporting letter;
  - MEASURED: lane-book lanes with a record, live today;
  - UNPRICED: estimates rising while the price lags;
  - CUSTOM.

  Each lane carries `why` letters and a `why_text`. Oil lanes never get a tab (`profile.no_oil`). Two new themes define the AI segments: `chips_semicap` and `datacenter_infra`.
- **Tickets.**
  - House legs: mark or band to T1 and to the street, killed at the bounce kill (or the judgment's kill on a held line).
  - Swing legs: +10% / -7% from a fill at the mark and resting at the nearest support. Shorts take -10% / +7%, and the 50-day with a +10% stop.

  Each ticket is read through ticket odds in four frames: same volatility, recent, before the regime split and since it.
- **Page.** The template `focus_book` (`focus-book-YYYYMMDD`) reads the DuckDB. Its tabs are Plan, Lanes, one tab per lane (`repeat`), Catalysts first, Key levels, Swing lab, Quality upside, Shorts, Wide ranking, Progression and Outside, plus one tab per `extra_tabs` row in the judgment.
- **Daily flow.** The refresh suite `focus_book` runs after `board`, `lane_book` and `journal`. The page renders with `page-all --set all`, or with `--page`. Its Plan shares the Daily's one budget.
- **Limits.**
  - About 7.5 minutes on the refresh (see R1).
  - Lane discovery and the set rules are recipe knobs; see R5.

### Ticket odds (`tv_scan_cli.py ticket-odds`)

- **Question.** If I put on this ticket (a limit or a mark order, a target and a kill), how often did the same stretch, in units of the name's own volatility, fill, win, lose or stay open? What did waiting miss, and what is it worth over cash?
- **Run.** `ticket-odds --pack PACK --tickets T.csv` takes a CSV with `symbol, side, size_usd, mark, limit, target, kill`, plus optional `vol`, `cluster` and `label`. `--line --h 28` prints one line per ticket. The focus book calls it for its own tickets.
- **Writes.** `PACK/ticket_odds/ticket_odds.duckdb`:
  - `tickets`: the input rows with the primary cell per horizon, plus the `rc_*` check cell;
  - `odds`: ticket × horizon (14 / 28 / 56 days) × cell (all, cluster, vol band, cluster × vol band, to Sep / from Oct, recent, cluster × recent).

  Each `odds` row has `p_fill`, `p_run`, `p_win`, `p_loss`, `p_open`, the mean outcome per state, `q10_pct`, `ev_pct` against cash at 4.75% a year, and the dollars on `size_usd` (`missed_usd`, `loss_risk_usd`). The new Ledger keys explain each column.
- **Limits.**
  - It reads closes only, and books a fill at the limit price.
  - Starts overlap: see R3.
  - The store is young, so these are frequencies, not forecasts.

### Add pricing (`tv_scan_cli.py add-pricing`, refresh suite `add_pricing`, holdings scan)

- **Question.** How much do I add, at the close or at the band, so the whole line breaks even, earns the cash rate or makes +10% if the price reaches the street, the forward-value base or the first structure target? How much can I add before the loss at the kill reaches 0.5% / 1% of NAV?
- **Run.** `add-pricing --pack PACK [--ids A,B | --theme T | --csv C] [--levels safety_band.csv] --line`. With no ids it covers every Book line from `PACK/book_risk`; named ids that are not held become new lines.
- **Writes.** `PACK/add_pricing/add_pricing.duckdb`:
  - `lines`: per line its targets, the return at each, the add per hurdle at the close / band, and the risk caps;
  - `solve`: status SOLVED / NO_ADD_NEEDED / OUT_OF_REACH / NEW_LINE;
  - `sizes`: $1k / $2.5k / $5k / $10k adds.
- **Holdings scan.** `run_holdings_scoring_analysis(add_pricing=True)` writes `add_pricing/` beside its exports and inserts an ADD PRICING section before LEGEND in the shortlist log. The manifest records `add_pricing`. An error is recorded there and never fails the scan.
- **Daily flow.** The refresh suite `add_pricing` runs after `board` (0.5 s).
- **Limits.**
  - A SOLVED add is arithmetic, not advice: the polar rule, the letters, the band and the cash floor still decide.
  - Street and fair-value prices quoted for a USD listing are rebuilt on a non-USD line from their percent field.

### Turnover and the liquidity beat bar

- **Panel store.** New feature `turnover`: the 30-day average dollar volume as % of market cap. It is filled on 524,171 of 527,876 rows (29 Mar to 2 Dec), so the history is covered, not only new days.
- **Print night.** New Liquidity pointers: `turnover`, `dollar_vol` and `vol_trend`. The beat bar's `pointer_keys` take the same three.
- **Beat bar variant.** `config/generic_utils/beat_bar_liquidity.json` sets the cell as terciles of the 3-month EPS revision × the 3-month tape × turnover. It runs as the optional refresh suite `beat_bar_liquidity` into `PACK/beat_bar_liquidity`, using the same `beat-bar` CLI with `--recipe` (3.6 s).
- **What it found.** Findings log, 28 Nov: estimates cut + tape down + heavy turnover paid +4.64 on a beat and -1.30 on a miss (n 194, t 4.1). The same set-up at thin turnover paid +0.50 on a beat.

### Grid column resizing (renderer) and `tv_scan_cli.py page-assets`

- **Use.**
  - Drag a header's right edge to resize a column.
  - Drag it past the column's own left edge, into the previous column: the column fades with "Release to hide <column>", and it is hidden on release. The Columns menu brings it back.
  - Double-click the edge for the natural width. **Columns → Natural widths** clears all widths, and Reset clears them too.
  - Widths are remembered with the order and the hidden columns (localStorage `w`), and they follow a moved column.
  - The last visible column cannot be hidden.
- **Old pages.**
  - `tv_scan_cli.py page-assets [--root logs/canvases] [--dry-run]` swaps only the embedded style and script of every grid page. Tables, text and file times are kept, so the index order stays the same.
  - Run once before this note: 328 pages upgraded, and a second pass found all 328 current.
  - 37 pages from 22-23 Oct predate the `data-page` marker and were skipped; they need a re-render.
- **Other renderer hooks** (used by the focus book templates):
  - a tab's `repeat` gives one tab per data row or judgment item, filling `{row.<field>}`;
  - a table's `screens_from` appends the screens a tool wrote;
  - `hide_empty` drops a table whose source has no rows;
  - `tone_for` tones a cell by its first word (`NEW (event 3 Dec, split)` → NEW).

### Storage prune runner (`src/run_storage_prune.py`, paste STORAGE PRUNE)

- **Question.** How much would capping the stored runs free, month by month, and how do I apply it safely?
- **Run.**
  - `python src/run_storage_prune.py` estimates every month.
  - `--months 2026-03,2026-04` or `--from 2026-03 --to 2026-10` narrow the range.
  - `--flows allfields,edge,mtp,finproj` picks the flows.
  - `--months YYYY-MM --apply` applies.
  - `--keep 3`, `--max-full 2`, `--no-prefer-open` and `--keep-backups` override the defaults. The paste block says to ask before using them.
- **Writes.** `logs/tradingview_analysis/storage_prune/<stamp>_<estimate|apply>/`:
  - `report.md`: the per-month table, skipped days, unreadable run folders, the apply command for each month with something to free, and the paste block filled with the months;
  - `months.csv`: per month × flow, plus a `total` row;
  - `days.csv`: per day, the kept runs and why;
  - `report.json`.
- **Estimate.**
  - All-fields freed bytes are scaled per run (`estimate_day`). They over-count slightly, because a rewrite also drops free blocks.
  - Flow bytes are exact, because run folders are removed whole.
  - `changed_by_open` counts the days where the open-hours order keeps a different set than the old order.
  - `freed_before` comes from `_prune_log.jsonl` (all-fields: the DuckDB file only) and from `_flow_runs_prune_log.jsonl`. Flow records written before this patch have no per-day bytes, so they are listed as lines and never split by guess.
- **Apply.**
  - Each month runs `prune_all_fields_day_runs(..., keep_backup=True)` on its days, then `prune_flow_runs(..., keep_backup=True, days=...)` per flow.
  - When every check of the month passed, the runner deletes that month's `.prune.bak` files and the `_prune_backup/<stamp>/` folder this run made, and nothing else.
  - The first failed check stops the run, and that month's backup stays.
- **Limits.**
  - Today's day and runs written in the last hour are skipped.
  - It never reruns a producer.
  - Not in the refresh graph (a CLAUDE.md line says to apply only on the user's word).
- **Runtime.** 14.6 s for the full estimate (166 day folders, 341 run folders).

### Open hours first in both prune tools

- **All-fields** (`trading_view_all_fields_prune_runs.choose_runs`). After the newest full run and the newest run:
  1. the further full slots take open-hours full runs first;
  2. then open-hours focused runs, newest first (`open_hours`);
  3. then the old phase spread (last pre-market / after-hours / overnight run) when the day still has room;
  4. then the newest of the rest.
- **Flows** (`flow_runs_prune.choose_runs`). After the protected runs (reader picks, the pack's sources):
  1. the newest open-hours run of each kind (`open_<kind>`);
  2. then the open-hours runs (`open_hours`);
  3. then the newest.
- **Open hours** means `session_marks.us_phase` = cash, 09:30-16:00 New York on weekdays, from the run's start stamp. Market holidays are not in the clock.
- **Effect.**
  - On 23 Nov (12 focused runs), the new order would have kept 23:00 (newest), 20:57 and 20:35. The old order kept 23:00, 20:57 and 11:35 (pre-market).
  - On 24 Nov (3 runs) the set is the same.
  - Days already pruned do not change: their dropped runs are gone.
- **`--no-prefer-open`** on both tools and the runner restores the old order.

## Feature changes

| feature | change | parts | what a user of it must know |
|---|---|---|---|
| `focus_book` | added | module, recipe, SQL folder, CLI `focus-book`, refresh suite, tests, skill `focus-book`, Ledger keys, daily-operator-scan step 7c4, daily-update step 5 | One command builds the data; the page reads it. About 7.5 min on the refresh |
| `(page) focus_book` | updated | template rebuilt | **Tabs changed:** Two weeks, Month lanes, Bounce tiers, Up-slope, Media protocol, Unpriced, Selloff and bottoms, Memory and NASDAQ:MU, AI lane, Rules and Sources left the page. Lanes, one tab per lane, Catalysts first, Key levels, Swing lab, Quality upside, Wide ranking and Progression came in. It now `requires` `PACK/focus_book/focus_book.duckdb`, so a pack without the suite skips the page |
| `(page) focus_book_scans` | added (on demand) | template | The old one-off scan tabs, each reading a recorded scan in `PACK/analysis_scans` (a note when that scan did not run). Not in `templates_all`: render with `page --template focus_book_scans` |
| `ticket_odds` | added | module, recipe, CLI `ticket-odds`, tests, Ledger keys | Odds of the ticket's own levels on analog paths; no ranking, no course |
| `add_pricing` | added | module, recipe, CLI `add-pricing`, refresh suite, tests, holdings scan hook | The holdings scan now writes `add_pricing/` and an ADD PRICING section by default (`add_pricing=False` turns it off) |
| `beat_bar` (recipe) / refresh suite `beat_bar_liquidity` | updated / added | `beat_bar.json` pointer keys, new recipe `beat_bar_liquidity.json`, refresh suite | Same CLI, second recipe; output `PACK/beat_bar_liquidity` |
| `panel_store` (recipe) | updated | feature `turnover` | New store column, filled over the whole history |
| `print_night` (recipe) | updated | Liquidity pointers `turnover`, `dollar_vol`, `vol_trend` | Three more pointer rows in matrix / pointers / cells |
| `canvas_page` | updated | column resize, `upgrade_page_assets`, CLI `page-assets`, `repeat` / `screens_from` / `hide_empty`, `tone_for` | Grids resize and hide by drag; old pages upgrade in place |
| `run_storage_prune` | added | runner, test file, paste block, run catalog, CLAUDE.md, `main.py` comment | Estimate by default; `--months YYYY-MM --apply` per month; backups are temporary |
| All-fields prune (`trading_view_all_fields_prune_runs.py`) | updated | `choose_runs`, `plan_day`, `estimate_all_fields_prune`, `prune_all_fields_day_runs`, CLI | **Default changed:** free slots go to open-hours runs before the phase spread. The pre-market run survives only when the day has more room than open-hours runs. New keep reason `open_hours`; `--no-prefer-open` |
| Flow-run prune (`flow_runs_prune.py`) | updated | `FlowRun.phase`, `choose_runs`, `plan_flow`, `prune_flow_runs`, CLI, log | **Default changed** the same way (`open_<kind>`, `open_hours`); new `days=` filter; the log records `per_run` day and bytes |
| Themes | updated | `chips_semicap`, `datacenter_infra` | The focus book's CHIPS and DC_INFRA segments |

Nothing was deprecated or removed. The focus book's old scan tabs moved to `focus_book_scans`, which is recorded as `on_demand` in `lifecycle.json`.

## Technical changes

| area | added | modified | deleted | lines |
|---|---|---|---|---|
| page templates | 1 | 1 | 0 | +8,050 / -981 |
| generic_utils | 3 | 0 | 0 | +1,802 / -0 |
| Ledger | 0 | 1 | 0 | +1,526 / -1 |
| recipes (incl. 6 focus book SQL files) | 10 | 7 | 0 | +893 / -1 |
| tests | 4 | 4 | 0 | +724 / -11 |
| runners | 1 | 0 | 0 | +410 / -0 |
| patch notes | 1 | 5 | 0 | +245 / -35 |
| page renderer | 0 | 1 | 0 | +202 / -12 |
| CLI (tv_scan_cli) | 0 | 1 | 0 | +178 / -0 |
| documentation (market insights) | 0 | 2 | 0 | +159 / -0 |
| data_analysis_scripts | 0 | 3 | 0 | +152 / -32 |
| skills | 1 | 3 | 0 | +87 / -1 |
| prompts | 0 | 2 | 0 | +32 / -0 |
| Book config | 0 | 1 | 0 | +28 / -1 |
| main.py | 0 | 1 | 0 | +3 / -2 |
| CLAUDE.md | 0 | 1 | 0 | +2 / -1 |

### `src/generic_utils/focus_book.py` (new, 1,037 lines)

- **Steps.** `build_focus_book(pack, steps=...)` runs `data → lanes → set → levels → odds → view → plan`. A later call can rerun only some steps; the rest are read back from `focus_book.duckdb` (`_read_tables`).
- **`data`.**
  - `store_mapping` fills the SQL files in `config/generic_utils/focus_book_sql/` (`swing_lab`, `swing_names`, `progression_panel`, `qv_live`, `short_lab`, `journal_prev`) from the recipe: regime split, swing and own windows, the washout day from `low_day_auto`, the AI case and the floor.
  - `build_wide` joins `board.names` (floor plus `in_book`) with the progression panel, the journal's last snapshot and call, the qv lanes and `lane_book.names`. Letters come from `letters_sql`; segments from `segment_case`.
  - Optional inputs that lack a column read as NULL (`ref`).
- **`lanes`.** `discover_lanes` builds segment lanes, `industry_lanes` (PRICED_UP / UNPRICED with `why` letters), `measured_lanes` (from the lane book) and custom lanes (`parse_lane_arg`, the judgment). `why_text` writes each lane's sentence and `lane_screens` its screens.
- **`set`.** `focus_set` takes the Book, plan names, the top names per tabbed lane (the recipe's `focus_set.long` / `basic` filters), catalysts and shorts. Each row gets a `role` and a `rule`.
- **`levels`.** Runs `name-levels`.
- **`odds`.** `make_tickets` builds the house and swing legs, then `ticket_odds.build_ticket_odds`; `_odds_pivot` makes one column per frame.
- **`view`.** `build_view` adds supports and resistances, the swing record and `play`.
- **`plan`.** `plan_input` / `build_plan` read `pages.focus_book.blocks.plan_rows`, scaled to each plan row's size.
- **Output.** `highlights` writes `highlights.log`; `write_focus_book` writes the run export.

### `src/generic_utils/ticket_odds.py` (new, 369 lines)

- `load_store` reads the store's `features` (symbol, ind, as_of, close, split segment, `rvol_20`, mcap) on the recipe's exchanges, with the cluster flag from `downside_risk.cluster_members`.
- `build_paths` returns forward log paths per start, as a starts × steps array that stops at a symbol or split-segment change, plus the days left in the segment.
- `evaluate` returns the state, profit and days per start. It handles mark vs limit orders, a run before the fill, the first close through the target or the kill, and incomplete windows (-1).
- `summarize` writes one cell's odds and dollars.
- `build_ticket_odds` loops over tickets × horizons × cells.

### `src/generic_utils/add_pricing.py` (new, 396 lines)

- `solve_add` reuses `recovery_ladder.add_to_break_even_at` at target / (1 + hurdle). `risk_cap_usd` gives the largest add whose loss at the kill is b% of NAV.
- `resolve_targets` / `_clean_levels` rebuild USD-listing targets on non-USD lines.
- `build_add_pricing` writes `lines`, `solve` and `sizes`.
- `levels_from_pack` reads `board/names.csv`, extra level CSVs, and the live premarket price (only when `us_phase` is pre).
- `holdings_add_pricing` / `add_pricing_text` serve the holdings scan.

### Renderer, CLI, refresh, holdings scan

- **`canvas_page.py`.**
  - New: `tone_for`, `_row_sub`, `_data_rows`, `_screen_from_row`, `expand_tabs`, `upgrade_page_assets`, `_GRID_TABLE`.
  - `resolve_table` / `resolve_cards` tone through `tone_for`. `build_page` honours `hide_empty`. `_fill_block` takes `screens_from`. `render_template` expands `repeat` tabs.
  - CSS and JS: the resize grip (`span.rz`), `widths()`, which writes one generated style element per grid on `nth-child` positions, `rszApply` / `endResize`, the "Natural widths" button, and `w` in the saved layout.
- **`tv_scan_cli.py`.** `_cmd_ticket_odds`, `_cmd_add_pricing`, `_cmd_focus_book` and `_cmd_page_assets`, each with a subparser.
- **`daily_refresh.json`.** Optional suites:
  - `beat_bar_liquidity`, after `week_plays`;
  - `add_pricing`, after `board`;
  - `focus_book`, after `board`, `lane_book` and `journal`.
- **`trading_view_holdings_scoring_analysis.py`.**
  - `_export_add_pricing`: a broad `except` that records the error.
  - `_write_shortlist_log(extra_sections=...)`, which inserts before LEGEND.
  - `run_holdings_scoring_analysis(add_pricing=True, add_pricing_pack_dir=None)`.
- **Ledger** (`canvas_ledger.json`, +1,526 lines). About 180 new entries: the ticket odds columns (`p_fill` … `ev_cash_usd`), the focus book's lens and stretch letters, lane kinds, `play`, roles and the frames, plus `PARK`. `letter_coded_headers` was extended.

### Data and documentation (operator records, not code)

- **`catalyst_calendar.json`** (+81): dated OUTSIDE rows from 25 Nov to 18 Dec (PCE + GDP, the NASDAQ:NVDA 10-Q, quad witching and others).
- **`sentiment_outside.json`** (+153): 18 outside readings, 24 Nov to 2 Dec (fear / greed, VIX, Fed December odds, 10-year yield, Brent, PCE, GDP, foreign index closes).
- **`findings_log.md`** (+102): ten dated entries, 25 Nov to 2 Dec (quality-value lanes, the AI dip, liquidity and the beat bar, ticket odds, stretched shorts, the +10% swings).
- **`regime_playbook.md`** (+57): two updates (24 Nov, the failed thrust; 25 Nov, the month's record).
- **`current_holdings.json`**: the operator's Book. It is the record; no sizes are given here.

### `src/run_storage_prune.py` (new)

| function | what it does |
|---|---|
| `allfields_days` | Calls `plan_day` per file, `focused_row_bytes` once, and `estimate_day` for days over the rule. Bytes now = DuckDB + `parquet/` + `runs/` |
| `flow_days` | Calls `plan_flow` per flow, with exact bytes |
| `month_rows` | Aggregates per month and flow, plus a `total` row |
| `logged_freed` | Reads the two tool logs |
| `paste_block` | Reads the STORAGE PRUNE block from `agent_copy_paste.txt` (one copy of the wording) and fills the months |
| `render_report` | Writes `report.md` |
| `_apply_month` | Prunes one month with temporary backups, then deletes them once every check passed |
| `run`, `run_storage_prune_local_main` | Entry points |

`data_dir`, `roots` and `logs_dir` are injectable, so the tests run on temporary folders.

### `trading_view_all_fields_prune_runs.py`

- New: `OPEN_PHASE = "cash"`, `open_first`.
- `choose_runs(..., prefer_open=True)`; the flag is threaded through `plan_day`, `estimate_all_fields_prune` and `prune_all_fields_day_runs`, plus `--no-prefer-open`.
- The module docstring now gives the order in four steps.

### `flow_runs_prune.py`

- New: `OPEN_PHASE`, and the `FlowRun.phase` property (`us_phase` on `created`).
- `choose_runs(..., prefer_open=True)`.
- `plan_flow(..., prefer_open, days)`: reader picks are still taken across all days, and the filter applies after.
- `prune_flow_runs(..., prefer_open, days)`; the report carries `prefer_open`.
- Each log record gains `per_run: {run: {day, bytes}}`.
- `--no-prefer-open`.

### Words and tests

- **Words.** `agent_copy_paste.txt` (STORAGE PRUNE block), `run_catalog.txt` (STORAGE PRUNE entry), CLAUDE.md (one Refresh-and-update line, which closes 0003 R13), `main.py` (the prune comment).
- **Tests.**
  - The old expectations stay as `prefer_open=False` cases.
  - New all-fields tests: open-first fill, open then spread, the second full slot, no open runs.
  - New flow tests: open after protected, newest of kind, days filter.
  - `test_storage_prune.py`: the estimate writes only the report; an apply leaves no backup.
- **Fixture fix.** The `_fin` fixture now sets mtimes from the name stamp.
- **Tests added after 24 Nov** (27 more methods):
  - `test_focus_book.py` (13): letters SQL, the segment case, industry lanes and their why, lane tabs (AI absorbed, oil skipped), a custom lane first, lane tags and screens, set roles, judgment kills, long / short / held tickets, NaN text, plus the renderer hooks `repeat`, `screens_from` / `hide_empty` and `tone_for`;
  - `test_ticket_odds.py` (5): a mark long's win / loss / open, a limit long's run / fill / no-fill, a short on a faller, an incomplete window left unread, the summary dollars;
  - `test_add_pricing.py` (7): break-even and hurdle on one solver, the risk cap, held / candidate / non-USD lines, extra level CSVs, the holdings export (folder and shortlist section, an error recorded instead of failing, a Book with no priced line);
  - `test_canvas_page.py` (2): the resize markers and `upgrade_page_assets` (dry run vs apply, skip reasons, mtime kept, idempotent).
- **Words.**
  - Skill `focus-book` (new).
  - `daily-operator-scan` step 7c4 and `daily-update` step 5 (the focus book).
  - `canvas-ledger`: the list of templates.
  - CLAUDE.md: the grid sentence (resize) and `page-assets`.

## Review

| # | severity | where | finding | status |
|---|---|---|---|---|
| F1 | medium | `src/tests/test_flow_runs_prune.py` `_fin` (from 0003) | `test_plan_keeps_reader_picks_and_kinds` failed about 1 run in 8. The fixture's finproj DuckDB files were written in the same clock tick, so the newest-by-mtime reader (`forward_value.discover_latest_projection_db` rule) sometimes picked `finvalue_…174036Z` over `…174058Z`. Test-only: real runs are minutes apart | Fixed: mtime from the name stamp; 25 / 25 repeats pass |
| F2 | low | `pattern_analysis/` in the all-fields folder | 57 GB that no prune covers: two June pattern-study runs (`scan_period_close_forward_tracking_29mar_15jun2026_*`: a 10.7 GB pooled DuckDB plus rolling-window pools of 1.5-1.9 GB each; 466 files). This is the gap between the folder (401.4 GB) and the runner's all-fields total (341.1 GB); every day folder matches the runner within 50 MB | Slimmed on 25 Nov at the operator's word (see "Applied on 25 Nov" below): 59.34 GB of intermediates deleted, 0.93 GB kept. Not deleted whole, because the daily `prediction` producer reads `aggregates/all_fields_pattern_aggregate.duckdb` for `regime_context_scores` (about 5,050 rows per run) |
| F3 | low | `run_storage_prune.logged_freed` | Flow log records written before this patch (the three of 24 Nov, 1.12 GB) have no per-day bytes. They are listed as lines rather than months. All-fields `freed_before` counts the DuckDB file only (not the `parquet/` re-export or the removed `runs/<id>/`), so it understates | Open, by design (no guessed split); new records carry `per_run` |
| F4 | low | `choose_runs` (both) | Open hours first trades away the pre-market run on busy days: it stays only when the day has fewer open-hours runs than free slots. `post-earn` `session --prior-run` on a pruned day then has no pre-market run. Market holidays read as sessions (`us_phase` has no holiday calendar) | Open: the requested default; `--no-prefer-open` restores the old order |
| F5 | low | runner, both tools | Still manual: nothing in the refresh graph runs them, so busy days pile up again (23 Nov had 12 runs) | Open (0003 follow-up 6) |
| F6 | low | `allfields_days` | Today's day file is skipped before its runs are read, so `days.csv` shows `runs` 0 with `skipped` = today, and November's kept-run count leaves today out | Open, cosmetic |
| F7 | medium | refresh suite `focus_book`; `ticket_odds.build_ticket_odds` | It is the slowest step on the refresh: 454.6 s in `refresh_20261202_2159_utc`, the last 7.5 minutes of a 13-minute run (21:59:16 to 22:12:23; the next slowest is `anatomy` at 89 s). The odds step calls `evaluate` once per ticket × horizon over every analog start: 917 tickets × 3 horizons = 2,751 passes over all starts (141,703 analog starts: 84 of the store's 167 files, US $2B+ with a volatility). UPDATE reruns it too | Open (follow-up 5) |
| F8 | low | `ticket_odds.summarize` | `n` counts overlapping starts: one name every 2 files, with windows of 14-56 days, so `n` overstates the independent sample. `n_days` and `n_names` are in `odds`, but the focus book's view shows `n` and `p_*` | Open: read `n_days` before a `p_win` |
| F9 | low | `ticket_odds.summarize` `ev_pct` | A WIN or LOSS that closes early earns nothing for the rest of the horizon, while `cash_pct` earns the whole horizon. This understates `ev_cash_pct` for tickets that close early, by up to 4.75% × remaining days / 365 (at most about 0.7 pp at 56 days) | Open, small |
| F10 | low | `focus_book.low_day_auto`; three recipes | Knobs repeated as literals: the washout day reads a US $2B+ median (`mcap >= 2e9` in the SQL, stated in the recipe note), while the book's universe is $3B+ (`universe.mcap_b_min` 3). The cash rate 4.75% sits in `ticket_odds.json`, `focus_book.json` and the `add_pricing.json` hurdle | Open: one `cash_rate_pct` for the three and a `low_day_mcap` knob |
| F11 | low | `focus_book.json` `focus_set` | Set eligibility (`min_pt_up` 15, `max_det` 1, `mcap_b_min` 5, `min_lens_with_q` 4 …) sits in a generic_utils recipe. That is the same pattern as board / lane_book, and each set row carries the `rule` that brought it in. Not a ranking, and nothing in `ranking.py` | Open, accepted pattern |
| F12 | low | CLAUDE.md (the "Focus book (on demand)" line), `run_catalog.txt` | That line still describes the 1 Dec page: `pages.focus_book` focus / book tables, the MU / memory and AI-lane tabs, and lanes from `PACK/analysis_scans` (`tv_scan_cli.py focus`). Those are now the `focus_book_scans` template; the focus book itself is `focus-book` plus the lean template. `add-pricing` and `ticket-odds` have no CLAUDE.md or run catalog line (blank wiring cells in the scan) | Open (follow-up 6) |
| F13 | low | `canvas_page._data_rows` | A `repeat` / `screens_from` source error returns `[]` when the message contains "does not exist" or "not found" (an older pack without the table), and raises otherwise. A typo in a column name that DuckDB reports as "not found" also yields no tabs, silently | Open |
| F14 | low | `upgrade_page_assets` | The 37 pages from 22-23 Oct have no `data-page` marker and keep the old script (no resize) until re-rendered | Open, by design (the swap refuses pages it cannot recognise) |

Not reviewed:
- Operator records: `catalyst_calendar.json`, `sentiment_outside.json`, `findings_log.md`, `regime_playbook.md`, `current_holdings.json`. Their content is the operator's; only the JSON parse and the new keys were checked.
- The two page templates line by line (`focus_book.json` +2,816 / -981, `focus_book_scans.json` +5,234). The focus book rendered in four 2 Dec runs (`logs/canvases/20261202/{1633_full,1733_update,2005_update,2212_update}/focus-book-20261202.html`); they were not re-rendered for this note.
- Each of the ~180 Ledger entries' wording.
- Of `focus_book.py`, these were read: `build_wide`, `store_mapping`, `low_day_auto` and the module contract. Lane discovery, `focus_set` and `make_tickets` were read only for their recipe knobs; their tests cover them.
- The two unreadable edge runs of 27 Jul (`edge_latest_500m_full_parent_20260727_1501_utc_*`), which both tools leave alone.

## Tests and checks

- `python -m pytest src/tests/test_storage_prune.py src/tests/test_flow_runs_prune.py src/tests/test_all_fields_prune_runs.py src/tests/test_all_fields_prune_validate.py -q`: 30 passed (25 / 25 repeats after F1).
- `python -m pytest src/tests -q --ignore=...metric_pattern_analyzer.py --ignore=...pool_analyzer.py`: 963 passed, 8 skipped (130 s).
- pyflakes on the three modules: clean. Scan: 0 findings.
- **3 Dec, the whole staged set.**
  - `python -m pytest src/tests -q --ignore=...metric_pattern_analyzer.py --ignore=...pool_analyzer.py`: 990 passed, 8 skipped (143 s).
  - pyflakes on `focus_book.py`, `ticket_odds.py`, `add_pricing.py`, `canvas_page.py` and `run_storage_prune.py`: clean. Scan `20261203_0802`: 0 findings.
- **Refresh timings,** `refresh_20261202_2159_utc`, the first run with all three new suites: `focus_book` 454.6 s, `beat_bar_liquidity` 3.6 s, `add_pricing` 0.5 s. The earlier 2 Dec runs (16:33, 17:28, 19:59) had the other two suites, which took 3.1-4.3 s and 0.4-0.5 s.
- **Store coverage:** `turnover` is filled on 524,171 of 527,876 feature rows, 29 Mar to 2 Dec, across all 167 files.
- **Resize** (before this note):
  - headless Chrome drove a synthetic grid through widen, narrow, minimum width, the fade and cancel, hide on release, saved and restored widths, a width following a moved column, double-click, Natural widths, Reset, the last-column guard and header moves;
  - it also drove every grid on two upgraded real pages: 36 on `daily-focus` (28 Oct) and 52 on the 13 MB `outlook` (4 Nov);
  - no script errors.
- **Real estimate**, `python src/run_storage_prune.py` at 16:27 / 16:29 UTC (report `logs/tradingview_analysis/storage_prune/20261124_162915_estimate/report.md`). Every month from March to November had 0 days over the rule and 0 GB to free:

  | month | on disk | already freed (logged) |
  |---|---|---|
  | March | 3.5 GB | 0 |
  | April | 23.5 GB | 0 |
  | May | 22.9 GB | 0 |
  | June | 46.2 GB | 0 |
  | July | 73.9 GB | 1.14 GB |
  | August | 77.5 GB | 13.54 GB |
  | September | 58.6 GB | 3.31 GB |
  | October | 44.2 GB | 5.41 GB |
  | November | 18.7 GB | 6.52 GB |

- Read-only what-if on 24 Nov's three runs: both orders keep the same set.

### Applied on 25 Nov (data only, no code change)

- **Storage prune.** The estimate at 09:58 UTC (`storage_prune/20261125_095858_estimate/report.md`) had one day over the rule, 24 Nov (6 focused runs), now that it is no longer today; every other month was at 0. `run_storage_prune.py --months 2026-11 --apply` (`20261125_095925_apply`) kept 19:05, 19:11 (open hours) and 21:59 (newest), and dropped 10:20 (pre), 15:53 and 16:19. The day file went from 0.51 GB to 0.22 GB; 40 of 40 checks and the 1,637-file fingerprint passed; no backup was left. The edge, MTP and projection flows had nothing over the rule.
- **`pattern_analysis/` (F2), coverage.**
  - The study `29mar_15jun2026_b108820e` covers 54 days (29 Mar to 15 Jun), 5,716 symbols, 3,403 predictor fields: one period return plus 21 rolling 8-day windows.
  - The panel store covers the same 54 days and runs on to 24 Nov (160 days, 4,032 symbols on the US $1B+ floor). It feeds signal lab, anatomy and the alpha model at 1 to 56 days, so as a research question the study is superseded.
  - Readers in the repo: the regime-context overlay (live, every `prediction` run: `aggregates/all_fields_pattern_aggregate.duckdb`, 25 MB); `trading_view_field_taxonomy_builder` (the rolling-window `period_field_performance_patterns.parquet`); `trading_view_scan_period_ticker_watchlist` and `trading_view_all_fields_upside_edge_research` (`period_total/period_analysis_input.duckdb`). The June scripts under `scripts/` read the same files.
  - Nothing reads the `pool/pooled_all_fields_patterns.duckdb` files: the analyzer writes them as views for interactive SQL. Nothing reads the per-window `period_analysis_input.duckdb` copies either, except the resume script when the study is rebuilt.
- **Slim (approved by the operator).**
  - Deleted 106 files, 59.34 GB: 44 pool files (42.66 GB), 21 rolling-window input copies (13.26 GB), and the 5-day test run `08jun_12jun2026_88ed0c38` (3.43 GB, which no code names).
  - Kept 360 files, 0.93 GB, including the test run's advised-conclusions note.
  - Checks, all passed: the kept files are unchanged (size, mtime); the overlay weights load (5); the period input, progression and boundary-return DuckDBs open; the 21 window summaries are present. No backup was taken: the drop set is intermediate output that the analyzer rebuilds from the day files, which are still on disk.

## Follow-ups

1. **Regime-context weights are a frozen Mar-Jun fit (F2).** `config/regime_context/mar_jun_2026_risk_on_v1.json` still weights the daily `regime_context_scores` from the 29 Mar-15 Jun risk-on study. A refit on the panel store (Mar-Nov, signal-lab IC per field) would replace the study's last live tie. If the study itself is ever rerun instead, cap it like the flow prune (newest run per study) and skip the pools unless asked.
2. **Wire the prunes (F5).** An optional post-refresh step: `run_storage_prune.py --months <previous month> --apply` once a week, never today. It needs the user's go-ahead, because it deletes data.
3. **Holiday calendar (F4).** If an exchange holiday list lands in `session_marks`, `us_phase` should return `closed` on those days. Both prune tools pick that up without change.
4. **Focus book runtime (F7).**
   - Batch the odds: one `evaluate` per distinct (fill, target, kill, sign) in volatility units and horizon. House legs at the same stretch repeat across names.
   - Or cut starts per cell before `evaluate`.
   - Or run the `odds` step only on a full Daily, with UPDATE reading it back (`--steps data,lanes,set,view,plan`).
   - Measure against the 454.6 s baseline.
5. **Words (F12).**
   - Rewrite CLAUDE.md's "Focus book (on demand)" line: the `focus-book` command, the lean template, and `focus_book_scans` for the old scan tabs.
   - Add `add-pricing` and `ticket-odds` lines to CLAUDE.md and `run_catalog.txt`.
6. **Recipe knobs (F10).** One cash rate for `ticket_odds`, `focus_book` and `add_pricing`, and a `low_day_mcap` knob.
7. **Ticket odds sample (F8, F9).** Show `n_days` beside `p_win` on the focus book's view, and credit cash for the days after an early WIN / LOSS.
8. After the commit, put its hash in the Commit row and run `patch_scan.py regen`.
