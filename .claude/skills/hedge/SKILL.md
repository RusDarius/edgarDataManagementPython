---
name: hedge
description: Hedge plan and sheet - for every held line a plan label (HEDGE / INSURE / ARM / HOLD_HEDGE / TAKE / LIFT / ROLL / NONE) with the order to type in, the open hedges marked against their stop / cover / time stop, the path record of every hedge rule on the store (as a trade after cost, and as insurance - drawdown cut per return point given up), and (and any named id at any dollar size) the short hedge that offsets part of its next 1 / 5 / 10 sessions at XTB or IBKR (index CFDs US500 / US100, semis ETF CFDs SMH.US / SOXX.US, share CFDs on the line, micro futures MES / MNQ, short ETF shares, puts) - units / lots and dollars, the hedge ratio with its standard error, cost, margin plus an adverse-move buffer at the broker's close-out level, cash fit, stop / cover / time stop, and the line's 5-session bad case unhedged vs hedged with a bootstrap band; RECOMMENDED only on held lines with a live trigger, COULD on the rest; the whole Book and the LIVE lines as one line against index / ETF hedges. Use when the user asks how to hedge a holding or the Book, how to protect a losing line without selling it or play its short-term downside, whether a hedge rule ever paid, to record / lift a hedge they placed, how many lots / units / dollars to short, what margin or cash a hedge needs, whether to hedge with the stock itself, the index or a semis ETF, protection against a short-term drop, a hedge calculator, broker swap / leverage terms, or pastes HEDGE. Not a sale (the line is kept), not a second budget, not a 0-100.
---

# Hedge sheet

**How much of which instrument do I short (or which put do I buy) to carry a held line through the next few sessions, what does it cost, what cash does it need, and how much of the bad case did that hedge remove on the store?**

## Commands

```powershell
python src/generic_utils/tv_scan_cli.py hedge-plan --ids MU                             # today's plan per held line + open hedges (reads the pack's run, instant)
python src/generic_utils/tv_scan_cli.py hedge-open --id MU                              # record the hedge the plan names (every field defaults from it)
python src/generic_utils/tv_scan_cli.py hedge-open --id MU --units 17 --px 741.2        # ... at your actual fill (stop / cover move by the same percent)
python src/generic_utils/tv_scan_cli.py hedge-close --id MU --px 655 --reason cover     # lift it: P&L to closed, journal note, the break-even after banked hedges
python src/generic_utils/tv_scan_cli.py hedge --pack PACK --plan --quiet                # recompute (about 11 s) and print the plan
python src/generic_utils/tv_scan_cli.py hedge --pack PACK --line                       # the sheet, one line per held line (+ highlights.log)
python src/generic_utils/tv_scan_cli.py hedge --pack PACK --ids NASDAQ:AVGO --usd 20000 --line   # a named id at a size (CALC row)
python src/generic_utils/tv_scan_cli.py hedge-calc --id NASDAQ:MU --usd 25000 --broker XTB      # one line per instrument, writes nothing
python src/generic_utils/tv_scan_cli.py hedge-calc --id MU --instrument SMH.US --horizon 10 --cover 0.75
python src/generic_utils/tv_scan_cli.py swing-hedge --pack PACK --line                  # the trigger states (run first: hedge reads it)
```

The refresh runs `swing_hedge` then `hedge` (optional suites); the brief renders the **Hedge** tab (sheet, Book / LIVE set) and **Hedge detail** (ladder at the default horizon, ratios, proxies, instruments, swing states). Read `PACK/hedge/highlights.log` first (one line per held line, the Book and the LIVE set at the default broker, the proxies' tracking).

Code: `generic_utils/hedge_book.py` (orchestration, status, sheet), `hedge_sizing.py` (windows, OLS + SE, shrinkage, out-of-sample HE, bootstrap, coverage solve, adverse move), `hedge_instruments.py` (units, carry, cost, cash, puts). Recipe `config/generic_utils/hedge_engine.json` (defaults, triggers, proxies, instruments with sources). **Your terms: `config/generic_utils/hedge_terms.json`** (every null = the estimate; a number wins and the row says `terms_from = yours`).

## Your terms file (fill once, adjust from the swap mail)

- `benchmark_pct_year.USD` (Fed funds mid; EUR / DKK for non-US share CFDs).
- `default_broker` (XTB or IBKR) and `brokers.<B>.cash_usd` = the cash you keep there for hedges. Without it the fit reads the pack's cash above the 20% floor, which is negative while the Book's cash sits under the floor: every row then reads NO_FIT and `fit_all_cash` is the useful label.
- `instruments.<key>`: `leverage`, `swap_short_pct_year` (+ credited / - charged, per year; weekend nights are inside the estimate), `spread_pct_roundtrip`, `multiplier`, `price`.
- `symbols.<EXCHANGE:TICKER>`: the share-CFD swap, a borrow fee, a known dividend, the broker that holds that line.

First values to verify (largest effect on the numbers): XTB's share / ETF CFD markup (0.30% on the page, read as per side = 0.6% round trip: the cost of every same-name and SMH.US hedge), the US500 / US100 contract size per lot (50 / 20 USD per point assumed), IBKR's index CFD unit and commission, MES / MNQ margin.

## The plan (read this first)

One label per held line, from fixed rules (labels, not courses), with `plan_text` and the order in `plan_*`:

| Label | When | What it asks |
|---|---|---|
| HEDGE | a trade trigger is live (the sheet's RECOMMENDED row: a measured swing state, a path rule MEASURED as a trade, the print inside the window, WARN_STRONG) | place the sheet's instrument and size at the close |
| INSURE | no trade edge, but a rule that cut drawdowns in the line's industry / cluster is live (`insure_read` FREE, or COSTS with `dd_per_ret` >= 1) | optional: the same-name share CFD at half the line; its price is the return given up |
| ARM | no hedge now; `arm_px` is the close under today's that turns the best insurance rule on | set a price alert |
| HOLD_HEDGE / TAKE / LIFT / ROLL | an open hedge's own status (closes since the entry: cover hit = TAKE, stop or time stop with no rule live or a sold line = LIFT, time stop with a rule still live = ROLL) | the order on the hedge |
| NONE | nothing live or armable (or the line is off the US floor) | the COULD row is the hand option |

`plan_alt_*` is the same hedge at the other broker: same-name share CFDs cost about 0.6% per round trip at XTB (the markup read per side) against about 0.07% at IBKR. On a 5-session hedge that difference is most of the edge any rule had. `be_px` -> `be_net_px` is the line's break-even after banked hedge P&L (an economic read, not a tax basis).

## Path record: what each hedge rule did (trade read and insurance read, never blended)

`generic_utils/hedge_path.py`, recipe `hedge_engine.json` -> `path`. Every rule is run on every store name's daily closes as a same-name short with its stop (1.5 ATR), cover (2 ATR), `exit_when` and a 5-session time stop, one hedge at a time per name, costed at both brokers. Tables `path_rules` (rule x scope: the held lines' industries, the AI cluster, the floor), `path_line` (held line x rule, with the record in the line's scope `q_*`), `path_episodes` (the held lines' past hedges with dollars at today's size).

- **As a trade** (`path_evidence`): net of the default broker's cost, t on calendar blocks and both halves. MEASURED + live = a trigger (HEDGE). About 20 rules are read: one in twenty can pass by chance, hence t >= 2 and both halves.
- **As insurance** (`insure_read`, `dd_per_ret`): the name held long all along with half shorted while the rule's hedge is on, against unhedged: drawdown and worst week cut, return given up (medians over the scope's names).

The rules test four research claims on this store:

| Claim | Rule(s) | Source |
|---|---|---|
| A hedge after a fall pays only if falls carry on (momentum after losses) | `trend_down`, `lost_20d` | [Kaminski and Lo 2014](https://dspace.mit.edu/handle/1721.1/114876) |
| Quiet falls are given back within weeks; news falls carry on | `quiet_drop` vs `news_drop` | Lehmann 1990, Jegadeesh 1990 (reversal); [Chan 2003](https://www.scribd.com/document/460236367/chan2003-pdf) (news) |
| Volatility forecasts volatility; returns do not forecast returns | `vol_up_trend_down` | [Moreira and Muir 2017](https://www.nber.org/papers/w22208) |
| Standing insurance is dear (puts: implied over realised vol) | `always`; puts on the ladder | [AQR, Still Not Cheap](https://www.aqr.com/insights/research/journal-article/still-not-cheap-portfolio-protection-in-calm-markets) |

On the 4 Dec 2026 store (Mar..Dec, mostly a rally): **no rule was MEASURED as a trade in any scope**: a timed short lost after cost. Quiet drops lost more than news drops (semis -2.3% vs -0.35% gross per hedge; on NASDAQ:MU itself -8.7% per hedge after quiet drops: it bounced), as the reversal literature says. As insurance, `trend_down` cut the semis median drawdown 4.9 pp for 1.65 pp of return (3 points per point), always-hedged 18.7 pp for 8.6 pp (2.2). So the honest use is protection with a stated price, not a profit engine; re-read after each regime turn.

## Open hedges

`config/generic_utils/hedge_positions.json` (`open` / `closed`), kept by `hedge-open` / `hedge-close` (each adds a journal note, kind `hedge`) or by hand. The suite marks each open row on its closes since the entry (`generic_utils/hedge_positions.py`): same-name at the line's store close (USD through the line's FX), index / ETF on the entry price moved by its ETF since the entry day (a CFD quoted in its own units follows the ETF). `open_status` is the first level event on those closes (STOP_HIT / COVER_HIT / TIME_UP with `hit_date`, `hit_px`, `pnl_at_hit_usd`), LINE_SOLD, NO_MARK, MANUAL (puts) or OPEN. UPDATE flags a held line whose plan label changes (`hedge A->B` in update.md; reviewed when either label asks for an order: HEDGE / HOLD_HEDGE / TAKE / LIFT / ROLL).

## Walk-forward (each cross-hedge, out of sample)

`oos` and the sheet's `he_wf` / `breach_pct` / `n_wf`: each month the cross-hedge's ratio is refitted on the windows before it and applied to the month. `he_wf` = share of the line's squared 5-session moves removed out of sample; `breach_pct` = share of hedged windows worse than the q05 known before (about 5 when calibrated). NASDAQ:MU vs SMH on 4 Dec: he_wf 0.82, 0 breaches in 24 windows (ratio 2.3 -> 1.7 as the store grew).

## How to read a row (left to right)

1. **hedge_status / call / trigger.** LIVE = a swing state live at the close whose day-weighted record beat the cost in both halves (`state_hedge_ev_pct`, `state_halves`, `state_t`), the print inside the window, or WARN_STRONG. RECOMMENDED only there; COULD = what a hedge would look like; ARMED = premarket only, wait for the close.
2. **instrument / pick_why.** Stock-scope trigger or an off-store line -> the share CFD on the line. Otherwise the proxy that explains most of the line's daily moves (`he` on ~165 daily steps), unless it explains under 15%, cannot be placed (`lot_flag` BELOW_MIN_LOT: a US500 lot is about $3.7k of notional at the minimum) or did not cut the line's q05 on the store: then the share CFD.
3. **Size.** `units` `unit_label` at `inst_px` = `hedged_notional_usd` (what you type). `hedge_ratio` +- `hedge_ratio_se` and `notional_lo_usd`..`notional_hi_usd` are the size the error allows. `hedge_per_1pct_usd` beside `line_per_1pct_usd`: their ratio is the share actually covered after lot rounding.
4. **Levels.** `stop_px` (lift on a close above), `cover_px`, `time_stop_sessions`. Same-name hedges use swing_hedge's levels (bounce band as the cover).
5. **Cost and cash.** `hedge_cost_usd` (spread + commissions + carry + dividends; a futures-priced index short earns the basis, so it can be negative). `cash_min_usd` = margin + adverse move at the broker's close-out (50% on ESMA retail CFDs), `cash_comfort_usd` = no margin call. The adverse move is the smaller of the q99 rise over the window and the stop plus a q99 gap: the buffer must sit at the hedge's broker, not with the long.
6. **Record.** `q05_line_usd` -> `q05_hedged_usd` (the 1-in-20 window, at the size placed, after costs), `protect_usd` with `protect_lo_usd`..`protect_hi_usd` (90% moving-block bootstrap). A band crossing 0 = no measured protection. `giveup_usd` = what carrying it cost on average on the store (a rising market: insurance was expensive). `he` / `he_oos` = variance removed in / out of sample. `hedge_evidence` labels the record; it never gates.
7. **c_tail / c_event.** The coverage that meets the tail target (-5% of the line; -4% of NAV for the Book); `c_event` for a print in the window from the set-up's q10 reaction.

## Margin of error (what can be wrong and how big)

- **Ratio:** `hedge_ratio_se` (store OLS on independent windows, shrunk toward TradingView's beta; plus the proxy's tracking SE). Index hedges on high-beta lines carry 10-15% ratio error.
- **Proxy vs instrument:** the proxies are built from the same store files as the lines (no scan-time mismatch); each is tracked against its ETF (`track_corr`, `track_scale`: SPY moved about 0.91x the store floor in Dec 2026, so index hedges are scaled up). Splits in the ETF scan are dropped (SOXX on 5 Nov 2026).
- **Tail:** about 33 independent 5-session windows on one store, mostly one regime. Read the band and `he_oos`, not the point.
- **Costs:** estimates until `spec_check` says page / yours.

## Blind spots the sheet does not close

- **Gaps:** a stop is an intraday order the store cannot see, and it does not protect through an overnight gap (prints, policy). Through a print the hedge is the size you can carry to the gap, or a put (`IBKR:PUT_*`, Black-Scholes on realised vol x a print knob: an estimate, real premiums carry skew; one SMH contract is about $44k).
- **Hours:** share and ETF CFDs trade the cash session only; index CFDs and micro futures trade nearly 24h (`premarket`).
- **Same account at IBKR:** a short of the stock itself in the account that holds it is a sale; use the share CFD.
- **FX:** non-USD lines (OMXCOP:NOVO_B, XETR:VUAA) carry their currency; a USD hedge does not hedge it.
- **Clusters:** five correlated LIVE lines hedged one by one pay five spreads; the LIVE-set row prices one ETF hedge for their common part (it leaves each name's own move).
- **Tax / reporting:** CFD and futures P&L is taxed apart from the shares in most places; a hedge that wins while the line loses is not netted automatically.

## Judgment

- Start from the plan label. HEDGE is the only label backed by a trade record; INSURE / ARM are insurance with a stated price (`d_ret_pp`, `dd_per_ret`): take them when the line's loss budget matters more than its upside (a large losing line you will not sell, a print or event you cannot sit through), not as a way to make money.
- A losing line you hold for the long run (no sales at a loss on NASDAQ:MU / NASDAQ:GOOG): the hedge is the tool to carry it through a bad week without selling. Bank a TAKE (cover hit) and read `be_net_px`; LIFT on the stop without re-adding the hedge until a rule turns on again.
- Course text on a held line: `HOLD + HEDGE (<instrument> <units> <unit_label>, N sessions)` with stop / cover; a RECOMMENDED line without a hedge states why (cost, cash, evidence).
- A same-name hedge is a temporary TRIM; an index / ETF hedge on the Book or the LIVE set uses an event slot. Never a second budget. Starter sizes and the 20% cash floor still bind.
- Outside news (a print date, guidance, a policy vote) moves timing or Grade only, tagged OUTSIDE.

## Generic vs domain

Units, costs, cash, ratios, windows and bands are generic (`hedge_*` modules, knobs in the recipe; no ranking, no composite). The trigger rule is a recipe knob; whether to hedge, how much and when is judgment.
