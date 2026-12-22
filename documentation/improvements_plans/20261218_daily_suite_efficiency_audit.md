# Daily suite and agent workflow audit (18 Dec 2026): tokens, storage, run time

Scope: the daily refresh graph (`run_daily_refresh.py`, `config/generic_utils/daily_refresh.json`), the generic tools an agent
calls in a Daily / UPDATE (judgment skeleton, page-all, capital-plan, name-levels, lane-book, print-night, week-plays), the
files an agent reads, and what a refresh leaves on disk. Every number below was measured on 17-18 Dec 2026 runs; nothing was
estimated without saying so.

## 1. Where the time and tokens go (measured)

| Item | Measure | Source |
|---|---|---|
| Refresh wall time (no producers) | about 11 min (18 Dec 13:02-13:13 UTC), about 17 min with an UPDATE replay (17 Dec 20:02-20:19) | `refresh_*/refresh.json` |
| Suite CPU per refresh | about 1,200 s summed over 50 steps | same |
| Largest steps | focus_book 571 s (17 Dec, 1,065 tickets) / 217 s (18 Dec, 637 tickets), anatomy 108, signal_lab 78, alpha_model 61-75, gmv 50, playbook 39, lane_book 27, compile 24 | same |
| UPDATE replay of recorded scans | 38 scans, 327 s per UPDATE (17 Dec): mostly one-off lane-book / name-levels runs from earlier days that no page read | `refresh_20261217_2002_utc/refresh.json` `update.replayed` |
| Files loaded into every session | CLAUDE.md 51.6 KB (about 13k tokens), MEMORY.md 4.8 KB | `wc -c` |
| Daily reading | briefing_pack.md 24 KB (5 KB of it one line: the MTP avoid list as Python dicts), skills 9-17 KB each (daily-operator-scan 17 KB) | same |
| Suite highlights | 188 KB across 30 suites; anatomy 27 KB, signal_lab 13.6, evidence_scan 12.4, hedge 11.2 | `PACK/*/highlights.log` |
| Outlook day summary | the 21 Dec cell repeated the Nasdaq-100 text once per symbol: about 2.5 KB in one cell | `PACK/outlook` `days.other` |
| Storage, logs/ | about 580 GB: all-fields day files 336 GB, prediction 140 GB, edge 30 GB, briefing packs 20 GB (174 packs, about 115-200 MB each; 8 on 17 Dec), canvases 2.1 GB | `du` |
| One pack (18 Dec) | 199 MB: signal_lab 23.5 MB, playbook 15, evidence_scan 13.8, focus_book 13.1, briefing_pack.duckdb 9.5, call_audit 8.5, anatomy 8.1, briefing_pack.json 6.2 | `du` |

## 2. Changed in this pass (working tree, not committed)

| # | Change | Effect (measured) | Test |
|---|---|---|---|
| 1 | `ticket_odds.evaluate`: z, its running max / min and each start's window length are built once per paths (`_side_cache`, `_window_cache`) and every first hit is read off them; the mask read stays as `_evaluate_masks` (fallback when a window is not a prefix, and the test reference). `summarize` counts names / days with a bincount. `build_paths`' last-day loop is vectorised. | focus_book odds + view + plan on 18 Dec (637 tickets): 298.7 s -> 151.9 s, the 15,096 odds rows identical; 300 tickets of 17 Dec: 83.8 s -> 43.5 s, identical | `test_ticket_odds.py` (fast vs mask on random walks with symbol, split and calendar gaps; last-day loop) |
| 2 | `judgment-skeleton` / `run_operator_day` carry only the recorded scans a selected template reads (output stem in the template text) or marked `"keep": true` (`judgment_tools.carry_scans`); `--carry-all-scans` keeps the old behaviour; the CLI prints what it dropped | On 17 Dec's judgment: 0 of 37 recorded scans carry (no core or on-demand template reads them; checked against all 22 templates); at 17 Dec's replay cost that is the 327 s (5.5 min) per UPDATE. A scan today's pages need is recorded again that day (18 Dec: print_night_today) | `test_lean_tools.py` |
| 3 | `week_plays.post_event`: on the reaction morning before the US open the premarket change stands in for the reaction (as after hours does on the print night) | correctness: on 18 Dec NASDAQ:MU (-5.9% premarket after a beat) sat in "bought 5%+" because the pre-print session (+7.2%) was read as the reaction; now "beat, sold 5%+" | `test_week_plays.py` |
| 4 | `catalyst_outlook` `days.other`: one entry per distinct event text, its symbols listed once | the 21 Dec cell 2.5 KB -> 401 characters | `test_catalyst_outlook.py` |
| 5 | `compile.py` pack md: the MTP avoid line lists ids only, first 15, `(+N more: pack json mtp.avoid)` | about -4.7 KB per briefing_pack.md read (the JSON keeps the full list) | pyflakes |
| 6 | `winners_anatomy.highlights_text`: top 6 stable patterns per horizon and side (was 12); every pattern stays in `anatomy.duckdb` `pair_lift` | about a third off the largest highlights file (27 KB) | `test_winners_anatomy.py` |
| 7 | Brief coverage: `earnings_week.json` weeks 3, beat bar W0-W2, brief Earnings tab W0-W2 with a W2 screen and a new **Next 3 weeks** tab (outlook `days` + `events`, `pages.brief.blocks.calendar_read`); the W0 / W1 literals in `earnings_week` summaries and the CLI line now follow the window | the operator ask (current week and the next two) | renders strict, 0 warnings |

Full suite: 1,133 passed, 8 skipped; the 3 failures and 4 errors are the baseline B6 files (prediction pool analyzer, all-fields metric pattern analyzer), unchanged.

## 3. Proposals (ranked by payoff; each needs the operator's word)

| # | Proposal | Payoff (estimate unless noted) | Risk / cost |
|---|---|---|---|
| P1 | **Slim CLAUDE.md** to an index (environment, invariants, the skill table, one line per tool pointing at its skill / `capability_index.md`); move the long per-tool paragraphs (refresh, focus book, lane book, event risk, outside flow ...) into their skills | 51.6 KB -> about 12-15 KB: about 9-10k tokens off every session and every subagent | the file is the operator's; skills must carry what moves |
| P2 | **Cache the store-history half of signal_lab, anatomy, alpha_model, evidence_scan, call_audit** per (store's last labelled day, recipe hash); an UPDATE the same day recomputes only today's live rows | about 3-4 min off each UPDATE and 50-60 MB per pack (measured step times; split not built) | design work; the live / history split differs per suite |
| P3 | **Prune packs** with the existing opt-in tool: `python src/run_storage_prune.py --flows packs` (max 3 per day; keeps the judgment's and priors' packs) | about 10 GB of the 20 GB (8 packs on 17 Dec alone) | none beyond the tool's own checks; apply only on STORAGE PRUNE |
| P4 | **A slim pack head** (`pack_head.json`: created, sources, capital, book) for readers that only need those (week_plays, capital-plan, scan_day lookups) instead of parsing the 6.2 MB `briefing_pack.json` | small per call, many calls per refresh | additive file in compile |
| P5 | **Highlights budget**: `run_export` warns when a highlights.log passes about 8 KB; trim signal_lab / evidence_scan / hedge the way anatomy was trimmed | about 20-25 KB per Daily read | wording per suite |
| P6 | **Roll-clean revision field** (`eps_rev_3m_clean`, additive in `panel_store.json`): the 3-month next-FY revision jumps by a year of growth at a September-November fiscal-year roll (19 AI-cluster names on 17 Dec, e.g. NASDAQ:AMAT +52% vs +1.9% without the roll) | correctness for lanes, signal lab, alpha model, board | additive; asked on 17 Dec, open |
| P7 | **name-levels from the panel store**: it walks every day file (178 DuckDB files, about 1 GB each) for the 7-month path; 15 s for 28 names, called by focus_book on 150-260 names | likely tens of seconds per focus_book run | refactor of `safety_band` history reads |
| P8 | ticket_odds `summarize` with one bincount per state | another 20-30% of the odds step | summation order changes the last decimal: a rounding may flip; only if P1-P7 are done |

## 4. Process notes for agent runs

- Record a day scan under a name that is unique for that day (17 Dec: a new `name_levels_ai` was skipped because an older scan of the same name existed, so an UPDATE would have replayed the old id list). With item 2 old scans no longer carry, which removes most collisions.
- Read `update.md` and the suite `highlights.log` files, never `queries.txt` or the pack JSON whole; prefer `named --db ... --fields ... --ids ...` for rows (the 18 Dec premarket ad-hoc reads hit DuckDB reserved words `close` / `day` and VARCHAR numbers: quote them or use the CLI).
- A premarket scan's `day` field is still the previous session's change: read `pre_chg` for this morning's move (now automatic in week_plays).

## 5. Second pass (18 Dec 2026, after the open): P1, P2 (signal lab), P6 applied

The operator's rulings: slim `CLAUDE.md` without losing context, decided on a run with market-open data; reuse the history-only
suites within a day but never the intraday intelligence; apply the revision correction to old data only when confirmed and
tested, with the precision written down. Two no-producer UPDATE runs on the 09:45 ET scan: 14:51 UTC (12.6 min wall, 984 s of
suite time) and 15:06 UTC (12.3 min, 970 s; focus_book 291, anatomy 112, signal_lab 96.5 (cache miss: the store's derived key
changed), alpha_model 68.5). The UPDATE replay carried 1 recorded scan (6 s), against 38 (327 s) on 17 Dec.

| # | Change | Effect (measured) | Test |
|---|---|---|---|
| P1 | `CLAUDE.md` -> 24.0 KB (was 51.6 KB): the 29 tool paragraphs of "Refresh and update" moved verbatim to `.claude/reference/tools.md` (one `## <Tool>` heading each, read by Grep), replaced by a one-line tool map (command, skill); the run mechanics (Daily outputs, one command, manual brief, agent UPDATE, post-close, pages, layout, standing evidence), the skill table, output modes, token budget, invariants, code conventions and Cursor notes are unchanged byte for byte | about 6.9k fewer tokens in every session and subagent. No context lost: 608 of 608 backticked facts and 2,125 of 2,125 distinct words of the old file are in the new file or the reference; 37 of 37 paragraphs verbatim. Coverage check before the move: facts for data health, field discovery, storage prune, research trim and field substitutes lived only in `CLAUDE.md`, so a move into skills alone would have lost them. `patch_scan` wiring reads the reference with `CLAUDE.md` | `test_patch_scan.py`; the coverage script (scratchpad `claude_cov.py`) |
| P2 | `generic_utils/suite_reuse.py` + `signal-lab --reuse-day` (refresh default): copy an earlier pack's `signal_lab` when the store's completed days (every day before the newest, with its run), the store's derived-recipe key, the lab recipe and the code digests match; a copy is never the source of another copy | 96.5 s -> under 1 s on a later same-day UPDATE (real store, staged packs). Drift it leaves out, measured 13:03 vs 14:51 UTC packs: feature IC within 0.0022 (1d) and 0.0004 (7d+), t within 0.21, 0 of 450 verdicts changed, 2 of 6,807 print events new. Not given to intraday readers (sentiment, intraday, intraday_lab, movers, premarket, board, focus_book, call_audit, alpha_model live rows, anatomy live rows) | `test_suite_reuse.py` |
| P6 | Fiscal-year roll guard in the panel store (`build_fy_rolls`, table `fy_roll`, recipe `fy_roll`): `eps_rev_1m`, `eps_rev_3m`, `rev_rev_1m`, `rev_rev_3m` leave out the steps inside a print-to-booking window; the unguarded values stay as `*_raw` in `features` (`audit_features`, not study features); new base fields `rev_fy` (`total_revenue`), `ni_fy` (`net_income`), `fy_end` (`fiscal_period_end_fy`, full-catalog days only) backfilled on all 179 days (88 s) | see the precision record below | `test_signal_alpha.py` (`TestFiscalYearRoll`, `TestDerivedRecipeKey`) |
| - | `panel_store.derived_recipe_key`: the store records a hash of the recipe parts its derived tables come from (`derived_meta`) and rebuilds them on the next update when it changes | an edited feature expression can no longer sit beside features built by the old one | `TestDerivedRecipeKey` |
| - | `catalyst_outlook.week_summaries` -> outlook table `weeks` (recipe `week_summary`): one row per calendar week W0-W2 with open sessions (closed days from the calendar text), print counts, the largest prints at $3B+, Book prints, dated events, lock-ups and `week_read`, a sentence built only from those fields; the brief's Next 3 weeks tab leads with it, the judgment callout is optional | the tab reads without any judgment (data-only pages included); 11 standing Ledger keys | `test_catalyst_outlook.py`; brief renders strict |

### P6 precision record (what was wrong, what changed, what did not)

- **Defect.** TradingView's `earnings_per_share_forecast_next_fy` / `revenue_forecast_next_fy` move to the following fiscal year when a
  company reports its year. The store's revisions divided today's value by the value 1 or 3 months earlier, so a window crossing that
  report measured a year of growth as an estimate revision (NASDAQ:MU +141.9% vs +2.7%, NASDAQ:AMAT +52.0% vs +1.6%, NASDAQ:AVGO +69.3% vs
  +0.6%, NYSE:JBL +73.1% vs +24.9%: JBL keeps its real post-print revision).
- **Marker.** The annual revenue field (`total_revenue`, on every day file) changes on the file where TradingView books the new year.
  Measured on 568,551 rows: of 298 year-end bookings (annual revenue change >= 0.5% and equal to the trailing twelve months) with an
  EPS-forecast step of 5%+ within six files, the step sat on the booking file in 166 and one file before it in 100 (the forecast
  rolls before the revenue is booked); April 2026 bookings after the Easter gap rolled before the print date appeared in the data.
- **Rule.** A file is flagged when it lies from the first file on or after the print date (the `earnings_release_date` seen one file
  after the booking) to the booking file, when the print is within 10 files of the booking and the store saw it (first file on or
  after the print date within 7 days), padded one file each side; any other booking flags its own file and pad. A revision is
  `exp(chain_b - chain_a) - 1`, the chain summing log steps between positive values with a step crossing a flagged file counted as 0.
- **Effect.** 2,285 of 568,551 files flagged (0.40%). Rows changed: `eps_rev_3m` 13,957 of 256,852 (5.4%), `eps_rev_1m` 7,705, `rev_rev_3m`
  15,695, `rev_rev_1m` 8,662; non-null counts unchanged; rows with no flagged file in the window changed: 0 (exact identity). Newest
  day, US $2B+: 99 of 1,472 names changed.
- **Caught / left.** 345 roll-sized steps (5%+) near year-end bookings are now left out. 25 EPS steps of 5%+ two to five files after a
  booking stay in: on all but two the revenue forecast had already moved to the new year before the step (a roll moves both), so they
  are analyst revisions after the print; ambiguous: NYSE:LUXE (+119%, forecast 3.4% over the booked year), NASDAQ:MLAB (+35.9%).
  Revisions inside a flagged window (a real revision on the roll days) are lost with the roll: inseparable without a FY+2 field.
- **Readers.** Every reader of the store's revisions now gets the guarded values: signal lab, alpha model (walk-forward refits on
  them; its stored live log keeps what it forecast), lane book, basket lab, anatomy, focus book, board joins. `gmv_lens` and
  `earnings_week` compute their own revisions from day files with a cruder guard (any step over 25% skipped): not changed (follow-up).

### Findings and follow-ups from this pass

- **F1 (high, open): Book marks during the session are the prior close.** The holdings scan reads `raw_scan_rows.close` of the newest
  prediction run (14:43 UTC), which held 17 Dec's close (NASDAQ:MU 859.81 while the tape had 797.90): NAV and Book P&L run about $2k high
  today; the recovery ladder's `close` rows inherit it (its band rows do not). Fix candidates: mark Book lines from the all-fields run
  of the pack (as the tape does) or flag `close_source` when the prediction run is older than the session.
- P2 rest: `alpha_model` (fit history vs live rows, 61-75 s) and `anatomy` (lifts and tests vs live names, 108-116 s) need the split
  before reuse; `call_audit` has live reads (no reuse).
- `gmv_lens` / `earnings_week` revisions: move to the store's `fy_roll` flags or keep their 25% step guard (decision).
- P3 pack prune, P4 pack head, P5 highlights budget, P7 name-levels from the store, P8: unchanged, open.
