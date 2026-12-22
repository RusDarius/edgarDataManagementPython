---
name: intraday-lab
description: Intraday lab - every all-fields run of every day file (premarket, session, after-hours) on the US $2B+ floor, the session's path run by run (cap-weighted move, gap, move since the open, breadth, names over VWAP, volume pace, the AI cluster's lead), industries extending / fading / reversing, and what each intraday state did next on months of day files (to the open, to the close, overnight, next session, 5 sessions, in excess of the floor; arrows only where t on days, both halves and the hit rate agree), named intraday patterns (gap-and-go, gap-and-fade, gap-down reclaim, after-hours spikes ...) with who is in them now, and the Book's lines with their cells and tail dollars. Use when the user asks about intraday moves, the session's swing, sentiment moving inside the day, gap and fade, premarket or after-hours moves and whether they hold, when inside the day to sell or buy, timing a fill, or pastes INTRADAY LAB. Not a course, not a 0-100, not the Daily budget.
---

# Intraday lab

**What is the session doing run by run, and what did states like this do next: to the open, the close, the next session?**

The Daily answers what to own; this answers when inside the day (and after hours) a fill tends to be better, and how much a
premarket or after-hours move tends to keep.

## Commands

```powershell
python src/generic_utils/tv_scan_cli.py intraday-lab --pack PACK --line                  # Book + named rows, highlights, summary
python src/generic_utils/tv_scan_cli.py intraday-lab --pack PACK --ids NASDAQ:MRNA,ANT --quiet
python src/generic_utils/tv_scan_cli.py intraday-lab --rebuild --quiet                    # re-read every day file (after a recipe field change)
python src/generic_utils/tv_scan_cli.py page --template intraday_lab --day D --judgment J --out-dir RUN_DIR --strict
```

The refresh runs it as the optional suite `intraday_lab` (after board, about 40 s once the cache exists); the page
`intraday_lab` is in `templates_all` (`page-all --templates intraday_lab`). Code `generic_utils/intraday_lab.py`, recipe
`config/generic_utils/intraday_lab.json` (floor, session hours in UTC with daylight time, holidays, phases, volume curve,
fields, features with the phases they are known in, targets, measure rules, patterns, market readings), run cache
`logs/tradingview_analysis/intraday_lab/cache.duckdb` (rows of every run, appended run by run). Read
`PACK/intraday_lab/highlights.log` first (about 6 KB); never print `live` or `cells` rows.

`PACK/intraday_lab/intraday_lab.duckdb`:

- `runs`: every cached run: `at_et`, `phase` (pre / open1h / morning / midday / afternoon / post; closed and settle runs
  only give closes), `frac`, `stale` (a session run still showing the previous run's closes), the market readings.
- `today` (the last two sessions' runs, the path), `today_ind` (per industry and run), `ind_now` (per industry from the
  first session run to the newest: `drift_med`, `path` EXTENDING / FADING / REVERSING_UP / REVERSING_DOWN / FLAT).
- `live`: every floor name on the newest run, the Book and named ids first: features, `drift_today` / `path_today`, per
  target the up / down arrow counts and lists and family counts, `pats` (live patterns), the risk cell's `risk_q10_*` /
  `risk_pdn_d5` and `risk_usd_d5` on held lines, the board's band / kill.
- `cells`: group x feature x quintile x target: `lift` (mean daily difference against every name), `lift_t`, `n_days`,
  halves, `hit_lift`, `q10` / `q90` / `p_dn`, `dir`, `read`.
- `patterns` (name-level states, `live_n`, `live_names`), `market_reads` / `market_cells` / `market_patterns`.

## How the labels are made

- Official closes come from later runs: a post-close run's close, the next premarket run's close, or a live session run's
  close / (1 + change). A run in the first minutes after the open that still shows yesterday's closes is `stale`.
- Targets are percent from the scan's mark (session price, premarket price, after-hours price): `to_open` (premarket /
  after-hours only), `to_close`, `overnight` (the next open's gap), `next_day`, `d5`; each minus the run's floor median.
- A feature known only in some phases is empty elsewhere (a premarket run's gap and VWAP are yesterday's).

## Reading (17 Dec 2026: 375 runs, 108 session days, 168 close days)

1. Session cells are small and stable: the top fifth of the day move lags the floor about 0.15 pp into the close and the
   bottom fifth leads by about 0.14 (103 days); in the first hour under-VWAP names beat over-VWAP names by about 0.66 pp
   to the close. Use them to time exits (into strength) and limit buys (under VWAP), never as a course.
2. Premarket extremes revert toward the floor by the close (about 1.2 pp each side, t about 7.8), but the first half of
   the days carried most of it (about 2 pp vs 0.4): re-read the halves before leaning on it.
3. After-hours extremes overshoot (5%+ rises opened 4.2 pp under their mark, t -6.6, 24 nights; 5%+ drops closed 4.4 pp
   over): a held line is decided at the cash close, and a hedge on a deep after-hours drop is covered there, not the next
   afternoon.
4. Market-level readings have one observation a day: today's percentile is context, and the patterns (5-10 days each)
   rarely agree.
5. Counts are counts: never add `to_close_up` to `d5_up` or to any other order; no 0-100.

## Generic vs domain

The cache, closes, phases, cells, patterns and joins are generic (recipe knobs, no cutoff beyond the floor). Which fill to
time, which exit goes first, and any size remain judgment on the Daily's one budget.
