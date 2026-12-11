# Hedge engine: plan of action (first enhancement of `swing_hedge`)

Written 6 Dec 2026. Status: phases 0-6 built on 6 Dec 2026 (section 10), with the plan labels and the open-hedge ledger; a
cross-hedge path record and the CLAUDE.md row are next.

**Goal.** For any long line (held or named, at any dollar size), show the hedge that offsets its short-term downside swing:
- which instrument;
- how many units / lots and how many dollars;
- what it costs, what margin and cash it ties up;
- where it is put on and taken off;
- what it protected and what it earned on the store's record.

Every estimate carries its margin of error. The tool runs every day in the refresh (agent mode), and by hand from the CLI and a
data-only page (manual mode).

The analysis note [hedging_design_notes.md](../market_insights/hedging_design_notes.md) stays as the 4 Dec Book-specific reading.
This plan is the general-purpose build.

---

## 1. Current implementation: audit

`src/generic_utils/swing_hedge.py` (406 lines), `config/generic_utils/swing_hedge.json`, `src/tests/test_swing_hedge.py` (5 tests).

It is wired into:
- the CLI: `tv_scan_cli.py swing-hedge`;
- the refresh: suite `swing_hedge` (optional, after board / downside / premarket_book);
- the brief template (two tables);
- the book-risk and daily-operator-scan skills.

**What it does well:**
- States are SQL conditions on the panel store, each with a record: mean, median, q10 / q90, hedge win, block t, halves.
- The premarket overlay is gated on the store's scan time.
- Levels are ATR-based, with the bounce-band top as the cover.
- The ticket arithmetic in dollars is correct for a same-name hedge.

### Correctness findings (each gets a fix and a test in phase 0)

| # | Finding | Effect on the numbers | Fix |
|---|---|---|---|
| C1 | **Entry time mismatch.** Every record is measured from the state day's close (`fwd_<h>d`). In premarket the overlay fires states before that close and shows the same record | A premarket ticket quotes a record that starts one session later than its entry would. The gap-split states (`failed_*`, `held_*`) cannot fire premarket at all, because there `r_1d = gap` | Tag each state `entry: close`. A premarket hit is `ARMED` (preview); it becomes `LIVE` only on the close it was measured from. The sheet shows both, never mixed |
| C2 | **Fixed window, not the trade.** The record is the close-to-close move over h. The ticket has a stop and a cover that the record never applies | `hedge_win` and `hedge_ev` describe a hold-to-horizon trade, not the one on the ticket. A stop hit on day 2 followed by a recovery is booked as a win | Path record via `ticket_odds.evaluate` (sign -1, fill at the mark, cover = target, stop = kill, time stop = h). It already handles first-close order, gaps through the level and incomplete windows. Both records stay, labelled `hold` and `path` |
| C3 | **Cost sign is assumed.** Financing is a charge on the short. XTB's stock-CFD cost sheet credits the short side when the benchmark rate exceeds the markup (OUTSIDE) | Cost overstated on same-name shorts. Index and ETF costs are not modelled at all | Per-instrument cost table with a sign per side, the source and the date read. A pessimistic default applies until the table is filled, and the sheet says which was used |
| C4 | **Dividends ignored** | A short over an ex-date pays the dividend. This matters for index and ETF hedges, and for payers | Ex-dates from the outlook `events` (stocks) and the ETF scan (funds). Debited when inside h |
| C5 | **Margin = initial margin only** | Cash needed is understated. A squeeze to the stop, or a gap through it, needs free margin | Required cash = initial margin + adverse-move buffer (section 3.4). Checked against cash above the floor |
| C6 | **Ratio sized off the line value only** | Correct for same-name only. It cannot size an index or ETF hedge, and ignores volatility and beta | Hedge ratio per instrument with its standard error (section 3.2) |
| C7 | **No units or lots** | The output cannot be typed into the broker | Instrument spec table (contract size, lot step, minimum lot, currency). Units are rounded, and the rounding error is shown in dollars |
| C8 | **No margin of error** on any record | A t of 0.93 and a t of 4 look alike on the page | Block-bootstrap intervals (blocks of h sessions, seeded) for the mean, the hedge win, the hedged q05 and beta. Evidence label per row (section 3.5) |
| C9 | **Ticket explosion**: live states x 3 horizons x 3 ratios | No single row says "this is the hedge". Hard to read | One default row per line (recipe defaults), with a ladder table beside it for the other sizes |
| C10 | **Non-US lines** (XETR:VUAA, OMXCOP:NOVO_B) get no record | Silent gap | Cross-hedge rows through the index proxy (VUAA tracks the S&P 500). The FX exposure is shown as its own column, not hedged |
| C11 | **Calendar labels vs sessions** (7 days = 5 sessions) | Holiday weeks shift the window | Path record counts sessions. The fixed-window record notes its calendar basis |
| C12 | **The `base` state is the comparison**, but the ticket's expected value is absolute | A hedge "costing" the drift is not separated from a state edge | Separate columns: `drag_usd` (base drift x notional) and `edge_usd` ((state - base) x notional) |

---

## 2. Instruments (the hedge universe)

Recipe `config/generic_utils/hedge_instruments.json`, one row per instrument:

```json
{"key": "US500", "kind": "index_cfd", "proxy": "AMEX:SPY", "proxy_scale": "returns",
 "contract_size": null, "lot_step": null, "min_lot": null, "currency": "USD",
 "margin_pct": 5, "spread_bps_roundtrip": null, "swap_short_pct_year": null, "swap_long_pct_year": null,
 "dividends": "debit_short", "source": "xStation spec", "read_on": null, "verified": false}
```

| Key | What it hedges | Price series for the record |
|---|---|---|
| `SAME` (share CFD on the line itself) | Everything about the line, basis 0 | The line's own store rows |
| `US500` | Market part (S&P 500) | SPY from the ETF scans (`etf_analysis_*.duckdb`, about 30 runs a week since week 33). Before that, the store's cap-weighted floor as a proxy, with the overlap used to check it tracks |
| `US100` | Market part, tilted to large tech | QQQ, same sources |
| `SMH.US`, `SOXX.US` (ETF CFDs, 1:5 on XTB, OUTSIDE) | The semis / AI-hardware part | SMH / SOXX from the ETF scans. Back to March: a constituent replica from the store, weights from the ETF holdings overlay. The overlap is the tracking check |
| `PAIR:<id>` (a short in another stock) | Cluster part, plus that name's own expected value | The store |

`verified: false` until each value is copied from xStation. The sheet prints "spec unverified" on any row that uses an unverified
field. I fill `margin_pct` from the published 1:5 / 1:20 figures and leave contract size, lot step and swap empty until the operator
pastes them from the instrument card.

---

## 3. The algorithm (general purpose)

Inputs per line L and instrument I:
- value V in USD, price P_L, ATR% a_L, daily volatility σ_L (`rvol_20`);
- the store history;
- the instrument spec and price series;
- horizon H in sessions (1, 5, 10);
- coverage c (the share of the line's move to offset).

### 3.1 Units and dollars (the number to type in)

- **Notional:** N = c x h x V, where h is the hedge ratio from 3.2 (h = 1 for `SAME`).
- **Units:** units = N / (P_I x contract_size x fx), rounded down to `lot_step` (and at least `min_lot`, else `BELOW_MIN_LOT`).
  `rounding_usd` = the notional lost or added by the rounding.
- **Per 1% move:** `hedge_per_1pct_usd` = N / 100 (what the hedge makes per 1% fall in I), beside `line_per_1pct_usd` = V / 100.
  This is the clearest single read of "how much of the swing is covered".

### 3.2 Hedge ratio with its error (cross-hedges)

- β̂ = cov(r_L, r_I) / var(r_I) on **non-overlapping H-session log returns** over the window (default: the whole store).
  A daily estimate is shown beside it as a check.
- SE(β̂) from the regression. Also shown: R² and ρ.
- **Shrunk ratio:** β_s = w x β̂ + (1 - w) x β_prior, with w = SE_prior² / (SE_prior² + SE(β̂)²).
  The prior is TradingView's beta scaled to the instrument; its SE is a recipe knob. This damps noisy betas on short series.
- **Hedge effectiveness** HE = ρ² (the share of the line's variance removed at the optimal ratio).
  Residual volatility σ_res = σ_L x sqrt(1 - ρ²): the part the hedge cannot touch.
- **Range:** `notional_lo` / `notional_hi` = c x (β_s ∓ SE) x V. The protection range follows from it.

### 3.3 Coverage: a ladder and three targets

The sheet shows c in {0.25, 0.5, 0.75, 1.0}, plus three solved rows:
- **`beta_neutral`**: c = 1 on the cross-hedge (the line's market or cluster part offset).
- **`tail_target`**: the smallest c whose hedged q05 over H is no worse than the target (recipe knob, % of the line or % of NAV).
  It is solved on the historical H-windows of r_L - c x β_s x r_I - cost, with a bootstrap interval on the resulting q05.
- **`event_tail`** (`SAME` only, when the line prints inside H): c = target dollars / (V x |set-up reaction q10|), from
  week_plays. A stop is not counted as protection through the print.

### 3.4 Safety margins (cash and margin)

- Initial margin M0 = N x `margin_pct`.
- **Adverse-move buffer** B = N x max(stop distance %, q99 of I's up-move over H, q99 overnight gap of I).
  It answers: how far can the hedge go against us before the stop, or through it on a gap.
- **Required cash** = M0 + B. The status against cash above the floor is `FITS` / `TIGHT` / `NO_FIT` (recipe knobs, labels only).
- **Margin burn:** `margin_burn_pct` = the move in I that consumes M0. On a 1:5 share CFD that is +20%.
- **Gap allowance:** the worst case on the sheet = a gap of the instrument's q99 overnight move through the stop, booked at the gap.

### 3.5 What the hedge did on the record, with the error

Per line, instrument, H and c, all in dollars on that line's notional.

**Protection:**
- `q05_unhedged_usd`, `q05_hedged_usd`, `protect_usd` (the difference), each with a block-bootstrap 90% interval;
- `worst_unhedged_usd` / `worst_hedged_usd`.

**Costs:**
- `carry_usd`: spread + swap + dividends over H (pessimistic side where the sign is unknown);
- `drag_usd`: the instrument's base drift over H x N (what a hedge gives up in an average tape);
- `margin_cash_usd`: cash interest forgone on M0.

**Edge** (state-conditional, `SAME` and `PAIR`; also index states once they are measured):
- `edge_usd` = (base move - state move) x N;
- `leg_ev_usd` = -(state move) x N - carry;
- `leg_ev_cash_usd` = leg_ev - margin_cash.

**Path record** (from `ticket_odds`, on the state's starts):
- `p_cover`, `p_stop`, `p_time`;
- mean dollars in each outcome;
- `path_ev_usd` with its interval.

**Evidence label** per row: `MEASURED` (n_days, block t, both halves and the interval agree; thresholds are recipe knobs),
`DIRECTION` (the point estimate only) or `UNMEASURED`.
- It labels the edge columns only. Protection is sized by the risk numbers whatever the label.
- It is never a gate, never summed with anything, and never a 0-100.

**Order on the sheet:** one column, `protect_per_cost` = protect_usd / (carry_usd + max(drag_usd, 0)). It is a ratio like `band_payoff`.
`leg_ev_cash_usd` is a separate order on the swing-return table. The two are never added.

### 3.6 Status per line (what the sheet tells the operator)

| Status | Rule |
|---|---|
| `NONE` | No trigger state live and no event inside H. The sheet still shows the ladder for a hand decision |
| `ARMED` | A state is live on the premarket overlay. Confirm at the close: the record starts there (C1) |
| `LIVE` | A state is live at the close, or a print or binary event falls inside H |
| `OPEN` | A hedge is recorded in the judgment `hedges` list. Shown with P&L at the mark and distance to stop / cover / time stop |
| `COVER_HIT` / `STOP_HIT` / `TIME_OUT` / `TRIGGER_OFF` | Close-based checks on an open hedge. UPDATE flags them |

These are labels from recipe rules. The course (HEDGE / COVER / LIFT, size, instrument) is judgment.

---

## 4. Output tables (`PACK/hedge/hedge.duckdb`, plus `highlights.log`)

| Table | One row per | Main columns |
|---|---|---|
| `sheet` | line (the default row) | status, instrument, H, c, units, lots, notional, `hedge_per_1pct_usd` / `line_per_1pct_usd`, entry / stop / cover / time stop, required cash (M0 + B) and fit, `protect_usd` [lo, hi], carry, drag, `leg_ev_cash_usd` [lo, hi], evidence label, spec verified |
| `ladder` | line x instrument x H x c | the same columns |
| `book` | Book-level target (beta 1.0, beta-neutral, q05 target, cluster-neutral) x instrument | notional, units, margin + buffer, Book q05 before / after [interval], drag per week |
| `ratios` | line x instrument | β̂, SE, β_s, R², ρ, HE, σ_res, n windows, out-of-sample HE |
| `states` | state x H | the existing columns, plus bootstrap intervals, plus path outcomes |
| `instruments` | instrument | spec, source, date read, verified, series source and its tracking check |
| `open` | open hedge (from the judgment) | mark, P&L, distance to stop / cover / time stop, flags |
| `oos` | month x instrument | out-of-sample: predicted vs realised variance reduction and q05 |

The existing `swing_hedge` tables (`lines`, `tickets`, `states`, `costs`) keep their columns (additive rule). The new module reads them.

**Where the code goes:**
- `generic_utils/hedge_instruments.py`: specs, units, costs, margin;
- `generic_utils/hedge_sizing.py`: ratios with SE, shrinkage, coverage targets, bootstrap;
- `generic_utils/hedge_book.py`: orchestration and tables;
- `swing_hedge.py` keeps the states;
- `ticket_odds.py` gains an additive `starts_mask` argument (a state cell) so the hedge path record reuses its engine.

---

## 5. Correctness and verification

1. **Unit tests per formula** (`src/tests/test_hedge_sizing.py`, `test_hedge_instruments.py`, unittest classes as in the repo):
   - Units round down to the lot step; below the minimum lot gives `BELOW_MIN_LOT`.
   - Margin and buffer worked by hand.
   - Cost sign per side.
   - β with a known covariance; SE against `statsmodels`-free closed form; shrinkage lies between β̂ and the prior.
   - The bootstrap is deterministic with its seed.
2. **Invariants:**
   - c = 0 gives hedged = unhedged.
   - `SAME` at c = 1 gives hedged P&L = -cost on every window.
   - A short gains when the price falls.
   - units x price x contract is within half a lot of N.
   - `protect_usd` is 0 when ρ = 0.
3. **Reconciliation:**
   - The path record with stop and cover set out of reach equals the fixed-window record within the closes-only tolerance (C2 / C11).
   - Book beta-dollars equal `downside.lines` on the same window.
   - SPY from the ETF scans tracks the store's cap floor on the overlap (correlation and tracking error reported in `instruments`).
4. **Out of sample** (the real margin of error):
   - Monthly walk-forward: β and coverage estimated up to month m, applied to m+1.
   - Realised variance reduction and q05 against the prediction go into `oos`.
   - The page shows out-of-sample next to in-sample on every ratio row.
5. **Data guards:**
   - Split segments (`series.split_flag`) cut every return series.
   - A stale price (age in days) and an ETF-series gap are flagged.
   - A line off the store floor is flagged and routed to a cross-hedge.
   - FX lines carry the currency.
6. **Measure before and after** on the 4 Dec pack: tables, row counts, refresh time added (budget: under 60 s).
7. **Patch note** before commit (`patch_scan.py scan`, then a patch file).

---

## 6. Visibility: the page and the manual tools

**Page `hedge-YYYYMMDD`** (template `config/generic_utils/pages/hedge.json`). It renders data-only (manual) or with
`pages.hedge` (agent).

| Tab | Content |
|---|---|
| **Sheet** | One row per line: status, instrument, units / lots, dollars, per-1% offset, required cash and fit, stop / cover / time stop, protect [interval], cost, leg EV [interval], evidence |
| Ladder | Coverage x horizon per line (filter to one line) |
| Book | Book-level index / ETF hedge to each target, with Book q05 before and after and the weekly drag |
| Open hedges | From the judgment: mark, P&L, distances, flags |
| Ratios | β, SE, shrunk β, R², HE in-sample and out-of-sample per line x instrument |
| States | State records with intervals and path outcomes |
| Instruments & costs | The spec table, the verified flag, the source and the date |
| Guide | How to read the sheet, generated by the renderer from `guide` |

**Screens:** Live / Armed, Fits cash, Measured edge, Same-name, Index, Semis ETF.

**Standing Ledger keys** for every new column go in `canvas_ledger.json` (one definition each).

**The brief's existing hedge tab** shrinks to the `sheet` default rows. The full read lives on the hedge page (one place per read).

**Manual commands:**

```
python src/generic_utils/tv_scan_cli.py hedge --pack PACK --line                          # Book sheet + highlights
python src/generic_utils/tv_scan_cli.py hedge --pack PACK --ids NASDAQ:MU --usd 25000     # any id, any size (not held)
python src/generic_utils/tv_scan_cli.py hedge-calc --id NASDAQ:MU --usd 25000 --instrument US100 --horizon 5 --cover 0.5
python src/generic_utils/tv_scan_cli.py page --template hedge --day YYYYMMDD --manual --out-dir RUN_DIR
```

`hedge-calc` prints one line: units, dollars, margin + buffer, per-1% offset, protect / cost with intervals, stop / cover. It is the
pocket calculator for a decision at the screen.

---

## 7. Making it core in the daily flow

**Refresh (`daily_refresh.json`):**
- Suite `hedge` after `downside`, `swing_hedge`, `premarket_book`, `board`, `event_risk`, `week_plays`.
- Suite `etf_steps` (a small ingest of SPY / QQQ / SMH / SOXX closes from the ETF scans into a store table) before it.
- `hedge` is added to the default `templates`, making four daily pages: brief, board, movers, hedge.

**Agent mode:**
- daily-operator-scan step 4b "Hedge sheet": read `PACK/hedge/highlights.log` (target under 5 KB); rule on every `LIVE` line and every
  `OPEN` hedge; write `courses` (HEDGE / COVER / LIFT with instrument, units, levels), `hedges` (the open list) and `pages.hedge.blocks`
  (read, plan).
- daily-update: `update.md` gets a Hedges section (status changes, stop / cover / time-stop hits, trigger off, buffer under the fit
  line, a hedged line sold).
- Journal: each hedge is recorded as a call (kind HEDGE). `hedge-review` measures closed hedges against their ticket.
- Priors carry the open hedges.
- New skill `.claude/skills/hedge/SKILL.md`.
- The CLAUDE.md skill-table row is a proposal for you to add (CLAUDE.md is yours).

**Budget:** to be decided (section 9). Hedges never open a second budget.

---

## 8. Phases

| Phase | What | Files | Done when |
|---|---|---|---|
| **0. Fix the record** | C1 entry tags + ARMED / LIVE; C3 / C4 / C5 cost, dividend, buffer; C9 default row; C12 drag / edge split; tests | `swing_hedge.py`, `swing_hedge.json`, `test_swing_hedge.py` | Existing tables unchanged; new columns; tests green |
| **1. Instruments and units** | Spec recipe, units and lots, rounding, margin + buffer, cash fit; `SAME` sizing; `hedge-calc` | `hedge_instruments.py`, `hedge_instruments.json`, CLI | `hedge-calc` gives units and dollars for any id and size; spec rows flagged unverified until filled |
| **2. Instrument series** | `etf_steps` from the ETF scans, constituent replica back to March, tracking check | `etf_steps.py` (or a panel-store table), refresh suite | SPY / QQQ / SMH / SOXX daily steps with the overlap check in `instruments` |
| **3. Ratios and targets** | β with SE and shrinkage at 1 / 5 / 10 sessions, HE, ladder, `beta_neutral` / `tail_target` / `event_tail`, Book-level targets, bootstrap intervals | `hedge_sizing.py`, `hedge_book.py`, tests | `ratios`, `ladder`, `book`, `sheet` written; invariants and reconciliations pass |
| **4. Path record** | `ticket_odds` state starts; hedge path outcomes with intervals | `ticket_odds.py` (additive arg), `hedge_book.py` | Path = fixed-window with levels out of reach; `states` carries both |
| **5. Page and daily wiring** | Template, Ledger keys, brief tab slimmed, refresh suite, default templates, skills, update.md flags, judgment `hedges`, journal kind | pages / ledger / refresh / skills / `daily_refresh` diff code | Four daily pages render with `--strict`, 0 warnings; UPDATE flags an open hedge |
| **6. Out of sample and review** | Monthly walk-forward table `oos`; `hedge-review` | `hedge_book.py`, CLI | `oos` populated; review of closed hedges on the page |

Phases 0-1 are the first enhancement that already gives units and dollars per line. Phase 3 is the core sizing. Phases 2 and 4 make
the numbers trustworthy. Phases 5-6 make it daily.

---

## 9. Decisions needed from you

1. **XTB instrument specs:** contract size, lot step, minimum lot and swap (long / short) for US500, US100, SMH.US, SOXX.US and a US
   share CFD. Paste them from the xStation instrument card, or I read the public spec pages (OUTSIDE, dated).
2. **Defaults for the one sheet row:**
   - instrument preference (proposal: `SAME` when a trigger state is live on the line; else the cross-hedge with the highest
     out-of-sample HE);
   - H (proposal: 5 sessions);
   - c (proposal: 0.5);
   - the tail target (proposal: hedged 5-session q05 of no worse than -5% of the line).
3. **Cash floor:** does posted margin count as floor cash? Proposal: M0 counts, and the buffer B must sit above the floor.
4. **Budget:**
   - a same-name hedge = a temporary TRIM;
   - a Book-level index / ETF hedge = one event slot;
   - a pair short = the short slot.
5. **Page placement:** a fourth default daily page (proposed), or only the brief tab plus an on-demand page.

---

## 10. Build status and decisions (6 Dec 2026; second pass the same day)

**Your decisions applied:**
- Broker terms: public pages read (XTB US500 / US100 / SMH.US / SOXX.US; IBKR's site refuses automated reads, so its rows are
  search-snippet and contract-spec estimates). Comfort estimates for both brokers live in `config/generic_utils/hedge_engine.json`
  with a source per instrument; your own numbers go in `config/generic_utils/hedge_terms.json` (null = estimate, a number wins, the
  row says `terms_from`). Weekend swaps are inside the estimate (carry accrues every calendar night).
- Recommendation only on held lines with a live trigger (`call` RECOMMENDED); every other held line shows the same row as COULD.
- Page: the brief (the page that carries the Book) has a **Hedge** tab (sheet, Book / LIVE set) and a **Hedge detail** tab (ladder,
  ratios, proxies, instruments, swing states). The swing-hedge tables moved there from the Book tab. No fourth daily page.

**Defaults taken where you did not decide (all recipe knobs):** 5 sessions x coverage 0.5 at `default_broker` XTB; tail target
-5% of the line (-4% of NAV for the Book) shown as `c_tail`, never applied silently; the cash fit shows both the floor rule
(`fit`: cash above the 20% floor, or your broker cash) and `fit_all_cash`; a same-name hedge = a temporary TRIM, a Book / LIVE-set
index or ETF hedge = an event slot (skills).

**Built:**

| Phase | What | Where |
|---|---|---|
| 0 | `scope` per state; `states_armed` (C1); costs from the shared terms, sign-correct (C3); `base_hedge_usd` + `edge_usd` (C12); `move_blk_mean` / halves / `hedge_ev_blk_pct` (C13) | `swing_hedge.py`, `swing_hedge.json` |
| 1 | Instruments for XTB and IBKR (index / ETF / share CFDs, MES / MNQ, short ETF shares, puts), units on the lot step with BELOW_MIN_LOT, carry by model, dividends from the outlook's ex-dates, cash at close-out and at 100%, `hedge-calc` | `hedge_instruments.py`, `hedge_engine.json`, `hedge_terms.json`, CLI |
| 2 | Proxies built from the store itself (SPX = cap floor; NDX / SMH / SOXX replicas with weight caps), tracked against the ETF scans with a split guard; the tracking slope (shrunk to 1) converts a proxy ratio into the instrument | `hedge_book.py` |
| 3 | Ratio with SE and shrinkage per H, HE in / out of sample, the ladder, `c_tail`, `c_event`, block-bootstrap bands, the Book and the LIVE set as one line | `hedge_sizing.py`, `hedge_book.py` |
| 5 (part) | Refresh suite `hedge`; brief tabs; 73 standing Ledger keys (+1 page row); skills `hedge`, book-risk, daily-operator-scan | config, skills |

Tests: `test_hedge_instruments.py` (11), `test_hedge_sizing.py` (11), `test_swing_hedge.py` (+2); 29 pass. Run time on the 4 Dec pack: about
5 s for 14 lines x 16 instruments x 3 horizons x 4 coverages plus the Book and the LIVE set.

**Findings while building (beyond C1-C12):**

| # | Finding | Effect | Done |
|---|---|---|---|
| C13 | The state's `move_mean` weighs every name-day; its t is on day blocks. One crash day with many names in the state carried the row mean: `spike_gap_failed` -2.9% on rows, +2.1% on day blocks; `spike_gap_down` -1.5% vs -0.1% | The 4 Dec "half hedge on spike_gap_failed" rule was resting on one cluster of days | Triggers read the day-weighted record (`state_stat: block`); book-risk skill corrected |
| C14 | A proxy is not the instrument: SPY moved 0.87x (shrunk 0.91x) the store's cap floor | Index hedges sized on the floor's beta were about 10% too small | `track_scale` per proxy; ratios divided by it |
| C15 | Choosing the instrument by out-of-sample HE on ~16 windows picked noise (GOOG -> SOXX, CRM -> a negative ratio) | Wrong instrument on the sheet | Chosen by daily in-sample HE (~165 steps), positive ratio, min_cross_he, placeable and protective, else the share CFD |
| C16 | The ETF scan's SOXX series has a split on 5 Nov 2026 (not adjusted) | Tracking read 0.28 | Split guard on the ETF series |
| C17 | VUAA tracks SPY, not the store floor | A 10% over-hedge | `line_proxy` multiplies by the tracking scale |
| C18 | XTB's 0.30% share / ETF CFD markup, read per side, makes a 5-session same-name hedge cost about 0.6% | Same-name triggers barely clear the cost; IBKR's share CFD costs a tenth | Flagged first in the terms file; verify one live quote |

**Second pass (6 Dec 2026): phases 4-6, the plan and open hedges.** The operator's aim restated: hold a losing NASDAQ:MU for the long
run, exploit short-term downside, protect against a decline. Research first, then each claim tested on the store.

| Piece | What | Where |
|---|---|---|
| 4. Path record | Every rule (7 recipe rules from the research + the 16 swing states) run on every store name's closes as a same-name short with stop / cover / `exit_when` / time stop, one hedge at a time per name, costed at XTB and IBKR; read as a trade (`path_evidence`: net t and both halves) and as insurance (overlay: drawdown / worst week cut, return given up, `insure_read`, `dd_per_ret`); per scope (held lines' industries, AI cluster, floor) and per held line with its past hedges in dollars | `hedge_path.py`, recipe `path` |
| Plan | One label per held line: HEDGE / INSURE / ARM / HOLD_HEDGE / TAKE / LIFT / ROLL / NONE, a sentence, the order (`plan_*`, the other broker's cost beside); a path rule MEASURED as a trade and live is a trigger (`triggers.path_rules`) | `hedge_book.plan_for_line` |
| Open hedges | `config/generic_utils/hedge_positions.json`; `hedge-open` (every field defaults from the plan), `hedge-close` (partial lifts, journal note, break-even after banked hedges), `hedge-plan`; marks on every close since the entry, first level event wins | `hedge_positions.py`, CLI |
| 6. Walk-forward | Each cross-hedge refitted monthly on the past only: `he_wf`, `breach_pct`, `oos` by month | `hedge_sizing.walk_forward` |
| 5. Wiring | Brief Hedge tab: plan table first, open hedges; Hedge detail: path record, per-line rules, past hedges, walk-forward, closed; update.md `hedge A->B`; 60 Ledger rows; skills hedge / daily-operator-scan / daily-update | pages, ledger, `page_update.py` |

Run time: about 11 s for the suite (5 s of it the path record: 306k store rows x 23 rules). Tests: `test_hedge_path.py` (10),
`test_hedge_positions.py` (6), walk-forward in `test_hedge_path.py`; 45 hedge tests pass.

**Findings (second pass):**

| # | Finding | Effect | Done |
|---|---|---|---|
| C19 | No rule is MEASURED as a trade in any scope on the 4 Dec store (Mar..Dec, mostly a rally): a timed short lost after cost | "Exploit the downside" has no measured edge here; the rules are insurance with a price | Plan separates HEDGE (trade) from INSURE / ARM (insurance); the skill says so |
| C20 | Quiet drops reversed, news drops less so (semis gross per hedge -2.3% vs -0.35%; NASDAQ:MU -8.7% per hedge after quiet drops) | Shorting a no-news down day on MU sold the bounce | `quiet_drop` stays as the control; never an insurance pick unless its overlay earns it |
| C21 | Same-name hedge cost 0.60% (XTB, markup per side) vs 0.07% (IBKR) per round trip | On 5-session hedges the cost is most of any edge | `plan_alt_*` beside every plan; first value to verify stays the XTB markup |
| C22 | Overlay medians and per-hedge means disagree when a few rallies carry the shorts' losses | A rule could read FREE while the average hedge lost | FREE needs both; COSTS needs `dd_per_ret` >= 1 to be offered |
| C23 | An arm price above the close (the average already lost, the rule wants a cross today) is not an alert | BIDU read "a close under 70 (+11%)" | Arm only under the close |
| C24 | An open hedge checked on today's close only misses the first event | A 24 Nov test hedge read STOP_HIT today but had run out its time stop on 30 Nov | Marks walk every close since the entry; the first event wins, with its date and P&L then |
| C25 | New headers clashed with standing Ledger keys (scope, insurance, start, family, n_days, THIN, plan_px, event_date, kind, entry_px, pnl_usd) | Wrong meanings on the page | Renamed at the source (rec_scope, insure_read, hedge_start, rule_family, start_days, FEW_HEDGES, plan_inst_px, hit_date, hedge_kind; SQL aliases for the positions file's own keys) |

**Today's plan (4 Dec pack):** NASDAQ:SNDK, NYSE:ANET HEDGE (comeback_leader); NASDAQ:MU INSURE (high_beta_run: semis median
drawdown -4.75 pp shallower at no return cost; on MU 18 hedges +$576 at today's size; 17 shares at XTB $74 or IBKR $6), ARM on
trend_down at $709.29; MU's SMH cross-hedge walk-forward he_wf 0.82, 0 breaches in 24 windows. NASDAQ:GOOG, NASDAQ:FSLR, NASDAQ:NXPI
INSURE; NYSE:RDDT ($95.35), NASDAQ:MCHP ($60.60) ARM; the rest NONE.

**Next (not built):**
1. A CLAUDE.md skill-table row for `hedge` (yours to add): "Hedge a holding or the Book, protect a losing line without selling,
   lots / units / dollars to short, record / lift a hedge, HEDGE paste | `hedge`".
2. Cross-hedge path record (the same rules with the index / ETF as the instrument, on the replica series); today the path record is
   same-name only and the cross-hedge record is the fixed-window sheet.
3. Re-read the path record after a regime turn: the store is one rally and one correction.
4. Patch note before the commit (`patch_scan.py scan`).
