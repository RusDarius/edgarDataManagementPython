# Reasoning map: how picks and lists are reasoned, and where every pipeline lives

Written 16 Dec 2026 for the operator and for any agent or model working on the platform. The numbers in sections 3-5 are from the 16 Dec pack (`briefing_pack_20261216_2002_utc_87f7cf8f`).

Re-read them each time:
- `tv_scan_cli.py evidence-scan --pack latest --line` prints the current gates.
- The page `evidence-scan-YYYYMMDD` has them on the Rules and Quality tabs.

## 1. There are no weights. There are gates and counts.

Nothing in the platform multiplies reads by weights and adds them up. That is a standing rule: no 0-100 composites.

Instead, four principles:

1. **Every read is a vote with one direction**: up or down, for one name, at one horizon.
2. **A vote counts only if its own measured record passes a gate.** The gate asks whether this kind of read has actually predicted later excess returns on our data, significantly, in both halves of history, and within industries. A read that fails is still shown, with its status, but it does not count.
3. **Votes are counted.** They are counted once per concept and across independent evidence groups. Different reads are never added into one number.
4. **The count becomes a label per horizon.** BACKED_UP, BACKED_DOWN, CONFLICT, MIXED or THIN. A label is not a course. Courses come from the finalist checks and the operator's rules (section 6).

So the closest thing to a "weight" is binary: a read either passed its gate (1 vote) or it did not (0 votes, shown as context).

Each list the pack publishes has exactly one order key (section 7). Two different orders are never blended.

## 2. The layers, top to bottom

| Layer | What happens | Tool / file |
|---|---|---|
| 0. Freshness | Which scan and pack the numbers come from; refresh if stale | `run_daily_refresh.py`, pack `sources` |
| 1. Deterministic orders | Each list sorted by its one key (section 7) | the briefing pack and the suites |
| 2. Evidence grade | Every name, every measured source, gated votes, label per horizon | `evidence-scan` (section 3) |
| 3. Finalist checks | Levels, ticket odds, print cells, deterioration, event risk, peers / forward value, our own record on the name | section 6 |
| 4. Operator rules | Budget, starter size, cash hurdle, risk-adjusted sizing, profile, invariants | section 6 |
| 5. Grade | High / Med / Low, from support and conflicts (judgment) | the judgment file |
| 6. Record and audit | Courses, scans, priors and journal; the call audit measures what followed | `journal`, `call-audit` |

## 3. Layer 2 in detail: how one read is graded

| Source | When the read fires | Its record | Gate to count (status) | If the gate fails |
|---|---|---|---|---|
| Store feature (signal lab `factor_summary`) | the name is in the top or bottom 20% of the newest store day on that feature | daily rank IC with later excess; t = the smaller of the Newey-West and independent-period t; industry-neutral IC; IC in each half; IC in up / down markets | verdict STRONG (\|t\| >= 3) or CONSISTENT (\|t\| >= 2), both halves on the same side, no regime flip, and the industry-neutral IC on the same side: **BACKED** | REGIME (shown apart, signed by today's market side), IND_DRIVEN, or not read (WEAK) |
| Lane (lane book) | the name is live in the lane today | the lane's excess at the horizon, block t, each half | \|t\| >= 2 and both halves on the lane's side: **BACKED** | WEAK; **CONTRA** when a long lane's record is negative |
| Basket (basket lab, newest run) | the name is in a named basket today | the basket lab's holdout verdict | CONFIRMED or REPLICATED: **BACKED** | WEAK (NOISE / UNCONFIRMED, whatever their t) |
| Pack list (call audit) | the name is on that list today | our own record of what that list's names did next | \|t\| >= 2: **BACKED** (direction = the record's sign) | WEAK |
| Model decile (alpha model) | decile >= 9 (up) or <= 2 (down) | the model's out-of-sample state; our record of that decile | state OK or WEAK: **BACKED** | **UNTRUSTED** (state DEGRADED / FAILING); **CONTRA** when our decile record has the other sign |
| Print set-up cell, deterioration cell | the cell mean is above 0 (up) or below 0 (down) | the cell's t | \|t\| >= 2: **CELL** | WEAK |
| Print-night pointers | up arrows minus down arrows >= 2 (or <= -2) | each arrow already passed t, n, halves and hit rate | counts as **MEASURED** | - |
| Beat bar | expected reaction > +1% or < -1% | the cell's number of past prints | n >= 40: **CELL** | WEAK |
| Event risk, letters, forward value, peer gap, street target, insiders, short volume, 13D, late filings | fixed thresholds (recipe `context`) | none | never counted: **CONTEXT** | - |

### Counting and the label

- **One count per concept.** The trailing and fiscal-year versions of one measure count once: `sloan` / `sloan_fy`, `fcf_g` / `fcf_g_fy`.
- **Independent evidence groups.**
  - **cash_quality** is one group, however many ways it is seen: accruals, gross margin, FCF growth, debt growth, FCF margin, interest burden, asset turnover, the `quality_cash` lane, and the accrual baskets.
  - The other groups are event (print cells, pointers, beat bar, low-bar lane, post-print-drift basket), state (deterioration cell), flow (insider, activist and late-filer baskets), tape, lanes, baskets, lists and model.
  - **A group with backed reads on both sides counts for neither side.**
- **Labels (recipe `classes`):**

| Label | Rule |
|---|---|
| BACKED_UP | at least 2 backed up concepts, leading the backed down ones by at least 2, from at least 2 independent groups |
| BACKED_DOWN | the mirror of BACKED_UP |
| CONFLICT | at least 2 backed concepts on each side |
| THIN | fewer than 2 backed concepts in total |
| MIXED | everything else (for example one group only, or a narrow lead) |

## 4. What passes the gates today (16 Dec)

| Horizon | Store features that are BACKED (direction, t) | Pack reads that pass |
|---|---|---|
| 7 days | FCF growth (+, t 3.2 ttm / 2.9 fy), last EPS surprise (+, t 2.6) | `quality_cash` lane; `pcont_chase` avoid lane (down); accrual-quality basket; print pointers; beat-bar cells; `low_bar_pre_print` lane |
| 28 days | accruals (-, t -5.8 ttm / -6.1 fy), gross margin (+, t 2.9), FCF growth (+, t 3.0), debt growth (-, t -3.1) | `quality_cash` lane; deterioration cells (305 names); print set-up cells; accrual-quality basket |
| 56 days | all of the above plus FCF margin (+, 3.9), interest burden (-, -10.0), asset turnover (+, 4.6), next-quarter EPS step (-, -6.4) | `quality_cash`; accrual-quality, post-print-drift and insider-cluster baskets (long); activist and late-filer baskets (short side) |

**Signed by today's market side, never counted (REGIME):** momentum, value, estimate revisions, beta and street upside. Today's side is down: the trailing month is -5.8%.

**Not counted at all today:**
- The alpha model's deciles (state DEGRADED / FAILING).
- Every pack list: our own record has no list at |t| >= 2. radar50 is -4.2 pp at 28 days with t -1.3.

**Share of all 55,886 fired reads:**

| Status | Share |
|---|---|
| REGIME | 43.5% |
| BACKED | 30.9% (almost all cash quality) |
| WEAK | 11.7% |
| CONTEXT | 8.4% |
| UNTRUSTED | 3.0% |
| CONTRA | 1.9% |
| CELL / MEASURED | 0.6% |

Most of what a quick read of a stock would cite (momentum, cheap multiple, rising estimates, street upside, top model decile) is REGIME, WEAK or UNTRUSTED on this store today.

## 5. Worked examples (28 days)

### NYSE:GIS: BACKED_UP

| Read | Status | Record |
|---|---|---|
| accruals low (Sloan -8.0 ttm / -11.7 fy) | BACKED, counted once | t -5.8 / -6.1 |
| debt growth low (-8.9%) | BACKED | t -3.1 |
| print set-up cell | CELL | +1.35%, t 2.5 |
| low-bar lane, deterioration cell | WEAK | t 1.5, t 0.3 |

Result: 3 backed up concepts and 0 down, from 2 groups (cash_quality, event).

### NASDAQ:AMAT: THIN

| Read | Status | Record |
|---|---|---|
| accruals high (Sloan 11.1) | BACKED down | t -5.8 / -6.1 |
| `unpriced_revisions` lane | CONTRA | the lane's record is -0.35 |
| decile 10 | UNTRUSTED | model DEGRADED; our decile-10 record -1.15 pp |
| repair and deep-value lanes | WEAK | t 1.2 and 1.0 |
| 6-month return, street upside | REGIME | - |

Result: 0 backed up concepts and 1 down.

### NASDAQ:MU: MIXED

| Read | Status | Record |
|---|---|---|
| gross margin 81%, FCF growth, debt growth -66% | BACKED up | - |
| accruals 29 | BACKED down | t -5.8 |
| print set-up cell | CELL up | t 2.0 |
| `ai_quality_dip` lane | CONTRA | - |
| decile 10 | UNTRUSTED | - |

The cash-quality group has backed reads on both sides, so it counts for neither. Only the event group is left.

Result: 4 up concepts and 1 down, but one group: MIXED, not BACKED_UP.

## 6. From a label to a pick (layers 3-5)

A label nominates a name. It does not pick it. A pick also needs every item in this table:

| Check | Rule | Source |
|---|---|---|
| Levels | entry band, kill on a close, first target, street; preferred entry with why, fill odds and the cost of missing it (shallow 1-5% limits lost to the mark on our own record) | `name-levels`, `entry-book`, the board; call audit `calib_entry` |
| Ticket odds | p_win / p_loss and dollars over cash at the mark and at the band, per frame | `ticket-odds` |
| Reporters | no pre-print long from ticket odds alone; a measured cell (set-up, beat bar, pointers), sized by its tail; decide at the reaction close | `beat-bar`, `print-night`, `earnings_playbook.md` |
| Book lines | letters beyond price (E R C S), recovery odds, hedge plan, event-risk level | `deterioration`, `recovery-clock`, `hedge-plan`, `event-risk` |
| Our record on the name | past calls on it, whipsaws, ran-away entries | `call-audit --ids`, `journal history` |
| Value | peer gap, forward value, cycle scenarios: context only | `peer-value`, the forward-value run, `cycle` |
| Upside hurdle | the upside must clearly beat brokerage cash (~4.75% a year); state it with beta, volatility and kill distance (risk-adjusted) | operator profile |
| Budget | per Daily: 0-2 NEW, 0-2 ADD, 0-2 TRIM / EXIT, 0-2 event, 0-1 short; one budget only | CLAUDE.md invariants |
| Size | starter about $5,000 with about 15% room (no under-sized probes); add about $1,000+; cash floor 20%; new starters funded by matching XETR:VUAA sales until it is sold | operator rules |
| Profile | no oil / energy tilt (flagged, never in the long set); AI in its own lane beside an outside-AI section; no sales at a loss on NASDAQ:MU / NASDAQ:GOOG (the kill is the exit) | operator rules |
| Invariants | the polar rule (ADD / NEW cannot become EXIT without `thesis_kill`); `avoid_value_trap` gives HOLD_NO_ADD; DERISK sticks while a print is 7 days or less away; MTP is climate, not a list; backtest IC is support, not a gate; `edge_only` gets no NEW | CLAUDE.md |
| Outside news | after the deterministic orders, tagged OUTSIDE; it changes timing or grade only, never a sort key or a size | CLAUDE.md |

**Grade** (High / Med / Low) is judgment on the pack's `suggested_conviction`. That is support for a named course (0.15-0.90), not a probability, read beside its evidence and conflicts and the label above.

## 7. The lists and their one order key

| List | Order key (never blended) | Where |
|---|---|---|
| Build-50 | `rr` = leftover / max(52-week range used, 15), industry-capped, Book exempt | pack `radar_curated_50` |
| Top 100 unpaid | `left` = max(street target upside, edge forward upside) | pack `radar_upside_100` |
| Payoff focus 10 | `band_payoff` = upside from the band top to the year-1 value price, over the stop | `payoff-focus` |
| Shorts 15 | limited leftover, short sleeve | pack `short_book_15_curated` |
| Movers | each horizon's return: top 25 up, bottom 25 punished, classed `up_class` / `down_class` | pack `movers_tails` |
| Earnings lanes | days to the print (0-7 / 8-21 / 22-60) | pack `earnings_*_curated` |
| Board screens | each screen one condition (timing / band state, beat-bar tercile, safe park, value) | `board` |
| Lanes | each lane one SQL condition, with its own record | `lane-book` |
| Focus book | lanes from the data (PRICED_UP / MEASURED / UNPRICED), plays, ticket odds | `focus-book` |
| Model | alpha decile / `pred_<h>`: its own order, read only in a trusted state | `alpha_model` |
| Evidence scan screens | label and backed concepts (counts) per screen | `evidence-scan --screen` |

## 8. Where the knobs are (changing one is the operator's decision)

| Knob | File / key |
|---|---|
| Tail that fires a store read (20%), t gate (2.0), which verdicts count, the industry-neutral requirement, concept pairs | `config/generic_utils/evidence_scan.json`: `store_reads`, `t_min` |
| Label thresholds (2 backed concepts, a lead of 2, 2 groups) | `classes` |
| Evidence groups (what counts as independent) | `groups` |
| Lanes, baskets, lists, model, cells, context thresholds | `lanes`, `baskets`, `lists`, `model`, `cells`, `context` |
| Quality flags (analysts, dollar volume, gaps, value outlier, print soon) | `quality` |
| Feature verdict bands (STRONG 3, CONSISTENT 2, regime IC 0.02) | `config/generic_utils/signal_lab.json`: `verdict` |
| Lane definitions | `config/generic_utils/lane_book.json` |
| Basket definitions and holdout | `config/generic_utils/basket_lab.json` |

## 9. Every pipeline is still here, for manual review and for any agent or model

The evidence scan is additive. It reads the suites; it replaces none, and no list, order or derived column changed.

The generated index `documentation/patch_notes/capability_index.md` lists, as of 16 Dec:
- 22 runners;
- 90 `tv_scan_cli.py` subcommands;
- 95 `generic_utils` modules, plus about 190 in the other packages (data loaders, analysis scripts, edge research, backtests, backtracking, financial projection, ...);
- 57 refresh-graph steps;
- 72 recipes;
- 22 page templates;
- 36 skills;
- 58 run-catalog blocks;
- 168 test files.

`documentation/patch_notes/lifecycle.json` shows nothing removed since the baseline. The only status changes are:
- pages moved to on-demand (still rendered by name);
- one renamed field (`er_letters`, old readers kept).

| Family | What it holds | How to reach it |
|---|---|---|
| Producers | TradingView scans (move prediction, all-fields day files, edge, MTP), holdings, panel store, outside flow | `main.py`, `run_daily_refresh.py` producers |
| Store and labels | `panel_store.duckdb`: features, labels (7-182 days), series flags, side panels | `tv_scan_cli.py panel-store`, `named --db` |
| Briefing pack | sleeves, derived columns (`left`, `rr`, `bo`, `band_payoff`, Mesh, peer and value fields), Book, capital | `example_entry.py compile / inspect / lookup / stance`; `PACK/briefing_pack.duckdb` |
| Daily suites (about 48) | movers, earnings week, week plays, outlook, print night / brief, deterioration, recovery, downside, pathway, peer value, event risk, board, lane book, focus book, sentiment, journal, call audit, evidence scan, ... | `PACK/<suite>/` (DuckDB, CSV, `queries.txt`, `overview.log`, `highlights.log`) |
| Research | signal lab, alpha model, basket lab, field mining, anatomy, beat bar, recovery clock, rotation pairs, backtests, backtracking | their CLIs and run folders |
| Records | decision journal, call audit, priors, judgments, pages | `journal`, `call-audit`, `logs/canvases/` |

How an agent or model should use them:
- Find the tool first: grep `capability_index.md`, then `feature_register.md` for its state.
- Read a suite's `highlights.log` before its tables, and grep its `queries.txt` for a field.
- Pull rows with `named --db/--csv --fields --ids --line` or `focus --sql --out`.
- Record every extra scan in the judgment `scans`.
- The skills in `.claude/skills/` route the questions. `opportunity-scan` is the wide, evidence-graded entry point.
