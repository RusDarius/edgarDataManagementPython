# Patch 0007: call audit (every recommendation against what followed), its daily read, episodes ended by dropped courses; global tape in the refresh; evidence scan and the opportunity-scan skill

| | |
|---|---|
| Date | 2026-12-16 |
| Commit | (pending; base `c3be560`) |
| Change set | Staged vs HEAD at the final scan: 28 files, +6,797 / -38 (13 added, 15 modified), plus the regenerated capability index, commit history and feature register. `CLAUDE.md` and `config/holdings_scoring/current_holdings.json` (the operator's own edits) are not staged |
| Scan | `logs/patch_notes/20261216_2106_staged-vs-head/inventory.md` (0 findings; the first pass `20261216_1712_staged-vs-head` had 9 lint findings, fixed) |
| Tests | 1124 passed, 8 skipped; 3 failed and 4 errors in the two baseline B6 files only (they fail at HEAD too) |

## Summary

- **An audit of our own calls.** `tv_scan_cli.py call-audit` measures every journal call since 1 Sep against what followed, split into the Cursor era (to 21 Oct) and the Claude era (from 22 Oct). Runs of calls on one name with the same intent are grouped into episodes. For each it checks the level first published, the fill, whether the target or the kill came first, kill whipsaws, entries that ran away, and the signed excess over the median US store name. It also covers what bubbled up from the pack lists and lanes, and what we converted. It finds the largest movers we missed and what they looked like before the move, which reads separated winners from losers, and whether the levels and the model decile were calibrated. The page is `call-audit-YYYYMMDD`.
- **A short daily read.** The refresh runs the audit after the journal and writes `PACK/call_audit/daily.log`, about 3 KB. It lists target and kill closes and limit fills in the last two sessions, open calls near their kill or target, entries that ran away, and limits still waiting with their gap's measured record. The Daily prompts and the daily skill read this file only. The deep read (`highlights.log`, the page) stays on demand.
- **Episodes end when the judgment stops carrying a name.** The journal writes a call only when a course changes, so a dropped name kept its old call open. The audit now ends an episode on the first coverage day the name has no course (two coverage days in a row) and re-opens it when the name comes back. 619 of 1,319 episodes ended that way, and open calls went from 333 to 125. Fixed-horizon reads did not move; reads to the episode end did (see Review R2).
- **Global tape in the refresh.** `global-tape` now runs after `board` with `--us-field auto`: the premarket change before the US cash open, the session change from the open on. It writes a one-line `highlights.log` that the baseline prompt and the daily skill read.
- **Faster.** The audit's build went from about 11 s to 4.4 s (6.5-7.5 s on a loaded machine) by replacing row-by-row inserts. Its refresh step took 14.2 s in the 16 Dec 16:01 refresh.
- **Evidence-graded wide scan on demand.** `tv_scan_cli.py evidence-scan` reads every US $1B+ name (2,445 on 16 Dec) by every source the project measures.
  - Each read carries its own record: signal-lab features by verdict and industry-neutral IC, lanes, baskets, our own record of each pack list and model decile, the model's state, print, beat and deterioration cells.
  - Reads are counted once per concept and across independent evidence groups into a class per horizon (BACKED_UP / BACKED_DOWN / CONFLICT / MIXED / THIN), with CONTRA reads, data-quality checks, levels and screens.
  - The skill `opportunity-scan` holds the procedure: freshness, regime, pools, finalist checks, the knowledge base, the operator's profile and the output.
  - It runs in about 2 s as an optional refresh suite that the Daily does not read; the page `evidence_scan` is on demand.

## What changed for the operator

### Call audit: the deep read (on demand, weekly, after a regime turn)

- **Question.** Which of our recommendations held and which did not? Was the level, the timing or the pick at fault? What did the lists surface, and what did we do with it? Which big movers did we miss, and what did they look like before? What is still open?
- **How.** Use the journal skill (Call audit section).
  - `tv_scan_cli.py call-audit --pack latest --full` prints `highlights.log` (about 10 KB).
  - `--ids APP,FFIV` prints one line per episode for those names.
  - `--line` prints the daily read.
  - Render the page with `page --template call_audit --day D --judgment J --out-dir RUN_DIR --strict`. The judgment's `pages.call_audit` carries the stats, the read, the improvements table with the operator's `Ruling`, the lessons, and one callout per tab.
- **Reads.**
  - The journal: calls, texts, snaps, and sessions with their judgment / priors files.
  - The panel store: closes, market caps, split / spike flags, labels, features.
  - Every pack's lane-book and focus-book lane tags since 11 Nov / 2 Dec.
  - The outside-flow features, when present.
  - Everything is read-only.
- **Writes.** `PACK/call_audit/` holds `call_audit.duckdb` (21 tables: `episodes`, `scorecard`, `by_course`, `by_grade`, `verdicts`, `discovery`, `discovery_era`, `discovery_conv`, `missed`, `missed_profile`, `missed_cats`, `missed_inds`, `lift`, `lift_q`, `call_lift`, `calib_decile`, `calib_target`, `calib_kill`, `calib_entry`, `pending`, `adjust`), plus CSVs, `overview.log`, `queries.txt`, `highlights.log` and `daily.log`.
- **Recipe.** `config/generic_utils/call_audit.json`: eras, coverage, families, level patterns with ratio guards, verdict thresholds, discovery sources, mover windows and features, lift fields, calibration buckets, pending families, daily.
- **Limits.**
  - Closes only, so a limit counts as filled on a close at or through it.
  - 28-day labels end 18 Nov.
  - One regime (the November AI unwind) dominates every number.
  - "To today" reads (`calib_entry`, `pending`) move with each close.

### Call audit: the daily read (every Daily, in the refresh)

- **Question.** What did our open calls do since the last Daily, and which need a decision today?
- **How.** The optional refresh suite `call_audit` runs after `journal`.
  - `daily_full.txt` and `daily_baseline.txt` read `{PACK}/call_audit/daily.log` after the play review.
  - The daily skill reads it in step 2.
  - Recipe `daily`: `sessions` 2, `top` 6, `near_pct` 3, families.
- **What it holds.**
  - A record line per family for the Claude era.
  - EVENTS: closes through a target or a kill after the fill, and limit fills. A kill line carries its distance bucket's whipsaw rate and median 28 days after the kill.
  - AT RISK: within 3% of the kill, or filled and 5 pp behind.
  - NEAR TARGET.
  - RAN AWAY.
  - WAITING AT A LIMIT, with the gap bucket's limit-vs-call record.
  - Book lines come first, then long / short, then watch. Labels and numbers only; no course is chosen.

### Episodes end on a dropped course (behaviour change inside the audit)

- **Coverage** is the course keys of each recorded session day: the session's judgment file, else its priors file. Bare priors keys map to the journal's id when the ticker is unique there.
- An episode ends on the first coverage day after its last call where the name is absent for `absent_days` (2) coverage days in a row, or absent on the newest day (`end_kind` dropped).
- A later coverage day with the name back adds a re-add call with the same course (`from_readd`), because the journal writes nothing for an unchanged course.
- **Effect** (16 Dec 16:01 pack): 619 of 1,319 episodes dropped, 11 re-opened, 125 open (was 333).
  - Claude longs: -1.5 pp to the end (was -1.6), -3.5 at 28 days (was -3.4).
  - PASS +3.7 at 28 days (n 193).
  - Cursor-era longs: -3.1 to the end (was -5.5).
  - Cursor-era avoids: -0.6 (was +14.5; old passes had been measured to 16 Dec).
  - Median long episode 4.5 days, watch 15.
  - The page and `findings_log.md` (2026-12-16 entry, re-run line) carry the new numbers.
- **Discovery conversion and the missed-mover status** use the same rule: a call only counts as in force at a day if it had not been dropped by then.

### Global tape in the refresh

- **What it does.** `global-tape` reads the newest all-fields run by region (US, Europe live, Asia closed, Canada) into region × industry cells, non-US movers, and US premarket names with the board's bands. It was a recorded judgment scan; it is now the optional refresh suite `global_tape` after `board`, at about 1 s.
- **`--us-field auto`** (new) reads the premarket change before the 09:30 New York open and the session change from the open on. It uses `session_marks.us_phase` on the run's `created_at_utc`, and `spec.us_phase` records which was used. The recipe default stays `premarket_change`.
- **Output.** `PACK/global_tape/highlights.log` is the summary line, now ending with the US phase.
- **Judgment.** The duplicate `global_tape` entry was taken out of the 16 Dec judgment's `scans`, so the replay no longer overwrites the session read with the premarket read.

### Evidence scan and the opportunity-scan skill (on demand)

- **Question.** Which names does the measured evidence actually back, on which horizon, from how many independent sources, and what would make the read wrong?
- **How.** Use the skill `opportunity-scan`.
  - `tv_scan_cli.py evidence-scan --pack latest --line` prints the highlights (about 12 KB).
  - `--screen <name> --top N` prints one screen in full; `--ids` / `--theme` print one line per name; `--floor 5e8` widens the universe.
  - `page --template evidence_scan` renders the tabs Long 28d, Short 7d, Long 56d, Shorts, Conflicts, Book and named, Reads, Rules, Quality.
- **Grading.**
  - A store read fires in the top / bottom fifth of the newest store day on a feature the signal lab measured. It is BACKED with a STRONG / CONSISTENT verdict whose industry-neutral IC agrees. It is IND_DRIVEN when the industry-neutral IC has the other sign, and REGIME (signed by the market's trailing month, shown apart) when the sign flips with the market.
  - Lanes and our list records are backed with |t| >= 2 and both halves on their side. A long lane with a negative record reads CONTRA.
  - Baskets are backed only on the basket lab's holdout verdict (CONFIRMED / REPLICATED).
  - Model deciles count only in an OK / WEAK state (UNTRUSTED otherwise). A decile whose own record has the other sign reads CONTRA.
  - Print, beat and deterioration cells count by their t or n. Event risk, value, street and outside flow are CONTEXT.
  - A class needs two independent evidence groups (recipe `groups`). Cash-flow quality seen through a feature, the quality_cash lane and the accrual baskets is one group.
- **What it showed on 16 Dec.**
  - The store backs cash-flow quality at every horizon (accruals t -5.8 / -6.1 at 28 days, gross margin, FCF growth, debt growth) and the last surprise at 7 days. Momentum, value, revisions, beta and street upside are REGIME.
  - The alpha model was DEGRADED / FAILING, so its deciles were not evidence.
  - 99 $2B+ names outside oil were BACKED_UP at 28 days. The second group was mostly the deterioration cell: quality names in a drawdown without fundamental damage.
  - NASDAQ:AMAT, argued that afternoon as an MU proxy, had no backed upside read and one backed down concept (accruals).
  - No name was BACKED_DOWN: the backed negatives are one group. The one-group cash-quality shorts are a separate, labelled screen.
- **Quality checks.**
  - Run level: pack age, store day, label ends, market regime, alpha states, basket-run age, outside-flow day, source counts.
  - Name level: NO_PACK_ROW, THIN_ANALYSTS, ILLIQUID (the store keeps log dollar volume), FEATURE_GAPS, SPLIT_RECENT, SPIKE_RECENT, VALUE_OUTLIER, PRINT_SOON.
- **Limits.**
  - One store regime and labels ending 18 Nov (28 days) / 21 Oct (56 days).
  - Groups are recipe-mapped: a new lane or basket is its own group until mapped.
  - First targets fall back to the 50-day for names outside the levels set (`t1_src`).

### Smaller changes

- **Reasoning map** (`documentation/market_insights/reasoning_map.md`, linked from the opportunity-scan skill), written for the operator and any agent:
  - there are no weights, only gates and counts, and how one read is graded by its own record;
  - what passes the gates on 16 Dec, and worked examples (NYSE:GIS, NASDAQ:AMAT, NASDAQ:MU);
  - the layers from a label to a pick, the one order key of each list, where every knob lives;
  - the inventory of pipelines, all still in place.

- **Name dossier page.** The Nearest peers table shows the peer lens as `peer_lens`, because `lens` is the focus book's letter-coded header in the standing Ledger.
- **Catalyst calendar (OUTSIDE dates).**
  - The Nasdaq-100 annual reconstitution (21 Dec).
  - NASDAQ:ANT lock-up releases (15 Dec, 5 Jan, 19 Jan, 2 Feb).
  - US PPI and retail sales.
  - Bank of England / ECB decisions.
  - Oracle's print.
- **Sentiment outside readings.** New dated rows.
- **Standing Ledger.** 20+ keys used by the global tape and the lane / deep-lane tabs: `fill_pct`, `region_no`, `pre_usd_m`, `xs_<h>_h1 / _h2`, `p_up_<h> / p_dn_<h>` and others.

## Feature changes

| feature | change | parts | what a user of it must know |
|---|---|---|---|
| `call_audit` | added | module A, recipe A, page A, tests A, cli `call-audit`, refresh suite `call_audit`, skill journal | `--line` = the daily read (`daily.log`, about 3 KB); `--full` = `highlights.log`; the page is on demand (`templates_all`). Episodes end on the next call in another family or on a dropped course (`end_kind`); open = in the newest judgment's courses |
| `global_tape` | added | module A, recipe A, tests A, cli `global-tape`, refresh suite `global_tape` | New `--us-field auto` (premarket before the US open, session after; the refresh uses it); writes `highlights.log`; the recipe default is unchanged (`premarket_change`) |
| `run_daily_refresh` | updated | recipe M (`suites`, `templates_all`) | Two optional suites: `global_tape` (after board), `call_audit` (after journal); `call_audit` page in `templates_all` |
| `name_dossier` | updated | module M | Nearest peers column `lens` is shown as `peer_lens` on the page (the DuckDB column is unchanged) |
| `tv_scan_cli` | updated | module M | `call-audit` and `global-tape` subcommands |
| Daily prompts / skills | updated | `daily_full.txt`, `daily_baseline.txt`, daily-operator-scan, journal | The Daily reads `call_audit/daily.log` and `global_tape/highlights.log`; nothing else from those folders |
| `evidence_scan` | added | module A, recipe A, page A, tests A, cli `evidence-scan`, refresh suite `evidence_scan`, `templates_all` | On demand (the Daily does not read it); `--line`, `--screen`, `--ids`, `--theme`, `--floor`; classes are labels from counts, never a score |
| `opportunity-scan` | added | skill A | The on-demand wide-coverage procedure: the grading map, work order, finalist checks, knowledge base, operator profile, output template |

Nothing was deprecated, renamed or removed; `lifecycle.json` is unchanged.

## Technical changes

| area | added | modified | deleted | lines |
|---|---|---|---|---|
| page templates | 1 | 0 | 0 | +1,704 / -0 |
| generic_utils | 2 | 1 | 0 | +1,432 / -1 |
| recipes | 2 | 3 | 0 | +607 / -1 |
| tests | 2 | 0 | 0 | +279 / -0 |
| Ledger | 0 | 1 | 0 | +204 / -0 |
| CLI (tv_scan_cli) | 0 | 1 | 0 | +95 / -0 |
| documentation | 0 | 1 | 0 | +65 / -0 |
| skills | 0 | 2 | 0 | +25 / -3 |
| prompts | 0 | 2 | 0 | +10 / -0 |

- **`generic_utils/call_audit.py`** (new, about 1,230 lines). The build is one in-memory DuckDB with the journal and the store attached read-only:
  - calls → `c0`;
  - coverage drops / re-adds (`_coverage`, `cflag`, `zout`, a loop until no re-add is left, at most `max_readds`);
  - episode breaks on a family change or a drop;
  - levels from Python (`resolve_levels`: capital-plan limit > the Reason's band / kill / target, kept only inside the recipe ratios to the call price > the pack snapshot; a snapshot band over the mark = entry at the mark);
  - the path, the fill, the first target / kill close, the whipsaw from the kill, horizons with ASOF on the store days;
  - one benchmark pass (the median US $2B+ store name per (start, end) pair);
  - the verdict CASE.
  - Discovery entries use day-clustered t (n_indep = min(days, span / h)). Movers come from label windows and a period window, with percentiles in the start day.
  - `_bulk_insert` replaces `executemany` (pandas frame with object dtype, so None stays NULL).
  - `daily_read` writes `daily.log`; `highlights` writes the deep read.
- **`generic_utils/global_tape.py`** (new): `pick_run`, `build_global_tape` (`us_field` `auto`), `summary_line` (adds the US phase).
- **`tv_scan_cli.py`:**
  - `_cmd_call_audit`: `--pack`, `--since`, `--recipe`, `--journal`, `--store`, `--out-dir`, `--ids`, `--line`, `--full`, `--quiet`; the summary line prints `seconds`.
  - `_cmd_global_tape`: writes `highlights.log`.
- **`generic_utils/evidence_scan.py`** (new, about 600 lines):
  - `_store_records` reads the signal lab's `factor_summary` into reads per horizon class.
  - `build_evidence_scan` builds the universe on the newest store day, with tail ranks by DuckDB `percent_rank` and the store's split / spike flags.
  - It joins the board, lane book, deterioration, print night (week, else next session), beat bar, call audit (discovery, calib_decile), alpha state, outside flow (newest row), the newest basket-lab run, and the focus-book oil profile.
  - It writes the reads with code, concept and group, counts per horizon, quality flags, and levels (T1 board or 50-day, kill, street, `t1_per_kill`).
  - `screens` runs the recipe WHERE / ORDER on the names table; `highlights` / `short_line` / `name_line` give the reads.
  - `write_evidence_scan` writes run_export (`names`, `reads`, `rules`, `quality`, `screens`) plus highlights.
- **Recipes:**
  - `call_audit.json` (new keys `coverage`, `daily`).
  - `global_tape.json`.
  - `daily_refresh.json`: two suites, `templates_all` + `call_audit`.
  - `pages/call_audit.json`: 10 tabs with screens, a guide, a page Ledger of about 290 rows, and `end_kind` / `from_readd` on Episodes.

## Review

| # | severity | where | finding | status |
|---|---|---|---|---|
| R1 | medium | `call_audit.build_call_audit` | 6.6 s of the 11 s build was `executemany` (71k discovery tags, 1.2k level rows, row by row). `_bulk_insert` loads them in 0.05 s; `_pack_tags` opens each pack database once instead of once per source. Build 4.4 s on the first measure; later runs 6.5-7.5 s while unchanged queries ran about 40% slower on a loaded machine (`fr` 1.26 → 1.78 s). The coverage step costs 0.13 s | fixed in this patch |
| R2 | high | `call_audit` episode ends | The first version (shown to the operator on 16 Dec) ended an episode only on the next call in another family. The journal writes no call for a dropped course, so dropped names stayed open and were measured to today: 333 open instead of 125, Cursor-era avoids +14.5 pp instead of -0.6, Cursor longs -5.5 instead of -3.1. Coverage from the session judgments now ends them. The fixed-horizon reads behind the proposals (28-day signed excess, PASS +3.7, long -3.5) did not move | fixed in this patch; page and findings_log updated |
| R3 | low | `call_audit.py` | 8 f-strings without placeholders, unused `h_main` (scan lint) | fixed in this patch |
| R4 | medium | coverage source | The day judgment file is overwritten through the day, so coverage reads each day's final courses. A name added and removed within one day counts as dropped. 22 Oct - 19 Nov judgments carried every course forward (up to 546 names), so most episodes from that window end on 23 Nov, the reset to 71 | open (read `end_kind` and the day before trusting an end-measured number from that window) |
| R5 | low | re-add calls | A re-add copies the earlier call's course, plan and snapshot levels; px0 is that day's close, and the ratio guards drop levels that no longer fit the price | open (by design; 11 re-adds on 16 Dec) |
| R6 | medium | `calib_entry`, `pending`, `daily.log` | "To today" reads move with each close: the 2-5% limit-vs-call read was -3.1 on the 09:59 pack and -3.7 on the 16:01 pack the same day. Fixed-horizon reads (`sfx_7` / `sfx_28`) do not | open (stated on the page and in the skill) |
| R7 | low | `pages.call_audit` judgment text | The Audit tab's stats, read and improvements are hand-copied numbers from one run; the data tabs are live | open (refresh the text when the audit is re-read) |
| R8 | low | `global_tape` `auto` | A run without `created_at_utc` gets phase None and reads the session change | open (all current runs carry it) |
| R9 | low | storage | `PACK/call_audit` is about 8.5 MB (21 DuckDB tables, block overhead; the CSVs are 1.2 MB) and `PACK/global_tape` about 2 MB (`movers.csv` 372 KB), 3-4% of a 233 MB pack | open (the storage prune caps packs) |
| R10 | low | helpers | `call_audit` adds more copies of `_f`, `_lit`, `_q`, `load_recipe` (baseline B2 / B9) | open |
| R11 | medium | `evidence_scan` first run | Three defects found on real data before the note: ttm and fy versions double-counted (now one count per concept), one factor seen through a feature, a lane and a basket counted as independent families (now recipe `groups`), basket t used instead of the basket lab's holdout verdict (high_accruals was NOISE). Also the store's log dollar volume flagged every name ILLIQUID. | fixed in this patch |
| R12 | medium | `evidence_scan` groups | Independence comes from the recipe's `groups` map: a new lane or basket is its own group until mapped, which can overstate independence | open (map new lanes / baskets when they are added) |
| R13 | low | `evidence_scan` store day | Store reads use the newest store day; a refresh without producers keeps that day's earlier run (16 Dec: the 15:42 UTC file under a 19:56 UTC pack) | open (stated in the Quality tab) |
| R14 | low | `evidence_scan` deterioration cell | The second group of most BACKED_UP names is the deterioration cell (drawdown x letters); its t is the deterioration study's, on the same store | open (read with the deterioration playbook) |

Not reviewed beyond JSON validity and a strict render: the sources of the new catalyst-calendar and sentiment-outside rows (OUTSIDE items entered during the 14-16 Dec sessions), and the wording of the 20+ standing Ledger keys (the global-tape and lane pages rendered with 0 warnings).

## Tests and checks

- `python -m pytest src/tests/test_call_audit.py src/tests/test_global_tape.py src/tests/test_journal.py -q`: 9 passed. The new `test_dropped_courses_end_episodes_and_readds_reopen_them` covers a drop after two absent coverage days, a re-add from a later judgment, a bare priors key, the call count without re-adds and the daily read.
- `python -m pytest src/tests -q`: 1122 passed, 8 skipped. 3 failed and 4 errors are all in `test_trading_view_all_fields_metric_pattern_analyzer.py` / `test_trading_view_move_prediction_pool_analyzer.py` (baseline B6; they fail at HEAD).
- `pyflakes` on `call_audit.py` and `global_tape.py`: clean after R3.
- Real data:
  - `call-audit --pack latest` on `briefing_pack_20261216_1601_utc_7bb50877`: 2,446 calls, 1,319 episodes, 24,557 discovery entries, 360 movers.
  - `daily.log` is 3.3 KB.
  - The page renders with `--strict`: 0 warnings, 290 Ledger rows (`logs/canvases/20261216/1708_ide/call-audit-20261216.html`).
  - `global-tape --us-field auto` on the 16:14 UTC run: phase `cash` → the session change.
- Refresh timing: `call_audit` 14.2 s in `refresh_20261216_1601_utc` (before R1), off the critical path (`focus_book` 498 s). Not re-run as a whole refresh after the change.

## Follow-ups

0. **Evidence scan.** Map new lanes and baskets into `groups` when they are added. A CLAUDE.md skill-table row for `opportunity-scan` is the operator's call (CLAUDE.md not edited).

1. **Operator rulings (16 Dec) that become separate focused requests** (paste-ready prompts in the 16 Dec chat; memory `project-call-audit-proposals`):
   - A: a right-tail lane (washed out + recent print + street upside, $0.5-2B) tested on a copy of the lane-book recipe.
   - B: falling-breadth rules for radar50 / pack ADD / beta / decile 9-10 / value gaps.
   - C: a projected preferred entry with fill odds and the cost of missing it; time to target; average down vs kill and re-enter.
   - Kill-distance downsizing was rejected.
2. **Intra-day coverage (R4).** Read run-folder judgments (`HHMM_*/judgment.json`) as well, so a name dropped within a day is seen; mark the 22 Oct - 19 Nov carry window.
3. **CLAUDE.md lines for `call-audit` and `global-tape`.** CLAUDE.md is the operator's file and was not edited; the journal and daily skills carry the words.
4. **Cache the pack tags.** Packs do not change after their day, so the tags could be cached by (path, mtime) and the 44-66 connections skipped (about 1 s).
5. **Baseline B6 test files** still fail (unchanged).
