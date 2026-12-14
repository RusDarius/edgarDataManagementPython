---
name: signal-lab
description: Backward evidence on the all-fields day history (panel store since 2026-03-29, US $1B+) - which features and move-prediction scores led later excess returns at 1d / 7d / 14d / 28d / 56d and how reliably (overlap-corrected t, industry-neutral, halves, up vs down market), what prints did before and after (surprise, reaction, run-up, drift, hold-through), and how each briefing-pack list (radar, earnings lanes, short book, movers classes, course buckets) did afterwards. Use when the user asks for backtesting, what works, which signal or screener predicts, pattern discovery, performance tracking of scans or lists, post-earnings drift, or pastes SIGNAL LAB. Not the forecast (alpha-model), not a gate, not a 0-100.
---

# Signal lab

**What has led later excess returns in this data, how reliably, and did the pack's own lists deliver?**

## Commands

```powershell
python src/generic_utils/tv_scan_cli.py panel-store --quiet                            # append new day files + prediction runs (incremental)
python src/generic_utils/tv_scan_cli.py panel-store --derived --quiet                  # rebuild prints / labels / features only (after a measure change)
python src/generic_utils/tv_scan_cli.py signal-lab --pack PACK --no-update --line      # all studies -> PACK/signal_lab + digest
python src/generic_utils/tv_scan_cli.py signal-lab --pack none --studies prints        # one study, stamped run folder
python src/generic_utils/tv_scan_cli.py signal-lab --pack PACK --first-day 2026-07-01  # a sub-period (regime check)
python src/run_signal_lab.py --page                                                    # no-arg runner, + data-only page
```

The daily refresh runs `panel_store` as a producer (before compile) and `signal_lab` as an optional suite; `page-all` renders the `signal_lab` template. Read `PACK/signal_lab/highlights.log` first (a few KB); grep `queries.txt` before any SQL.

## Winners anatomy (the event view)

`tv_scan_cli.py anatomy --pack PACK --line` (`generic_utils/winners_anatomy.py`, recipe `config/generic_utils/anatomy.json`) answers "what did the big movers look like before they moved": top / bottom 5% tails per day, single legs and pairs of extreme legs by lift and `asym_up` (lift_up / lift_dn), a hold-out on the last window, the winner mix (print in window, industry wave), named patterns by month (`--test 'a:lo & b:hi & dte<=28'`), and today's names with pattern letters joined to the outlook (`candidates`, `short_candidates`). Order up-patterns by asymmetry, not lift (raw lift is volatility), and trust a pattern only if its month table holds through a bad month. Use it when the ask is pattern discovery, "obvious in hindsight" winners, or short-move alpha.

## Field mining (the wide search: what to look for next)

`tv_scan_cli.py field-mining [--catalog focused|full] --line` (`generic_utils/field_mining.py`, recipe `config/generic_utils/field_mining.json`; writes `logs/tradingview_analysis/field_mining/<stamp>_<catalog>/`) tests every numeric all-fields column, not only the store's ~70 features: the focused daily list on every store day (plus the slow columns' 5-file changes: estimate, target, rating and fundamental revisions) or the full ~3.5k catalog on the days a full scan ran. Price- and size-scaled columns become ratios to the close / market cap (a correlation test, then the recipe's `scale_name_rules` for long averages, per-share amounts and dollar flows); pre / post-market fields are excluded (they leak into close-to-close labels). Per feature x horizon (7d / 14d / 28d): rank IC and industry-neutral IC with a Newey-West t, a purged discovery / holdout split on the feature's own days, Benjamini-Hochberg q across all features, halves, `months_same` / `months_n` (months whose IC has the full sample's sign: the regime read), the recent window, tail lifts for big up / down moves with `tilt_top` / `tilt_bot` (up lift / down lift: above 1 the quintile's big moves lean up; both lifts high with tilt near 1 = volatility, size it, do not take a side), novelty against the store's features; `status` CONFIRMED / REPLICATED / UNCONFIRMED / NOISE, where CONFIRMED also needs `hold_indep` (holdout days / horizon files) >= `hold_min_indep` (3): at 28 days the store's holdout is about 2 windows, so 28-day features stop at REPLICATED until the store is longer; read 14d and the month counts there. Lesson of the first run (12 Dec 2026): quality and capital-allocation fields (buyback yield, Piotroski, gross margin, FCF growth) paid June-October and lost March-April and November; only accruals (`sloan_ratio_ttm`, low leads) held every month. Full-catalog-only columns are measured on full-scan days only (none since 28 Nov). Read `highlights.log`; `promote` lists CONFIRMED, novel features: candidates for a SQL line in `panel_store.json` (the user decides; never added by the tool), after which the signal lab and the alpha model follow them. Exploratory `market` table: each field's floor median vs the floor's forward return (n_indep small). Before trusting any field, run `tv_scan_cli.py data-health` (dead / renamed / rescaled fields, label anomalies).

## Basket lab (which groupings of stocks paid, and is it worth the risk)

`tv_scan_cli.py basket-lab [--horizons 28d,56d] [--floor 500000000] [--no-mine] --line` (`generic_utils/basket_lab.py`, recipe `config/generic_utils/basket_lab.json`; writes `logs/tradingview_analysis/basket_lab/<stamp>/`: `basket_lab.duckdb` with `named`, `mined`, `months`, `walkforward`, `live`, `legs`; `highlights.log`, `named.csv`, `mined_high.csv`, `live.csv`) holds equal-weight baskets on the US $500M+ floor (the store records $300M+ since 29 Mar) to each horizon against the floor's mean and, separately, against each name's industry mean (`mean_ex_ind`; `sector_bet` = the industry-neutral excess is under a third of the floor excess). Named baskets are one SQL condition each: S&P 500 / 400 / 600-like eligibility (cap band, positive GAAP EPS over four quarters and the last one, float 10%+, traded value 0.75x float cap; membership itself is not in the data), cap-line crossers, top-1000 / next-2000, classic factor screens (Piotroski value, magic formula, QARP with low accruals, shareholder yield, diluters, quality momentum, revision leaders) and outside-flow events. Mined baskets are every leg (a feature's top / bottom fifth that day, an outside event, a size tier, a sector), every pair and beam triples, chosen on discovery dates and judged on a purged holdout with BH q; `lift` says whether a pair / triple beat its own legs; near-copies (membership Jaccard 0.5+) fold into one representative (`dup_of`). `high` LONG / SHORT = annualised excess past the recipe hurdle (15%) in full, half of it in the holdout and half of it industry-neutral. **Read `walkforward` before any mined basket**: each month it picks the top baskets on what was known before that month and measures them in that month - the mining process out of sample. Thousands of mined baskets pass a one-year holdout in a trending year; the walk-forward says whether picking them works. `live` lists today's names in every named basket and every representative high basket (largest first): candidates for the Daily's one budget, never a second one. Lesson of the first run (13 Dec 2026, findings_log): the walk-forward of mined baskets lost 16% a year at 28 days (long side) although thousands passed the holdout; what held at every horizon was cash-backed earnings (+17-20% a year over the floor) and funded buybacks, and on the short side late filers, the accrual trap, offerings and new 13Ds at companies under $10B (-20% to -55% a year). Index eligibility and insider buying did not pay in that window.

## Outside flow (what TradingView does not print)

`tv_scan_cli.py outside-flow [--form4] [--sources ...] [--refetch sec_index] --quiet` (`generic_utils/outside_flow.py`, recipe `config/generic_utils/outside_flow.json`; store `logs/tradingview_analysis/outside_flow/outside_flow.duckdb`): SEC filings of listed companies by form family from the EDGAR full index (8-Ks = the corporate news flow, Form 4 / 144 / 3, new 13D vs 13D amendments, 13G, registrations and prospectus takedowns, late filings, M&A / tender, proxy contests, issuer tenders, delistings), insider open-market purchases and sales from the SEC insider data sets (owner role, 10b5-1 flag) plus the Form 4 documents filed since the newest data set (`--form4`, resumable), FINRA daily short-sale volume; `features` per store (as_of, symbol): window counts, insider dollars over market cap in bp, short-volume share and its z against the name's prior 60 days. Point in time (a filing counts from the store day after it was filed); a window the data does not cover is NULL, not zero. Generic user agent, no personal details. main.py runs it after the focused export; `run_daily_refresh.py --with outside_flow` refreshes it after the store. Headline tone / social sentiment has no free history: only forward collection could measure it.

## Data

- Store `logs/tradingview_analysis/signal_lab/panel_store.duckdb` (`generic_utils.panel_store`, knobs `config/generic_utils/panel_store.json`): `panel` (one row per as_of and id, newest run per file, $300M ingest floor), `pred` (move-prediction scores of the newest run before the scan), `series` (split flags), `prints` (one row per detected print), `labels` (`fwd_<h>`), `features` (the recipe's SQL expressions, point-in-time).
- Lab `PACK/signal_lab/signal_lab.duckdb` (`generic_utils.signal_lab`, knobs `config/generic_utils/signal_lab.json`): `factor_summary`, `factor_days`, `factor_month`, `feature_corr`, `print_events`, `print_cells`, `scan_summary`, `scan_days`, `scan_obs`, `scan_packs`, `market`.
- A new feature is a SQL expression in `panel_store.json` `features` (then `panel-store` rebuilds `features`); a new raw field is a line in `fields` (the next `panel-store` backfills it on every logged day from the run that day was ingested from, `backfill_log`, about 2 minutes; no full rebuild); a new pack list is a SQL line in `signal_lab.json` `scans.lists`. No script.
- Side panels (`side_panels` in `panel_store.json`): narrow per-day tables with their own floor, e.g. `multiples` (every market's stocks / DRs at $500M+: close, P/E, EV/revenue, EV/EBITDA, P/B, quarterly P/B, EV/FCF), read by `run_discount_path.py` (13 s instead of 10.5 min; `--from-files` walks the day files). A new side panel or a changed floor refills itself on the next update.

## How to read it

1. IC is the daily Spearman between a feature and the later excess return (minus that day's US $1B+ median). Sign says the direction: `lower` means low values led.
2. Trust `ic_t_indep` (non-overlapping periods) over `ic_t_nw`; the verdict uses the smaller. `n_indep` is how many independent periods back the number. 56d has one to three: direction only.
3. About 5% of tests clear |t| 2 by chance (`expected_false_at_t2` in the spec). STRONG over CONSISTENT; REGIME means it flips across halves or with the market (`ic_up_mkt` / `ic_down_mkt`).
4. `ic_ind` is the industry-neutral twin: a feature that only works across industries (sector momentum) shows a high `ic_mean` and a low `ic_ind`.
5. `feature_corr` shows which features rank names the same way (do not count them as separate confirmation).
6. Prints: `react` is the reaction session, `react_fx` against the market, `drift_fx_<h>` from the reaction close, `hold_fx_<h>` from the close before the print (the pre-print entry). Cells treat prints as independent; earnings season clusters them.
7. Scans: entry is the close the pack saw; excess is over the same pack's US $2B tape median. `side short` lists work when the excess is negative. Few pack days: the 28d rows are early.

## Using it in judgment

- A pointer from the lab can change Grade or the order you read a table in. It never filters a list, sizes a ticket, or creates a second NEW / ADD budget.
- Quote the number with its t and `n_indep` ("p_def 7d IC +0.06, t_indep 2.4, 14 independent periods"), not "works".
- Re-run after a regime change (`--first-day`) before leaning on a factor that was STRONG over the whole sample.

## Generic vs domain

The store, labels, features, IC, cells and list returns are generic (zero cutoffs beyond the floors in the recipes). The verdict bands are statistical conventions in the recipe. What to do with a pointer is judgment.
