# Hedging the Book with short CFDs: preliminary analysis and design notes

Written 5 Dec 2026 from the 4 Dec pack (`briefing_pack_20261204_2006_utc_76b274da`, scan 15:03 ET). Status: analysis and design only.
Nothing here changes a course or a budget yet. Every number below comes from a pack table or the panel store unless it is tagged
OUTSIDE (broker terms) or ASSUMPTION.

---

## 1. Three different jobs

"Hedge" has been covering three trades. They need different instruments, sizes and triggers, so the design keeps them apart.

| Job | Question it answers | Typical instrument | Held for | How it is judged |
|---|---|---|---|---|
| **A. Protection** | How much can the Book lose in a bad week, and can we cap it? | Index CFD (US500 / US100) or a sector ETF CFD (SMH.US / SOXX.US) | The risk window only: a print, a binary event, a breakdown | Dollars of tail removed per dollar of expected cost |
| **B. Neutrality** | Can we keep the stock picks and drop the market / AI-cluster beta? | The same, sized to a beta target | Weeks | Variance removed, and the drag paid in up tapes |
| **C. Swing return** | Can a short leg earn money on its own while it offsets the longs? | A same-name short CFD in a measured state (`swing_hedge`), or shorts in weak names inside the same cluster (pair) | 1-10 sessions | The leg's own expected value over cash, after costs |

Only job C can have a positive expected return by itself. A and B are insurance: in a rising market their expected cost is the
market's drift times the hedge size. The pipeline in section 7 prices each candidate on both protection and its own expected value,
and it never merges the two into one number.

---

## 2. Where the Book stands (4 Dec)

Source: `PACK/downside/downside_risk.duckdb` (`lines`, `scenarios`, `steps`).

- NAV $145.5k, equity $126.3k, cash $19.2k (13.2%, under the 20% floor).
- **Book beta to the US $2B+ cap-weighted floor: 1.85 x NAV** (sum of `value_usd x beta_used`, $269k of beta-dollars). A daily
  regression of the replayed Book on the floor (168 sessions) gives **2.13 on equity, which is the same $269k**.
- **The AI cluster is 50% of NAV**: MU 17.7%, SNDK 7.3%, ANET 6.4%, GOOG 6.4%, FSLR 4.8%, MCHP 4.0%, NXPI 2.7%, DY 0.8%. Its own betas
  run high: MU 3.56, SNDK 3.92, ANET 2.40, MCHP 2.26.
- Market scenarios (`scenarios`, store beta): a -3% market costs -$8.1k (-5.6% NAV), -5% costs -$13.5k (-9.3%), and -10% costs -$26.9k (-18.5%).
- The next Book print: **NASDAQ:MU on 17 Dec, after the close** (W2). It is 17.7% of NAV with a 3.56 beta, so it is the largest single event risk in the Book.

### What explains the Book's daily move (168 sessions, today's weights replayed)

| Regressor | Hedge ratio (per $ of Book equity) | R² daily | R² 5 sessions | R² 10 sessions |
|---|---|---|---|---|
| Cap-weighted floor (market) | 2.13 | 0.66 | 0.53 | 0.41 |
| AI cluster (store, cap-weighted) | 1.32 | 0.77 | 0.61 | 0.49 |
| Both together | market -0.03, cluster 1.34 | 0.77 | 0.62 | 0.50 |

**Reading.**

- The AI cluster explains the Book better than the market does. Once the cluster is in the regression, the market adds nothing,
  because the two correlate at 0.93 day to day.
- At the 5-10 session horizon where swing hedges live, any hedge removes only half to 60% of the variance. The rest is name-specific.
  A market or cluster hedge cannot touch MU's own print.

### Tail with and without a hedge (rolling windows, Book equity $126.3k)

| Hedge (notional as a multiple of Book equity) | 5-session q05 | as % NAV | 5-session worst | Hedge leg mean per 5 sessions |
|---|---|---|---|---|
| None | -7.80% | **-6.77%** | -15.87% | 0 |
| Market x1.0 (≈ $126k index short) | -5.50% | -4.77% | -9.44% | -0.37% |
| Market x1.9 (beta-neutral, ≈ $240k) | -4.75% | -4.12% | -8.60% | -0.71% |
| AI cluster x0.6 (≈ $76k) | -5.28% | -4.59% | -8.90% | -0.31% |
| AI cluster x1.2 (beta-neutral, ≈ $152k) | -3.58% | **-3.11%** | -5.57% | -0.61% |

At 10 sessions: none -9.03% NAV q05; market x1.0 -6.63%; cluster x1.2 -4.09%.

**What it costs.** Since March the floor rose +13% and the cluster +15%. A standing market x1.0 short would have lost about
-0.37% of Book equity per 5 sessions, roughly **$15k over the 168 sessions**. A standing cluster x1.2 short would have cost about
twice that. This is the central trade-off: **an always-on hedge pays the market's drift, so hedges must be conditional.**

**Caveats on this table.**

- The Book is replayed at today's weights. Lines held today were partly chosen because they rose, so the Book's mean is biased up.
  The tails are less affected.
- The store covers one mostly rising regime (29 Mar to 4 Dec). The drag figures are therefore near the worst case for hedging, and
  the protection figures are a floor: the store holds no 10% index fall.
- Overlapping windows. Read q05 and worst as a description of this sample, not as a forecast.

---

## 3. What exists today: `swing_hedge`

Files: `src/generic_utils/swing_hedge.py`, `config/generic_utils/swing_hedge.json`, `src/tests/test_swing_hedge.py`. Not yet committed.

- A short share CFD on the same stock, held 1, 5 or 10 sessions, at ratios of 0.25, 0.5 or 1.0 of the line.
- **States** are SQL conditions on the panel store. Each carries its record: move, hedge win %, q10 / q90, n, t.
- **Levels**: stop = close + 1.5 x ATR; cover = the larger of close - 2 x ATR and the bounce-band top. The premarket overlay stands in
  for the gap.
- **Ticket** in dollars: notional, CFD cost, margin, hedge expected value, good / bad case, and the line's q10 with and without the hedge.

### What the state records already say (5 sessions, 4 Dec store)

| State | Hedge ev | Hedge wins | Read |
|---|---|---|---|
| `spike_gap_failed` (gap up that closed under its open) | **+2.73** | 63% (n 297, 66 days, t 0.93) | The one state where shorting into strength has paid |
| `spike_gap_down` | +1.33 | | |
| `comeback_leader` | +1.21 | 54% | |
| `spike_gap_held` | +0.76 | 52% | |
| `base` (any day) | -0.50 | 47% | A random hedge loses the drift |
| `held_gap_down` | -1.51 | | |
| `market_down_week` | **-2.42** | 34% | Hedging after the market's down week lost |
| `ai_down_day` | **-3.17** | 41% | Hedging after an AI down day lost: the bounce came |

**Lesson 1: timing beats size.** In this store, the hedge that is put on *after* the fall is the one that loses. The data favour
shorting into failed strength and covering into weakness. Reacting to a red day does the reverse. This matches the bounce lab:
AI names after a day of -5% or worse were +2.27 at 7 days, although -3.02 at 28 days.

**Lesson 2: the evidence is thin.** t is under 1 on the best state, the sample is one regime, and the windows overlap. The records
are direction, not proof.

---

## 4. Issues (what can go wrong, and the fix)

| # | Issue | Why it matters | Fix (section) |
|---|---|---|---|
| 1 | **The record is a fixed-window close-to-close move**, not the stop / cover path | A stop hit on day 2 and then a recovery counts as a win in the record and as a loss in the account | Path simulator (8.1) |
| 2 | **The store has no intraday high or low**; XTB stops are intraday orders | A stop at close + 1.5 ATR fills on an intraday spike the store never sees, so the real stop rate is higher than modelled | Model stops on closes, add a measured intraday-overshoot haircut (ATR-based), and offer a close-only stop (manual at the close) |
| 3 | **Gaps**: CFD stops are not guaranteed and fill at the gap | MU on a print can gap 10-15%. A short stop over the close fills at the open, beyond the stop | Size print-window hedges by the gap tail (`setup_rx_q90`), not by the stop distance; no stop-reliant hedge through a print |
| 4 | **A same-name hedge is a partial sale with costs** | On a line we want to keep, a 50% short CFD = selling half and buying back later, plus spread and swap | Use same-name only in job C states with a positive record. Otherwise trim (budget) or hedge the cluster |
| 5 | **Costs are assumptions** (spread 10 bps, financing 3%/yr, borrow 0.5%/yr) | XTB publishes a weekly swap table. Its stock-CFD cost sheet shows the short side *credited* at current rates (OUTSIDE). Index and ETF swaps differ | Recipe `costs` keyed by instrument, filled from XTB's tables with a date; the ticket prints which value it used |
| 6 | **Dividends on shorts** are debited | Small on the AI names, real on index and ETF shorts held over an ex-date (SMH and SOXX pay) | Add the ex-date from the outlook `events` to the ticket and debit it |
| 7 | **Margin vs the 20% cash floor** | Stock and ETF CFDs: 1:5 (20% margin; SMH.US shows 1:5, OUTSIDE). Index CFDs under ESMA retail rules: 1:20 (5%) (OUTSIDE, verify in the margin table). A $76k SMH short ties up about $15k, which is most of today's cash | Margin efficiency is a column. Index first for job A/B. Keep 2x margin free as a buffer for adverse moves. Decide whether posted margin counts as floor cash (section 9) |
| 8 | **Margin calls on squeezes** | A same-name short at 20% margin loses its whole margin on a +20% move. MU's 28-day q05 is -28%, so its up-tail is as wide | The ticket shows the move that eats the margin (`margin_burn_pct`) and the free margin left |
| 9 | **Basis**: the hedge instrument is not the exposure | US500 covers the market part (R² 0.66 daily, 0.53 at 5 sessions). SMH / SOXX are not the store's AI cluster (MU, SNDK and ANET weigh differently) | Add index / ETF series to the store (8.2) and measure each instrument's R² against the Book at 5 and 10 sessions |
| 10 | **FX** | XETR:VUAA (EUR, 20% NAV) and OMXCOP:NOVO_B (DKK) carry currency risk that a USD hedge does not touch. VUAA is an S&P 500 fund: its market beta is real and is already in the $269k | Report the FX exposure beside the hedge. Out of scope for the first build |
| 11 | **Regime dependence** | The whole record is one mostly rising tape. Hedges are judged in exactly the regime where they lose | Walk-forward by month, report since-October separately (it already differs on the bounce lab) |
| 12 | **Tax** | CFD gains and losses may be taxed differently from share gains, and may or may not offset them | Operator question (section 9) |
| 13 | **Standing rules** | No sale at a loss on MU / GOOG; XETR:VUAA never sold; one budget; hedges count as temporary trims | A same-name hedge on MU is not a sale and does not breach the rule, but a hedge that is never covered acts like one. Time stop on every hedge |
| 14 | **Overlay drift** | An index hedge left on after the trigger ended becomes a permanent short, paying the drift | Every hedge carries its trigger state and a lift rule. UPDATE flags hedges whose trigger is off |
| 15 | **No record of real hedges** | We cannot learn whether the levels work | Hedge journal (8.6) |

---

## 5. Sizing: four methods, with today's numbers

All four go into the output as separate columns. None of them is a score.

1. **Same-name fraction** (current tool). Notional = ratio x line value. Example: NASDAQ:MCHP 0.5 = $2.9k notional, about $580 margin.
   Removes that line's risk only.

2. **Beta target (job B).** Hedge notional = (Book beta-dollars - target beta x NAV) / instrument beta. Today the Book holds
   $269k of beta-dollars.
   - Target beta 1.0 (the Book moves with the market, not 1.85x): short about **$124k of US500**.
   - At ESMA 1:20 that is about **$6.2k margin** (OUTSIDE, verify).
   - Drag in this sample: about 0.37% of equity per week.

3. **Tail target (job A).** Choose the 5-session q05 loss the Book should not exceed (for example -5% NAV), then solve for the
   notional on the rolling windows.
   - Today, unhedged: -6.77%.
   - Market x1.0 brings it to -4.77%.
   - So about $120k of index while the trigger holds.
   - This is the most direct method: it answers "how far can we fall this week" in dollars.

4. **Event tail (job A on a print).** For a line printing inside the window, hedge size = the dollars the operator will not lose on
   the reaction, divided by the set-up's reaction q10 (week_plays `setup_rx_q10`). The index does not cover this. Same-name is the
   only instrument, and a stop does not protect through the gap (issue 3). For NASDAQ:MU on 17 Dec: a 25% same-name short ($6.4k)
   removes a quarter of the reaction tail and costs about four sessions of swap.

**Job C (swing return)** is not sized to the Book. It is a ticket sized by its own record: $2.5k split tickets, as with the shorts.
Its hedge value is a by-product.

### The pair idea (protection that can earn)

The bounce lab (4 Dec) measured punished AI names with a weak business (cash burn or estimates cut): **-4.86 pp at 28 days,
-14.73 since October**. Strong punished AI names did better.

A short in the weak names of the same cluster (today SMCI, FN, AMKR: `ai_fade` scan) against the Book's strong AI longs therefore:

- offsets part of the cluster move, since they share its beta;
- and, if the record holds, earns its own spread.

This is the best candidate for the "protection that also returns" requirement. It needs its own walk-forward test before it gets
capital (n is small, and the result is one regime).

---

## 6. Levels

Levels carried over from `swing_hedge`, with the changes needed.

| Level | Today | Change |
|---|---|---|
| Entry | At the close in a live state, or at the premarket gap | Add a "short into strength" entry: a limit at the close + k x ATR on a spike day, from the failed-spike record |
| Stop | Close + 1.5 ATR, intraday order | Path-tested stop width per state (8.1). Choice between an intraday stop and a close-only stop, priced separately |
| Cover | Max(close - 2 ATR, bounce-band top) | Keep. The bounce-band top is the right cover: it is where the long side's buy band starts, so covering the short there and holding the long is one consistent read |
| Time stop | Implicit (horizon) | Explicit: cover at the close of session N whatever the price |
| Lift (job A/B) | None | The trigger state turns off, or the event passes, or the Book's beta falls under the target after a trim |

Today's same-name levels (4 Dec, from `swing_hedge`; stop / cover):

| Line | Stop | Cover |
|---|---|---|
| NASDAQ:MU | 834.36 | 644.80 |
| NASDAQ:SNDK | 123.14 | 87.21 |
| NYSE:ANET | 213.41 | 176.19 |
| NASDAQ:MCHP | 69.73 | 57.77 |
| NASDAQ:NXPI | 296.39 | 253.08 |
| NASDAQ:GOOG | 298.31 | 266.09 |
| NASDAQ:FSLR | 162.58 | 138.28 |

---

## 7. Proposed algorithm (one CLI, run in the refresh after `downside` and `event_risk`)

Working name: `tv_scan_cli.py hedge-book --pack PACK --line`, writing PACK/hedge_book. It is generic: no thresholds in code; the
targets are recipe knobs or judgment.

**Step 1. Exposure.** For each Book line:
- value, beta to the market and to the AI cluster at 1 / 5 / 10 sessions;
- idiosyncratic volatility;
- the next print and event (outlook, event_risk);
- its live swing states.

Book totals: beta-dollars to the market and to the cluster, and the 5- and 10-session q05 / worst in dollars and % NAV.

**Step 2. Gap to target.** Recipe `targets`: for example a 5-session q05 of -5% NAV and a beta ceiling. Report the gap in dollars.
Do not act on it: the gap is a reading.

**Step 3. Triggers.** Which windows are live, each a named state with its measured record:
- a Book print inside N sessions;
- event_risk WARN_STRONG on a binary;
- a failed spike on a held line;
- sentiment distribution-day patterns;
- the Book's close under its 50-day with letters.

Each trigger is tested walk-forward and reported by month.

**Step 4. Candidates.** For each instrument (US500, US100, SMH.US, SOXX.US, same-name, pair shorts), compute in separate columns:
- the hedge ratio, estimated at the hedge horizon on the store;
- R² against the Book at that horizon;
- notional;
- margin;
- the margin-burn move;
- weekly cost (spread + swap + dividends from the cost table);
- tail removed in dollars;
- the leg's own expected value (its state record or lane record), and the expected drag (beta x the trailing drift).

**Step 5. Order.** One order per table: dollars of q05 removed per dollar of expected cost (cost = drag + carry - the leg's own
expected value). Filter: margin must fit inside the cash above the buffer.

Job C tickets get their own table, ordered by their expected value over cash.

**Step 6. Levels.** For each candidate: entry, stop, cover, time stop and lift rule. All are path-tested (section 8.1).

**Step 7. Monitor.** UPDATE reads the open hedges (from the journal) and flags `COVER_HIT`, `STOP_HIT`, `TIME_OUT` and `TRIGGER_OFF`,
plus the Book's beta and q05 after the hedge.

**Step 8. Review.** `hedge-review` measures every closed hedge against its ticket: did the level fill, what did it save, what did
it cost.

**Tables:** `exposure`, `targets`, `triggers`, `candidates`, `tickets_c`, `levels`, `open`, `review`.

**Page:** one tab on the board or the brief ("Hedges") plus an on-demand template. It is not a new set of focus-book tabs.

---

## 8. Improvements to build (in order)

1. **Path simulator.** Replay stop / cover / time-stop on the store's daily closes for every state, ratio and stop width.
   - Report the realised hedge P&L distribution next to the fixed-window record (issue 1).
   - Add an intraday-overshoot haircut: the stop counts as hit when the close comes within x ATR of it (issue 2).
   - This changes the reported records, so it is additive: a new table, and the old columns stay.
2. **Instrument series in the store.** Daily closes for SPY / QQQ (standing in for US500 / US100) and SMH / SOXX.
   - The ETF rows are probably reachable through the same TradingView scan with an ETF filter. Check before writing a fetch.
   - Without them, basis and R² per instrument are guesses (issue 9).
3. **Cost table.** `config/generic_utils/hedge_costs.json` per instrument class: spread, swap long / short, margin, the dividend
   rule, the source and the date read. It is filled from XTB's swap and margin tables (issues 5-7).
4. **Book-level sizing** (section 5, methods 2-4) and the candidates table (section 7, steps 1-5). This is the core of `hedge-book`.
5. **Trigger tests.** Walk-forward record per trigger, by month, with since-October split out. This reuses signal-lab's block t and
   halves.
6. **Hedge journal.** Open and close rows in the existing journal DuckDB (`journal note` kind `HEDGE`, or a small `hedges` table),
   so UPDATE and review can read them (issue 15).
7. **Pair lane.** Weak-business AI shorts against the strong AI longs, tested as a lane in `lane_book`, including its correlation to
   the Book's cluster (section 5).
8. **FX line.** EUR / DKK exposure in the exposure table. Read only.

Tests for each: unittest classes in `src/tests/test_hedge_book.py`, the way `test_swing_hedge.py` does it. Patch note before commit.

---

## 9. Questions for the operator (they change the design)

1. **Where do the longs sit?** If the shares are at another broker, the XTB CFD account needs its own margin cash, and that cash
   leaves the Book's floor. If they are XTB shares, check whether XTB counts them as collateral (usually it does not).
2. **Does posted margin count as floor cash?** Proposal: yes, but only the margin, not the free buffer. Unrealised hedge losses
   reduce it.
3. **Target.** What 5-session loss should the Book not exceed? Today the q05 is -6.8% NAV, about -$9.9k. A -5% target means about
   $120k of index short while a trigger is live.
4. **Drag tolerance.** How much a month can protection cost in an up tape? On this sample, market x1.0 cost about $470 per week.
5. **Tax.** Do CFD losses offset share gains in your jurisdiction, and how are CFD gains taxed? This can decide between a trim and
   a hedge.
6. **Budget slot.** Proposal:
   - a same-name hedge = a temporary TRIM (TRIM/EXIT slots);
   - a Book-level index or ETF hedge = one event slot;
   - a pair short = the short slot.

---

## 10. What to do before anything is built (judgment, no code)

- **NASDAQ:MU, 17 Dec AMC**, is the decision that matters for the next two weeks.
  - The choice is: trim (budget, but no sale at a loss: MU is under cost), a same-name hedge sized by the reaction tail, or nothing.
  - Decide in the print week from the beat bar cell. Do not hedge after a red AI day: that is the state that lost.
- **NASDAQ:MCHP / NXPI** hedges (already HOLD + HEDGE in the 4 Dec judgment) stay as written: failing-spike tickets with stops,
  $2.5k-sized.
- **No standing index hedge** until the cost table and the instrument series exist. On today's store a standing hedge would have cost
  more than it saved.

Sources (OUTSIDE, to verify against XTB's current tables):
- [XTB: What are your swaps?](https://www.xtb.com/int/help-center/instruments-2/what-are-your-swaps) (daily swap points, weekly table)
- [XTB stock CFD ex-ante cost sheet](https://xas-new-cdn.xtb.com/file/0104/62/dfaabb01-3b00-4594-bb9b-77fb4bbf70b4/ex-ante-eur-en-cfd.pdf) (short-side swap credited)
- [XTB: VanEck Semiconductor ETF CFD (SMH.US)](https://www.xtb.com/en/etfs-cfd/vaneck-vectors-semiconductor-dist-usd) (1:5)
- [XTB: iShares PHLX Semiconductor ETF CFD (SOXX.US)](https://www.xtb.com/en/etfs-cfd/ishares-phlx-semiconductor)
- [BrokerChooser: XTB short CFD](https://brokerchooser.com/th/broker-reviews/xtb-review/short-position-cfd) (dividends debited on shorts)
