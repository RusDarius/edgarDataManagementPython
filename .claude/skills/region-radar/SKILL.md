---
name: region-radar
description: Region radar - every listed stock in the all-fields scan read by region and market (US, Europe, Japan, China & Hong Kong, Korea, Taiwan, India, ASEAN, Australia, Canada, Latin America, Middle East, Africa) - where the money went over the week / month / quarter / year (local currency), breadth, valuation and street medians, region x industry and region x sector cells against their own region and the same US industry, which cells are building or fading over the stored day files, the measured record of regional leadership, every non-US name at the floor with its cell, forward P/E against its cell and the US industry, street upside, quality, its US line and the entry book's band / kill, and a coverage table of which project layer sees which region. Use when the user asks about markets outside the US (Europe, STOXX 600, Japan, Asia, emerging markets), regional rotation or flows, a sector or industry abroad that ran (e.g. European IT services), non-US value or growth, whether coverage is wide enough or something non-US is being missed, or pastes REGION RADAR. Not the Daily budget, not a 0-100.
---

# Region radar

**Where outside the US is money going (and where is it leaving), on which horizon, in which industries, against the same US industry, and which names in those cells are worth a band and a kill?**

The rest of the project is US-first: the panel store and every measured study (signal lab, lane book, alpha model, rotation, sentiment, deterioration, focus odds) read NASDAQ / NYSE / AMEX only; move-prediction and edge score the US, Europe, Canada and Mexico (`PREFERRED_MARKETS` has Asia-Pacific commented out); the global tape reads today's change only. The all-fields scan itself reads every TradingView market and the day files keep it since 29 Mar 2026. This tool reads that scan for every region on every horizon, with no new producer.

## Commands

```powershell
python src/generic_utils/tv_scan_cli.py region-radar --pack PACK --line          # about 10 s: snapshot + 36 checkpoints + record + coverage -> PACK/region_radar
python src/generic_utils/tv_scan_cli.py region-radar --pack PACK --no-history --line   # snapshot only (no _prev / path / record)
python src/generic_utils/tv_scan_cli.py region-radar --db DAYFILE --run RUN --out-dir DIR --line   # a given run
python src/generic_utils/tv_scan_cli.py named --db PACK/region_radar/region_radar.duckdb --table names --ids EURONEXT:CAP,TSE:6503 --fields ... --line
python src/generic_utils/tv_scan_cli.py page --template region_radar --day YYYYMMDD --judgment J --pack PACK --out-dir RUN_DIR --strict
```

Code `generic_utils/region_radar.py`, recipe `config/generic_utils/region_radar.json` (markets -> regions by exchange, exclusions with a reason, floors, names fields, history step / horizons / split guard, record signals, coverage layers), page `config/generic_utils/pages/region_radar.json`, test `src/tests/test_region_radar.py`. Read `PACK/region_radar/highlights.log` first (about 6 KB); never print `names` rows.

`region_radar.duckdb`:

- `regions`: one row per region (`level` region) and per market (`level` market): n, mcap, `top_w`, cap-weighted `cw_d / cw_w1 / cw_m1 / cw_m3 / cw_m6 / cw_ytd / cw_y1`, medians, `*_vs_us`, breadth `pct50 / pct200 / pct_hi`, `med_pe_fwd` + `pe_fill`, `med_pt_up` + `pt_fill`, growth / FCF / yield medians, `_prev` and `path`.
- `cells` (region x industry) and `sectors` (region x sector), `cell_min_names`+ names: the same reads plus `xs_*` (over the region), `us_*` (the same US industry), `vs_us_m1` / `vs_us_med_m1`, `pe_vs_us`, `largest`, `xs_m1_prev` / `d_xs_m1` / `d_pct50` / `path`.
- `names`: every non-US name at `names_mcap_usd` (fields in the recipe), its cell, `pe_vs_cell` / `pe_vs_us_ind`, `us_line`, `in_book`, the entry book (`sma_role`, `entry_low`, `entry_high`, `kill_px`, `trim_px`, `exit_target`, `mark_vs_band`, `rr_at_band`). Prices in the quote currency.
- `region_trend` (wide: `<region>_m1`, `<region>_p50` per checkpoint), `cell_trend` (long).
- `record`: per group (`non_us` pooled, each region, `us` the check), signal (`xs_m1`, `xs_m3`, `pct50`), horizon (5 / 20 files) and quantile: `mean_fx`, `date_mean_fx`, `hit`, `n_dates`, `n_indep`, `t_indep`; `Q5-Q1` rows are the spread.
- `coverage`: names at the floor per region in each layer (all_fields, prediction, edge, store, pack_tape, focus_book, earnings_week, global_tape); `spec.coverage` lists unmapped exchanges (read as `other`) and the excluded ones.

## How to read it

1. **Currency.** Every return is local currency. The USD market cap does not track price outside the US (q90 gap 8-17 pp a month), so it is a floor, a weight and a split guard, never a USD return. Say "in EUR / JPY" when quoting; FX is an OUTSIDE read.
2. **top_w before cw.** A cell whose largest name is 40%+ of its cap is one stock: read `med_m1` and `vs_us_med_m1`. (21 Dec 2026: China & HK information-technology services +47% cap-weighted, +7% median, one name +304%.)
3. **Where money goes** = a cell that leads its region (`xs_m1` > 0) with breadth (`pct50` 60%+), beats the same US industry on medians (`vs_us_med_m1`), and is not one name (`top_w` < 30). **Building** = `d_xs_m1` > 0 with `pct50_prev` -> `pct50` rising; `path` shows whether it turned recently or has run for weeks.
4. **Record first.** On Apr-Dec 2026 no region x industry signal separated next-month returns (|t| < 1.7; Japan the only market leaning toward persistence). A hot cell is a map, not an edge: the name still needs value (`pe_vs_us_ind`, `pe_vs_cell`), street (`pt_up`), quality (`fcf_m`, `nd_ebitda`) and levels.
5. **Levels.** `mark_vs_band` inside = buy in the band; `reclaim` = only on a close through the 50-day; the kill ends this entry. `us_line` is the line a US account trades (its own price and band: run `entry-book` / `name-levels` on it).
6. **Coverage.** A region whose `not_seen_by` lists prediction / edge / store has no project score and no measured record: its names are screens, not proofs. Say so beside any non-US idea.

## Judgment (`pages.region_radar`)

`blocks.stats`, `blocks.read` (callout), `blocks.watch` `{headers: [Symbol, Cell read, Course, Band, Kill, Street, US line, Why], rows}`, `blocks.cells_read`, `blocks.building_read`, `blocks.names_read`, `blocks.record_read`, `blocks.coverage_read` (callouts), `blocks.coverage_layers` (table), `blocks.coverage_notes`, `blocks.sources` (lists), `ledger_entries` (flat `[key, meaning]` for judgment headers). Record the run in the judgment `scans` so UPDATE replays it. Names in `courses` only when they take capital.

## Rules

- One budget: the radar never spends NEW / ADD; its names are WATCH or `NEW (queue)` for the Daily.
- No oil / energy tilt (feedback): an energy cell is mapped, not bought.
- OUTSIDE news (FX, policy, flows, ECB / BoJ) is timing or Grade only.
- Do not edit producers' market lists or the Daily flow from this skill; coverage changes are the user's call (open decisions in the page's Coverage tab).

## Generic vs domain

Region map, cells, history, record, coverage and the entry book are generic (recipe floors only, no ranking beyond one field per list). Which cells matter, the watch list, courses and sizes are judgment.
