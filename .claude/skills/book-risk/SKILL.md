---
name: book-risk
description: Data-driven Book risk exposure and loss tolerance (position %, net $, % of NAV including cash). Progressive ladders, SMA50/ATR structure, trim-and-reenter cash, industry concentration. Use when the user asks how much loss to tolerate, whether to trim or add, cut-and-go-back-in, NAV risk, or to run a standalone check on current_holdings.json / the latest holdings scan. Do not use for leftover radar, movers, Build-50, or week/month IC plans.
---

# Book risk (loss vs NAV)

**Canvas = operator HTML page** (JSON spec in `logs/canvases/` rendered by `tv_scan_cli.py page`, see `.claude/skills/canvas-ledger/SKILL.md`). Not a Cursor `.canvas.tsx`.

**How much loss can this Book absorb — on the name, in dollars, and as % of NAV (equity mark + cash)?** Daily leftover answers **can this still pay**. This suite answers **what a drop costs**.

`duckdb output` stops at `book_risk.md` and `book_risk.duckdb`. Write `book-risk-YYYYMMDD` only when the paste says `canvas output`. Position rows keep `opm`, `pe`, `left`, `vs50`, and `dte` next to the ladder.

Do not invent a 0–100 "risk score". Do not write `logs/_tmp_*.py`.

Standalone: `current_holdings.json` and/or latest `holdings_scoring_*` scan. Join leftover / vs50 / ATR from the briefing pack when a pack exists.

On DAILY (full): cite pack `capital` / `wt_nav` / `wipe_nav_pct` on Book. Do not steal Daily tabs. Full ladders are this suite — **own canvas**, same pattern as `daily-focus-YYYYMMDD` and `movers-3m-YYYYMMDD`.

## Commands

```powershell
$env:PYTHONPATH='src;.'
python src/operator_briefing/example_entry.py inspect
python src/generic_utils/tv_scan_cli.py risk --run latest --pack logs/tradingview_analysis/operator_briefing/runs/<newest>/briefing_pack.json --out-dir logs/tradingview_analysis/operator_briefing/runs/<newest>/book_risk
python src/generic_utils/tv_scan_cli.py risk --holdings config/holdings_scoring/current_holdings.json --config-only --out-dir RUN/book_risk_cost
```

`--out-dir` is the **scan** folder: `book_risk.md`, `book_risk.csv`, `risk_levels.csv`, `industry_exposure.csv`, `capital.csv`, `book_risk.duckdb`, `overview.log`. If omitted, CLI writes `logs/tradingview_analysis/operator_briefing/runs/book_risk_YYYYMMDD_HHMM_utc/`. Pass `--out-dir` for a custom scan location.

`--config-only` is USD-naive on DKK/EUR names (NOVO, VUAA). Prefer `--run latest` for mark-to-market. Ladders use `close_usd` and cost USD/share.

Recipe (ladder sizes, not eligibility): `config/generic_utils/book_risk.json`.

**Crowd baskets (a crowd the Book does not hold):** the downside recipe's `baskets` (default `neocloud`: GPU clouds, AI hosts, NYSE:ORCL) give each line `bk_neocloud_beta` (slope on the basket with the market held), `bk_neocloud_corr` and `bk_neocloud_worst5_usd` (its median move on the basket's worst 5-file windows, today's dollars); table `baskets` holds the Book's median dollars on those windows (22 Dec 2026: -$7.4k, -4.9% of NAV; NASDAQ:MU and NASDAQ:SNDK carried most of it). Credit risk at the neoclouds reaches memory lines through price even when their own balance sheets are clean.

**Downside (how much further can it fall):** `python src/generic_utils/tv_scan_cli.py downside --pack PACK --line` (PACK/downside, refresh
suite `downside`; `generic_utils/downside_risk.py`, knobs `config/generic_utils/downside_risk.json`). From the panel store: `steps` (the
cap-weighted US floor, the median name, the AI cluster and today's Book at today's weights, with drawdowns), `windows` / `dist` (1-56 day
windows: quantiles, worst, `n_indep`), `episodes` + `replay` (the store's deepest drawdowns and each Book line through them), `lines`
(store beta, down-session beta, TradingView beta, one-month volatility, own 28-day q05 / worst, levels under the close with dollars,
`mkt<k>_usd`), `scenarios` (a market move -> the Book's dollars at each beta) and `plans` (each capital plan's beta dollars;
`spec.plans_after`). Read `beta_nav_pct` first: a Book at 185% moves about 1.85x the market whatever its cash. The store holds no 10%
index fall, so its tails are a floor for the bad case; pair them with OUTSIDE index levels and base rates. Page pattern:
`logs/canvases/20261030/1924_update/downside-risk-20261030.json` (hand spec; a `chart` block draws `steps` drawdowns).

**Hedge engine (the sizing: units, dollars, cash, protection with its error):** `python src/generic_utils/tv_scan_cli.py hedge --pack PACK --line`
(PACK/hedge, refresh suite `hedge`; `generic_utils/hedge_book.py` + `hedge_sizing.py` + `hedge_instruments.py`; recipe
`config/generic_utils/hedge_engine.json`; your broker terms `config/generic_utils/hedge_terms.json`; the brief's **Hedge** and **Hedge
detail** tabs). The calculator for a decision at the screen: `tv_scan_cli.py hedge-calc --id NASDAQ:MU --usd 25000 [--instrument SMH.US]
[--broker XTB] [--horizon 5] [--cover 0.5]`. Skill: `.claude/skills/hedge/SKILL.md` (how to read every column). One row per held line:
RECOMMENDED only on a held LIVE line, COULD on the rest; the Book and the LIVE lines as one line against the index / ETF hedges.

**Swing hedge (the trigger states behind LIVE):** `tv_scan_cli.py swing-hedge --pack PACK --line` (PACK/swing_hedge, refresh suite
`swing_hedge`; `generic_utils/swing_hedge.py`, recipe `config/generic_utils/swing_hedge.json`). A short CFD on the same stock for 1 / 5 / 10
sessions against a long line kept for the long term. `states` = each state's raw move after it on the store (one SQL condition each, with a
`scope`: stock / cluster / market / print); `move_mean` weighs every name-day, `move_blk_mean` every day once (the number `move_t` is about);
`hedge_ev_blk_pct` and `move_blk_h1` / `_h2` are what the hedge engine's trigger reads. `lines` = the states live at the close, the ones only
armed on the premarket (`states_armed`), stop (1.5 ATR over the mark) and cover (a bounce-band price at least 1 ATR under, else 2 ATR);
`tickets` = state x window x ratio with the CFD cost (the default broker's share CFD from the hedge terms), `hedge_ev_usd` = `base_hedge_usd`
(the same hedge in an average state) + `edge_usd` (what the state adds). Logic flow:

1. Trigger: a held line in a state whose day-weighted record beat the cost (`hedge_ev_blk_pct` > 0) in both halves of the store. The
   row-weighted mean can be carried by one crash day with many names in the state: on 6 Dec `spike_gap_failed` read -2.9% on rows but
   +2.1% on day blocks, `spike_gap_down` -1.5% vs -0.1%. Only `comeback_leader` passed at 5 sessions (block -1.2%, halves -1.8 / -0.4,
   t -0.8: a direction, not proof). Never hedge into `market_down_week` (it bounced). After an AI crash day (`ai_down_day`: +1.3% on day
   blocks over 5 sessions) do not open a hedge or a short late.
2. Window: 5 sessions by default; never across the line's own print or an ex-dividend date (the short pays it) unless that is the point.
3. Size: the hedge sheet's coverage (default 0.5 of the line's exposure; `c_tail` = the coverage that meets the tail target). A hedge is a
   temporary trim: it uses the Daily's 0-2 TRIM / EXIT slots, not a second budget. Cash: `cash_comfort_usd` must fit at the hedge's broker
   (`fit`; `fit_all_cash` if the hedge may use cash under the floor).
4. Entry at the trigger day's cash close (the record is close to close); an ARMED line waits for that close. Index CFDs and futures trade
   before the open (`premarket` true) when the hedge is a market hedge.
5. Exit on the first of: cover price, a close over the stop (the long is running: lift the hedge, keep the line), the time stop. Re-read
   the state before any second window; no automatic roll.
6. The line's own course and kill do not change (no sale at a loss on NASDAQ:MU / NASDAQ:GOOG still binds: the hedge is how a swing is
   carried there). Course text: `HOLD + HEDGE (<instrument> <units>, N sessions)` with the levels; UPDATE replays it.

## Deliverables (same turn — do not announce then stop)

RISK is a canvas-first suite, like DAILY and MOVERS (3M).

1. **Generic scan** (always): `tv_scan_cli.py risk --out-dir …` → `book_risk.md` in that folder. Numbers only. No TRIM/HOLD/EXIT in the md.
2. **Agent canvas** (always): write `logs/canvases/YYYYMMDD/book-risk-YYYYMMDD.json` (or in the open run folder) and render it with `tv_scan_cli.py page` (same folder as `daily-focus-YYYYMMDD` and `movers-3m-YYYYMMDD`; `.claude/skills/canvas-ledger/SKILL.md`). Ladder tables point at `--out-dir/book_risk.csv` / `risk_levels.csv` as the table `source`; do not retype them. Cover **every** Book name. One Ledger. Tabs: **Guide / Plan / Positions / Ladders / Path / Setup / Concentration / Ledger**. Chat is a short snapshot **plus a markdown link to that canvas**.
3. **Fallback:** if the page render fails, the brief still exists at `--out-dir/book_risk.md`. Link that path in chat and finish the course there. Never end a turn with “writing the canvas next”.

Do not put RISK tabs on `daily-focus-YYYYMMDD`. Do not skip the canvas because the operator “only asked for a look”.

## What the numbers mean

| Field | Meaning |
|---|---|
| NAV | equity mark + cash. Pack `capital.nav_usd`. |
| wt_nav / wipe_nav_pct | This name as % of NAV. Ceiling if it goes to zero. |
| vs_cost / nav_now_pct | Already-booked P&L vs cost, and that $ as % of NAV. |
| m5/m10/m15/m20 | Further drop **from today's mark**. `_usd` and `_nav`. |
| c15 | Price 15% below **cost** (continuity thesis-kill zone). `c15_usd` is additional vs mark. |
| sma50_nav / atr_nav | $ / % NAV if price prints SMA50 or close − 1.5×ATR(P). |
| trim33_cash / trim33_remain_nav | Sell 33%: cash raised, leftover NAV-at-risk. |
| stress_m10_nav | If **every** name is −10% from here, NAV change. |
| max_wipe_nav | Largest single-name wipe %. |

`wt` on old pack Book is **cost** weight and **excludes cash**. Use `wt_nav` for risk.

## Work order

1. inspect. Prefer pack `capital` + `book[]` after compile. Else `risk --run latest --pack PACK.json --out-dir`.
2. Capital first: NAV, cash %, unrealized, `stress_m10_nav`, `max_wipe_nav`, industry `nav_pct`.
3. Per name: vs_cost already taken, leftover/rr/rsi/vs50/dte/mix, then the ladder (mark → SMA50/ATR → cost −15). Quote **three frames**: position %, $, % NAV. If vs50 > 0, SMA50 is the first stop *below*; if vs50 < 0, SMA50 is a **bounce above** — stop is ATR or c15.
3b. Path: `history` / `span` on Book tickers (all-fields close, street PT, RSI, ATRP, **and the row’s `val_field`** — not EV/Rev for every name). Leftover opening vs leftover dying vs cheap-and-broken. Do not invent a 0–100.
3c. Premarket, when the session is still before the cash open: `python src/generic_utils/tv_scan_cli.py premarket-book`. That command is not a compile. `pre_repeat` true keeps the cash close. `pre_px` is the morning mark only when the percent changed. A named check without the book list stays `tv_scan_cli.py session --ids`.
3d. Setup: `tv_scan_cli.py setup` / pack `val_field` `val_vs_ind` `peer` `tech_sma` `tech_rng`. Dedicated Value + Tech section. Do not quote EV/Rev when PE / EV/EBITDA / P/B is the native field.
4. Course: TRIM / HOLD / HOLD_NO_ADD / EXIT / ADD using Daily polar + leftover + path — **not** a new score. Size the TRIM with trim33/50 vs remaining wipe_nav and cash for re-entry. **Average down** only as polar ADD: leftover live, mix not avoid, cash from EXIT/TRIM, toward SMA50/ATR, remaining wipe still wanted. Default is no. Never average into dte ≤ 7.
5. Write `book_risk.md` via the CLI, then **write the canvas in this turn**, then chat (NAV snapshot + names that change capital + canvas link).
6. Generic-vs-domain note.

## How much to tolerate (judgment on top of the ladder)

There is no single stop %. Bound each name by **wipe_nav** (size) and the **next structure print** (sma50_nav or atr_nav).

- **Noise vs thesis.** Live leftover + unused range (low rng) + live bo/cont → a −5/−10 from mark is usually ATR noise. Do not cut a live thesis for m5. Continuity already codes the floor: **vs_cost ≤ −15 and lost SMA50 and weak RAS** → thesis-kill, not "wait for −25".
- **Paid / chase.** Leftover gone, rng ≥ 85, RSI ≥ 70 → further-loss budget is small. TRIM here **locks a win**, it is not "cutting a loser".
- **Mix `avoid_value_trap` + live leftover Book** → HOLD_NO_ADD, not EXIT. Polar ADD/NEW cannot become EXIT unless thesis_kill.
- **Cut some, go back in.** TRIM so (1) remaining `wipe_nav` is a size you still want if the name is right, and (2) `trim*_cash` can fund a starter at SMA50 or ATR without enlarging the original. Do not 100% EXIT then re-enter bigger.
- **Average down / double down.** Not the same as ADD. Adding to an underwater line is allowed only when leftover is live, mix is not avoid, cash comes from EXIT/TRIM (not from another live leftover), and the add is toward SMA50/ATR — not a chase of the mark. Thesis-kill, leftover-gone, street-PT-cut-with-price, and dte ≤ 7 are all **no**. Polar ADD ↛ EXIT unless thesis_kill.
- **Concentration.** Two names in one industry at 9% NAV each = 18% industry NAV. `industry_exposure.nav_pct`. Size is the risk even if leftover is live.
- **Cash** is reload, not a reason to hold a broken name. High `cash_pct` after a TRIM is the point of the TRIM. The dollars are for the next starter, named before the sale. A sale without a named entry is just a smaller book.
- **When the new dollar goes in.** `entry_levels(close, vs50, atrp=...)` in `generic_utils.risk`. `sma_role=stop_below` means the 50-day is under the price: the starter can be the mark, and that 50-day is the first stop. `sma_role=reclaim` means the 50-day is overhead: do not buy the mark. The entry is a print through that price. `atr_stop` is the further stop, 1.5 times ATRP. `entry_exit_band` turns those prices into an entry low, an entry high, an exit stop, and an exit target. The target is the street price the caller passes. It is not blended with the 52-week high. A double-down is a later $1,000 toward the 50-day on a line you already hold, and only when leftover is live, mix is not avoid, and the price is still above `atr_stop`. Thesis-kill has no add band.
- **General book.** `stress_m10_nav` is the "if the whole book is −10% from here" number. `max_wipe_nav` is the largest single-name disaster. If that is large, TRIM is de-risking **size**, not a leftover call.
- MTP ENTER_SMALL is climate, not a buy-the-dip list. Earnings dte ≤ 7: DERISK sticks; do not add into the print to "average down".

Cash recycle after the course is written: `tv_scan_cli.py capital-plan --plan PLAN.csv --pack PACK.json --out-dir RUN/capital_plan` (cash from EXIT/TRIM into the named starters, industry NAV % after).

Standing spec: `src/research_prompt/risk_generic.txt`. Field map: [reference.md](reference.md).
