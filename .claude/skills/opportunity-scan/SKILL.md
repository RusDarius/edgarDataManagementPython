---
name: opportunity-scan
description: Wide, evidence-graded opportunity scan on demand - every US $1B+ name read by every source the project measures (signal-lab features by verdict and industry-neutral IC, lane-book lanes, basket-lab baskets, our own record of each pack list and model decile, the alpha model's state, print cells and pointers, the beat bar, deterioration cells; event risk, value, street, insiders and short volume as context), each read with its own record, counted once per concept and by independent evidence group into a class per horizon (7 / 28 / 56 days), with CONTRA reads, data-quality checks, levels and screens; then the finalist checks and the knowledge base (playbooks, findings, our call audit, the operator's profile) before anything is called an opportunity. Use when the user asks for a wide / deep / thorough scan, the best opportunities now, what the data actually backs, more analysis and logic, quality checks on picks, a scan that accounts for the whole knowledge base, upside and downside candidates across the market, or says a scan was too soft or thin. Not the Daily budget, not a 0-100.
---

# Opportunity scan (wide coverage, evidence-graded)

**Which names does the measured evidence actually back, on which horizon, from how many independent sources, and what would make the read wrong?**

A thin scan picks a few reads that agree with a story. This scan reads every name by every measured source, shows the record behind each read, and refuses to call a name backed unless independent evidence agrees.

## Commands

```powershell
python src/generic_utils/tv_scan_cli.py evidence-scan --pack latest --line                      # highlights.log: run checks, backed reads per horizon, every screen's top names (~12 KB)
python src/generic_utils/tv_scan_cli.py evidence-scan --pack latest --screen long_mid --top 40   # one screen in full (long_mid, long_short, long_long, catalyst, defensive, short_mid, short_quality, conflict, book, contra)
python src/generic_utils/tv_scan_cli.py evidence-scan --pack latest --ids NASDAQ:AMAT,NYSE:GIS  # one line per named id: classes, backed codes, contra, untrusted, levels, flags
python src/generic_utils/tv_scan_cli.py evidence-scan --pack latest --theme ai_core --floor 5e8 # a theme, a wider floor
python src/generic_utils/tv_scan_cli.py page --template evidence_scan --day D --judgment J --out-dir RUN_DIR --strict
```

`generic_utils/evidence_scan.py`, recipe `config/generic_utils/evidence_scan.json`. The refresh runs it as the optional suite `evidence_scan` (about 2 s; the Daily does not read it). Tables in `PACK/evidence_scan/evidence_scan.duckdb`: `names`, `reads` (every fired read with source, code, group, status and record), `rules` (the measured features and their records), `quality` (run checks), `screens`.

The full reasoning map (no weights, only gates and counts; the layers from a label to a pick; the one order key of each list; where every knob and pipeline lives) is `documentation/market_insights/reasoning_map.md`. Show it when asked how picks are reasoned.

## How a read is graded (the logic, so you do not have to redo it)

| Source | What it reads | Its record | Counted as backed when |
|---|---|---|---|
| store (signal lab `factor_summary`) | a feature in the top / bottom fifth of the newest store day | IC, Newey-West t, industry-neutral IC, halves, up / down-market IC | verdict STRONG / CONSISTENT and the industry-neutral IC agrees; REGIME features are signed by today's regime and shown apart; WEAK features are not read |
| lane book (`lanes`) | each live lane / avoid lane | lane excess, block t, halves | \|t\| >= 2 and both halves on its side; a long lane with a negative record reads CONTRA |
| basket lab (newest run, `named`) | named baskets live today | the basket lab's own holdout verdict | status CONFIRMED / REPLICATED (NOISE / UNCONFIRMED read WEAK whatever their t) |
| call audit (`discovery`) | the pack lists the name carries | our own record of that list | \|t\| >= 2 (on 16 Dec no list passed: radar50 -4.2 pp at 28 days, t -1.3) |
| alpha model (`state`) + call audit (`calib_decile`) | decile 9-10 / 1-2 | the model's out-of-sample state; our record of that decile | state OK / WEAK; otherwise UNTRUSTED; a decile whose own record has the other sign reads CONTRA |
| print night / beat bar | set-up cell, pointer arrows, expected reaction | cell t; pointer arrows (measured by construction); cell n | t >= 2 / arrows / n >= 40 |
| deterioration | the drawdown x letters cell | cell t | t >= 2 |
| event risk, value, street, outside flow | warn level, letters, forward value, peer gap, street upside, insiders, short volume, 13D, late filings | none (unmeasured) | never: CONTEXT |

Concepts count once (ttm and fy versions of one measure). A class needs **two independent evidence groups** (recipe `groups`): cash-flow quality seen through a feature, the quality_cash lane and the accrual baskets is one group, not three. Classes: BACKED_UP / BACKED_DOWN / CONFLICT / MIXED / THIN. They are labels from counts, not scores.

What the store backs today (16 Dec 2026; re-read `rules` each time): cash-flow quality at every horizon (low accruals, gross margin, FCF growth, debt growth, interest burden, FCF margin, asset turnover), the last surprise at 7 days. Momentum, value, revisions, beta and street upside are REGIME reads whose sign flips with the market's month. The alpha model was DEGRADED / FAILING: its deciles are not evidence until its state recovers.

## Work order

1. **Freshness.** `evidence-scan --line`, read the QUALITY line first: pack age, store day, label ends, alpha states, basket run age. A pack older than the newest all-fields run: `run_daily_refresh.py --update-day D --no-producers` first (about 10 minutes), or say which scan the numbers come from.
2. **Regime and participation** (context for every class): `PACK/sentiment/highlights.log` (breadth, up-volume, distribution / accumulation, live patterns), `tv_scan_cli.py intraday --run-a EARLY --run-b LATE` for a session shift, `PACK/global_tape/highlights.log`, `PACK/lane_book/highlights.log` (which lanes pay, industries leading). State the market regime the REGIME reads were signed with.
3. **Pools from the screens**, wide: long 28d, short 7d, long 56d, catalyst (print in 0-21 days), defensive (beta < 0.8), shorts (class, then the one-group cash-quality list, labelled as one factor), conflicts, Book. Keep AI and outside-AI apart (the `ai` flag); oil-linked names stay out of the long pools (profile).
4. **Finalist checks** (the connections; run only on the names that could take capital):
   - levels: `name-levels --pack PACK --ids ...` when `t1_src` is sma50 or the kill is empty; ticket odds at the mark and at the band: `ticket-odds --tickets CSV` (symbol, side, size_usd, mark, limit, target, kill);
   - reporters: `beat-bar` / `print-night` / `print-brief` (pre-print longs only with a measured cell, sized by the tail);
   - long horizon: peer value, forward value, cycle scenarios (CONTEXT, never the backing);
   - Book lines: `deterioration`, `recovery-clock`, `hedge-plan`, event risk;
   - our own record on the name: `call-audit --ids`, `journal history`;
   - one to three finalists that matter: `deep-dive-agent` (outside read checked against the data).
5. **Knowledge base** before writing: `documentation/market_insights/regime_playbook.md` section 3, `earnings_playbook.md` How to use, `deterioration_playbook.md`, the newest `findings_log.md` entries (the call audit: vetoes worked, shallow limits were adverse selection, chase and thrust names faded), and the operator's profile (below).
6. **Write** (tables first, short text):
   - per pool: id, class s / m / l, backed codes and groups, contra, regime reads, levels (T1 / kill / street, `t1_per_kill`), beta, catalyst, flags;
   - **what is NOT backed**: names the story favours whose reads are THIN / MIXED / REGIME-only / UNTRUSTED (say it plainly; e.g. 16 Dec: NASDAQ:AMAT had no backed up read and one backed down concept, accruals);
   - the CONTRA and quality flags on anything proposed;
   - OUTSIDE items tagged, timing and grade only.
7. **Record**: add the evidence-scan argv to the judgment `scans`; courses only for names that take capital (one budget); render the page on demand.

## Operator profile (standing, from the operator's rules)

- Upside must beat brokerage cash (~4.75% a year): lead with large-upside longs, downside for shorts, and rank by metrics, each metric its own order.
- Risk-adjusted: beside every return its beta, volatility and kill distance; size by risk share; no oil / energy tilt (flagged, never in the long set).
- Catalysts first; AI in its own lane beside an outside-AI section; research floor $500M+ when asked to go wide (`--floor 5e8`).
- Starter about $5,000 with about 15% room (no under-sized probes); one budget per Daily; no sales at a loss on NASDAQ:MU / NASDAQ:GOOG (the kill is the exit).
- Shallow limits (1-5% under the mark) lost to the mark on our own record: give the preferred entry with why, its fill odds and the cost of missing it.

## Do not

- Call a name backed on REGIME, CONTEXT, WEAK, UNTRUSTED or CONTRA reads, or on one evidence group.
- Quote a model decile as support while the alpha state is DEGRADED / FAILING.
- Sum classes, counts, ratios or reads into a score, or turn a class into a course without the finalist checks.
- Chase names in the chase / thrust avoid lanes without stating their record (-1.8 pp at 28 days; -1.4 pp next 7 days on 16 Dec).
- Hand-write SQL for what `evidence-scan`, `named`, `focus` or a suite already answers; a new reading goes into the recipe (`cells`, `context`, `groups`, `screens`).
