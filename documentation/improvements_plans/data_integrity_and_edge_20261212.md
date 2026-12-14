# Data integrity and edge search (12 Dec 2026)

Three questions, asked on 12 Dec 2026 about the daily flows the operator relies on:

1. **Is the raw TradingView data valid?** Is it reliable and consistent with its own past? Did any field or structure change without the code following it?
2. **Do the derivation pipelines and the daily analysis data hold up?** These are the prediction profiles, the edge scan, MTP, the projection, growth radar, discount path, the pack and the panel store. Where is a bug, and where is a fix needed?
3. **Where is more edge?** What should we look for ahead of time to catch moves up or down?

Two read-only tools came out of it:

- `tv_scan_cli.py data-health` (questions 1 and 2) lives in `generic_utils/data_health.py`, with recipe `config/generic_utils/data_health.json`.
- `tv_scan_cli.py field-mining` (question 3) lives in `generic_utils/field_mining.py`, with recipe `config/generic_utils/field_mining.json`.

Neither tool changes a recipe, a profile or the store. Every fix below waits for the operator's word: an improvement is a new column or tool beside the existing ones, never a silent rewrite.

Flows covered:

- `run_upside_opportunity_scan.py --full-flow`
- `run_market_timing_policy.py`
- `run_growth_radar.py`
- `run_discount_path.py`
- `run_financial_projection.py`
- the raw sources `run_etf_scan_and_analysis_suite(...)`, `daily_prediction_move_analysis_suite()` and `export_focused_tradingview_fields_duckdb()`

---

## 1. Raw data (all-fields day files and move-prediction weeks)

**Scope:** 369 all-fields runs from 29 Mar to 11 Dec 2026, and 179 days of move-prediction outputs. Health is measured on the US floor (NASDAQ / NYSE / AMEX, stock / dr, $2B+).

### Sound

- **No truncation.** Stored rows equal `scan_data_count` on every run.
- **No type drift.** Every `all_fields_rows` column is VARCHAR by design; readers `TRY_CAST`.
- **No unit or scale change** on any focused field. The median jumps that did appear were near-zero oscillators and the volume of the session seen at scan time.
- **Column lists.** Full runs request 3,515 to 3,521 columns. Focused runs requested 242, then 243 from 29 Oct, then 253 from 18 Nov.
- **Full-scan history.** Full scans ran daily until about 13 Oct, then on 20 Oct, 28 Oct, 2 Nov, 6 Nov and 28 Nov. Since 28 Nov there are focused runs only.
- **Full catalog.** Across seven full scans (Jun to Nov), 95 of 3,521 columns were never filled on the floor. The `pre_change` / `post_change` families only look dead: they are session fields, filled only in their own session. The one real death in the catalog is `dividend_yield_recent`.
- **Universe.** The floor went from about 1,770 to about 2,010 names between 13 Oct and 6 Nov. The cause is US secondary listings, which entered on 3 Nov (known; patch 0001 R4).

### Fields that are dead or were never filled (focused list, US floor)

The "Weight in profiles" column shows each dead field's weight inside the profile component that reads it.

| Field | State | Who reads it | Weight in profiles | Live substitute (fill on 11 Dec) |
|---|---|---|---|---|
| `cash_ratio` | never filled since requested (3 Jun) | safety component of `forward_edge_active_v2` (w 0.9), `quality_value_compounder` (1.05), `durable_value_compounder_v1` (1.05), `asymmetric_value` (1.1), `defensive_fortress_v2` (1.15), `fragility_short` (1.05); the edge safety lens | 1-10% of the safety component, about 0.3-3% of the profile | `cash_n_short_term_invest_to_total_current_liabilities_fq` (89%) |
| `debt_to_assets` | never filled | none | - | `debt_to_asset_fq` (98%) |
| `price_earnings_forward_fy` | never filled | `durable_value_compounder_v1` valuation (w 1.25); configs `durable_value_compounder_v1`, `quality_growth_at_reasonable_price_v1` | about 3% | `non_gaap_price_to_earnings_per_share_forecast_next_fy` (89%), or close / `earnings_per_share_forecast_next_fy` (98%) |
| `dividend_yield_recent` | went dead: about 60% filled until 18 Aug, 0% from 1 Sep | quality component of `quality_value_compounder` (0.7), `durable_value_compounder_v1` (0.75), `asymmetric_value` (0.55); configs `income_compounder_v1` | 1-5% | `dividends_yield_current` (99.95%) |
| `ex_dividend_date_upcoming` | went dead: 16.7% filled on 8 Dec, 0% from 9 Dec, while `dividend_amount_upcoming` is still 16.5% filled (326 names on 11 Dec) | `config/generic_utils/catalyst_outlook.json` (`"exdiv"`) | - | `dividend_ex_date_upcoming` (identical values in the full scans; not on the focused list; unverified after 28 Nov) |
| `shareholder_yield`, `short_term_cash_coverage`, `_peer_market_cap_share`, `_peer_revenue_share` | never filled **in the day file**, by design | the prediction pipeline computes them in-process; in `profile_prediction_rows` `shareholder_yield` has 60,240 of 60,348 rows filled and `short_term_cash_coverage` 51,636 | - | none needed for the prediction profiles; see 2.2 for the edge safety lens |

**The effect on the scores is small.** The scorer skips a missing signal, so the remaining weights carry the component. Across 179 days the profile outputs have no NaN score and no 3-sd jump. Config hash changes appear in June and on 18 Nov, which are the known suite edits.

**The one visible loss is the outlook's ex-dividend events since 9 Dec.**

---

## 2. Derivations and daily analysis data

### 2.1 Sound

- **Refresh graph.** The last 29 refreshes were clean. The exceptions are `intraday` (3) and `compare` (1), both expected on a day with one run. The slowest steps are `focus_book` (about 498 s), `edge` (192 s) and `prediction` (122 s).
- **Pack.** The invariant `left = max(street, edge)` holds on all 179 names. Pack `pe_fwd` is filled on 47 of 50 names through the backfill.
- **Financial projection** (10 Dec): `fields_missing []`. Only 2 names have their bear / base / bull out of order. A name flagged for a currency mismatch gets no fair value, which is intended.
- **Growth radar.** The last stored run is 5 Nov, but a smoke run works (5 s).
- **Discount path** works, but takes 10.5 minutes because it walks three months of day files.
- **Edge outputs** are current (`source_date` 11 Dec).
- **Panel store.** 174 days with no duplicates in features, labels or series. The gaps are 2-7 Apr (Easter) and 14-21 Sep (4 trading days missing; the labels across the gap are correctly empty). All 523,851 7-day labels recompute with 0 mismatches.
- **Static scan.** No other NULL-skipping `least` / `greatest` bug (the rest wrap in COALESCE), no `or 0` averaging of numbers, and `date.today()` is used only as a fallback.

### 2.2 Bugs and fixes needed (each waits for the operator's word)

| # | Where | What is wrong | Measured effect | Proposed fix |
|---|---|---|---|---|
| F1 | prediction profiles | the dead raw inputs in section 1 | 0.3-3% of a profile's weight is silently missing; the ranking barely moves | A fallback layer: when a field is empty, read its substitute. It lives beside the profiles (a substitute map in the recipe), not as an edit to each profile |
| F2 | edge safety lens (`run_edge_research_tools.py`) | its indicators on `cash_ratio` / `shareholder_yield` / `short_term_cash_coverage` read the day file, so they are always 0; `indicator_pass_count` peaks at 8 of 11, which makes the tier thresholds (lines 594-598: 6 / 5 / 3 of 11) stricter than designed | with the substitutes, 34 of 4,707 names (0.7%) move up a tier | Same substitute map; or compute the two derived fields as the prediction pipeline does |
| F3 | catalyst outlook | `ex_dividend_date_upcoming` has been empty since 9 Dec | no ex-dividend events on the outlook since 9 Dec | Add `dividend_ex_date_upcoming` to the focused list and read it in `catalyst_outlook.json` (`exdiv`), falling back to the old field |
| F4 | panel store split guard | the guard flags a split only when TradingView's own `change` is under 25%; a split TradingView reports as a move slips through | missed splits: NYSE:CDLR 5 Nov (price ×0.296, market cap flat), NASDAQ:SVRE 18 Nov (×2.11, market cap flat). (Corrected 13 Dec: NASDAQ:SION 7→10 Aug was a real crash, not a split; its market cap followed the price a file later, ×0.14.) One-day spikes that reverse: NASDAQ:REPL, NASDAQ:PHOE, AMEX:EGG, NASDAQ:NMRA. NYSE:DOCS 7 Aug is borderline. Each poisons its forward labels and any IC that day for that name | Add a second guard beside the first: flat market cap on the day and three files later means a split; a one-day jump that reverses next file means a spike. Flag, do not delete |
| F5 | discount path | walks three months of day files | 10.5 minutes per run | Read the panel store's `series` and `features` for the history |
| F6 | pack sources | `focus_pool_dir` points at 1 Sep | none: no reader uses it | Cosmetic; drop it or point it at the newest pool |

**Intended behaviour, not bugs.** These looked wrong at first but are right:

- Session fields (pre / post market) are judged only in their own session.
- A currency-mismatched name gets no fair value.
- Labels stay empty across the September gap.
- The scorer skips a missing signal instead of filling it with 0. Filling with 0 would skew every ranking toward names with fewer fields.

### 2.3 Watching data health from now on

Run `tv_scan_cli.py data-health --line` after any TradingView change or before trusting a new field. The history file is incremental, so later runs read only new runs.

Optional: add it to the refresh as a light suite, since it is read-only. Until then it is on demand.

---

## 3. Edge search: field mining

### 3.1 What the tool does

`tv_scan_cli.py field-mining [--catalog focused|full] --line` tests every numeric column of the all-fields day files against the panel store's forward excess returns (7d and 28d by default). It also tests each slow focused column's 5-file revision (`__p5` = percent change, `__d5` = difference).

- **Data used.** It uses the run the store ingested that day, so every feature is known at the close that starts the label.
- **Scaling.** Price-like columns are divided by the close (`/px`) and size-like columns by the market cap (`/mcap`).
- **Exclusions.** Session, identity and text columns are left out.

For each feature and horizon it gives:

- the rank IC and the industry-neutral IC, with Newey-West t;
- a purged discovery / holdout split on the feature's own days, and Benjamini-Hochberg q across all features;
- halves, months and the last 21 days;
- the quintile spread;
- **tail lifts**: how much more often the top or bottom quintile had a big up move or a big down move than the floor did;
- **tilt**: the up lift over the down lift, which says whether a quintile's big moves lean up or down;
- **novelty**: the maximum rank correlation with any panel-store feature;
- a market table: each field's floor median against the floor's forward return (exploratory, few independent weeks).

`promote` lists the CONFIRMED features that are novel. They are candidates for `config/generic_utils/panel_store.json`, and the tool never adds them itself.

**Limits.** All of this is in-sample on one store and mostly one regime. A feature that only full scans carry is tested on roughly the days a full scan ran.

### 3.2 First results

**Focused catalog.** Run `logs/tradingview_analysis/field_mining/20261212_2148_focused/`, the final one: 7d, 14d and 28d, scaling name rules, and CONFIRMED needs 3+ independent holdout windows.

- Coverage: 174 days (29 Mar to 11 Dec) and 356 features, which are the 253-column daily list plus the 5-file revisions of its slow columns.
- On the US $2B+ floor, about 1,700 names a day.

At **7 days, nothing passes**: 354 of 354 features are NOISE. On this store, no single raw field leads one-week excess returns once 354 tests are corrected for.

At **14 days, 1 feature is REPLICATED**: `free_cash_flow_yoy_growth_ttm`. Its IC is +0.030 (industry-neutral +0.028), t is 4.26 in discovery and 1.01 in holdout (4.8 windows), and its IC has the right sign in 7 of 8 months. The low-FCF-growth quintile has 1.71× the floor's big 14-day down moves (±15%), with a tilt of 0.73.

At **28 days, 2 features are REPLICATED and 10 are UNCONFIRMED.** Nothing can be CONFIRMED at 28 days yet: the holdout is about 2.2 independent windows, and an overlap-corrected t on that is not reliable. The month counts are the better read there.

| Feature | Read | IC (ind-neutral) | t disc / hold | Months | Tails (28d, ±20%) | Novelty |
|---|---|---|---|---|---|---|
| `sloan_ratio_ttm` (accruals: earnings not backed by cash) | **low leads** | -0.041 (-0.034) | -3.55 / -3.72 | negative in 8 of 8 months (Apr to Nov) | the high-accrual quintile has 1.63× the floor's big down moves vs 1.15× its big up moves (tilt 0.71) | 0.22 (`ey_ttm`): not in the store |
| `ncavps_ratio_fq__d5` (5-file change in net current assets per share) | rising leads | +0.009 (+0.003) | 4.37 / 2.58 | positive in 7 of 8 | none (tilt about 1.0) | 0.04 |

- **`sloan_ratio_ttm`** is the classic accruals effect, and here it is steady, industry-neutral and novel to the store. Two prediction profiles already weight it inverted (`durable_value_compounder_v1` 1.15, `value_recovery_v1` 1.1), but the panel store, the signal lab, the alpha model and the lane book never see it. **Promote** it, and use its high quintile as a down-tail flag on longs.
- **`ncavps_ratio_fq__d5`** passes the statistics, but its quintile spread is 0.027 pp over 28 days. The revision exists on only a few names in any week, so the dense IC is diluted. Test it in the event mode (roadmap 2) before promoting.

**Steady but not past the q test** (status NOISE because q is above 0.10 across 354 tests): the cash-quality group.

- `free_cash_flow_margin_ttm` IC +0.063, t 2.14 / 2.08
- `gross_margin_ttm` +0.062, t 2.09 / 2.41
- `free_cash_flow_yoy_growth_ttm` +0.039, t 2.84 / 1.40

Its bottom quintile is the clearest down-tail finder in the focused list: **1.85× the floor's big 28-day down moves vs 1.10× its up moves (tilt 0.59)**. Its top quintile tilts up (1.24). This agrees with the lane-book reading of 11 Dec (punished quality outside AI paid; cash burners after a move did not).

**UNCONFIRMED** (the discovery passes, the holdout does not):

- **Flipped in the holdout:** `cash_per_share_fq` and `_current` (+0.038 in the first half, -0.012 in the second); `ebitda_yoy_growth_ttm` (recent -0.080).
- **Volatility, not direction:** `ebitda_yoy_growth_ttm`, both quintiles have 1.3-1.7× both tails. Size these names down; don't take a side on them.
- **Direction-leaning:** `debt_to_revenue_ttm`, whose high quintile tilts down (0.62).

**Market table (exploratory, about 34 independent weeks).** The floor's median 30-day traded value over market cap against the floor's next week: rho +0.60 (t 4.2, halves 0.52 / 0.63). Both series trend with the year, so a shared trend can produce this. It is context, not a timing signal, until it survives a detrended test.

**The regime lesson.** Several capital-allocation and quality fields are on the focused list, so the 174-day run shows their months:

| Field | 28d IC by month: Mar / Apr / May / Jun / Jul / Aug / Sep / Oct / Nov |
|---|---|
| `buyback_yield` | -0.074 / -0.058 / +0.068 / +0.085 / +0.097 / +0.035 / +0.142 / +0.179 / -0.025 |
| `piotroski_f_score_ttm` | -0.081 / -0.058 / +0.029 / +0.057 / +0.038 / +0.056 / +0.214 / +0.046 / -0.056 |
| `gross_margin` | -0.008 / -0.002 / -0.007 / +0.179 / +0.095 / +0.076 / +0.089 / +0.031 / +0.025 |
| `free_cash_flow_yoy_growth_ttm` | -0.002 / -0.002 / +0.050 / +0.069 / +0.025 / +0.042 / +0.119 / +0.030 / -0.028 |
| `sloan_ratio_ttm` (low leads) | +0.019 (3 days) / -0.043 / -0.028 / -0.033 / -0.037 / -0.049 / -0.061 / -0.055 / -0.026 |

- **Quality and capital discipline paid from June to October**, during the AI de-rating, when quality was in demand. They lost in the spring rally and again in November's bounce.
- **Accruals were the one fundamental that led in every month.**
- **Over the year as a whole**, `buyback_yield` is NOISE (t 1.3) even though it averaged +0.10 from June to October.
- **Practical reading:** treat quality and capital-allocation fields as a regime lane, not a standing signal. They pay when the tape punishes stories and is selective, and they lag when the tape is broad and speculative. The sentiment tool's breadth and dispersion readings are the switch to test (roadmap 5).

**Full catalog.** Run `logs/tradingview_analysis/field_mining/20261212_2304_full/`, with the same rules as the focused run above.

- Coverage: the 90 days with a full scan, which is 19-21 days a month from June to September, 10 in October and 2 in November. The 28 Nov scan has no 28-day label yet.
- 3,233 features: 1,467 price levels divided by the close (`/px`), 123 dollar amounts divided by market cap (`/mcap`), 51 date stamps and 1,450 raw columns.
- Each field is filled on 1,500-1,800 names a day.

At **7 and 14 days, nothing passes.** The two 14-day UNCONFIRMED rows are `recommendation_under` and a doji flag.

At **28 days, 762 features are REPLICATED and 486 are UNCONFIRMED.** That count overstates the evidence, for three reasons:

- The holdout is 1.3 independent windows, so REPLICATED only means the sign held for about one more month.
- The months cover only June to October. The focused run shows that quality and reversal both paid in that stretch.
- Thousands of correlated technical columns repeat the same few factors.

**What most of the 762 are: technical levels and oscillators** (RSI, Stoch, Recommend, ADX ±DI, MoneyFlow, Aroon, moving averages over the close). They all say one thing. Over 28 days, names stretched above their monthly averages gave back, and washed-out names bounced.

- Examples: `Recommend.All|1M` IC -0.100, `RSI|1M` -0.111, `SMA20|1M/px` +0.123.
- It depends on the regime: strong in June, July and October, flat or reversed in August and September. The first-half IC is -0.17 and the second-half IC is -0.03.
- The store already carries it: novelty is 0.62-0.94 against `rng52`, `r_12m` and `vs200`. **Do not add these columns.**
- The same group gives the useful tail read:
  - Names far above their monthly lower Keltner or Bollinger band had 3.1-3.5× the floor's big 28-day down moves.
  - Names far above their monthly 200-300 EMAs had 2.8-2.9× the down moves and no extra up moves (tilt 0.34-0.36).
  - A stretched long carries a down tail rather than a lower mean. Size it; don't fade it.

**Capital allocation and the balance sheet.** These are the reason the full catalog was rerun with dollar amounts scaled to market cap.

| Feature | Read | IC (ind-neutral) | t disc / hold | Months (Jun-Oct) | Tails (28d, ±20%) | Novelty | On the focused list |
|---|---|---|---|---|---|---|---|
| `issuance_of_stock_net_ttm/mcap` | low leads (net buyers) | -0.104 (-0.098) | -2.61 / -5.07 | 5 of 5 | heaviest issuers 2.18× down moves, heaviest buyers 0.37× | 0.51 (`fcf_yield`) | no; mirror of `buyback_yield` |
| `share_buyback_ratio_fq` | high leads | +0.081 (+0.082) | 2.36 / 4.01 | 5 of 5 | low quintile 2.14× down moves | 0.43 | no |
| `effective_interest_rate_on_debt_fy` | **low leads** | -0.055 | -7.61 / -2.92 | 5 of 5 | no clear lean | **0.26** (`nd_ebitda`) | no |
| `effective_interest_rate_on_debt_ttm` | low leads | -0.033 (-0.032) | -7.93 / -2.66 | 4 of 5 | no clear lean | 0.27 | no |
| `total_debt_yoy_growth_fy` | **low leads** | -0.027 (-0.025) | -2.61 / -5.35 | 5 of 5 | fastest debt growers 1.81× down moves (tilt 0.68) | **0.24** (`rev_yoy`) | no |
| `fixed_assets_turnover_fq` | high leads | +0.084 (+0.090) | 2.57 / 5.56 | 5 of 5 | low quintile 1.47× down moves (tilt 0.55) | 0.38 | no |
| `free_cash_flow_yoy_growth_fy` | high leads | +0.046 (+0.046) | 5.37 / 5.10 | 5 of 5 | low quintile 1.84× down moves (tilt 0.55) | 0.36 | no (the `_ttm` is) |
| `sloan_ratio_fy` | low leads | -0.038 | -5.80 / -7.35 | 5 of 5 | as `_ttm` | 0.20 | no (the `_ttm` is) |
| `beta_5_year` | low leads | -0.121 (-0.072) | -2.98 / -2.22 | 5 of 5 | high quintile 2.74× down moves | 0.65 (`beta`) | no; the store has `beta` |
| `buyback_yield` (for comparison) | high leads | +0.104 (+0.098) | 2.61 / 5.07 | 5 of 5 | top quintile 0.37× down moves (tilt 3.15) | 0.51 | yes |
| `sloan_ratio_ttm` (for comparison) | low leads | -0.049 (-0.039) | -6.07 / -6.78 | 5 of 5 | high quintile 1.74× down moves | 0.23 | yes |

Reading:

- **The scaling fix works.** As a share of market cap, net issuance is the exact mirror of `buyback_yield`: the same |IC| (0.104) and the same tails. It adds nothing that `buyback_yield` does not already give.
- **Full-only fields can only be judged in the friendly regime.** The full catalog sees June to October, the months in which the focused run shows quality and capital discipline paying.
  - `buyback_yield` is 5 of 5 here, but NOISE on the 174-day focused run (6 of 8; it lost in March-April and November).
  - So every full-only "5 of 5" describes that regime only. These fields have not been collected since 28 Nov, so no other regime can test them until they are collected daily.
- **The novel group is the debt side** (novelty under 0.3, with nothing in the store measuring it):
  - Companies that paid a high rate on their debt, or grew debt fast, lagged the floor. Fast debt growers also carried 1.8× the down tails.
  - With `fixed_assets_turnover_fq`, this is the balance-sheet half of the quality lane. The store holds only `nd_ebitda`.
- **Next step: decision (g).** Add `effective_interest_rate_on_debt_fy`, `total_debt_yoy_growth_fy`, `fixed_assets_turnover_fq`, `free_cash_flow_yoy_growth_fy` and `sloan_ratio_fy` to `FOCUSED_REQUIRED_FIELDS` in `src/data_analysis_scripts/trading_view_export_all_tdfields.py`.
  - The focused request goes from 253 to 258 columns, which is still one request under `FOCUSED_CHUNK_SIZE` 300.
  - In 2-3 months they can be judged across regimes, the way `sloan_ratio_ttm` was.
  - `share_buyback_ratio_fq` and net issuance are left out because `buyback_yield` covers them.

**Earlier runs are superseded.**

- The first run (`20261212_2007_focused`) mixed 45 days of full-scan columns into the focused list. Its extra passes (`ADX-DI|240`, `BB.upper|240/px`) came from correlated technical columns with no holdout.
- The second run (`20261212_2015_focused`) labelled the two 28-day features CONFIRMED on a 2-window holdout.
- The first full run (`20261212_2139_full`) ranked price levels and dollar amounts unscaled (`SMA300|1M`, `issuance_of_stock_net_ttm`), and it called features CONFIRMED on t values inflated by a short holdout (`dps_common_stock_prim_issue_yoy_growth_fy` t 13.7 on IC 0.033).

The tool now restricts the focused catalog to the focused list, holds out each feature on its own days, scales price levels and dollar amounts by name rules when the correlation test misses them, and requires 3 independent holdout windows.

---

## 4. Roadmap: where the next edge is likely

The ordering is by expected value per hour of work, judged from what the store already shows.

1. **Promote the confirmed fields** into `panel_store.json`, so the signal lab, the alpha model, the lane book and the dossier can use them. Section 3.2 has the list. This is a recipe change and needs the operator's word.
2. **Revision events, measured as events.** A slow field changes on only a few names in any week (a print, an estimate change), so a dense IC over every name dilutes it to around 0.01 even when the effect is real.
   - Next step in `field_mining`: an event mode that measures only names whose field changed in the window, splits up changes from down changes, and reports the drift after the event at each horizon.
   - This is where pre-announcement and post-announcement drift live: estimate revisions, guidance, balance-sheet changes after a print.
3. **Tail tilt before IC for trade choice.** A quintile with fat tails on both sides is a volatility pool: size it down or hedge it.
   - A quintile whose big moves lean one way (tilt well above or below 1, and stable across months) is a direction finder.
   - Use it for the long-or-short side of a ticket. Do not turn it into a score.
4. **Orthogonal data:** `holder_base_and_flow_plan.md`.
   - Layer A, the flow profile from the store, needs no new data. Start there.
   - Then Form 4 insider cluster buys and FINRA short interest / short volume.
   - The SEC loaders in `src/data_loaders/sec_api_loaders` and `edgar_*` already exist. This data is not in TradingView's price fields, so it is the most likely source of edge the tape has not paid for.
5. **Regime-conditioned IC.** Split each feature's IC by market state (floor 5-day move up or down, breadth quintile, drawdown depth).
   - The October 2026 lesson (most up patterns lost) says a feature's sign can flip with the regime.
   - The signal lab already splits up and down markets. Field mining should add the same split and the sentiment tool's state.
6. **Market sentiment readings that are not in TradingView**: put / call, VIX term structure, AAII, fear / greed.
   - They go in today as OUTSIDE rows (`sentiment-add`), shown but never measured.
   - Automating a daily fetch would let `market_sentiment` measure them once there are about 40 independent weeks.

---

## 5. Decision list for the operator

| Code | Decision | Default if nothing is said |
|---|---|---|
| (a) | Substitute map for dead fields in the prediction profiles and the edge safety lens (F1, F2) | nothing changes; about 0.3-3% of some profiles' weight stays empty |
| (b) | `dividend_ex_date_upcoming` on the focused list and in the outlook (F3) | ex-dividend events stay missing |
| (c) | Second split / spike guard in the panel store (F4) | the 7 names above keep bad labels |
| (d) | `data-health` as an optional refresh suite | on demand |
| (e) | Discount path reads the panel store (F5) | 10.5 minutes per run |
| (f) | Promote `sloan_ratio_ttm` into `panel_store.json` (3.2). It is the only fundamental that led in every month, both catalogs, industry-neutral and novel. The FCF growth / buyback / gross margin / piotroski group goes in as a regime lane, not a standing signal | candidates stay in the mining run folder |
| (g) | Add the 5 full-only debt and cash-quality fields to `FOCUSED_REQUIRED_FIELDS` (3.2, full catalog) | not collected since 28 Nov; they can only be judged on the June-October regime |

---

## 6. Status on 13 Dec 2026

The operator approved (a), (b), (c) and (d) as one task, then (e), (f) and (g) as the second task with the basket and outside-flow research (section 7).

| Code | State | What was done | Measured effect |
|---|---|---|---|
| (a) F1 | done | `config/generic_utils/field_substitutes.json` with `generic_utils/field_substitutes.py`. The prediction scan requests the substitutes of the fields it asks for. `_enrich_with_peer_metrics` (every scoring path) fills a dead field from its first live substitute, original first. Profiles are unchanged | 11 Dec run rescored offline. 6 profiles read a dead field. Rank correlation with vs without the fill is 0.994-0.9999 per horizon; top-50 overlap is 46-50 of 50. `cash_ratio` is filled on 4,419 of 5,030 rows and the dividend yield on 5,020. `price_earnings_fwd` arrives with the next live scan |
| (a) F2 | done | The edge safety lens reads `cash_ratio` through its substitute. It computes `short_term_cash_coverage` (cash and short-term investments over short-term debt, FY then FQ) and `shareholder_yield` (buyback plus dividend yield) as the prediction scorer does | Same day (11 Dec), 4,707 names: the three indicators go from 0 names to 1,130 / 3,004 / 3,514. `indicator_pass_count` now reaches 11 of 11. 531 names change tier: 128 up, 403 down. "Safer" goes from 57 to 31. Averaging three more percentiles narrows the safety score, so the fixed 0.80 / 0.68 / 0.55 cut points in `run_edge_research_tools.py` bite harder. Recalibrating them is the operator's decision (follow-up) |
| (b) F3 | done | `dividend_ex_date_upcoming` and `price_earnings_fwd` are on `FOCUSED_REQUIRED_FIELDS`, and the export also requests every substitute of a requested field (focused list 253 → 256 columns). The catalyst outlook reads its fields through the substitutes | Ex-dividend events return with the next focused export: the 11 Dec file does not carry the new column. On 10 Aug both fields were filled; all 10,918 rows matched to the same UTC day |
| (c) F4 | done | Second split rule (`split_rule` = `mcap`: cap flat on the day and 3 files later; that file must exist) and `spike_flag` (cap flat, a next close comes back). Labels never start on a spike close and skip it as a target. The old rule's 34 splits are unchanged. Switch: `split_guard.mcap_rule` | On the store: 3 new splits (NYSE:CDLR, NASDAQ:SVRE; NYSE:DOCS 7 Aug borderline, price ×1.90 while the cap rose 26%, flagged so its doubtful labels go empty) and 4 spikes (NASDAQ:REPL, NASDAQ:PHOE, AMEX:EGG, NASDAQ:NMRA). Labels changed: 8 at 1 day, 16 at 7 days, 36 at 28 days, on 7 names. Rebuild cost about 3 s. A fallback to "the last file there is" was tried and rejected: it flagged 19 real crashes whose cap caught up a day later before the name left the floor |
| (d) | done, opt-in | `data-health` no longer reopens unchanged day files and caches each full run's fills: 36 s → 1.8 s with nothing new. `--if-due` does work only when a full-catalog run arrived or `due_days` (7) passed (0.7 s otherwise). It keeps the 12 newest run folders. The refresh has a generic `on_demand` step flag with `--with NAMES`; `data_health` is such a step, off by default | Space: history 3.1 MB plus about 1.4 MB per run folder, capped at 12 |
| new | done | `tv_scan_cli.py field-discovery` (`generic_utils/field_discovery.py`): TradingView's own field list against a probe of the largest names per industry / sector / ETF focus and the newest full run; `--augment` appends new live fields to the catalog CSVs | 13 Dec (a Sunday): 4,148 fields listed. Stocks: 3,379 live, 273 new and live, 8 went dead (the old `ex_dividend_date_*` / `payment_date_*` / `amount_*` family), 33 dead, 59 ETF-only. Every substitute is live. Augmented: stock catalog 3,515 → 3,788, ETF 2,936 → 3,126; backups `savedData/*.backup_20261213_1623.csv` |
| (e) F5 | done (13 Dec, second task) | The store has side panels (`side_panels` in `panel_store.json`): `multiples`, every market's stocks / DRs at $500M+ (close, P/E, EV/revenue, EV/EBITDA, P/B, quarterly P/B, EV/FCF), filled from each day file's own run. `run_discount_path.py` reads it plus any day file newer than the store (`--from-files` keeps the old walk). A field or side panel added to the recipe is backfilled on the next `panel-store` from each logged day's run (`backfill_log`), with no full rebuild | 10.5 min → 12-13 s. Against the 12 Dec file walk on the same newest file: 3,117 of 3,127 names identical, the reading list identical (778 / 778), every path label identical but one. The 10 that differ are recent listings whose first days were under $500M or had no market cap (NASDAQ:AGLT, NYSE:MSGR, ...): their window starts a few days later. Backfill of 11 new fields + the side panel on 174 days: 1 min 38 s; a floor change refills the side panel in 32 s |
| (f) | done | `sloan` (`sloan_ratio_ttm`) and the quality group (`bb_yield`, `piotroski`, `gm`, `fcf_g`) plus `float_pct` are store fields and features on all 174 days (backfilled). The signal lab follows them automatically; the alpha model's feature list is unchanged (a change there is a separate decision). Lane book: `day_fields` (one reading per store day; `story_gap_1m` = cash burners' median month return minus cash makers'), lanes `quality_cash` (low accruals, FCF growing, gross margin 30%+, buybacks or F-score 7+), `quality_cash_punish` (the same while `story_gap_1m` < 0) and the avoid lane `accrual_trap` | On the $2B floor, 29 Mar - 11 Dec: `quality_cash` +1.89% 28d excess vs the median name (≈ +28% a year), block t 3.7, both halves positive (+1.81 / +1.95), 54% hit, about 230 names a day. The regime switch did not help: +1.77% on the 112 days stories were punished, +2.16% on the other 62, so quality-with-cash was a standing lane this year, not a regime lane. `accrual_trap` (top accrual fifth burning cash): -2.2% 28d, 29% of names down 10%+ in 28 days vs 17% for the floor |
| (g) | done | `effective_interest_rate_on_debt_fy`, `total_debt_yoy_growth_fy`, `fixed_assets_turnover_fq`, `free_cash_flow_yoy_growth_fy`, `sloan_ratio_fy` on `FOCUSED_REQUIRED_FIELDS` (focused request 260 columns, one call) and in the store (`int_rate`, `debt_g`, `fa_turn`, `fcf_g_fy`, `sloan_fy`) | The backfill found history the mining run had not used: the store's newest daily run was a full-catalog scan on every day from 29 Mar to 1 Sep (about 2,700-2,860 names a day), so the five fields span the spring rally too. 28d rank IC by month on the $500M floor (daily mean, not overlap-corrected): `fa_turn` +0.071, positive in all 7 months including March-April; `sloan_fy` -0.028, 6 of 7; `int_rate` -0.033 and `debt_g` -0.016 were positive in the March-April rally and negative May-September, like the quality group (`bb_yield` +0.080, `piotroski` +0.052, `gm` +0.057, `fcf_g` +0.055: all lost March-April). Daily collection restarts with the next focused export |

**Is field discovery reliable?** For names, yes: the list is TradingView's own, and it matched 3,501 of the catalog's 3,515 names. The other 14 are virtual columns the scanner accepts anyway. For fill, it is reliable enough as a probe, with three limits:

- A listed field can be empty everywhere: `cash_ratio`, `price_earnings_forward_fy` and the old dividend-date family are all listed and dead.
- About 330 large names can miss a field that fills on a few small names. The full-run history separates RARE from WENT_DEAD (an empty probe where the full run's fill predicted 3+ hits).
- Intraday fields read best on a weekday in the cash session. The first run was on a Sunday.

The new fields worth testing are the forward estimate sets (`*_estimate_fy` / `_ntm` / `_fq`: EBITDA, EBIT, FCF, net income, capex, DPS, 86-100% filled), the `*_fwd` multiples (`price_earnings_fwd`, `price_sales_fwd`, `enterprise_value_ebitda_fwd`) and the IPO set.

**Follow-ups:**

1. Secondary readers of `debt_to_assets` outside the daily flow (`trading_view_safety_check_v1`, `financial_projection/overview_fields`, `tools/edge_opportunity_deep_dive`) still read it directly. Each needs one `fill_rows` / `coalesce_sql` call when it is next touched.
2. `downside_risk` and `recovery_clock` read panel closes directly. They can skip `spike_flag` rows.
3. The safety lens tier cut points (F2 above).
4. Test the new estimate and `_fwd` fields in field mining once the focused list carries them (they arrive with (g)).
5. `fa_turn` (fixed-asset turnover) led in every month it was collected, including the spring rally: a candidate for the alpha model's feature list once the daily collection gives it the autumn too (the store has it 29 Mar - 1 Sep, then from 13 Dec).


## 7. Basket and outside-flow research (13 Dec 2026)

**What the operator asked.** Custom baskets (S&P-like criteria and other groupings) and characteristics that predict returns, on a wider universe ($500M+ instead of $2B); the outside blind spot (news flow, sentiment) combined with the data; and alpha high enough to be worth the risk (5% a year is not).

**The wider universe already existed.** The panel store has recorded every US stock and DR from $300M since 29 Mar (about 3,400 names a day, ~490 between $500M and $1B). Only the readers filtered at $1B (signal lab, alpha model) or $2B (lane book, field mining). The basket lab reads $500M+; `--floor` changes it. No producer change was needed in `main.py` for the floor.

**New tools.**

| Tool | What it adds | Cost |
|---|---|---|
| `tv_scan_cli.py outside-flow` (`generic_utils/outside_flow.py`) | SEC filings by form family (EDGAR full index from Oct 2025: 186k Form 4, 62k 8-K, 42k Form 144, 13D / 13G, offerings, late filings, M&A ...), insider open-market purchases / sales (SEC data sets through 30 Sep 2026; Form 4 documents after that, resumable: 25,603 documents for Oct - 11 Dec read in 2 h 13 min, 21,635 purchase / sale rows), FINRA daily short volume (238 days), the TradingView US stock headline stream from 13 Dec (forward only: the feed keeps about a day and a half; per-name history is 200 items) | First load: 33 s (SEC) + 2 min 20 s (FINRA) + about 2 hours (Form 4 documents, once); daily: under a minute plus that day's Form 4s. Store about 150 MB |
| `tv_scan_cli.py basket-lab` (`generic_utils/basket_lab.py`) | Named baskets (index rules, factor screens, outside-flow events) and mined baskets (legs, pairs, beam triples), against the floor and against each name's industry; holdout, BH q, lift, near-copy folding, a month-by-month walk-forward of the mining, today's names | About 7 minutes for four horizons; `--no-mine` about 100 s |

**Findings** (full numbers in `documentation/market_insights/findings_log.md`, 13 Dec):

1. **Mining combinations does not produce tradeable alpha on this history.** Thousands of mined baskets passed a one-year holdout with 100%+ annualised excess, but picking the best of them each month on what was known then lost 16% a year at 28 days (long side, 2 of 5 months positive). In-sample combinations are this year's regime, not an edge.
2. **What held at every horizon is simple and economic.** Cash-backed earnings (low accruals with FCF growing: +17-20% a year over the floor, 8 of 9 months; about half of it industry-neutral) and funded buybacks (+16-23%). These clear the 15% hurdle against the floor; industry-neutral they are about 9-14%.
3. **The outside data earns its place on the short side.** Late filers -55% a year; the accrual trap (top accrual fifth burning cash) -28.5%; prospectus takedowns and new 13Ds at companies under $10B -22% each; merger / tender filers -12%. Each worked in 6-7 of 9 months.
4. **Index eligibility and insider buying did not pay here.** S&P-like eligibility baskets were within ±5% a year of the floor. Insider cluster buys lost 10% a year at 28 days; with the October - December Form 4s read (run `basket_lab/20261213_2043`) they lost 8% (-7.6% industry-neutral, 4 of 9 months positive), officer buys 3.5%.
5. **High enough, honestly.** No single long basket that survives the walk-forward clears 15% a year industry-neutral. The 15%+ comes from a long / short spread: long cash-backed quality and funded buybacks, short the red flags (about 30-40% a year in-sample at 28 days). The short legs are small and mid caps; borrow and CFD availability decide whether they can be traded.

**Data notes.**

- The headline stream has no history, so it can only be tested after two or three months of daily collection.
- `takedown` counts every 424B prospectus, and a large company's 424B is usually a bond issue. The equity-like read is the under-$10B basket.
- New 13Ds at large companies are mostly parents and foundations, not activists. Hence the under-$10B restriction.
- TradingView's Sloan ratio includes investing cash flow: in 2026 the high-accrual fifth holds the AI capex spenders. `accrual_trap` (cash burners only) is the clean short.

**Follow-ups.**

1. ~~Rebuild `outside-flow` features when the Form 4 read finishes, then re-run `basket-lab` for the insider baskets with October-December.~~ Done 13 Dec: features rebuilt (13D new / amend split, headline columns), run `basket_lab/20261213_2043`; insider buying still negative (finding 4).
2. A long / short basket page (the quality longs and the red-flag shorts with today's names, bands and kills), if the operator wants one.
3. A borrow / CFD check for the short candidates before any short is proposed.
4. Re-run the walk-forward each month: a mined basket earns trust only when the process itself starts working out of sample.
