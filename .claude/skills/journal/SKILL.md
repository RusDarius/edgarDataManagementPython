---
name: journal
description: Decision journal - one small DuckDB that records, per session, the market regime, a point-in-time snapshot of every covered name (pack reads - bands, kill, model decile, peer gap, letters, warn level, lists), the agent's calls only when a course / grade / plan changes (reason text stored once), and dated notes (OUTSIDE news, guidance, sentiment, lessons); then measures what followed on the panel store at 1 day to 6 months (raw, excess vs the median store name, signed by the call's direction, kill / band / target touches). Use when the user asks how past calls or recommendations played, to go back to what was decided on a name and why, how covered / listed names behaved in similar conditions, to log a news / sentiment insight on a name, for a track record or lessons, for a deep audit of every recommendation (call-audit: fills at the published level, kills and whipsaws, ran-away entries, what bubbled up and what we converted, the movers we missed and what they looked like before, level / model calibration, what is still open), or pastes JOURNAL. Not a Daily budget, not a 0-100.
---

# Journal

**What did we decide and see at the time, and what happened next?** Deterministic recording and scoring; the lessons are judgment.

## Commands

```powershell
python src/run_journal.py                        # record newest pack + day judgment, review, render journal-YYYYMMDD
python src/run_journal.py --backfill             # first run / after a gap: every priors file, judgment and pack on disk
python src/run_journal.py --history NASDAQ:MU,NASDAQ:GOOG
python src/generic_utils/tv_scan_cli.py journal note --ids NASDAQ:INTU --kind outside --text "Guidance cut ... (OUTSIDE)" --source URL [--tone -1]
python src/generic_utils/tv_scan_cli.py journal review --line      # scorecard lines; writes PACK/journal (journal_review.duckdb)
python src/generic_utils/tv_scan_cli.py journal stats | compact
```

It records itself: the refresh suite `journal` (record + review, after board / sentiment / lane_book) and `priors` (records the judgment's calls under the pack it was reviewed on; `--no-journal` to skip). Page: `page --template journal` (in `templates_all`). Code `generic_utils/journal.py`, recipe `config/generic_utils/journal.json` (coverage condition, snapshot fields, horizons, course classes, buckets, studies, text caps), store `logs/tradingview_analysis/journal/journal.duckdb`.

## Storage

- `snaps`: one row per (day, covered name), REAL numbers; a later session the same day overwrites. Coverage = pack lists + Book + named + W0 / W1 reporters + every judged name (about 250-650 a day).
- `calls`: change-only (the call in force at a time is the newest row at or before it); `texts` holds each reason once (capped, "Earlier:" tail cut).
- `outcomes` is a temp table rebuilt from the panel store on every review / history: nothing derived is stored.
- About 7 MB for 48 days; `journal compact` rewrites the file. Raw TradingView fields are not copied (the panel store holds them).

## How to read it

1. **Scorecard** (calls by class): `fx` = excess over the median store name; `sfx` = sign x fx (+1 held / bought, -1 sold / passed / trimmed): positive = the class was right. `_now` runs to the newest close, mixed lengths; `_7d` / `_28d` / `_91d` / `_182d` are fixed windows (91 / 182 days fill from Dec 2026 / Mar 2027).
2. **Lists and regimes**: one observation per name per day, overlapping windows: read `n_names` and `n_days` beside `n`. A list that lagged in one regime is a question for the next Daily, not a ban.
3. **Similar now**: today's names with their cell's earlier record (list; decile x market month; band state). A record of the cell, not a forecast.
4. **Calls / history**: what was decided, the reason then, and what it did since. Use it before re-ruling a name: cite the previous call and its outcome.
5. Notes are OUTSIDE context: they change timing or Grade, never a sort key or size. Log news, guidance, sentiment or a lesson the moment it matters (`journal note`), with the source.

## Call audit (deep audit of every recommendation, what bubbled up, what we missed)

```powershell
python src/generic_utils/tv_scan_cli.py call-audit --pack latest --line          # PACK/call_audit, prints daily.log (about 7 s)
python src/generic_utils/tv_scan_cli.py call-audit --pack latest --full          # prints highlights.log (the deep read, about 10 KB)
python src/generic_utils/tv_scan_cli.py call-audit --pack latest --ids APP,FFIV   # one line per episode of named ids
python src/generic_utils/tv_scan_cli.py page --template call_audit --day D --judgment J --out-dir RUN_DIR --strict
```

`generic_utils/call_audit.py`, recipe `config/generic_utils/call_audit.json` (eras, families, level patterns and ratio guards, verdict thresholds, discovery sources, mover windows and features, lift fields). The refresh runs it as the optional suite `call_audit` after journal; `page-all --templates call_audit` renders `call-audit-YYYYMMDD` (judgment `pages.call_audit`: `stats`, `read`, `improvements` table with the operator's `Ruling`, `lessons`, one `*_read` callout per tab). Two reads:

- **Daily** (every Daily, the continuity step): `PACK/call_audit/daily.log`, about 3 KB, recipe `daily` (sessions, top, near_pct): a record line per family (Claude era), then EVENTS (target / kill closes and limit fills on the last two store sessions; a kill line carries its distance bucket's whipsaw and 28-day-after record), AT RISK (open calls within 3% of the kill, or filled and 5 pp behind), NEAR TARGET, RAN AWAY (open entries never filled while the close went past them), WAITING AT A LIMIT (with the gap bucket's limit-vs-call record). Book lines first. Nothing else from this folder on a Daily.
- **Deep** (on demand, weekly or after a regime turn): `highlights.log`, the page, and the tables in `PACK/call_audit/call_audit.duckdb`:

- `episodes`: a run of calls on one name in one family (long / watch / avoid / reduce / short / short_watch), ended by the next call in another family or by a drop (`end_kind` dropped: the name left the session judgments' courses for two coverage days; the journal writes no call for a drop) and re-opened when the name comes back with the same course (`from_readd`, recipe `coverage`). Open = still in the newest judgment's courses. The level as first published (`entry_src` plan > text > snap > mark), fill on a close, target or kill first, `whipsaw` (back over the kill 28 days later), `ran_pct`, signed excess (`sfx_*`) per (start, end) pair against the median US $2B+ store name, `verdict` / `outcome`. `scorecard`, `by_course`, `by_grade`, `verdicts` group them by era (cursor = Cursor agent to 21 Oct, claude = Claude Code from 22 Oct) and family.
- `calib_entry` (limit vs buying the mark, by gap), `calib_kill`, `calib_target`, `calib_decile`: are the levels and the model calibrated.
- `discovery` / `discovery_conv`: pack lists, lane-book and focus-book lanes: entries, excess at 7 / 14 / 28 days with day-clustered t, and `conv_edge_*` (our long picks minus the names we left).
- `missed` / `missed_cats` / `missed_profile` / `missed_inds`: the largest store movers each way and whether we held, bought late, watched, stood aside, listed before, saw only after the run or never saw them, with the pre-move percentiles.
- `lift` / `lift_q` / `call_lift`: which pack reads separated winners from losers (covered names; our own episodes). `pending`: open episodes with today's reads, distances, short volume and insiders. `adjust`: every lever's number.

Reading: one regime can dominate (16 Dec run: the November AI unwind); read n, n_days and t before a mean, and turn a lever into a rule only on the operator's word (the Audit tab's improvements are proposals). Standing results: `documentation/market_insights/findings_log.md` (2026-12-16 call audit).

## Execution ledger (the operator's own fills)

```powershell
python src/generic_utils/tv_scan_cli.py execution-ledger --pack PACK --line     # scorecard (last 7 / 28 days, whole window), buys by depth, by plan, latest fills
```

`generic_utils/execution_ledger.py`, recipe `config/generic_utils/execution_ledger.json`, refresh suite `execution_ledger` (after journal), the dip-lab page's Execution tab. Fills come from the Book file history (holdings-scoring runs): BUY = added cost / added shares, SELL = that run's close, OPEN / CLOSE for new / gone lines, renames skipped; the run time is the fill time. Each fill: depth under the 60-file high, the journal call in force (`plan` on_plan / above_band / off_plan / against / no_call; a buy on a NO_ADD course is against), returns at 7 / 28 days and to now, `edge` signed by side (a sale scores the move it avoided). Read the scorecard weekly: the deep share of buy dollars (35%+ under the high paid +4.1% at 28 days since 1 Sep 2026; shallower buys lost 5.6-10.2%) and the on-plan share (21% of buy dollars; buys against the call lost 9.3%). It measures execution, not the calls: the call audit measures the calls.

## Do not

- Write notes as a substitute for the judgment's courses, or hand-edit the DuckDB.
- Read the journal as a score: classes, lists and cells stay separate columns.
