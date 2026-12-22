# Findings log (newest first)

Each entry: date, data window, what was measured, the numbers with t and sample size, and what changed in
the playbooks. Source tables: `PACK/signal_lab/signal_lab.duckdb`, `PACK/alpha_model/alpha_model.duckdb`.

---

## 2026-10-30: the AI-capex sell-off, the states by regime, and what averaging down buys

Data: pack `briefing_pack_20261030_1604_utc_b0098e99` (intraday 11:59 ET), panel store 2026-03-29..10-30
(254,091 study rows), deterioration cells, the new recovery ladder (`tv_scan_cli.py recovery`).

- Tape: US $2B day -1.5%, 33% up; the universe's trailing month still +3.0 (up regime). Book equity -$7.0k (-5.1%):
  NYSE:RDDT -28.1%, NASDAQ:QCOM -11.2%, NASDAQ:RMBS -7.0%, NASDAQ:WDC -6.4%, NASDAQ:MU -5.4%. OUTSIDE: Nasdaq -2.5%,
  VIX 20.0, 10-year 4.95%, NASDAQ:INTC -29% on its guide.
- Factor tape (trailing 7-day IC): beta -0.133, street upside -0.113, volatility -0.109; forward EPS yield +0.122,
  FCF margin +0.100, p_dvc +0.098, closeness to the high +0.085. The Book: beta 85th percentile, street upside 82nd.
- Attribution: 1M gap -16.0% (-$14.4k) = industry -10.9% ($9.8k) + stock -5.1% ($4.6k); 3M -11.5% ($10.4k).
- States by market regime (28-day excess, drawdown x letter count x market): dd 50+ | 0 +6.9 up / +5.1 down
  (n 691 / 227; odds of -10% more 14% / 30%); dd 35-50 | 1 -0.3 up / -1.5 down (56d -0.4 / -5.8, odds of -10%
  more within 56d 37% / 43%); dd 20-35 | 2 +1.8 up / -1.2 down; dd 20-35 | 0 +1.6 / +2.3; crowded winner
  dd 20-35 | 0 | 12M 100+ -2.4 (n 1,267, q10 -24%, 34% odds of -10% more).
- Recovery ladder: at the bounce band a $2.5k add lowers a line's average 2-5% (NASDAQ:MU 1.8%, NYSE:RDDT 12.5%).
  After it, break-even sits +7.6% (NASDAQ:RMBS), +9.9% (NASDAQ:STRL), +12.0% (NASDAQ:WDC) above the buy, under
  their 50-days; NYSE:RDDT stays +46% even after $5k, NASDAQ:FSLR +17.7%, OMXCOP:NOVO_B +16.2%.
- Play review (29 Oct calls): the two DERISK_INTO_PRINT were right and not taken (NYSE:RDDT -28.1%, NASDAQ:FSLR
  -3.1% next session); NASDAQ:QCOM HOLD closed under its kill (-8.5%).

Changed: the Daily reads the recovery ladder before any add (`recovery`, refresh suite after deterioration);
`deterioration_playbook.md` rule 5 now names the average-under-the-50-day test.

## 2026-10-29 (print night): every pre-print field against what prints did next

New study `tv_scan_cli.py print-night` (PACK/print_night) on pack `briefing_pack_20261029_1411_utc_fa5d9ba1`: 23 pre-print
pointers and 5 print pointers, quintiles on 5,204 lab prints (2026-03-30..10-29), lift vs every other print, Welch t,
halves split at the median print date, hit-rate rule. 70 of 407 cells carry an arrow. Page: the outlook's Tonight tabs
(`logs/canvases/20261029/1423_full/outlook-20261029.html`).

- Reaction session vs the market, before the print: 5 arrows, all middle quintiles, |lift| 0.61-0.92 pp (t 2.1-2.6).
  Nothing known before the print sorts the reaction (base hit 49.9%, q10 -9.1, q90 +10.0).
- Hold 28d from the pre-print close: up r_1m Q5 +2.87 (t 4.47, n 977), p_dvc Q5 +2.62 (3.66, 439), peer_rx Q5 +1.98
  (2.85, 746), rev_rev_3m Q1 +1.98 (2.55, 431), vs50 Q5 +1.91 (3.08), rsi Q5 +1.81 (3.03), runup Q1 +1.47 (2.59, 889);
  down rvol_20 Q1 -2.13 (-5.33, 694), peer_rx Q2 -2.18 (-3.88), eps_rev_3m Q5 -1.84 (-2.29, 379), runup Q3 -1.54 (-3.19).
  AMC slot +1.02 vs BMO (t 2.3).
- Hold 7d: up runup Q1 +1.37 (3.62, 933), p_cons_w Q1 +1.20 (3.16), vs50 Q1 +1.17 (3.06); down rsi Q4 -1.05 (-3.02),
  eps_q_step Q5 -1.04 (-2.71).
- After the print: B/B reaction +3.43 (13.66, 3,038), M/M -5.09 (-11.18, 478); EPS surprise Q5 +4.22 (11.12);
  after hours < -3.5% (AMC) reacted -9.97 but closed +1.68 above the after-hours read (2.0, n 50); reaction Q1
  (< -5.0) drift 28d +1.14 (2.32, 916).
- Tonight (29 Oct AMC + 30 Oct BMO, 146 names, 145 pre-print): 23 lean up on the 28-day hold (3+ up, at most 1 down,
  2+ families), 19 on the 7-day (2+ up, none down), 11 on both, 18 lean down (4+ down, at most 1 up). Book: NYSE:RDDT
  h28 5 up / 2 down, h7 4 / 1; NASDAQ:FSLR h28 5 up / 0 down from five families.
- Playbook: earnings_playbook "Every field, one at a time" and How to use step 0.

---

## 2026-10-29 (later): pathway - the Book's tilt and attribution

New study `tv_scan_cli.py pathway` (PACK/pathway) on the same pack; page `logs/canvases/20261029/1423_full/pathway-20261029.html`.

- Attribution (US lines, 71% of the Book, today's weights): 1M -9.41 pp vs the market (+3.44): industry -7.48
  (-$7,224), stock -1.92 (-$1,856). 3M -5.00: industry -4.35 (-$4,198), stock -0.65 (-$625).
- Tilt (NAV-weighted percentile; tilt_month = gap x October 7d IC): paid p_dvc 0.80 (+0.030), fcf_margin 0.74
  (+0.030), p_recov 0.75 (+0.024), ey_fwd 0.64 (+0.022), p_qvc 0.77 (+0.020), p_def 0.79 (+0.010); cost beta 0.83
  (-0.062), pt_up 0.78 (-0.038), rvol_20 0.69 (-0.029), hi_prox 0.27 (-0.021). Trailing tape (20 labelled days to
  22 Oct): beta -0.135 (30% positive days), pt_up -0.130 (10%), rvol_20 -0.111 (25%), p_dvc +0.114 (85%), fcf_margin
  +0.112 (90%), ey_fwd +0.132 (90%).
- 1-day IC, beta: +0.43 (26 Oct), +0.25 (27 Oct), -0.14 (28 Oct): the chip bounce did not hold.
- Regime series: above the 200-day 45% (14 Oct) -> 57% (29 Oct); the market's month -3.2 -> +3.4; median distance
  to the 52-week high -19.9% -> -16.5%.
- Rebalance deltas on beta percentile: $5,000 of NYSE:EOG -0.041, NYSE:HIG -0.035, NYSE:AMP -0.018; a third of
  NASDAQ:MU sold -0.009.
- Playbook: new `investing_pathway.md` (diagnosis, stages, triggers).

---

## 2026-10-29: deterioration beyond price, the factor month, and the Book's two-month drought

Pack `briefing_pack_20261029_1411_utc_fa5d9ba1` (10:06 ET scan, 142 store days 2026-03-29..10-29); new study
`tv_scan_cli.py deterioration` (PACK/deterioration, 252,326 name-days, US $2B+, 384 cells); pages
`logs/canvases/20261029/1423_full/`.

- Drawdown x letters beyond price (E, R, C, S; from July, about 3 independent 28-day periods): no letter at
  20-35 / 35-50 / 50+ under the high +1.89 / +6.49 / +6.51 over 28 days (hit 0.56 / 0.65 / 0.65; t_nw 6.2 /
  5.1 / 4.9; non-overlapping t 2.2 / 2.9 / 6.2 on 3 periods, 1.3 / 1.6 / 3.5 from a mid-June start); 3+ letters -0.89 / -0.21 / -0.26 (56d -1.79 / +0.47 / -2.02). With the
  market's trailing month down, 3+ letters -4.18 / -4.64 / -6.52.
- C (negative FCF) is the most consistent single letter (full sample): 28d on vs off -1.22 vs +1.35 (dd 20-35),
  -0.82 vs +2.27 (35-50), +0.21 vs +3.25 (50+). 200-day trend and street target cuts read the wrong way round in
  deep drawdowns: they follow the price and are now splits, not letters.
- Crowded winners (12M +100%): dd 20-35 with no letter -2.15 over 28 days (hit 0.42, q10 -23.6, 34% odds of
  -10% more). Half the gap to the high regained within 56 days: 38% (dd 0-10), 16% (20-35), 7% (35-50), 2% (50+).
- Factor month, 7-day IC (signal lab): October beta -0.185, rvol_20 -0.157, pt_up -0.137, r_12m -0.091,
  fcf_margin +0.127, p_dvc +0.100, hi_prox +0.092. Beta, volatility and momentum also lost in July and August;
  September was the exception (r_12_1 +0.22). The Book is top 15% on p_def / p_dvc and top 20% on volatility.
- Alpha model: 28d WEAK (OOS IC +0.054, t_indep 1.34, 4.3 independent; does not beat its best baseline); 7d
  WEAK; 1d and 56d FAILING. 28d top decile realized +0.76% (hit 0.53).
- Play review (28 -> 29 Oct, one session, tape +1.0%): week list -1.97 vs the tape (19% up), NASDAQ:GOOG -13.6;
  PASS calls NYSE:NOW (-24) and NASDAQ:SFM (-20) avoided; no band above the price filled. The holdings file
  showed the planned derisks not taken and $2,000 each added to NASDAQ:GOOG and NASDAQ:STRL before the prints.
- OUTSIDE: Fed held 3.75-4.00% on 28 Oct (10-2, two hike dissents); Alphabet 2027 capex above $300B.
- Playbooks changed: new `deterioration_playbook.md`; `regime_playbook.md` section 2 update (29 Oct).

---

## 2026-10-28 (post-close): the reaction night, a stale revenue field, and the kill on the reaction close

Pack `briefing_pack_20261028_2138_utc_01ecf61f` on the 17:24 ET scan (`focused_intraday_20261028_2124_utc_8c77d0b9`,
after hours); page `logs/canvases/20261028/2141_update/post-earn-20261028.html`. 4,994 prints, US $1B+,
2026-04 to 2026-10. New studies in `signal_lab.print_cell_studies`: `set-up x reaction`, `gap x session`,
`opening gap quintile (reaction day)`, `after-hours read quintile (AMC)`; tails (`_q10` / `_q90`) on every cell.

### Data defect fixed (it changed today's calls)

- On print day TradingView rolls `revenue_forecast_fq` to the new quarter before it posts `total_revenue_fq`
  (VRT / GEV still unposted at 17:24 ET after a BMO print). `actual / forecast` then set last quarter's revenue
  against this quarter's estimate. `earnings_week.revenue_posted` now compares with the last file before the
  print; reactions take the surprise from the first file that posts it; the live row falls back to
  TradingView's own `revenue_surprise_percent_fq` (now in the focused field catalog).
- Remeasured: B/M went from n 1,297 (react_fx +1.12) to n 591 (react_fx -0.97, drift28 -0.32, t -0.69);
  B/B n 2,872, drift28 +1.00 (t 4.35); M/M react_fx -4.34, drift28 +0.01. About 700 "B/M" prints were B/B or
  revenue-pending.
- Today: NYSE:RNR was B/M (revenue -11% posted, -6.3% TradingView), not "+55%": NEW -> WAIT.
  NASDAQ:FFIV was B/B (+3.8%), not B/M: WAIT -> NEW at its band. NYSE:GRMN is B/M by 0.13%.

### The reaction night

- No pre-print set-up beats the market on the reaction day more than 53% of the time (best cell 52.9%,
  worst 48.4%); tails q10 -7.6% to -9.4%, q90 +8.6% to +10.4%. The best cell's +3.11% is a 28-day hold.
- Set-up x reaction, drift from the reaction close (28d): sold into + previous down | sold 5%+ +3.31% (t 2.21,
  n 94), | inside +3.63% (t 4.92, n 330), | bought 5%+ +1.06% (t 0.87). Sold into + previous up | sold 5%+
  +2.77% (t 2.35). Ran into + previous down | sold 5%+ +2.36% (t 1.99). Ran into + previous up | sold 5%+
  -0.17% (t -0.15): the only set-up where a sell-off does not rebound.
- Gap x session: gapped down 5%+ and sold after the open (n 402, react_fx -14.9%) drifted +2.39% (t 3.01);
  bought after the open +0.63% (t 0.93). Gap bottom quintile: open-to-close +0.48% (t 2.23).
- After-hours read (AMC, post-close scans only, n 159): below -3.7% the next close came back +2.24 pp
  (t 2.38, n 31); above +4.0% it held (-0.36 pp). Thin.

### Tonight (OUTSIDE where tagged)

- 70 US $2B+ AMC prints, mean after hours -0.69%. Software sold: NASDAQ:FTNT -25.0% (EPS beat), NYSE:NOW
  -15.2%, NASDAQ:GOOG -9.4%, NASDAQ:TENB -6.6%, NYSE:TYL -4.7%; NASDAQ:MSFT +2.6%, NASDAQ:KLAC +2.9%.
  Best set-up names: 5 up, 5 down.
- NASDAQ:GOOG (OUTSIDE): revenue $127.6B in line, Cloud +103%, capex $51.4B, FCF -$9.1B, EPS $2.12 with a
  $0.55 equity-stake mark; capex guide $195-205B unchanged. NASDAQ:STRL: EPS +22.3%, revenue pending.

### Changed in the playbooks

- earnings_playbook: B/M / B/B tables remeasured; new section "The reaction night"; a hold-through's kill
  no longer fires on the reaction close or the after-hours print in the three set-ups whose sell-offs drift
  (re-armed at the reaction session's low from the second close, unless thesis_kill); size into a print by
  the cell's q10 (`rx_tail_usd`); decide at the cash close, not in the premarket.
- daily-update: `update.md` flags after-hours moves on tonight's prints (`after_hours` in daily_refresh.json).

---

## 2026-10-28: first scored day (play-review, alpha live track), regime turn signal

Pack `briefing_pack_20261028_1721_utc_6c810f87` (17:10 UTC scan); page
`logs/canvases/20261028/1733_full/week-plays-20261028.html`. New generic: `tv_scan_cli.py play-review`.

- **Yesterday's list, one session (27 Oct 17:08 -> 28 Oct 17:10 UTC, market +0.23%):** the 19 week-plays
  names +0.97% vs the tape (median +0.88%, 74% up). BUY_PRE NASDAQ:STRL +4.0%, NASDAQ:GOOG +0.8%; WAIT
  names that printed ran (NYSE:EVR +11.9% B/B, NYSE:VRT +13.5% B/M); PASS NASDAQ:FFIV -20.1% (B/M guide
  cut); DERISK_INTO_PRINT -1.2% (n 2); STAND_ASIDE -1.1% (n 6); WATCH +0.67% (n 108); PASS +0.09% (n 75).
- **Levels:** 17 of 19 never traded into the published bounce band (4-8% under the mark); the two that
  did (NYSE:XYL, NASDAQ:LAUR) fell -6.7% / -4.7% vs the tape. Changed in `earnings_playbook.md`: pre-print
  limits go between the 7d q20 and the band top; post-print dips keep the full band, filled on a close when
  the day class is CONTINUE_DOWN.
- **Alpha model, first live label:** 1d IC of the 27 Oct forecast -0.114 (n 2,227; decile 10 -0.12%,
  decile 1 +0.75%), a high-volatility-led day. Consistent with the 1d FAILING state (OOS IC -0.001).
  7d labels arrive 4 Nov, 28d 24 Nov. States unchanged: 7d WEAK (+0.023), 28d WEAK (+0.054, recent +0.171).
- **Signal lab (141 days):** no ranking changes. p_def 28d +0.111 (t_indep 3.4, STRONG), p_dvc +0.134;
  B/B drift +1.13% (t 4.25, n 2,235); sold into + previous print down +3.11% (n 547).
- **GMV walk-forward (12 days, 28d):** RERATE IC +0.083 (t 5.4), VALUE_TURN +0.049 (t 4.9); momentum lens
  -0.009, participation -0.021. Same tilt as the lab.
- **Regime:** `mkt_regime` positive since 23 Oct (+1.39 on 28 Oct); see `regime_playbook.md` section 2
  update. The month read (alpha `month_ind`) leads with shipping, insurers, oil / refiners, investment
  managers; utilities moved to the bottom.
- **Under-appreciated prints found (B/B, small reaction, decile 10):** NYSE:RNR (-3.1%), NASDAQ:ACGL,
  NASDAQ:UMBF, NYSE:STNG, NYSE:EQT; beat sold 5%+: NYSE:GRMN (-5.4%, decile 9). Score after 28 days.
- **Check later:** NYSE:RNR / NYSE:AMP (today's NEW / event) and NYSE:GRMN (queue) vs the tape on 4 Nov and
  25 Nov; whether band-top limits fill more often than band middles (`play-review` min_state over a week).

---

## 2026-10-27 (week list): this week's plays placed in the measured cells

`tv_scan_cli.py week-plays` (new generic join, PACK/week_plays) on pack `briefing_pack_20261027_1712_utc_1e675dc8`;
page `logs/canvases/20261027/2121_ide/week-plays-20261027.html`. Score it after the season (print_cells by cell, alpha
`live_track`).

- Best pre-print cell (sold into + previous print down) holds 85 unprinted $2B+ names this week; 13 of them with
  revisions under +6.6% and alpha 28d decile 8+. Reading order used: NASDAQ:STRL, NASDAQ:GOOG (events), NYSE:EVR
  (the only one also in the bottom revision quintile, +1.96%, t 2.7), NYSE:GEV, NYSE:VRT; NASDAQ:SNDK blocked by
  memory concentration (swap for NASDAQ:WDC only).
- Post-print candidates: NYSE:AIT (B/B, beat sold 5%+: +1.26%, t 2.3), NYSE:XYL (miss sold 5%+: +1.64%, t 2.0;
  reaction Q1 +1.37%, t 3.0), NYSE:AWI (second tier). NYSE:BA passed: in the sold-off cell but alpha decile 1.
- Book in cells: NYSE:RDDT sold into + previous down (+3.11%), NASDAQ:FSLR sold into + previous up (+1.33%, t 2.1),
  NASDAQ:QCOM and OMXCOP:NOVO_B ran into + previous down (+1.10%, t 2.1), NASDAQ:PGY ran into + previous up
  (-0.35%, t -0.6: the weakest cell). NYSE:UNH is the weakest alpha read in the book (decile 4) and the funding line.
- Note for next time: run-up Q1 (< -3.8%) alone held +1.74% (t 3.4) and street upside Q5 (> +38%) +1.42% (t 2.4)
  before the print, although street upside fails as a cross-sectional factor in October. Check whether the two
  overlap with the set-up cell before using them as separate support.

---

## 2026-10-27 (17:08 UTC scan): first Daily run on the evidence

Applied in `logs/canvases/20261027/judgment.json` (run `1714_full`); score it in two to four weeks.

- Event slots moved from NYSE:PWR / NASDAQ:SIMO (previous print up, PWR model decile 3) to NASDAQ:STRL and
  NASDAQ:GOOG (sold into + previous print down, deciles 9 / 10), limits inside the buy-in-red bands only.
- NASDAQ:SNDK and NYSE:VRT fit the best cell but wait (memory concentration; above band before a BMO print).
- NYSE:SCCO short stood aside (model decile 10; the pack short book rose in the lab).
- 1M BOUNCE crypto miners passed (model bottom decile); day-punished B/B prints (NYSE:AIT) moved to WATCH as
  post-print recovery candidates.
- Check later: did the sold-into + previous-print-down names beat the others this week (print_cells after
  the season), and did the model's decile 10 Book names (NASDAQ:MU, NASDAQ:WDC, NASDAQ:FSLR, NYSE:RDDT)
  outperform NYSE:UNH (decile 4) over 28 days (alpha `live_track`).

---

## 2026-10-27: first signal lab and alpha model run

Window: 140 all-fields day files 2026-03-29 to 2026-10-27, US $1B+ (313,693 name-days); 28 briefing packs
8 Sep to 27 Oct; 4,840 measured prints. 390 feature x horizon tests (about 18 clear |t| 2 by chance):
5 STRONG, 14 CONSISTENT.

### Features (rank IC vs later excess return)

| Feature | 1d | 7d | 14d | 28d | 56d | Note |
|---|---|---|---|---|---|---|
| p_def (defensive_fortress_v2) | +0.028 C | +0.060 S (t_indep 3.0) | +0.080 S | +0.111 S (3.4) | +0.159 S | from 2026-06-25; up and down markets |
| p_dvc (durable_value_compounder_v1) | +0.041 C | +0.088 C (2.9) | +0.117 C | +0.134 C | +0.179 C | |
| p_recov (value_recovery_v3) | +0.035 C | +0.074 C (2.4) | +0.096 C | +0.104 | +0.140 | |
| p_fwd (forward_edge_active_v2) | | +0.043 | +0.051 | +0.063 | +0.127 | |
| last_surprise (EPS surprise, last quarter) | +0.012 S (3.3) | +0.027 C (2.9) | +0.034 C (2.5) | +0.043 | | stronger in down markets |
| fcf_margin | | +0.042 | +0.056 C | +0.065 | +0.094 | |
| p_bo (breakout_long_v1) | | -0.010 | | -0.025 | | negative in up markets |
| p_conv (conviction_score) | | +0.000 | | +0.004 | | no lead |
| p_cons_w (consensus weeks) | | +0.015 | | +0.034 | | weak |
| r_1w | | -0.012 | | -0.039 | | 28d reversal |
| since_print | | -0.032 | -0.040 C | -0.053 | | ran since the print -> gives back |

S = STRONG, C = CONSISTENT. Monthly 7d ICs and regime splits: `regime_playbook.md` section 3.

### Prints (`earnings_playbook.md` has the full tables)

- B/B drift +1.13% / 28d (t 4.3, n 2,183); B/M +0.18%; M/B +0.27%; M/M +0.09%.
- Sold into + previous print down: hold-through +3.11% (t 4.5, n 517). Ran into + previous print up: -0.35%.
- Revisions top quintile before the print: hold -0.51% (priced). Old BUY_PRE set-up: no edge (+0.94 vs +0.90).
- Reaction < -5.1% vs market: drift +1.37% (t 3.0); beat and sold 5%+: +1.26% (t 2.3).

### Pack lists (excess vs the pack's US $2B tape, 7 days, 21 pack days)

- trim_exit -2.2% (t -3.9): the cuts held. pass -0.9%, short_wait -0.2%: right direction.
- add -3.3% (18 obs), book -0.8%, hold_no_add -1.5%: held and added names lagged.
- short_15 +0.6% (shorts rose), earnings_down -0.75% (worked), earnings_up +0.4%, radar_25 +0.2%, radar_50 -0.5%.
- Movers tails (25 days): 5D laggards -5.3% (t -2.7), week laggards -4.7% (t -2.8) over 7d; 1M leaders
  -6.9% over 28d (t -2.6); 1M laggards +0.9% over 28d (t 2.5). Class history (BOUNCE / CONTINUE_DOWN): 3 days.

### Alpha model (walk-forward, out of sample)

- 1d WEAK (IC +0.002), 7d WEAK (+0.025, t_indep 1.2), 28d WEAK (+0.054, t_indep 1.3; about +0.13 since
  August with a +5% top-bottom decile spread), 56d FAILING (one independent period).
- Ridge (all features together) lost to the best single feature at every horizon; IC-weighted with
  select_t 2 and half-life 60 is the default. 28d deciles: bottom -1.5%, top +0.76% (sharper on laggards).
- Weights in use: p_dvc, p_def, p_qvc, p_asym, fcf_margin / fcf_yield, ey_fwd.

### Changed in the playbooks

- Retired the earnings-week BUY_PRE rule "every past print up"; replaced by "sold into + previous print down,
  revisions not in the top quintile".
- Added: lead the reading order with the value / quality profiles, not `bo`, in the current regime.
- Added: punished 5D / week tails are not bounce trades in a down regime.

### Regime context (OUTSIDE, 2026-10-27)

Fed funds 3.75-4.00% after a September hike; December hike about 82% priced, October about 11% (CME FedWatch
via Reuters / CNBC); September CPI 3.7%; Brent about $110; Anthropic IPO filing and a $63B Broadcom financing
revived the AI trade; Philadelphia semis +2.8% on 26 Oct.

## 2026-10-30 (3:20pm ET): market beta, not the paper loss, is the Book's downside

- `tv_scan_cli.py downside` on pack `briefing_pack_20261030_1921_utc_aba00e04` (store 29 Mar - 30 Oct, 143 files). The Book carries 185% of
  NAV in beta-weighted exposure to the cap-weighted US $2B+ floor (8 of 14 lines above beta 2; NASDAQ:MU alone 22% of the beta dollars).
  About -$2.6k per -1% in the market; a 10% S&P correction from the record (about -7% from the mark) is about -$18.5k (-13% NAV).
- In the AI-cluster leg of 6-30 Oct the Book fell 2.5x the market, about 1.35x what linear beta implied: cluster tails run past beta.
- Every line sliding to its bounce kill = -$10.3k, the same as the Book's store 28-day q05 (-$10.1k). The store holds no 10% index fall
  (cap-weighted max drawdown -4.6%): its tails are a floor for the bad case.
- Plans change beta more than the trims suggest: the morning plan's two high-beta adds (beta 3+) outweighed the trims (185% -> 188%);
  queuing them gave 177%. Read `spec.plans_after` before shipping adds in a sell-off.

## 2026-11-02: what paid going into the midterm week

- Signal lab (144 days): p_def 28d IC +0.106 (t_indep 3.1, STRONG), p_dvc +0.133 (t 2.7); last_surprise leads 1-7 days (t 3.1 / 2.9).
  Prints: B/B drift +1.0% over 28 days (t 4.4); beat sold 5%+ +1.29% (t 2.4); set-up sold into & previous print down holds +3.11% over
  28 days (n 594), sold into & previous up +1.38% (n 643), ran into & previous up -0.35% (n 894).
- Factor month (pathway, 7d IC this month): forward EPS yield +0.136, FCF margin +0.101, p_dvc +0.078; beta -0.164, volatility -0.145,
  street upside -0.108. The Book sits at the 89th percentile of beta and trails the market by 19.8% over a month (industry part -15.4).
- GMV walk-forward (28d, 13 days): value lens t 2.14; RERATE t 5.46 (92% positive days), VALUE_TURN t 5.35 (100%); participation t -1.95.
- Alpha model: 28d WEAK (IC 0.054, t 1.38, 4.4 independent) but now above its walk-forward baseline; 56d FAILING.
- Deterioration: dd 50+ | 0 +6.43% over 28 days (t 6.18, 18% odds of another -10%); dd 20-35 | 2 +0.84% (t 0.87).
- Play review (30 Oct calls vs 2 Nov, market +1.8%): the untaken NASDAQ:FSLR trim +5.4% excess, NASDAQ:BIDU exit +1.5%; NYSE:HIG ran 1.4%
  above its limit. A limit set under the mark on a low-beta name misses in a relief rally.
- Downside: selling NYSE:UNH (store beta 0.18) raised cash to 17% but left beta at 185% of NAV; today's plan takes it to 176%.


## 2026-11-02 (evening): winners anatomy - what the top 5% looked like before they ran

- `tv_scan_cli.py anatomy --pack PACK` (new; recipe `config/generic_utils/anatomy.json`) on pack `briefing_pack_20261102_1642_utc_5762ac21`
  (144 files, 29 Mar - 2 Nov, US $1B+, top / bottom 5% of each day's later return). Page `logs/canvases/20261102/1802_ide/alpha-hunt-20261102.html`.
- Winner mix: about half of every horizon's top-5% movers rode a top-quintile industry over the same window (28d 53% vs 19% base; losers 9%).
  Past industry momentum is not directional (ind_r_1m:hi lifts both tails about 1.4x). A print beat in the window lifts top-5% odds 2.5x at 7d.
- Raw winner lift is mostly volatility (atrp / rvol_20 legs lift both tails 2.5x); order up-patterns by asym_up = lift_up / lift_dn with an
  excess t, not by lift.
- Durable up patterns (positive in every entry month including October): rsi:lo & p_fwd:hi 28d +5.1% (t 3.2, hit 64%, Oct +1.9);
  beat-and-sold (since_print<=10 & last_surprise>0 & r_1w:lo) +2.2% (t 4.7, Oct +1.2); industry turn (ind_r_3m:lo & ind_last_surprise:hi)
  +3.5% (t 3.2, Oct -0.3); r_1m:lo & p_dvc:hi +3.2% (t 2.4, Oct +0.1).
- Hindsight shape of October's winners (r_1m:lo & pt_up:hi & dte<=28) lifts both tails about 2x: +3% a month Mar-Sep, -2.4% to -4.6% in
  October. r_3m:lo & pt_up:hi & eps_rev_3m>=0 was the most one-sided (lift up 2.8 / dn 0.7, 28d +5.3%) until October (-4.8%): regime.
- Down side is the robust result: p_bo:hi & p_cons_w:lo 28d -11.7% (hit 22%), p_bo:hi & p_fwd:lo -10.3%, r_1m:hi & p_fwd:lo negative every
  month (Oct -21.5%). Hold-out: down patterns mined before each window caught losers 2.4-2.6x; up patterns mined before October lagged in it.

## 2026-11-02 (night): beat bar - what a beat paid by positioning (5,360 lab prints, 30 Mar - 2 Nov)

- Base: beat rate 73%; a beat +1.27 pp on the reaction vs the market (hit 55%), a miss -2.31 pp (hit 37%); 45% of beats were sold.
  B/B +1.75, B/M -0.95 (an EPS beat with a revenue miss lost). 28-day hold from the pre-print close: beat +1.85, miss -2.40.
- Low bar pays: runup:T3 & r_3m:T1 & eps_rev_3m:T1 (bounce into the print after a 3-month slide, estimates cut) beat +4.9 pp, hit 83%,
  17% sold, lift t 4.2 (second half only: 2 early beats); runup:T1 & r_3m:T1 & eps_rev_3m:T1 beat +3.1 (t 2.35, both halves +), h28 +5.9.
- High bar: estimates raised (eps_rev_3m:T3) with r_3m T2-T3 sold about half of beats (beat -0.6 to -0.9 pp, t -2.1 to -2.6) and
  needed EPS +10% to +24%. Crowded misses (r_3m:T3) cost -5.5 to -8.2 pp, h28 to -13.
- Pointer cells (halves rule): beats paid more after a prior miss (last_surprise Q1 +1.7, t 3.6), target cut, high pt_up; less after
  EPS revisions up (eps_rev_3m Q4 -1.3, t -3.1), revenue revisions up, target raises.

## 2026-11-02 (late): recovery clock - how long drawdown states took to come back (51,371 weekly starts, 29 Mar - 2 Nov)

- New scan `tv_scan_cli.py recovery-clock` (Kaplan-Meier on the store's closes, censored starts count while seen; a touch, not a hold).
- Crowded winners in a drawdown kept falling: dd 20-35 | 12M 100+ ended 91 days later -11.7% (median, 200 names), excess -5.4 pp,
  path-low median -23%, a further -20% in 57% of starts; yet +13.5% was touched in 59% within 91 days (volatility both ways: sell them
  into the 50-day, do not add). dd 35-50 / 50+ | 12M 100+: -15.0% / -7.3% median.
- Not-crowded deep drawdowns drifted up: dd 35-50 / 50+ | 12M down +7.1% / +5.4% over 91 days (median), excess +7.8 / +6.2 pp;
  no-letter count cells (from July) +11.7 / +13.3 pp mean excess. One letter at 35-50%: -7.9% median, path low q10 -37%.
- Starts in a down market month (median name's trailing month down) paid +9% to +12% over 91 days at 10-50%+ drawdowns vs +1% to +2%
  in up months: averaging down pays in a washout, not on a calm day.
- Half-way back to the high inside 182 days: 55% at dd 20-35, 35% at dd 35-50, 21% at dd 50+ (dd-only cells).
- Caveats: a young, mostly rising store; the letter cells start in July so their 126 / 182-day odds stay empty; starts overlap (read names).

## 2026-11-03: peer value - is the discount to peers earned by growth and quality? (29 store days, 9 Jun - 3 Nov, US $2B+)

- New scan `tv_scan_cli.py peer-value`: per TradingView industry (sector when thin), the log forward P/E / EV/EBITDA / EV/sales fitted
  on z-scored growth and quality (ridge); `gap_pct` = fitted vs actual multiple. Median R2 0.49 (P/E, 74 fitted groups), 0.40
  (EV/EBITDA), 0.65 (EV/sales).
- The adjusted gap beat a plain peer discount: 28d IC 0.024 (t 0.86, hit 56%) vs 0.012 (t 0.30, 44%); 56d 0.043 (t 1.31, 74% of days
  positive) vs 0.044 (t 0.88, 61%); 7d 0.014 (t 1.12) vs 0.011 (t 0.57). 28d quintile excess: gap Q5 +1.86 / Q3 +0.41 / Q1 +0.90;
  plain discount Q5 +1.26 / Q1 +1.15 (flat). Direction only: no t above 2 yet.
- What industries pay for (P/E lens, % multiple per 1 sd): Semiconductors revenue growth +46, ROE -24, EPS revisions -34 (rising
  estimates lower the forward P/E before the price follows: the gap partly reads estimates outrunning price); Internet software revenue
  growth +52, margin -37; Packaged software growth +28; P&C insurance growth +8, margin -28.
- Book today: MU gap +90 (cyclical at peak margins, read `cycle` beside it), PGY +127, FSLR +123 (sits in Semiconductors: wrong peers),
  STRL +35, QCOM +31, RDDT +28 (still under its profile after -57% in 12 months), RMBS -10, GEV -14 (premium 33% vs 14% earned).
  Candidates: HIG +66, AMP +46, PDD +111 (sector peers), DINO -9 (its discount is earned).

## 2026-11-03 (16:12 UTC update): peer gaps move between two fits of one day; low-bar cells for this week's prints

- Peer value re-fitted on the afternoon store day (the 16:12 UTC focused run replaced the morning row): Semiconductors grew from 48 to
  55 fitted names and the P/E fit's weights changed sign (ROE -24 -> +4, operating margin -6 -> -29). Single-name gaps moved by up to
  40 points: NASDAQ:QCOM +31 -> +70, NASDAQ:RDDT +28 -> +63, NASDAQ:RMBS -10 -> -29, NASDAQ:WDC unfitted -> -27. Signs held for every
  Book line that had both. Rule: use the sign that agrees across fits, not the size; a pooled fit over the last few store days is the
  fix to test.
- Beat bar, W0 / W1: the best low-bar cell is run-up T3, 3-month tape T1, EPS revisions T1 (n 102 past prints): beats paid +5.1 on the
  day with 17% sold and held +6.4 over 28 days; misses held +7.3. Run-up T1 / tape T1 / revisions T1 (n 137): beats +3.2 on the day,
  28% sold, held +6.1; misses -1.6. High bar (revisions and tape T3): about half of beats sold and misses held -11.8 over 28 days.
- New `tv_scan_cli.py board` (PACK/board) joins all of it per name; the page's screens are the reading orders.

## 2026-11-03 (16:12 UTC): market sentiment, first measurement

- New `tv_scan_cli.py sentiment` (PACK/sentiment; also inside `run_market_timing_policy.py`): 35 market-level readings on the US $2B+
  floor, 145 store files (29 Mar - 3 Nov). None clears the arrow rule (|t| >= 2 on n_indep = days / h, both halves, today's lean, the
  quintile's lift) at 1 / 5 / 10 / 21 sessions: at 21 sessions the store holds about six independent windows. Closest: volume pace at 5
  sessions (IC +0.35, t 1.9, halves +0.11 / +0.23). Read percentiles and patterns as context until the store grows.
- Patterns (episodes are the sample): distribution clusters (5+ in 25 sessions, 6 episodes) were followed by -0.7 pp at 5 sessions and
  -0.9 pp at 21 vs all days; beats-sold stretches (8 episodes) -0.8 / -1.7; momentum unwinds (3 episodes) -1.9 / -2.0; the AI cluster
  trailing the market by 3 pp+ over five sessions (4 episodes) +2.0 at 5, -0.2 at 21. Live today: ai_lags and accumulation_cluster
  (8 accumulation vs 3 distribution days, 97th percentile) with the cap index at its weakest 21-session return in the store (1st percentile).

## 2026-11-04 (13:01 UTC premarket scan): the midterm sweep sorts groups; the Book leans the way October punished

- Premarket after the Democratic sweep (OUTSIDE, Reuters / CNBC 4 Nov), measured on 70 names with `premarket-book` and a policy recipe:
  data-center builders -3 to -11 (NYSE:FIX -10.6, NASDAQ:IESC -7.1, NASDAQ:STRL -7.0, NYSE:PWR -5.2), ERCOT / data-center power -4 to -6
  (NYSE:VST -6.4, NYSE:GEV -6.3, NASDAQ:TLN -4.8), neoclouds -4 to -7, defense -2 to -4; utility-scale solar +6 to +9 (NASDAQ:ARRY +8.8,
  NASDAQ:NXT +6.2, NASDAQ:FSLR +6.0), hospitals / Medicaid insurers +4 to +9, hyperscalers +1 to +4, homebuilders +4. NASDAQ:SEDG -14.5 on a
  Q4 guide under Q3: inside the policy winners, results still set the sign.
- Data on the policy names: the solar names with letters (ARRY revenue cut, ENPH ERS, RUN cash burn) sit in model deciles 1-4; only
  NASDAQ:NXT is decile 10 with no letter. NYSE:VST carries ERS and its cell (dd 20-35 | 3+) is -0.9 over 28 days, t -3.0. NASDAQ:STRL is
  price-only with the strongest cell in the store (dd 50+ | 0: +6.3, t 6.2). Hospitals: NYSE:UHS forward PE 7.9, peer gap +74, no letter.
- Factor month (signal lab, October): forward earnings yield and FCF yield led (28d IC +0.25 / +0.28), beta / ATR / realized volatility
  lagged (28d IC -0.27 / -0.28 / -0.29). November's first sessions reversed (1d IC of rsi, vs20, r_1m about -0.15). The Book sits at the
  92nd percentile of beta and the 82nd of realized volatility; 1M gap to the market -20.5 pp (industry -12.7, stock picking -7.8).
- Alpha model: 28d WEAK (OOS IC 0.055, t 1.43, beats its best baseline), 7d WEAK, 56d FAILING.
- Data gaps found: the holdings producer's FX call timed out (OMXCOP:NOVO_B valued in DKK as USD until a rerun); NASDAQ:GOOG is held but
  unmatched (the move-prediction scan carries only NASDAQ:GOOGL), so the pack's NAV leaves out about $6.3k.

## 2026-11-04 (23:03 UTC post-close scan): big-move odds on prints; size is measurable, side is not

- New print-night measures (recipe `tail_measures`, `generic_utils/print_night.py`): u10 / d10 = reaction vs the market at +10 / -10 pp
  or beyond (0/1 per print), b10 = +1 / -1 / 0 (up odds minus down odds), with Size pointers (own_abs = the name's mean |past reaction|,
  mcap, rev_yoy) measured on these only, so the rx / h7 / h28 counts are unchanged. On 5,699 lab prints (base u10 10%, d10 9%):
  realized volatility Q5 17% / 16% vs Q1 1% / 3%; own past move Q5 15% / 17%; small cap, fast revenue growth and high street upside
  raise both tails. Side tilts are small: previous print <= -10 vs the market u10 17% / d10 15% (mean reaction +1.3, 28-day hold +3.0,
  both halves); previous print >= +10 u10 12% / d10 16%; next-FY EPS revised up 3 months (top quintile) d10 12% vs u10 9%.
- Out of sample on the 179 after-hours reporters of 4 Nov, scored from the 17:03 pack: u10_hi >= 0.16 moved 6.2% on average (47% 5%+,
  16% 10%+ either way), 0.13-0.16 moved 2.7%, under 0.13 moved 1.2% (none 10%). The b10 up-tilt group (momentum: r_1m / rsi / vs50
  top quintile) had 21% of its names at -10 or worse: the side read failed while momentum reverses.
- NASDAQ:APP (+25.5% AH) and NASDAQ:SEZL (+28.2%) both fit "good print, punished print (-19 / -29), rebound": so did NYSE:HUBS (-9.3),
  NASDAQ:FSLY (-14.8), NYSE:BROS (-17.4). After a +10 reaction that follows a punished print the store's next 7 days averaged -1.75 and
  28 days -0.5 (38 prints); after any +10 reaction the 28-day drift is +1.4 mean / -0.2 median with the halves disagreeing. Prints that
  fell 10+ drifted +1.8 over 28 days (both halves positive).
- Lesson for the Book: a best-cell line into a print is a size decision. Cutting NASDAQ:APP to half instead of out would have kept about
  $950 of the +25% night with half the -10% tail.

## 2026-11-09 (16:24 UTC intraday scan): day 2 of the rally; band discipline vs a gap day

- Session: cap-weighted +2.35%, 79.8% of US $2B+ names up, up-volume 76.9%, 59.5% over the 50-day; 8 accumulation vs 3 distribution
  days in 25. The sentiment suite's live patterns both lagged afterwards in the store: follow-through (n 4) 5s -1.14 / 21s -2.40 pp vs
  all days; accumulation cluster (n 3) -0.55 / -1.22 pp. Only measured arrow: median gap down at 1 session. OUTSIDE: VIX 20.9, 10-year
  4.87%, December hike odds about 78% before the 10 Nov CPI.
- Play review of the 6 Nov judgment (6 Nov -> 9 Nov, market +1.59%): WAIT courses +2.86 vs the market (mean, n 38), WATCH (AI bounce)
  +6.74 (n 4), NEW (queue) -1.56 (n 13). The bands held price discipline but cost the strongest movers: NASDAQ:SANM +11.4% from its
  124-127 pre-print ticket, NASDAQ:AEIS +11.6%, NASDAQ:AMAT +10.1%, NASDAQ:GFS +6.5% all left their bands unfilled on a 2-day rally.
  NASDAQ:MNDY's after-print band (82.81-88.28) sat above the reaction (82.2): set post-print bands from the reaction, not before it.
- Bounce tier table shrank from 60 to 28 names in one session: the band-in-reach family (b) is the one a rally removes first.
- Week plays: the best pre-print cell (sold into, previous print sold off, revisions under the priced quintile) still +2.92 hold-through
  (t 4.2). NASDAQ:MNDY post-print cells: B/B +1.01 (t 4.4), reaction Q1 +1.43 (t 3.1), beat sold 5%+ +1.29 (t 2.4).
- Alpha model unchanged: 28d WEAK (OOS IC 0.054, t 1.42, beats its baseline), 7d WEAK, 1d and 56d FAILING.
- Renderer fix: preferred / unit ids with a slash suffix (AMEX:TXCP/PB) were flagged as bare tickers; `symbol_identity._QUALIFIED_TOKEN`
  now reads the suffix as part of the id.

## 2026-11-11 (17:21 UTC intraday scan): lane book - which kinds of trade paid, and when a discount pays

- New suite `tv_scan_cli.py lane-book` (recipe `config/generic_utils/lane_book.json`): 20 lanes plus a base row, each one SQL condition on
  the panel store, measured at 7 / 14 / 28 days (US $2B+, 29 Mar-11 Nov; 28-day labels to 14 Oct; 89 days for lanes that need 3-month
  revisions). Base: 28-day excess +0.6 (the zero line: excess over a median is skewed positive), odds of +10% 18.7%, of -10% 15.7%.
- Non-AI lanes with block t 2+: cheap to peers (forward earnings yield 2+ points over the industry), estimates up, under the 50-day, week up
  +4.8 (t 3.1, +10% 33%, -10% 7.9%); quality washed out (strong, RSI 35 or under) +2.7 (t 3.7, 8.1%); street deep value +4.6 (t 3.7,
  13.6%); quality repairing from depth +4.7 (t 2.2, 11.3%). The first two were positive in every entry month Jun-Oct, including October
  (base -2.4); the depth lanes lost in October (-1.9 / -3.1). Pre-print: low bar +4.0 (positive every month), build-up +2.9 (-10% 8.5%).
- Not edges: estimates up 5%+ with the month down (+0.7, t -0.3), beat-both gap-ups (+1.3, t -0.5), moving without a print (+1.3, second
  half -3.0). Avoid lanes held: any +7% day -0.8 (32% odds of -10%; October entries -18.8 / 64%), cash burner after a big move -2.1
  (40%), big mover the continuation score likes -2.1 (31%), momentum at the high -4.0 (AI -19.1 / 64%). Estimate cuts in a downtrend were
  not a reliable short (+0.8).
- AI cluster: the same quality-from-depth rule had 25.6% odds of -10% in AI vs 11.3% outside; the AI quality dip lane lost 20.9 in
  October entries with 69% odds of -10%. Only cheap-and-turning held inside the cluster (+2.9, t 2.6, -10% odds 20%).
- Premium vs discount has a clock: for strong businesses the cheapest fifth to peers beat the dearest by +5.6 pp over 28 days 8-21 days
  before a print (+10% odds 34% vs 18%), +4.4 at 0-7 days, +2.1 at 22-45 days, -0.8 in the two weeks after the print. With no print near
  the cheap fifth jumped 10% less often (-4.1 points). For weak businesses a discount mainly cut the left tail.
- Industry rotation did not persist: quadrant -> next 28 days Leading 0.0, Improving -0.05, Weakening +0.4, Lagging +0.8 (hit 48-53%).
- Correction: `since_print` is the close vs the last reaction close (%), not days since the print (`dsp`). The 11 Nov mover study's print
  split and its "beat-both gap-up drifted +0.9 to +1.4" rule, the anatomy B letter (`since_print<=10`) and the quiet_accumulation focus
  scan used it as days. Corrected: a +7% day on a print (dsp 0-2) +1.0 over 28 days (-10% odds 20%) vs no print -1.15 (34%); B letter on
  dsp<=10: 5,697 rows (was 27,689), +1.5 at 28 days, t 1.9. The outlook and the board now carry `dsp`.
- NVIDIA's fiscal Q3 print is official for 17 Nov after the close (NVIDIA IR, 28 Oct); the 18 Nov calendar estimate is marked disputed.

## 2026-11-12 (19:05 UTC intraday scan, 71% of the session): a rates day plus the NVIDIA CEO exit; the lane map holds on one more day of labels

- Tape: cap-weighted -0.12% but the median US $2B+ name -0.85%, 28.4% up, up-volume 21.9% (a narrow, rates-driven day). Store step since
  the 11 Nov scan: cap -0.22%, median -0.44%, AI cluster -0.47%, Book -1.2% (-$1,008). The AI cluster sits 11.6% under its high and 5.5%
  over its 5 Nov low (117.76). Sentiment: no measured arrow at 5-21 sessions; the accumulation-cluster pattern is live (after it -0.47 pp
  over 5 sessions, -1.13 pp over 21; 4 episodes).
- OUTSIDE: NVIDIA's CEO resigned (CFO interim; NASDAQ:NVDA opened 151.0, under the old 158.93 stage-C kill, then 164.65); 10-year 5.11%
  (+11 bp); a December hike about fully priced after the hot October CPI; claims 200k; oil up on Iran headlines; Anthropic IPO dates
  confirmed (prices 18 Nov, trades 19 Nov).
- Lane book, labels to 15 Oct (non-AI, 28 days vs base +0.66): cheap and turning +4.65 (t 2.96, +10% 33%, -10% 7.9%; months +11.1 /
  +8.1 / +2.5 / +1.7 / +3.1 Jun-Oct), street deep value +4.52 (t 3.47), washed-out quality +2.57 (t 2.67; every month positive), quality
  from depth +4.55 (t 2.15; October +0.6). AI split: turning up from depth -2.68 with 41.5% odds of -10%; high-continuation chase -10.3
  (55.5%). The edges shrank from June to October in every long lane.
- Today's live cheap-and-turning names outside AI are mostly energy (NYSE:CRGY, NYSE:PARR, NYSE:DK, NYSE:SM, NYSE:INSW), decile 9-10
  with rising estimates and negative store beta (-0.6 to -1.5): the lane and the Book's missing hedge (rates / oil) point the same way.
- Deterioration on the Book: price-only lines kept positive cells (NASDAQ:MU 35-50% no letter +4.86, t 2.91; NYSE:RDDT 50%+ no letter
  +5.05, t 6.18); NASDAQ:FSLR (one letter) -1.17 (t -1.08) is the only negative cell; NASDAQ:GOOG has two letters (one is the
  investment-mark artefact) and sits 12% over its bounce kill.
- Model and lab: alpha 28d WEAK but ahead of its baseline (recent IC +0.093), 7d DEGRADED, 1d / 56d FAILING; p_dvc leads at 7-56 days
  (28d IC +0.122, t_nw 5.8); GMV value lens IC +0.060 (t 2.38), VALUE_TURN t 5.16, momentum and participation negative.
- Play review (11 Nov calls vs the 12 Nov mark, market -0.44%): nothing in the day plan traded into its band on opens and closes;
  day-plan names beat the tape by +1.0 to +2.0 except NASDAQ:DLO (-1.0); NEW (queue) n 13 +0.12 mean / +0.77 median vs PASS -0.52 and
  WAIT -1.0.
- AI trigger 1 (the 11 Nov follow-through day) did not count: the store's volume pace was 0.79 vs 0.96. 1 of 4 triggers on 12 Nov.

## 2026-11-13 (16:43 UTC intraday scan, 34% of the session): beat-and-raise sold in AI hardware; the rest of the tape held

- Tape: cap-weighted -0.72% at the scan but the median name +0.06% and 52% up (up-volume 36%): the selling sat in the AI cluster
  (-2.0% on the step, 13.5% under its high, still over its 5 Nov low 117.8 at 121.4). NASDAQ:AMD -9.7% after +18.9% in five
  sessions: the AI high-continuation chase lane (-10.33 over 28 days, 55% odds of -10%) unwound on schedule.
- Last night's prints: NASDAQ:CSCO and NASDAQ:AMAT beat on both lines, raised / guided above and were sold 5%+ vs the market. Both
  sit in three measured post-print cells that point up (beat on both lines +1.00 over 28 days, t 4.39; reaction in the bottom
  fifth +1.45, t 3.19; beat sold 5%+ +1.32, t 2.47). NYSE:NU +11.2% and NASDAQ:LFTO +26.3% sit in the weaker beat-bought cell
  (+0.78, t 1.73). NASDAQ:DLO opened inside its post-print band and closed the scan over it (revenue actual not posted, mix unused).
- Lane book on one more day of labels (to 16 Oct): non-AI cheap and turning +4.62 (t 3.00, odds of -10% 7.7%), street deep value
  +4.42 (t 3.23), quality from depth +4.45 (t 2.14), washed-out quality +2.49 (t 2.34); the AI split holds only cheap and turning
  (+2.92, t 2.72). When-grid: strong names' cheapest fifth beat the dearest by +5.31 pp 8-21 days before a print.
- Pre-print cells for W1: NASDAQ:PDD is the only decile-10 name in the best cell ('sold into & previous print down' +2.76, t 4.11)
  with a low beat bar; its report date is not confirmed by the company (OUTSIDE), so the event ticket is Grade Low.
- Play review (12 Nov calls vs the 13 Nov scan, market median +0.06%): nothing on the day plan filled on opens and closes;
  NASDAQ:CSCO went through its old post-print band on the reaction day (-5.4%), NASDAQ:MU closed inside yesterday's band.
- OUTSIDE: 10-year 5.16% (highest since October), VIX over 20, October PPI +0.3% m/m (0.4% expected). AI triggers still 1 of 4.

## 2026-11-16 (15:47 UTC open-session scan, 20% of the session): risk-off into NVIDIA and the Anthropic pricing

- Tape: cap-weighted -1.02%, 37% of names up, up-volume 22%; two live patterns (distribution cluster; risk-off rotation, 5s -1.02 /
  21s -2.14 pp after it on 5 episodes). The AI cluster index 118.9 sits 1.0% over its 5 Nov low (117.8); semiconductors -9.2% and
  computer hardware -13.1% over five sessions. Resting limits worked: NYSE:CRGY (11.76) and NYSE:GAP (20.76) traded inside their
  13 Nov bands; NASDAQ:ADBE (+1.8%) and the NOVO add ran away above theirs.
- NVIDIA into its 17 Nov print: pointers 0 up / 0 down on the reaction, 7 up / 1 down on the 7-day hold and 5 up / 0 down on the
  28-day hold (4 families); set-up 'sold into & previous print up' night range q10 -10.1% / q90 +9.7%. Post-reaction cells for that
  set-up: sold 5%+ +2.99 over 28 days (t 2.64), inside the band +1.15 (t 1.88), bought 5%+ +1.38 (t 1.05); after-hours reads of
  +2.3% or more gave back 1.34 by the next close (t -1.85).
- Hot-listing analogs in the store (two names, not a cell): NASDAQ:SPCX (first scan 15 Jun) +6.5% the next session, then -17.6%
  after 5 sessions, -27.6% after 20, -20.9% after 60; NASDAQ:CBRS (15 May) -13.6% the next session, -23.8% after 5, -26.1% after 60.
- OUTSIDE: VIX 21.4, 10-year 5.12%, WTI -2% (IEA surplus); Trump backed Huang's return; Anthropic books reported 6-7x covered.

## 2026-11-17 (16:46 UTC open-session scan, 35% of the session): AI cluster at a new low on NVIDIA day; software crash

- Tape: cap-weighted -1.14%, 20% of names up, up-volume 21%; the cap index (-6.85%) and the AI cluster (-17.1% under its high, under
  the 5 Nov low of -16.2%) both at their drawdown lows. Live patterns: distribution cluster (5s -0.66 / 21s -1.36 pp after it, 7
  episodes) and risk-off rotation (5s -0.99 / 21s -2.66 pp, 5 episodes). Packaged software -4.12% (z -2.49) and IT services -3.8%
  (z -2.21); after an industry crash step the industry beat the median by +1.07 pp over 5 sessions (hit 59%, n 128) and -0.18 over 20.
- Pre-print cells (signal lab re-run): 'sold into & previous print down' +2.65 hold-through over 28 days (t 4.09) is this week's best
  cell; NASDAQ:INTU (decile 10, peer gap +50) and NASDAQ:ZM (decile 10) sit in it after the software sell-off; NYSE:TJX sits in it
  but at peer gap -45 / decile 6. NVIDIA's set-up x reaction cells unchanged: sold 5%+ +2.94 (t 2.61), inside +1.11 (t 1.84),
  bought 5%+ +1.38 (t 1.05); after-hours reads of +2.3% or more -3.93 over 28 days (t -1.98).
- Lane book (labels to 20 Oct): non-AI cheap and turning +4.61 (t 3.11), street deep value +4.17 (t 2.71), quality from depth +4.23
  (t 2.05); AI split: cheap and turning +2.90 (t 2.75), quality dips -1.08 (odds of -10% 31%), quality repairing and turning -2.54
  (odds of -10% 41%).
- Book: the operator added $5,000 to NASDAQ:MU (average 919) and started NASDAQ:NVDA ($4,000 at 155) with the AI gate at 0 of 4: the
  AI cluster is 28.3% of NAV (cap 25%), Book beta 117% of NAV (a -5% market about -$8,070). Monday's resting orders traded on two red
  days (NYSE:CRGY, NYSE:GAP Monday; NASDAQ:ADBE and the NOVO add today); NASDAQ:DLO went through its kill before a close in its band.
- OUTSIDE: VIX 26.2, 10-year 5.10%; Musalem wants 100-150 bp more of hikes by spring; October retail sales +0.2% (control +0.5%),
  industrial production -0.4%, NAHB 25; Commerce licenses for advanced AI chips to Southeast Asian data centers (filed 16 Nov).

## 2026-11-17 (18:55 UTC late-session scan, 68% of the session): selling built through the day; rotation to energy, shipping, insurers

- Tape: cap-weighted -1.00% (from -1.14% at 16:46), median -0.81%, 24% of names up, volume pace 0.72; cap index -6.72% under its
  store high, median name -5.74%, AI cluster -16.91%, the Book -21.24% (all at their store lows except the median name's -8.39%).
  Same two live patterns (distribution cluster, risk-off rotation). Defensive-over-beta 10-session spread at the 100th percentile;
  10-session advance share 44% (2nd percentile), up-volume 43% (3rd); no washed-out or thrust day.
- Industry map (lane book, 85 groups, $93T): Lagging $29.1T (semiconductors, packaged software, major banks), Weakening $26.8T,
  Leading $21.9T (insurance, utilities, specialty stores), Improving $15.2T. Quadrant record over the next 28 days: Lagging +0.60,
  Weakening +0.34, Leading +0.03, Improving -0.05 (leaders did not carry). Week leaders energy and shipping (+3 to +5%), laggards
  precious metals -9.3%, metals -8.5%, airlines, homebuilders.
- Alpha model month_ind (28d WEAK, beats baselines): favoured precious metals +2.53, marine shipping +2.30, refiners +2.28,
  integrated oil +2.20, P&C insurance +2.13; disfavoured entertainment, biotech, gas distributors, electric utilities (bond proxies).
- Signal lab factor tape, 7-day IC this month: size, 12-1 momentum, ROE, revenue revisions paid; 1-week return, days since print and
  distance over the 20-day lost (-0.12 to -0.15): short-term reversal, so red-day bands over green-day chases.
- Book: holdings as listed by the operator (no Monday order filled; NASDAQ:BIDU still held); AI cluster 28.4% of NAV, beta 117%
  (down-beta 122%); a -5% market about -$8,114.
- OUTSIDE: S&P 500 -1.2% (about 6% under its 6 Oct record), Nasdaq -1.2% (about 12% under); VIX 25.6; 10-year 5.12%, 2-year
  4.81%; December hike 95% priced; import prices +1.1% vs 0.7%; dollar index 103.7 (19-month high); gold lowest since Sep 2025;
  tech at 17.2x forward earnings vs staples 24.2x; NVIDIA options about +/-7.8%.

## 2026-11-18 (13:48 UTC premarket scan; the file carries the 17 Nov close): breadth at the store's low, NVIDIA beat, reversal factor live

- Tape (US $2B+): 17 Nov closed cap-weighted -1.02%, median -1.28%, 19% of names up (2nd percentile); 10-session advance share 38.7% and up-volume 38.5% are the lowest in the store; cap index -6.75% under its store high (its low); 5 sessions -4.01%, 21 sessions -4.81% (1st percentile). Distribution cluster and risk-off rotation live; no washed-out or thrust day. No family arrow.
- Factor month (7-day IC): return on equity and size +0.075, one-month target revisions +0.057, 12-1 momentum +0.053; last week's return -0.141, days since print -0.133, beta -0.117, volatility -0.093. Quality and low beta pay; the short-term reversal is the strongest read.
- Lanes (non-AI, 28 days): quality repair and turning +6.55 (t 1.79), cheap and turning +4.57 (t 3.11), quality from depth +4.14 (t 2.01), street deep value +4.08 (t 2.60); AI quality dips -1.31 (32% odds of -10%).
- Print cells: beat / beat drift +0.97 over 28 days (t 4.35, n 3759); after-hours read Q5 (+2.3% or more, AMC) gave back 1.34 by the next close and drifted -3.93 (t -1.98): the cell that frames NASDAQ:NVDA's +3% premarket after its beat.
- Alpha model: 28d WEAK (IC 0.049, beats baselines), 7d WEAK, 1d DEGRADED, 56d FAILING. Month-ahead industries: refiners +2.90, integrated oil +2.72, property and casualty insurance +2.65, marine shipping +2.57; against gas distributors -2.44, biotech -2.40, electric utilities -2.39.

## 2026-11-25 (13:11 ET scan): what beats cash - quality-value lanes by depth, and the long-short pair

- Three scores carried the store's forward returns (signal lab): p_dvc (56d IC 0.165, STRONG), p_recov (0.127, CONSISTENT), fcf_yield (0.133); street upside pt_up had none (IC 0.014, t_indep 0.28). Scans `metric_lab`, `metric_lab_months`, `qv_live`, `metric_ranks` (judgment scans, 25 Nov).
- Per 28 days raw, US $2B+, Jun-Oct 2026 (cash 4.75% a year = 0.36%): top quintile on 2+ of the three and 30%+ under the 52-week high +3.42% (name-weighted +4.24%, 62% beat the median; 56 days +5.26%, 23% odds of +20%, 10% of -20%); the same quality under 15% from the high -0.35% (below cash); bottom quintile on all three -4.04% (56 days -7.72%, 29% odds of -20%).
- By market direction: when the median name's next 28 days fell, the deep lane lost 1.25% and the bottom-3 lane fell 5.78%; long deep / short bottom-3 made +7.46 pp per 28 days on average, positive in every month (Jun +16.9, Jul +9.8, Aug +2.6, Sep +6.3, Oct +8.4) and +4.53 pp in down months.
- Today the deep lane is mostly gold and silver miners (16 names; OUTSIDE: gold fell as rate-cut bets faded), memory and AI semis (NASDAQ:SNDK, NASDAQ:SKHY, NASDAQ:MU lead all three scores), Brazil / oil (NYSE:PBR) and lithium (NYSE:SQM). Street upside ranks decile-1 names first (NASDAQ:NBIS, NASDAQ:CRWV, NASDAQ:ASTS).
- Caveat: in-sample (the three scores were picked from the signal-lab table), about 5 independent 28-day periods, the scores start in June. Re-test on the December store before a second round.

## 2026-11-26 (Thanksgiving, 12:43 UTC scan): does the quality-value lens travel, and were crash days bought abroad?

- Source: 117 all-fields day files (3 Jun - 26 Nov 2026, every market, primary listings, $5B+, local currency); scans `global_qv_lab`, `global_drop_lab`, `global_tape`, `global_live` / `global_levels` (judgment scans, 26 Nov). The panel store is US-only, so the lens uses fields every market reports: FCF yield, earnings yield (100 / P/E) and ROE, quintiles per day inside US / Europe / Asia.
- The proxy reproduces the US store result: top quintile on 2+ and 30%+ under the high +5.72% per 28 days (66.5% beat the median, 11.9% odds of +20% vs 2.0% of -20%). Europe: top on all three +4.02% (63% hit), deep +3.69%, all names +0.89%. It failed in Korea (deep -7.45%, Korea's $5B+ median -4.7% per 28 days: the memory unwind) and Japan (deep -3.61%). The bottom lane fell in Asia (-4.27%, China/HK -4.77%) and the US (-2.31%).
- Crash days (cap-weighted region basket, -3% or worse): Korea 32 events since June: next session +0.33% (59% up), 7 days +1.39% (52%), 28 days -3.21% (46%); Korea's +1.5% days were followed by -9.04% over 28 days. Taiwan 14 events: +3.31% in 7 days (75%), +4.89% in 28 (71%). Japan 6 events: +2.66% / +2.44%. Single $5B+ names after a -8% day: a one-week bounce in Korea, Japan and the US (+2.0% to +2.4%), then a lag over 28 days (US -4.96 pp vs the median); Taiwan's kept going (+3.79 pp).
- Use: no Korea line after its 25 Nov -6.2% day (memory is already the Book's largest risk through NASDAQ:MU); the Taiwan leg is NYSE:TSM on its band, funded by the NASDAQ:MU third; Europe's lane is a watch list for red days (OMXCOP:NOVO_B held; OMXHEX:NESTE and XETR:MBG are cyclicals at peak profit).
- Caveat: in-sample, one regime (an AI / memory unwind), local-currency returns (no FX), crash-day counts small outside Korea. Re-test after December.

## 2026-11-27 (US half day, 13:22 UTC scan): the AI trade from a 20% drawdown, thrust days and rebounds

Source: PACK/analysis_scans ai_thrust_cells, ai_rebound_cells, ai_giveback_cells, ai_capitulation_days and cycle_scenarios on briefing_pack_20261127_1328_utc_693d4b8c (panel store 2026-03-29..2026-11-27, US $2B+; AI = the build-out industries plus the AI ticker list).
- The US AI cluster sat 20.1% under its high at the 25 Nov close (deepest -23.0% on 20 Nov). Friday 27 Nov premarket: AI hardware +3% to +10% on 0.1-5.6% of a day's volume, after Asia's AI hardware rose +4% (Korea) to +11% (China).
- Thrust days (the cluster up about 6% in a day; 3 episodes): week one gave back (all AI names -0.8% over 7 days; names 30%+ under the high -1.7%; the day's leaders -1.6%), then 28 days paid: 30%+ under the high +4.16 pp over the median name (63.6% beat it, 8.5% fell 10%+), the day's leaders +3.49 pp, strong fundamentals +2.2 pp; weak-fundamental laggards -3.65 pp (17.9% beat). Names within 10% of the high -2.89 pp.
- Rebound days by depth: inside a 15-20% drawdown (n 6, all November) the cluster was -0.55% five sessions and -5.92% ten sessions later (two thirds fell 5%+ within five sessions); near the high (0-5%, n 82) +0.86% / +1.56%. The 20 Nov capitulation (-6.1%, 23% under the high) was followed by +8.1% the next session and +4.0% after five.
- Single-name big days: an AI big day followed by a 5%+ giveback lagged by -5.46 pp over 28 days (51.5% fell 10%+); held or added the next day with mid fundamentals +1.07 pp over 7 days.
- Cycle scenarios split the chain: NASDAQ:MU (drop_in_k0 131%), NASDAQ:SNDK (147%) and NASDAQ:SMCI (128%) are priced for a bust; NASDAQ:NVDA needs a 35x exit P/E if EPS halved, NASDAQ:AVGO 63x, NYSE:VRT 59x, NYSE:ANET 94x, NASDAQ:ALAB 112x, NASDAQ:AMD 128x (priced for the boom).
- Use: buy the giveback inside bands, not the thrust-day gap (half at the close only where the band is far); one name per layer (foundry, then compute, then semicap); kill on a close; pass names priced for perfection; size through the AI cluster cap.
- Caveat: three thrust episodes and one drawdown episode, in-sample; the deep-depth rebound cells are this November alone. Re-test after the 9 Dec FOMC and the December prints.

## 2026-11-28 (weekend, Friday 27 Nov closes): liquidity sets the size of a print gap, the bar sets its direction; the paying lanes paid outside AI only

Source: briefing_pack_20261128_2025_utc_dfd1629f (panel store 2026-03-29..2026-11-28, 164 files; 6,679 lab prints to 2026-11-25). New store feature `turnover` (30-day average dollar volume as % of market cap per day); print_night Liquidity pointers (turnover, dollar_vol, vol_trend); beat-bar variant `config/generic_utils/beat_bar_liquidity.json` (cell = terciles of 3-month EPS estimate change x 3-month return x turnover); lane_book lanes split ai / other; rotation_pairs.
- Turnover sets the size of the reaction, not its direction: the least-traded fifth (under 0.6% a day) moved 10 pp or more vs the market on 5% of prints up and 5% down, the most-traded fifth (1.8% or more) on 16% up and 14% down (both directions t 7 to 9, halves agree); tail balance about 0. Log dollar volume barely moved the tails. Thin names drift, they do not gap.
- What a beat paid: lowest dollar-volume fifth +2.2 pp on the reaction vs +0.6 for the most liquid (t 3.3), but its misses kept falling (7-day -3.1, 28-day -3.3).
- Grid cells (n 64-232 each): estimates cut + tape down + turnover top tercile (E1 R1 L3, n 194) paid +4.64 on a beat and -1.30 on a miss (all prints +2.19, one beat in ten +15.1, 28-day hold +4.31; t 4.1, halves +4.66 / +3.50); the same set-up at thin turnover (E1 R1 L1) paid +0.50 on a beat but drifted +5.06 over 28 days. Mirror cells: estimates raised + tape up + heavy turnover (E3 R3 L3) +0.27 on a beat, -8.44 on a miss (miss q10 -22.4), 28-day -1.86; E3 R3 L2 all prints -1.43, 28-day -2.88 (halves -0.16 / -2.59).
- Lanes over 28 days, outside AI vs inside (lane book cluster): base +0.60 vs -0.75 (odds of -10% 15.0% vs 25.5%); discount_turn +3.91 (t 2.4, hit 62%) vs +1.21; quality_repair +3.64 vs -1.60; quality_repair_turn +5.94 vs -3.85; street_deep_value +3.58 (t 2.5) vs -1.76; low_bar_pre_print +2.97 vs -4.51; ai_quality_dip -2.50 (odds of -10% 35.8%).
- Residual correlation with the AI cluster (market move removed): staples -0.84, insurance -0.84, health -0.80, utilities -0.66, energy -0.50, telecom -0.14, software -0.07, industrials +0.18.
- Use: a pre-print gap ticket needs the bar for direction and turnover for size; buy the low bar with heavy turnover, short or avoid the high bar with heavy turnover, treat thin low-bar names as 28-day drift. New money goes outside AI into lanes that paid outside it; the AI sleeve stays capped and staged (page upside-ex-ai-20261128).
- Caveat: in-sample and one regime (the Oct-Nov AI drawdown); prints cluster by date and industry, so print t-stats are optimistic; most lane t-stats are under 2.5. Re-test after the December prints and the 9 Dec FOMC.

## 2026-11-30 (Monday, focused scan 10:03 UTC: Asia closed, Europe live, US premarket): the AI dip pays only in an AI uptrend, and the store cannot price a turn from today's depth

- Store 29 Mar - 30 Nov (165 files; 28-day labels to 2 Nov). Pack `briefing_pack_20261130_1115_utc_5ad71ec4`; scans in `PACK/analysis_scans` (ai_dip_regime on the panel store, global_ai_tape on the day file, ai_universe, upside_map).
- AI build-out cluster: -23.0% under the store high at the 20 Nov close, +8.1% on 23 Nov, now -18.2% (+6.3% off the low), 9.6% under its 50-day; 32% of AI build-out names over their 50-day vs 58% of the rest. The store holds no earlier thrust from a deep drawdown (the only +4% cluster days: 30 Mar from the high, 14 Sep at -0.9%).
- The ai_quality_dip lane (AI cluster, FCF margin 10%+, estimates not cut, net debt under 2x, 20%+ under the high) by month of entry, 28-day excess vs the median name: Jun -3.7, Jul -0.7, Aug +4.0, Sep +6.3, Oct -16.2 (odds of -10% 66%), Nov -7.8. quality_repair and street_deep_value inside AI follow the same path (Sep +7 to +8, Oct -15). Outside AI the same lanes stayed positive or flat through October.
- Cut by the cluster's regime on the day bought (cluster vs its 21-step average, its 10-step move, its depth under the high): no bucket is positive (all -0.9 to -7.9 pp; after a +5% 10-step cluster move -7.9, hit 30%). No labelled day sits 15%+ under the high, so a turn from here has no in-store precedent: trade it as a staged option on dated gates, not as a measured edge.
- Rotation pairs: hyperscalers vs chips at the 94th percentile; past top-tail extremes saw hyperscalers lag chips by 2.0 pp over 5 sessions (80% reversal, about 4 independent episodes); memory basket -52% from its high, chips -33.6%.
- Live read (OUTSIDE plus the scan): Seoul +6.2% on an expanded stabilization fund, SK Hynix +11.4%, Kioxia +12.4%, TSMC +4.6%; EU chip equipment +2.4 to +3.5% on light volume; US premarket AI build-out median +2.0% (memory +4.4, foundry +3.7, semicap +2.7) vs +0.2% for everything else.
- Alpha model 28-day state WEAK (OOS IC 0.046, t 1.4); its top decile leans on fcf_yield / fcf_margin / ey_fwd and p_dvc, which puts memory (MU, SNDK, SKHY, WDC) and TSM / NVDA at the top: read as a reading order, not a size.
- Use: a rebound is bought by swapping inside the 25% AI cap (MU trim into TSM, NVDA after its 4 Dec 10-Q, semicap only after the cluster reclaims its 50-day), one tranche per clean gate (1-4 Dec, 9-10 Dec, 17 Dec); a new cluster low under -23% cancels staged AI orders (page ai-rebound-suite-20261130).
- Caveat: one cycle of AI up / down in the store; the monthly lane cells hold a few hundred name-days each and overlap within the month. Re-run ai_dip_regime once November entries carry 28-day labels (late December).

## 2026-11-30 (afternoon): ticket odds - no AI long beats cash in any AI frame; resting band limits lost to the mark

`tv_scan_cli.py ticket-odds` (new, generic_utils/ticket_odds.py) on 197 tickets from the 30 Nov suite (levels from name-levels, marks = premarket), 139,692 analog starts, levels in volatility units, closes only, complete windows (starts 14 Apr - 5 Nov).

- AI-cluster longs at the mark to the 50-day, against their bounce kill: EV over cash negative in every AI frame, including the 14 Apr - 30 Sep uptrend (MU -$52, TSM -$13, NVDA -$65 per $2.5k over 28 days) and deeply negative from 1 Oct (-$230 to -$540). Positive only on the all-names frame (MU +$125, NVDA +$116). Break-even confidence in "AI trades like every other name": SNDK 66%, CRDO 69%, MU 75%, NVDA 76%, TSM 90%. Semicap (AMAT / LRCX, read as AI) the same.
- AI shorts (NBIS, CLS, SMCI, ORCL at the mark, cover at the band low) were positive in every AI frame, uptrend included; DLR short negative in every frame.
- Non-AI longs at the mark beat cash in the same-vol, recent and uptrend frames (RDDT, OSCR, ALNY, MNDY, PBR, EXPE: +$20-32 per $2.5k), mostly negative from October; GS was the only long positive in every frame (+$6-13).
- Resting limits at the bounce-band top had lower EV than the mark leg on almost every name (they fill on the paths that keep falling and miss the runs: p_run 5-55%). Closes only, so intraday fills are not seen and the band reads low; the gap is still wide. This qualifies the 25 Nov chase study (10 sessions, same returns): at 28 days the mark won.
- Caveat: young, mostly rising store; overlapping starts; the 20 Nov low is not in any complete window yet. Re-run after the 1-4 Dec and 9-10 Dec gates.

## 2026-11-30 (US open re-measure): a rally does not improve the AI long tickets; refiners positive in every frame

Ticket odds re-run at the 16:40 UTC marks (283 tickets: the suite, 30 lane-scan candidates, NASDAQ:MU and NASDAQ:NBIS also on their published levels), same store and windows as the entry above.

- Correction to the entry above: in the uptrend frame (starts to 30 Sep) seven large AI caps at the mark do beat cash, by $3-16 per $2.5k (NASDAQ:MSFT, NASDAQ:GOOG, NASDAQ:META, NASDAQ:AVGO, NYSE:GDDY, NYSE:COHR, NYSE:ST). None of the 38 AI longs beats cash in the same-vol, recent or Oct-Nov frame.
- A +4% to +9% AI day raised the marks against unchanged kills, so every AI long ticket read worse (NASDAQ:MU at the mark -$73 per $2.5k, Oct-Nov -$272); NASDAQ:NBIS short on its published cover / stop read better at the higher entry (+$44 same-vol, +$118 Oct-Nov).
- Positive in every frame, Oct-Nov and 'all' included: NYSE:DINO, NYSE:PARR, NYSE:JEF, NYSE:BWA, NYSE:GS (+$1 to +$26 per $2.5k). Small edges; they work as a park, not alpha.
- Lane scan (lane_book names, discount_turn / quality_repair_turn / low_bar_pre_print, US $3B+, no avoid lane): 104 live; NYSE:HUBS (+$27 / +$27 / +$36, Oct-Nov -$24) the best new one with low kill odds (13%).
- The day was narrow_up (39% of names up on +0.87%): the pattern's record is -0.59 pp over 5 sessions and -1.13 pp over 21 vs all days (7 episodes).

## 2026-11-30 (evening): stretched alone is not a short; stretched with estimate cuts is

`stretch_lab` (panel store features x labels, US $3B+, 142 start days; recorded scan in the 30 Nov judgment). S = RSI >= 70 or 20%+ over the 50-day.

- Stretched alone: +0.58% raw / +0.43 pp excess over 28 days, 20.4% odds of +10%: no short edge.
- Stretched + 3-month EPS revision negative: -2.20% / 28 days and -5.69% / 56 days (excess -1.29 / -2.97 pp), 9.5% odds of +10% in 28 days; down in both halves (to Sep -2.50, from Oct -1.18). Adding "above the street" (S+A+E, n 515): -2.29% / -5.05%, 7.2% odds of +10%.
- Stretched + cash burn: flat over 28 days, -5.25% over 56. Stretched + a 40%+ 3-month run + (A, E or C): -0.61% / -2.54%, but +0.27 to Sep and -11.29 from Oct: a regime cell.
- Stretched with estimates rising and under the street kept going (+1.05% / 28 days, +2.52% / 56): never short those.
- Ticket geometry (cover at the 20- / 50-day, stop = mark + 2.5 ATR) lost to cash for every stretched name: the analog paths do not know the setup, so these shorts need the cell's own record, a +10% stop and a 56-day horizon.
- Quality rerun (27 Nov metric lab replayed): top on 2+ of the three quality-value reads and 30%+ under the high: +4.12% raw / +4.36 pp over 28 days, hit 62%, 23% odds of +20% over 56 days; bottom on 3 of 3: -4.16% / 28 days, -7.98% / 56. Today's deep long lane is about one in six miners.

## 2026-11-30 (late): the +10% swings came from beaten-down names outside AI; waiting at support cost

`swing_lab` and `swing_names` (panel store closes, US $3B+, starts 29 Mar - 2 Nov with 28 days after them; recorded scans in the 30 Nov judgment). Ticket = +10% target against a -7% stop on closes within 28 days (else the 28-day end); cash is +0.36% per 28 days.

- Oct-Nov, outside AI: under the 50- and 200-day +3.32% per ticket (target first 44.5%, stop first 25.5%), RSI under 35 +3.13%, at the 50-day +2.09%; dips in uptrends +0.19%, the clean trend (over 20 / 50 / 200, RSI under 70) +0.93%, stretched -0.21%. To Sep the same beaten-down state made +1.16% and washout weeks +1.55%.
- Volatility decides the stop: beaten-down names with ATR 4%+ made -0.04% in Oct-Nov (stop first 55.8%); under 2.5% +4.79%, 2.5-4% +3.31%. A -7% stop sits inside one day's range on the 8-14% ATR AI names.
- AI cluster: every long state lost in Oct-Nov (best: at the 50-day -0.51%); before October its oversold dips made +2.28% and stretched AI +1.12%. Shorting stretched AI with rising estimates made +6.82% per -10% / +7% ticket in Oct-Nov: the unwind trade.
- Stretched + estimates cut as a -10% / +7% short ticket: +0.95% overall, -0.77% in Oct-Nov: the S+E edge is the 56-day drift, so the stop must be wider than +7%.
- Ticket odds on the 131-name focus set (18:46 UTC marks): the +10% / -7% ticket resting at the nearest support lost to the same ticket at the mark on 86 of 87 names in the same-vol frame (median outside AI +$8 at the mark vs -$30 resting per $2.5k; fill odds about 62%, median missed win $89 when the level never filled). Every chip, data-center and hyperscaler ticket is negative in the same-vol frame; NASDAQ:MSFT (84%), NASDAQ:GOOG / NASDAQ:META (90%), NASDAQ:AVGO (96%) and NYSE:ANET (99%) beat cash only if the pre-October regime returns; NASDAQ:NVDA, NYSE:TSM and the semicap lose even then.

## 2026-12-02 (post-close): value calls the month, not the print night; the week-after revisions and the session decide

`print_value_lab` and `gap_fade_lab` (panel store prints x features x labels, US $2B+, 5,340 prints 30 Mar - 2 Dec; recorded scans in the 2 Dec judgment). Prompted by NYSE:CRM -8.5% after hours on a double beat with a soft Q4 guide and NYSE:SNOW +8.7% on an EPS miss with 45% product growth.

- Cheapness to the industry (ey_fwd_ri quintile) does not sort the reaction: 0.0 / 0.0 / +0.4 / +0.1 / +0.5% (t under 2). It sorts the month after: cheapest fifth +1.76 pp over 28 days (t 3.97), +2.9 over 56. Sales-yield and growth quintiles and the coming quarter's step are flat on the night too.
- What sorts the night: the mix (B/B +1.37%, M/M -2.97%) and the street's next-FY revisions in the week after the print (raised +1.68%, t 9.5; cut -2.03%, t -8.9).
- After a -7% gap: 28-day excess about +2.4 pp whether estimates were raised or cut, but regaining the pre-print close within 56 days was 49% when raised and 30% when cut (28% for an EPS beat sold on the outlook). Cheap names bounced less than not-cheap ones (+1.63 vs +2.82).
- Software inverts value after prints: the most expensive fifth drifted +5.17 pp over 28 days (t 3.4) vs the cheapest +3.57; fast growers after a +7% gap +2.74 (t 2.0).
- Session edges: cheap names opening 10%+ down closed +1.77% over the open (hit 60%, t 2.3, n 111; flat since October), expensive ones -1.13% (t -2.3). Top-quintile after-hours pops closed -1.85% under the after-hours price (t -2.3, week plays ah_q); +6-10% pops -4.8% (n 17). Deep after-hours drops did not recover by the close.
- CRM's set-up (ran into, previous print up | sold 5%+) drifted +0.40 pp (t 0.43, n 189): the kill fires as written.

## 2026-12-03 (premarket): news gap-ups of +8% fade in the session; not-cheap gap-downs keep losing over the month

`news_gap_lab` and `print_session_odds` (panel store features x labels, US $2B+ non-print gaps: no print in the last 3 sessions; signal-lab print events for the print rows; SQL in `logs/canvases/20261203/premarket/sql`, page `logs/canvases/20261203/1154_ide/premarket-20261203.html`). Prompted by the post-quantum encryption call (cyber +7-11% premarket, bitcoin -10% with MSTR / COIN / HOOD -9 to -15%) on the morning NYSE:CRM opened about -10% under its kill.

- Non-print gap-ups of +8% or more closed -0.63% under the open (37% up, t -3.2, 920 gaps); since 1 Oct -1.55% (26% up, t -8.1, 449 gaps on 34 days) and the next session -2.6 pp more. +5-8% gaps are flat in-session. Software is the exception: its +5-8% and +8% cells are flat in-session and +1.3 to +1.9 pp at 28 days (t under 1.2), so there is no edge in chasing either way.
- Non-print gap-downs of -8% or more bounced +0.73% in-session (58% up, t 1.9) but lost 4.2 pp over 28 days (t -3.4); not-cheap names (ey Q1-3) -6.9 (t -3.95), cheap names flat (-0.07). A dip in a not-cheap name hit by news is not a buy, and a short in one is not covered on the first bounce.
- Print gap-downs of -8 to -12% (all industries) closed +0.29% over the open (median -0.14; 45% at least +1%); software +1.22% (median +1.12; 52% at least +1%, 45% at least +2%; n 60). Selling a held software line into the opening print gives up about a point on average: decide at the close.
- After-hours pops of +6-10% closed 1.7% under the after-hours price on average (median -0.06; 41% at least 1.5% under, 33% at least 4% under; n 27); +10% or more -2.8% (n 30). The post-print entry band below the pop fills often enough to wait for it.
- Overlapping days are not independent; the since-October rows are one regime (the November drawdown sits inside the 28-day labels).

## 2026-12-03 (premarket, later): a theme's second leg is where gappers give back; the cheap laggards hold up

`theme_gap_lab` (panel store, US $2B+, 30 Mar - 2 Dec: industry days with 4+ names, or 3+ and a quarter of the industry, gapping +4% without a print; 81 dates, 376 industry themes; SQL in `logs/canvases/20261203/premarket/sql`, page `logs/canvases/20261203/1347_ide/post-quantum-20261203.html`). Prompted by the post-quantum theme: leg 1 on 30 Nov (cyber platforms +8% median), a 2% give-back, leg 2 on 3 Dec (+7%); NYSE:NET, NASDAQ:PANW, NASDAQ:ZS, NASDAQ:CRWD +21-25% since 27 Nov and over their street targets.

- First theme day gappers kept going: +1.93 pp over 7 days, +2.31 over 28 (51% beat the median; 22% down 10%+ at 28 days).
- Second-leg gappers (a theme day in the same industry within 14 days) lost: x1 -1.42, x7 -2.02, x28 -7.61 pp (t -11.6 on 1,003 names, 64 dates; 29% beat the median); 47% down 10%+ at 28 days and 35% down 20%+ at 56 (base: 16% and 9%). Rich second-leg gappers (sales yield Q1-2) about the same (-7.6, 48% / 31%).
- Same-industry laggards (gap under 1%) beat gappers: +0.46 pp at 28 days overall, software +1.15 (t 3.0, 52%), cheaper laggards +0.82 (t 2.4); the richest-fifth laggards lost (-4.8).
- The theme day itself is flat in-session (oc -0.21, 44% up); gaps of 8%+ -0.86 (31% up).
- Reading: buy a cheap laggard or a quality gapper after the give-back, not a second-leg leader at the open; the correction odds on rich second-leg leaders are about 3-4x the base. One regime; overlapping windows make the t-values optimistic; the since-October 56-day rows are thin (n 19).

## 2026-12-03 (full Daily, 10:51 ET scan): a second leg that extends after the open is worse, chip comebacks give back first, and the ticket odds favour shorts since October

Panel store, US $2B+, 29 Mar - 3 Dec (168 files); SQL in `logs/canvases/20261203/1620_full/sql`, pages in `logs/canvases/20261203/1620_full`.

- Theme gappers split by the session after the open (oc = open to close): second leg that extended (oc >= 2) -4.20 pp at 7 days and -9.25 at 28 (t -7.8, 297 rows on 55 dates, hit 29%; 49% down 10%+ at 28 days, 38% down 20%+ at 56); second leg that faded under the open -7.22. First theme day that extended: +2.28 at 28 days. So the extension does not rescue a second leg. On 3 Dec cyber platforms went +7.3% premarket to +13.3% at 10:51 ET and quantum +5.8% to +14.8%.
- Industry comeback days (median name +8%+ on the week while the month is flat or down; 88 industry-days on 41 dates): -3.02 pp at 28 days (t -6.9), +7.67 at 56. Chip industries (27 industry-days on 11 dates, about four clusters: Apr, Aug, Sep-Oct, Nov): -6.87 pp at 28 days (raw -9.2%, 51% down 10%+), +12.5 at 56 (raw +6.0%). Under the 200-day +1.38 / +14.2; over it -5.80 (t -11.9) / +4.1; richer than the industry -5.74 vs cheaper -0.63 at 28 days; estimates cut over 3 months +0.89 vs raised -1.26. 3 Dec was the largest chip comeback in the store (Semiconductors median week +24.5%).
- Ticket odds on the day (focus book, $ over the 4.75% cash rate per ticket): every chip band-to-T1 ticket lost to cash at 28 and 56 days (NASDAQ:NVDA -254 per $5k, win 8%; NASDAQ:CRDO -210; NYSE:TSM -164); short tickets paid in the post-1 Oct frame (NASDAQ:RIOT +158, NASDAQ:QBTS +96, NYSE:NET +54, NASDAQ:PANW +54 per $2.5k) and not over the full sample (-23 to +11). Short lab: software names stretched or at the high, rich to peers and above the street: -11.95% raw at 28 days since 1 Oct, +1.30 before.
- Play review of 2 Dec: the cyber names on the short watch list rose +5.06% vs the tape (NASDAQ:ZS +14, NYSE:NET +13): the short side was a day early; the queue's NEW names mostly fell (-1 to -5%), NASDAQ:ALNY (+7.7) the exception.
- Reading: buy chip names in the under-200 / cheap cell on the give-back, not on the comeback week; short theme second legs only with a stop, sized for squeezes, and know the edge is the post-October regime. One regime; overlapping windows; few independent chip episodes.

## 2026-12-03 (post-close, 18:02 ET scan): the pre-print reads called size, not side; off-season high bars sell beats

`tv_scan_cli.py print-scorecard` (new: `generic_utils/print_scorecard.py`, recipe `config/generic_utils/print_scorecard.json`; PACK/print_scorecard in `briefing_pack_20261203_2321_utc_af7983d7`). Point-in-time: the latest pre-print pack's print-night and beat-bar reads and the day judgment's course for 1,021 US $2B+ prints reacting 30 Oct - 3 Dec, joined to the reaction vs the market; context cells on 5,359 lab prints (29 Mar - 3 Dec). Prompted by 3 Dec AMC: NYSE:PATH (our one pre-print NEW) -12.5% after hours, NYSE:GWRE -12.6% and NYSE:VEEV -8.8% after beats, NYSE:S +14.9% (a short-queue name on 1 Dec).

- Direction reads had no edge on the reaction: print-night reaction pointers leaning up -1.34 pp (n 70), beat-bar `ev_rx` over +0.5 -0.51 (wrong sign, n 305), alpha `dec_1d` flat across terciles, set-up cells within +/-0.6. Our own courses: NEW -2.64 (n 7, 75% of beats sold), WATCH -1.35 (n 132, 15% odds of a -10 pp session), PASS +2.02 (n 89, hit 64%, t 2.2, both halves +1.6 / +2.6).
- Size reads worked: print-night `d10` pointers +8 or more (more cells raising the -10 pp odds than lowering them) 16.8% odds of -10 pp and 20.8% of +10 pp, vs 5.8% / 8.3% at -2..+2 (n 101 / 120). The tail counts say how far, not which way.
- One sign read held in both halves: beat-bar cells selling under 38% of beats +1.45 pp (hit 61%, n 102 on 11 dates, halves +1.34 / +2.04).
- Season context (floor prints reacted in the 14 days before; off < 150, peak >= 600): off-season high bar (EPS estimates raised most over 3 months, tercile T3) -1.91 pp, hit 41%, 12.6% odds of -10 pp vs 3.4% of +10 pp, beats sold 57% (n 175 on 38 dates; halves -0.47 / -3.47; t on react-day means -0.4: concentrated on a few days). With a run-up in the bottom tercile -2.73 (n 63, 27 dates, 19% / 3.2%, halves -1.57 / -3.52, t -2.2). Off-season software -1.26 (18.6% / 16.1%, beats sold 55%, t -2.3, n 118). Off-season low bar (T1) +0.49, +2.73 at 28 days. The high-bar minus low-bar reaction gap by month: Jul -0.13, Aug -0.58, Sep -1.66, Oct -1.87, Nov -1.56, Dec -4.08 (10 prints).
- The season's own reaction tape did not persist: today's beats' mean reaction vs the trailing 14 days corr -0.07 (90 days), the industry's trailing 35-day reaction no lift. Not a context pipe.
- 3 Dec prints: beats sold on guidance (GWRE EPS +21.6% vs a +9.8% cell bar, Q2 revenue guide; VEEV flat Q4 guide; PATH Q4 outlook cut for FX and macro; OUTSIDE). The EPS bar does not see the guide.
- Playbook: earnings_playbook rules 8-10 (context, size-not-side, guidance). One regime; prints cluster by date; the off-season cells hold 38-89 react days since March.

## 2026-12-04 (premarket, 10:48 UTC scan): what a few-session short hedge on a held line has earned, by state

`tv_scan_cli.py swing-hedge` (new: `generic_utils/swing_hedge.py`, recipe `config/generic_utils/swing_hedge.json`; PACK/swing_hedge in `briefing_pack_20261204_1051_utc_f8c18e20`). Panel store 29 Mar - 3 Dec, US $2B+ (302k rows); raw forward moves at 1 / 7 / 14 calendar days (1 / 5 / 10 sessions); a short CFD earns the raw move with the sign flipped, less 0.11-0.23% of cost (10 bp spread, 3.5% a year financing and borrow). Prompted by the morning's AI give-back (WSJ OpenAI revenue report: Nasdaq-100 futures -1.9%, Kospi -5.0%) the day after the largest chip comeback in the store.

- Base (every row): +0.33% over 5 sessions, +0.45% over 10: a hedge on a random line loses its cost and the drift.
- Comeback leader (led an industry comeback week): -1.43% over 5 sessions (median -0.83, 54% of windows past the cost), -3.83% over 10 (58%); halves -0.31 / -2.66 and +0.86 / -9.10: the recent half carries it (t -0.85 / -1.42 on 22 / 15 blocks).
- Gap-down of 3%+ while the week is still up 5%+: -1.03% the next session, -1.50% over 5, -2.59% over 10; halves -1.67 / -1.34 at 5 sessions (both negative). A hedge opened after the first gap-down was still early, not late.
- High beta after a run -0.32 / -0.62; week spike -0.26 / -0.69: thin. Stretched, over the street, AI spike, print window: about zero, no hedge.
- Market down 2%+ on the week: +2.25% over 5 sessions (t 6.1, 18 days): the bounce state; never hedge into it.
- Dollars on 4 Dec: half of NASDAQ:MU over 5 sessions +$169-178 on the average window (good case +$1.8-2.1k, the bad case gives up $1.2-1.8k of a rebound), its 1-in-10 loss -$4.3k -> -$2.2k; half of NASDAQ:SNDK +$65-69. Ticket odds at the premarket marks agree: every chip long ticket lost to cash (MU hold to T1 -617 / -961 at 28 days).
- Defect found and fixed: DuckDB `least()` / `greatest()` skip NULLs, so `greatest(least(fwd, hi), lo)` turned every unlabelled recent row into the clip ceiling. lane_book's raw `fwd_<h>` means were inflated by it (base lane +47.5% at 28 days vs a +0.05% median); its excess, median, quantile, t and halves columns, and every page, were unaffected (no page or tool reads the raw mean). Both modules now clip only non-NULL values.
- In-sample, one store, mostly one regime; every hedge-state t is under 1.5: a hedge is sized as a temporary trim, not a conviction short.

## 2026-12-04 (open, 11:09 ET scan): the failed close is the hedge trigger inside the run-up state; AI crash days bounce for a week

Store 2026-03-29..2026-12-04 (the 4 Dec row is the intraday scan), US $2B+ floor, raw moves over 1 / 5 / 10 sessions (h 1 / 7 / 14 calendar days), `tv_scan_cli.py swing-hedge` with four new recipe states and the split of `spike_gap_down` by the session (`spike_gap_failed` / `spike_gap_held`).

- Gap-down of 3%+ after a 5%+ week that closes under its open (`spike_gap_failed`, 297 rows on 66 days): -1.29 next session, -2.90 over 5 (median -4.94, hedge win 63%, halves -2.36 / -3.31), -3.44 over 10 (median -4.09). The same gap bought back over the open (`spike_gap_held`, 719 rows on 108 days): -0.98 / -0.93 / -2.21. In the AI cluster (`ai` and the same gap): -2.32 over 5 (median -3.60).
- A failed gap-down of 2%+ without the run-up week (`failed_gap_down`, 6,238 rows): +0.70 over 5 sessions (both halves positive); a held one (`held_gap_down`) +1.34. The failed day alone is no hedge trigger; it matters inside the run-up state.
- AI cluster name down 7%+ on the day with no print (`ai_down_day`, 1,590 rows on 105 days): +0.58 next session, +3.00 over 5 (median +2.80, halves +2.38 / +3.56, odds of +5% 42.8% vs -5% 27.1%), +0.14 over 10 (median -1.90). A short that paid on the crash day gives part back within the week; the bounce is not a long (every AI long ticket lost to cash at 28 days on 4 Dec).
- t on day blocks stays under 1.6 for all of these (row means and day means differ on crowded days): leans for sizing a temporary hedge or a cover, not forecasts.
- Tool fix: in session (the store's newest file scanned after the US open) the swing-hedge tool had compounded the morning's premarket change onto the intraday row (NASDAQ:MU would have read about 689 instead of 715.5); the overlay is now skipped (`store_scan_open`, test added).
- The day: payrolls -6k (OUTSIDE), AI hardware -7 to -15% (24 of the 25 worst names), 61.8% of US $2B+ names up, up-volume 35%, pattern `hidden_strength` live (5 past episodes: -0.88 / -3.89 pp under all days at 5 / 21 sessions). Play review of 3 Dec: the AI-hosting shorts paid (NASDAQ:NBIS -12.0%, NYSE:CLS -11.3%, NASDAQ:RIOT -7.4%); the declined trims of NASDAQ:SNDK / NYSE:ANET would have saved 1.2% / 3.6%; the outside-AI queue rose (+1.0 to +3.3%) except NASDAQ:FFIV (-5.6%).
- Reading: hedge a run-up line only on a cash close under its open after the gap (half), a quarter at most when the gap is bought back; take half off a short that paid 10%+ on an AI crash day and stop the rest at that day's open; open no hedge or short late on a crash day.

## 2026-12-08 (open, 10:10 ET scan): performers did not keep running; the discount that paid needed quality and a turn, and went flat in Oct-Nov

Store 2026-03-29..2026-12-08 (171 days), US $2B+ floor, 28-day labels to 10 Nov; run-local lane recipe `logs/canvases/20261208/1532_full/performers_lanes.json` (`tv_scan_cli.py lane-book`), excess vs that day's median floor name; base row +0.40 at 28 days. t on non-overlapping 28-day blocks (about 6).

- Leaders: top 10% by 3-month return -0.81 pp over 28 days (hit 47%, halves -0.57 / -1.05); 6-month -0.80; 1-month +0.30. Priciest 20% vs industry among 3M leaders (`lead3_rich`) -3.60 (t -1.42, halves -4.31 / -2.81, hit 42%, 35% odds of -10% vs 21% of +10%; outside AI -2.95, t -2.0), negative in 7 of 9 entry months. Still-cheap leaders +0.36; leaders at the high -0.29; leaders with 3M estimates up 5%+ -3.00 (AI -12.48, other -1.28).
- Discount: cheapest 20% vs industry on forward EPS yield (`cheap_q5`) +1.42 (t 2.06, halves +1.53 / +1.32, n 59,380 rows); + quality +2.08 (t 2.09, halves +2.09 / +2.08); + 3M estimates up +2.38 (outside AI +2.64, t 2.47); + strong + week up +2.33 (hit 60%); + quality + 30% under the high +3.23 (outside AI +3.34; +10% odds 30% vs -10% 18%). Quality 3M laggards outside AI +3.04 (hit 62%); top-decile street upside with estimates intact outside AI +4.10 (t 1.26). Trap check: cheap + estimates cut 2%+ in AI -4.22.
- By entry month: discount lanes +2 to +11 pp for June-September entries, -0.4 to -2.8 for October and November (cheap_q5 -0.43 / -0.86, cheap_quality -1.62 / -1.37, cheap_deep_quality -2.77 / -2.16); first December week (7 days) +0.5 to +1.5. 3M leaders: October -8.25, November -0.19.
- Rotation: industry quadrant barely separates (Lagging +0.49, Leading 0.00, Improving -0.33 at 28 days; t under 1.2).
- The day: cap-weighted +0.52% at 15% of the session, 42.7% of names up; leaders IT services (+24.2 pp 3M vs floor, +12.3% on the week), biotech, pharma, insurance, media; semis -24.3 pp (10% over the 50-day). Software / cyber squeeze (NASDAQ:DDOG, NASDAQ:OKTA, NASDAQ:SAIL, NYSE:SNOW +9-11%). NYSE:AZO printed B/B (EPS 37.51, OUTSIDE) and was -0.4% at the scan. Play review of 7 Dec: NYSE:ANET +3.4% (the 188.10 trim filled on price), NYSE:GFI +3.0% after the demotion, NYSE:DY -4.2%.
- Reading: lean to discount outside AI with quality, estimates intact and a turn (split tickets); do not chase rich leaders (short only after a failed day); the AI-hardware discount is a cycle bet, not this lane. Re-test the discount lanes when the first December entries reach 28 days (5 Jan).

## 2026-12-08 (afternoon, 13:39 ET scan): AI sell-off states bounced about a week and then lagged; no turn on the tape before NVIDIA's 10-Q

Store 2026-03-29..2026-12-08 (171 days), US $2B+ floor, 28-day labels to 10 Nov; run-local lane recipe `logs/canvases/20261208/ai_turn_lanes.json` (`tv_scan_cli.py lane-book`), read on the AI cluster split (ai_buildout + hyperscalers + NASDAQ:GOOG). The cluster's own drift: -0.67 pp over 28 days (halves +1.49 / -2.87).

- AI flush states, 7 / 28 days vs the median name: week down 8%+ +1.14 / -1.79 (33% odds of another -10%, halves -0.46 / -2.78); week down 12%+ +1.54 / -2.52; flush + estimates up 5%+ +1.02 / -3.09; the first up day after a flush +0.21 / -2.48 (with estimates up -6.17); oversold + estimates up +2.82 / -0.29. Outside AI the same flushes were positive at 28 days (+0.81 to +1.47).
- AI sold into a print 5-12 days out (month down 10%+): -1.64 / -4.21 (40% odds of -10%, halves +10.97 / -6.03); with estimates up -6.00. AI cheap-and-falling: +1.73 at 28 days but -0.83 in the second half; with estimates up -1.67.
- The exception, thin: AI 6-month leaders 5%+ under the 50-day with estimates up +1.61 (second half +4.30, t -0.84).
- Cluster path (downside steps): peak 6 Oct, low -23.0% on 20 Nov, rally to -14.7% on 30 Nov, -18.8% at the scan. NASDAQ:NVDA 2.5% over its 20 Nov low (127.42), NASDAQ:AVGO 1.4% (303.02); NASDAQ:MU made a higher high on 4 Dec (727.08). Rotation pairs: memory vs chips after extreme lows +8.7 over 21 sessions (2 independent periods); AI vs staples after extreme lows bounced 5 sessions, lagged 21.
- OUTSIDE: NVIDIA NT 10-Q (4 Dec, extended deadline 9 Dec; material weaknesses, no misstatement found, export review of Taiwan shipments open). The 9 Dec row in `catalyst_calendar.json` turned NASDAQ:MU, NASDAQ:SNDK, NYSE:ANET and NASDAQ:MCHP WARN_STRONG (E) and the hedge engine to HEDGE at the close.
- Reading: a clean filing / NASDAQ:AVGO beat is a one-week trade at best on this store; a turn needs higher highs (NASDAQ:NVDA 151.19, NASDAQ:AVGO 329.12, NASDAQ:MU 727.08). Event hedges at the binary's close, not before it. Re-read the AI split when the November flush entries reach 28 days (mid-December).

## 2026-12-09 (14:08 ET scan, right after the Fed's second hike): AI hold states lagged, pops inside a drawdown faded, and quality led after the first hike

Store 2026-03-29..2026-12-09 (172 days), US $2B+ floor, 28-day labels to 11 Nov; run-local lane recipe `logs/canvases/20261209/yearend_lanes.json` (`tv_scan_cli.py lane-book`), split all / ai (ai_buildout + hyperscalers + NASDAQ:GOOG) / other.

- Hold states, 28 days vs the median name. Inside AI: 20%+ under the high with estimates up 5%+ -3.19 (hit 41%, 37% odds of -10%); strong business (FCF 10%+, estimates not cut, low debt) 20%+ under the high -2.19; 6-month leader 20%+ off its high -4.74; 35%+ under with estimates cut or cash burn -4.31. Outside AI: +0.92, +3.09 (t 1.8, hit 58.5%), -0.39, -0.11 for the same states.
- A +7% day while 15%+ under the 52-week high: all -2.06 (t -1.1, 36% odds of -10%); AI -3.33 (hit 39%, 43% odds of -10%); with estimates up AI -5.48; the cheapest quintile vs peers outside AI +1.37 (t 1.91). NASDAQ:MU was in all three on 9 Dec (+10.3% on its buyback window).
- The hike episode (one date: 14 Sep, the store's last file before the 16 Sep hike; n_indep 1): the median name -2.78% raw over 28 days; quality +3.64 pp (hit 62%, 7.8% odds of -10%), weak balance sheets -2.05; the most expensive quintile on forward earnings +2.85 at 7 days then -1.50 at 28; high beta +4.47 then +1.72 (outside AI +0.12); low beta -0.49; cheap -0.73; the AI cluster +4.48 (the run into its 6 Oct peak).
- Standing lanes on the same store: quality repair turning +3.49 (hit 61%), discount turning +3.12 (t 1.24), quality repair +2.26, oversold quality +1.60; every one weaker in the second half (quality repair +6.88 / +1.49). The AI quality dip -2.19; big-day chases -1.54.
- Track record (journal, 1 Sep - 8 Dec): exit / trim / pass calls right by +5.58 / +9.16 / +5.25 pp signed at 28 days; buy calls -3.38, hold calls -5.34 (hit 36%). The Book's NAV (holdings files, typed cash) 94.2 vs the cap-weighted floor 102.0 and the median name 104.6 since 14 Sep; cash went from 44% (6 Nov) to 10% (7 Dec), mostly into chips.
- Reading: in this regime the cost of holding an AI drawdown line was 2-5 pp per 28 days against the median name, and the same money in quality outside AI earned 2-3.5 pp over it. Hold without adds, insure pops into dated events, deploy in bands outside AI. One regime: re-read the AI split when the November flush entries reach 28 days (mid-December) and after the first AI higher highs (MU 9 Dec; AVGO 329.12, NVDA 151.19 pending).

## 2026-12-10 (13:21 ET scan, an in-line CPI that sold off): washout days bounced within two weeks; AI names led the bounce and then lagged

Store 2026-03-29..2026-12-10 (173 files), US $2B+ floor. Run-local: `logs/canvases/20261210/macro_washout_lab.sql` (`tv_scan_cli.py focus` on PACK/rotation_pairs/series.csv + PACK/sentiment/daily.csv) and `logs/canvases/20261210/washout_lanes.json` (`tv_scan_cli.py lane-book`, 15 down / narrow-breadth days 29 Mar - 20 Nov).

- The cap-weighted floor after its washout days (down 1.5%+ with 25% or fewer names up; 6 days, about 2-3 episodes): +1.84% over 5 store days (80% up), +3.39% over 10; the lowest close inside 10 days averaged -2.04% (worst -6.73%). Floor down 2%+ (6 days): +1.45 / +2.11, low10 -1.30. AI cluster down 3%+ (9 days): floor +1.08 at 5, -2.06 at 21; the AI cluster -4.70 at 21.
- Macro days on the store (FOMC / CPI / payrolls since September, 6 days): -4.26% at 10 days, -3.68% at 21 (0 of 3 up), staples +4.96 pp over the floor at 21. n is tiny; it describes the autumn's sequence into the 20 Nov low, not a law.
- Names after washout days, excess over the median name: AI cluster +0.93 at 14 days, -2.68 at 28; AI names that fell 4%+ that day +2.04 / -5.15; AI 6-month leaders +2.43 / -6.07 (hit 35%); AI weak names 20%+ off the high -7.60 at 28 (44% odds of -10%). Outside AI: hard-hit names +0.84 at 28, high beta +0.59, weak -0.32, low beta -1.63.
- 10 Dec itself: floor -2.44% at 13:21 ET, 7.2% of names up, up-volume 14.8%, 9.2% under the store high; capitulation_day pattern live. OUTSIDE: CPI in line (core +0.2% m/m, 2.9% y/y), Treasuries up, January hike priced 70-80%, Nscale paused a $45B Anthropic campus pending financing, NVIDIA's 10-Q shows a grand jury subpoena.
- Reading: in this regime a positioning washout is not the place to sell or to open hedges; raise capital and insure AI into the 1-2 week bounce, because AI's 28-day record after washouts is a lag. Re-test when today's labels mature (17 Dec for 5 days, 7 Jan for 28).

## 2026-12-10 (cash close, 16:24 ET scan): the washout closed at its low; washouts deep in a drawdown bounced less and dipped more; the November low came after four washout days

Store 2026-03-29..2026-12-10 (173 files), US $2B+ floor. Run-local: `logs/canvases/20261210/macro_washout_days.sql` (one row per washout / macro day, same CTEs as `macro_washout_lab.sql`), `washout_lanes.json` (today added to `{wash}` so the lanes list today's names; new lanes `wash_rs`, `wash_rs_strong`, `wash_hit4_weak`), `logs/canvases/20261210/close_path/` (`tv_scan_cli.py intraday` per scan: the session path).

- The close: floor -2.88% (13:21 ET -2.44%), 8.1% of names up (the store's weakest breadth; 20 Nov 19.9%, 19 Nov 10.1%), names down 4%+ 21% at 13:21 ET -> 32% at the close; electronic technology -3.1% at 15:48 ET -> -3.9%. Floor 9.6% under its high, -4.7% over 5 sessions.
- Washouts that came when the floor was already 5-10% under its high (4 days, about two episodes): +0.18% at 5 days, -0.14% at 10, +1.2% at 21; the lowest close inside 10 days -4.37% (vs -2.04% for all washouts). Per day: 5 Nov (-6.3% under the high) +3.0 at 5, -2.9 at 10; 16 Nov -2.6 / -1.5 (low10 -6.7); 19 Nov +0.1 / +4.0; 20 Nov (-12.1% under the high, the low that held) +4.8 / +8.0.
- Names that closed up on washout days did not lead afterwards: -0.25 pp at 28 days (outside AI -0.03, AI -2.04); with quality too +0.65 (t 0.67). Weak names (cash burn or estimates cut 2%+) down 4%+ on the day: -3.06 at 28 (AI -9.40, 48% odds of another -10%; outside AI -0.65).
- 10 Dec breadth of the AI-financing chain (OUTSIDE context for the store move): life / health insurers -6.3% (z -5.3; Prudential -6% on capital rules and private-credit scrutiny), private-credit managers (APO, KKR, ARES) -4.6 to -5.8%; January hike odds 80%.
- Reading: the first washout inside a 5-10% drawdown bounced weakly and then made a lower low in this regime; the low that held came near -12% after a cluster of washouts. Raise capital on the first bounce; buy bands outside AI on the retest; weak AI names hit hard are the avoid / short list. Re-test on 17 Dec (5 days) and 24 Dec (10 days) with today's labels.

## 2026-12-11 (11:02 ET scan, the bounce after the washout): the drawdown is a multiple reset on an intact earnings line; the store paid for upgrades only with a price turn

Store 2026-03-29..2026-12-11 (174 files), US $2B+ floor. Run-local: `logs/canvases/20261211/fundamentals_vs_price.sql` (cap-weighted chained price and next-FY EPS indices, print and split days out; forward multiple = price / EPS), `derating_cells.sql`, `line_fundamentals.sql`, `macro_lines.json` + `macro_lines.sql` (rotation-pairs baskets per Book line; residual links to AI, rate-sensitive and oil baskets), `upcycle_lanes.json` (lane-book).

- Since the forward multiple peaked (2 Jun): the floor's EPS +4.0%, price -9.6%, multiple -13.1%. Tech (Electronic Technology + Technology Services): EPS +4.2%, price -21.3%, multiple -24.5% (back to its 30 Mar level); outside tech the multiple fell 3.3%. At the 20 Nov low the floor multiple was 97.96 (30 Mar = 100); today 101.12 (tech 98.17 then, 102.52 now).
- The slope flattened: the floor's EPS +0.1% over the last 21 store days (0.3-1.7% per 21 days earlier); 1-month estimate breadth +7 today vs +33 on 19 Nov; target breadth -1.9.
- De-rating cells (multiple down over 21 days, EPS not falling): outside tech -4 to -8% -> +3.12% over 21 days (5 labelled days, all up); tech -8% or more -> -4.15% (11 labelled days, 18% up). About one episode per cell.
- Lanes (28 days vs the median name): estimates +5% / price -10% in 3 months: other +1.20 (t 1.3, h2 +0.60), AI -0.16 (p_dn 33%); estimates up and 25%+ under the high: other +1.30, AI -2.73; estimates up with the price already up 10%+: AI -8.36 (hit 31%); unpriced_revisions (estimates +5%, month down): other -0.02, AI -1.54. Turn lanes: quality_repair_turn other +5.23 (hit 67%, h2 +3.50), discount_turn other +3.31 (hit 60%, h2 +1.81). De-rating days 2 Nov - 11 Dec with estimates +5%: +0.26 at 28 days (one episode, half labelled).
- Since 1 Sep the AI cluster's residual move (net of the floor) correlates -0.68 with the rate-sensitive basket's (REITs, homebuilders, utilities); Book lines' oil residual correlations sit in -0.1..+0.1. On the autumn's 8 FOMC / CPI / payroll days the floor averaged -0.57%: NASDAQ:MU +1.56, NASDAQ:NVDA -2.40, NASDAQ:MCHP -3.93.
- Reading: the earnings line has the level but not the momentum; rising estimates alone have not stopped a de-rating in AI on this store. Outside AI, buy upgrades whose price has turned. In AI, wait for the front end (8 / 13 Jan data, 26-27 Jan FOMC) or an earnings vote (NASDAQ:MU 17 Dec) plus price confirmation. Re-test when the de-rating-day labels mature (early January).

## 2026-12-11 (13:11 ET update): beyond value, what paid outside AI was quality sold on sentiment and growth at a low multiple; resting bids at support trailed starters at the mark

Run-local lane recipe `logs/canvases/20261211/focus_lanes.json` (lane-book on the panel store, US $2B+, 29 Mar - 11 Dec; 28-day labels to about 13 Nov; in-sample, one regime). 28-day excess over the median name, outside the AI cluster unless stated:
- Punished quality (FCF 10%+, estimates not cut, debt under 2x; week -7% or month -15%): +3.37 (t 1.5, hit 58%, halves +4.99 / +3.16); oversold (RSI < 35) +2.41; the same in AI -3.47; punished with cash burn or estimate cuts -0.20 (AI -4.68).
- Growth at a discount (next-year EPS +15%+, forward P/E <= 25, estimates not cut): +1.45 (t 2.1); 20%+ under the high +2.84 (t 1.8, halves +7.07 / +2.06); cheaper than peers +1.64; PEG <= 1 +0.81; growth at P/E 50+ -1.05 overall (AI -3.38). In AI the cheap-growth lane is -0.49 (second half -1.25).
- Following the repricing: month in the top fifth, over the 50-day, estimates rising +0.66 (t 0.4); price-only leaders +0.04; in AI -9.74 (second half -9.12). Industry up 3%+ with the name leading it +1.56, lagging it +1.15 (t <= 0.2).
- Street sentiment: targets +3% in a month while the price fell 5%+ +0.39; target cuts +1.38: target revisions did not lead the tape.
- Ticket odds (focus book, since 1 Oct, $ over cash per $2.5k, outside AI, medians): +10% swing at the mark -14, resting at support -44 (fills came on names still falling), hold to the street target over 56 days +36; AI -164 / -153 / -463. Within the bounce lane, banks' tickets were positive (NYSE:C mark +13 / street +59) and high-multiple software's negative (NASDAQ:CRWD -100 / -136).
- Reading: outside AI, buy quality the tape sold and cheap growth after a de-rating, at the mark when the name's mark ticket beats cash (split the ticket with the band), and hold to the target rather than swing. Do not follow price leaders or target raises on their own. In AI the discount has not paid since October: the Book's existing AI weight is the participation in any repricing.

## 2026-12-12 (field mining, first runs): only accruals led in every month; quality and capital discipline paid only from June to October; nothing leads 7 days

Store 2026-03-29..2026-12-11, US $2B+ floor. Runs: `logs/tradingview_analysis/field_mining/20261212_2148_focused/` (the daily list, 174 days, 356 features) and `20261212_2304_full/` (full catalog, the 90 full-scan days in June to early November, 3,233 features). Every numeric all-fields column was tested against the store's 7 / 14 / 28-day excess labels: rank IC and industry-neutral IC, Newey-West t, a purged holdout on each feature's own days, BH q, same-sign months, tail lifts and `tilt`. Plan and tables: `documentation/improvements_plans/data_integrity_and_edge_20261212.md` section 3.2.
- 7 days: nothing passes in either catalog. 14 days: `free_cash_flow_yoy_growth_ttm` REPLICATED (IC +0.030, 7 of 8 months; the low quintile carries 1.71× the floor's big down moves).
- 28 days, focused: `sloan_ratio_ttm` (accruals) low leads, IC -0.041 (industry-neutral -0.034), negative in 8 of 8 months, the high quintile 1.63× big down moves vs 1.15× up; novelty 0.22. It is the only fundamental steady in both catalogs. CONFIRMED needs 3+ independent holdout windows, so 28-day reads stop at REPLICATED on today's store.
- 28d IC by month on the focused run (Mar..Nov), for `buyback_yield`: -0.07 / -0.06 / +0.07 / +0.09 / +0.10 / +0.04 / +0.14 / +0.18 / -0.03. `piotroski`, `gross_margin` and FCF growth follow the same shape. Over the whole year `buyback_yield` is NOISE.
- Full catalog: 762 REPLICATED at 28 days, mostly oscillators and price levels saying one thing (stretched names gave back over 28 days; first half -0.17, second half -0.03; novelty 0.62-0.94 against `rng52` / `r_12m` / `vs200`). Tail read: names far above their monthly lower bands had 3.1-3.5× the big down moves and no extra up moves. Novel full-only fields, steady from June to October (no data since 28 Nov): `effective_interest_rate_on_debt_fy` (low leads, -0.055, novelty 0.26), `total_debt_yoy_growth_fy` (low leads, fastest growers 1.81× down moves), `fixed_assets_turnover_fq` (+0.084). Net issuance scaled to market cap is the mirror of `buyback_yield`.
- Reading: treat quality and capital allocation as a regime lane. It pays when the tape punishes stories (June to October, the AI de-rating) and lags in broad rallies (spring, the November bounce). Accruals are the standing down-tail flag on longs. Stretched names carry a down tail rather than a lower mean: size them down, don't fade them. Nothing in the raw fields leads a week. Re-test the debt fields across regimes once they are collected daily (decision (g)).

## 2026-12-13 (basket lab and outside flow, first runs): mined baskets did not survive a walk-forward; cash-backed quality and the outside-flow red flags did

Store 2026-03-29..2026-12-11, US $500M+ floor (about 2,750 names a formation day, every 2nd file, 87 days), labels clipped -90..+300, excess vs the floor's equal-weight mean and vs each name's industry mean. Outside flow: SEC filings 1 Oct 2025 - 11 Dec 2026, insider trades through 30 Sep 2026 in the first run, through 11 Dec 2026 in the re-check, FINRA short volume from 2 Jan 2026. Runs: `logs/tradingview_analysis/basket_lab/<stamp>/` (tv_scan_cli.py basket-lab); lane probe on the $2B floor through the lane book recipe. In-sample, one year, mostly one regime.
- Mining: 32-36k baskets per horizon (226 legs, every pair, beam triples). At 28 days 3,049 passed BH q with the holdout's sign (3.1 independent holdout windows) and 46 distinct LONG baskets cleared the 15%-a-year hurdle in full, in the holdout and industry-neutral (100%+ a year in-sample, 10-20 names, high-volatility legs). Walk-forward (each month, pick the top 10 on what was known before it, hold them that month): 28 days LONG -16.1% a year, 2 of 5 months positive (Jul -1.5, Aug +0.1, Sep -2.2, Oct -3.1, Nov +0.1 per 28 days); SHORT +10.2% a year, 4 of 5; 7 days LONG +5.9%, SHORT +9.9%; 56 days about 0. The month-to-month leadership changed faster than any mined basket.
- Named baskets that held at every horizon (annualised excess; industry-neutral in brackets; months positive / negative at 28 days): accrual quality (low Sloan fifth, FCF growing; ~250 names) +17.4% (+9.1%) at 28d, t 3.0, 8/1, +19.7% at 91d with 7/0; shareholder yield (net buybacks 2%+, FCF yield 4%+; ~600 names) +20.2% (+11.3%), 7/2; QARP with low accruals (~95 names) +18.5% (+7.4%).
- Red flags (28d): late filers (NT 10-K / 10-Q in 90 days, ~15 names) -55% (-47%); accrual trap (top accrual fifth burning cash, ~160 names) -28.5% (-23%); recent prospectus takedowns at companies under $10B (~77 names) -22% (-20%); a new 13D at companies under $10B (~44 names) -22% (-21%); merger / tender filers -12%; net issuers (buyback yield -5% or less) -15%; the top accrual fifth as a whole -14% (-11%, t -3.2; it holds the AI capex spenders because TradingView's Sloan ratio subtracts investing cash flow).
- Index rules: S&P 500 / 400 / 600-like eligibility, top-1000, next-2000 all within ±5% a year (no edge in eligibility itself); profitable names crossing the S&P 500 cap line (~15 a day) +6.7%, noise.
- Insider buying lost in this window: two-plus insider buyers in 30 days -10% a year at 28d, an officer buy -4%, insider buys at small caps +0.6%; insiders selling 0.5%+ of the company outside 10b5-1 plans +8%. Short-volume crowding (5-day share 2 sd over its own 60 days, ~17 names) -13%, noise.
- Insider re-check with trades through 11 Dec (Form 4 documents for Oct - Dec read: 21,635 transactions; run `basket_lab/20261213_2043`, 75 formation days at 28d instead of 60): unchanged in sign. Two-plus insider buyers in 30 days -8.1% a year at 28d (-7.6% industry-neutral, t -0.9, 4 of 9 months positive), -12.4% at 56d; an officer buy -3.5% (2 of 9 months positive); insider buys at small caps -0.5%; heavy insider selling outside plans +4.4%. Mined triples with an insider leg (officer buy after a weak quarter step, no insider sales in health services) reach 60-185% a year on 9-15 names, the same small in-sample combinations the walk-forward rejects. Short-volume share z: +2 to +4% a year as a single leg. The 28d walk-forward with the full insider data: LONG -16.1%, SHORT +9.6% a year.
- Lane probe ($2B floor): cash-backed quality (low accruals, FCF growing, gross margin 30%+, buybacks or F-score 7+; ~230 names) +1.89% per 28 days, block t 3.7, halves +1.81 / +1.95; it paid both while stories were punished (+1.77%, 112 days) and while they were not (+2.16%, 62 days).
- Debt and cash-quality fields, now on the store for 29 Mar - 1 Sep (full-catalog days) and daily from 13 Dec, 28d rank IC on the $500M floor: fixed-asset turnover +0.071, positive in all 7 months including the spring rally; interest rate on debt -0.033 and debt growth -0.016, both positive in March-April and negative May-September.
- Reading: the edge that survives is simple and economic, not combinatorial: own cash-backed earnings and funded buybacks (about +17-20% a year over the floor, about half of it industry-neutral), and avoid or short accrual traps, small-company offerings, new 13Ds at small companies and late filers (-20% to -55% a year). As a long / short spread that is the 15%+ the operator asks for; no single mined combination is. Insider buying stays a no with Q4 read.

## 2026-12-14 (risk profile): the Book is one AI-factor bet; cash-backed quality paid more per unit of risk and hedged it

Store 29 Mar - 9 Dec 2026, US $500M+ floor, portfolios formed on the first store day of each month and held the month, daily returns from the 1-day labels (clip -50 / +100), Sharpe over 4.75% cash, alpha from a Newey-West regression on market / size / value / momentum / quality / low-volatility / AI-cluster factors built on the floor. Book = today's weights (pack 11 Dec; 11 of 13 lines, 63% of NAV), a backcast: its return is flattered by hindsight, its risk is the read. Full write-up: `documentation/improvements_plans/edge_and_risk_profile_20261214.md`.
- The Book's stock lines: volatility 57.5%, beta 2.6 to the cap-weighted market, max drawdown -44%, worst month -18%; 81% of daily variance is factor exposure (AI load 0.56, t 4.0; low-volatility -0.90). Month by month they followed the AI factor: +39 / +34% in April / May, -14.5 / -18% in July / October. NASDAQ:MU (19% of NAV) carries 47% of the Book's risk, NASDAQ:SNDK (7.5%) 21%.
- Quality core (accrual quality or funded buybacks, ~760 names): +34.6% a year, volatility 15.6%, beta 0.66, max drawdown -9%, Sharpe 1.68 vs the market's +11.7% / 16.6% / -13.5% / 0.46; alpha after factors +10% (t 1.2): mostly the quality / value / low-volatility premia, not stock-specific. Shareholder yield +36.9% / 15.5% / -8.2%; lane quality_cash +40.2% / 18.8% / -9.4%.
- 2026 had one axis: quality, value and low volatility correlated 0.8-0.9 with each other and about -0.8 with the AI factor. The core rose in the AI sell-off months (+3.5% July, +6.8% October).
- Red flags (accrual trap, offerings and new 13Ds under $10B, late filers) had beta 1.47; the long core minus them lost in the AI rally (-30% a year in the first half) and made +11% / +20% in July / October: a hedge for an AI-heavy book more than a standalone edge.
- Concentration: random 20-name books from the core had a median excess of +17% a year but a 10-90% range of 0 to +35%; the 20 largest quality names only +10% (the effect sat in mid caps).
- Blends (backcast): 30% today's lines + 50% core + 20% cash = 36% a year, volatility 21%, drawdown -15%, beta 1.1, against today's 35% / 36% / -29.5% / 1.6.
- Long-run calibration (Fama-French 1963 - Oct 2026): a quality / conservative tilt on the market lifted the Sharpe ratio over cash from 0.47 to 0.71 and cut the longest underwater stretch from 72 to 41 months; long / short factor premia were 2-4% a year with 10-20 year droughts; 2x the market kept a 0.47 Sharpe with a -79% drawdown.
- Reading: size by risk share, not dollars; the core is the diversifier of the conviction sleeve; budget a long-run excess of a few percent from tilts plus whatever picking adds, not 2026's numbers.

## 2026-12-14 (11:08 ET open): the AI rebound is sorted by estimate revisions; on this store AI laggards did not catch up and bounced leaders gave back

Store 2026-03-29..2026-12-14 (175 files), US $2B+ floor; live close from `focused_intraday_20261214_1608_utc_12f732c5`. Run-local: `logs/canvases/20261214/ai_from_low.sql` (high before the fall from 1 Aug, Oct-Dec low, split-consistent, spike closes out; output `PACK/ai_from_low.csv`), `logs/canvases/20261214/ai_rebound_lanes.json` (lane book; `PACK/lane_book_ai_rebound`). Pack `briefing_pack_20261214_1634_utc_f475000f`.
- Recovery map, 90 US AI / chip / data-center names ($10B+ plus hyperscalers, AI software, Book lines): median +9.1% off the Oct-Dec low, 21% of the fall regained, +30.7% still needed to the old high. NASDAQ:MU +32.5% (39% regained); NASDAQ:NVDA +2.0%, NASDAQ:MSFT -1.2%, NASDAQ:GOOG +1.4%, NYSE:TSM +3.2%, NASDAQ:ASML +5.1% (lows on 10-11 Dec).
- By rise from the low (median next-FY estimate revision over 3 months / peer gap): 20%+ (22 names) +7.0% / -17.5% (rich to their profile's peers); 10-20% +5.0 / -1.4; 5-10% +2.6 / -3.2; under 5% (23 names) +1.8 / +8.8 (cheap). The tape paid for revisions.
- Lanes, 28-day excess over the median name (AI cluster): laggards (month 5 pts under the cluster's median, 25%+ under the high) -2.28 (hit 41%, p_dn 33%, t -0.62, halves +0.37 / -3.82); with estimates +2% -2.16; with estimates cut -3.75 (t -2.19); turning (week +5%) -2.81; turning with rising estimates -5.17. Leaders (month 10 pts over the cluster) +0.48 (t -0.29, halves +3.38 / -3.40); leaders with estimates +5% -8.10 (hit 36%, halves -16.25 / -6.75); 30%+ under the high and month +15% -0.89 (halves +6.21 / -10.68). A 'cluster rebounding' day (cluster month +3%, 3 months -5% or worse) occurred once: no read.
- Reading: in the AI de-rating regime neither convergence nor follow-through paid at 28 days; the spring-summer half paid bounces. A laggard needs its own estimate turn (and a price turn) before it shares the leaders' destination. NASDAQ:MU's 17 Dec print is the next vote. Re-test when the 14 Dec labels mature (11 Jan for 28 days) and after a regime turn.

## 2026-12-14 (12:08 ET, the midday turn): the AI-hardware rally reversed within the hour; a faded gap-up is not a signal on its own

Runs `focused_intraday_20261214_1608_utc_12f732c5` (11:08 ET) and `..._1708_utc_4cd6e9a3` (12:08 ET), US $2B+; `tv_scan_cli.py intraday` into `PACK/intraday_turn` (pack `briefing_pack_20261214_1718_utc_5c6a57c5`); run-local `logs/canvases/20261214/gap_fade_days.sql` (store days by cap-weighted open gap and day change, next 1 / 5 / 10 store days).
- The hour: floor +0.47% -> -0.27% cap-weighted, median +0.12% -> -0.38%, 54% -> 39% up; 79% of names drifted down (median -0.53%). Semiconductors -1.79% median drift (0 of 50 up), chip equipment -1.48%, components / hardware / electrical -1.3 to -1.4%; utilities, biotech, pharma, REITs, restaurants flat. The AI recovery map (90 names) gave back 1.2-1.7% in every bucket (median off the low +9.1% -> +6.8%). OUTSIDE timing: Musalem at 11:00 ET.
- Store days 29 Mar - 14 Dec: gap-up fades (gap +0.3%+, closed <= 0) 7 days, next 5 days +0.19% (43% up, median -0.01) vs +0.81% all days; gap-up held 55 days +1.02% (67% up); gap-down reversed 5 days +3.27% (80% up). The two fades inside the November drawdown split: 13 Nov -8.18% over 5 days, 19 Nov -0.59% (the next day was the low that held, +4.64% over 10). Store rows are the day's newest run, so a few days end before the close.
- Reading: a single fade carries no edge here; the regime read of 10 Dec (inside a 5-10% drawdown the first bounces failed; the low that held came near -12% after a cluster of washouts) still frames it. Keep resting bands and do not chase; re-read with today's close.

## 2026-12-14 (post-close): the fade ran into the close; cash quality and low leverage are the reads that pay, swing tickets trail cash

Run `focused_intraday_20261214_2217_utc_6b9a5d52` (17:17 ET, after hours) against `..._1924_utc_a7d0504f` (14:24 ET), US $2B+; pack `briefing_pack_20261214_2229_utc_957ac856` (signal lab, lane book, focus book, print night re-run on the store to 14 Dec).
- The close: floor -0.99% cap-weighted (median -0.85%, 31% up); 14:24 ET -> close -0.72% with 24% of names up; semiconductors -2.15% median in that leg (0 of 50 up), -2.93% on the day. After hours flat (median 0.0%, cap-weighted +0.26%; 0.05-0.2x volume). AI recovery map median +6.5% off the Oct-Dec low (+9.1% at 11:08 ET); NASDAQ:NVDA closed under its low close. Second faded bounce in two sessions, consistent with the 12:08 entry.
- Signal lab (175 days): FCF growth positive at every horizon (t_indep 2.3-3.4), Sloan accruals negative at 14 / 28 / 56 days (t_indep -2.5 / -3.0 / -3.6), interest rate paid on debt the strongest 56-day read (t_indep -3.2), debt growth negative (-2.0 / -2.9). Lane book: quality_cash +1.87 vs the median name at 28 days, t 3.63, halves +1.90 / +1.85 (the only lane over t 3); avoid lanes cash_burn_mover -2.99 (dn10 41.6%), accrual_trap -2.19.
- Ticket odds (focus book, 28 days, $ over cash per $2.5k): the best swings at the mark +2 to +3; band tickets on outside-AI quality names -$23 to -$28 (fills come on down days); every NYSE:ORCL ticket -$44 to -$94; the one positive short ticket NYSE:MOD at the mark +$34 (53.8% win, n 1,791).
- Print cells: beat/beat 28-day drift +1.10 (t 5.83, n 3,671); the low-bar cell (sold into, estimates cut, tape down) beats paid +3.85 reaction / +6.0 at 28 days, 30.5% sold (n 188). The high-bar cell for NYSE:ACN weakened to ev -0.46 / -0.42 (n 127) from -1.71 / -3.65.
- Reading: in a hiking regime with AI financing under strain (OUTSIDE: 9 Dec hike, hyperscaler spreads about 165 bp, Oracle FCF -$24.4B) the store pays cash generation and punishes leverage; swing tickets do not beat cash, so the edges are print cells and the quality_cash lane, sized as half tickets. Re-read when the 14 Dec labels mature (11 Jan for 28 days) and after MU's 17 Dec print.

## 2026-12-15 (09:53 ET scan): deep returns came from cash the market sold, not from revisions, momentum or insider flow

Run `focused_intraday_20261215_1453_utc_f4a56f86` (09:53 ET); pack `briefing_pack_20261215_1511_utc_ac741446`; panel store 2026-03-29..2026-12-15 (176 days). Run-local lane-book recipe `logs/canvases/20261215/deep_lanes.json` (24 lanes, US $500M+, horizons 28 / 56 / 91 days, big_move_pct 20: p_up / p_dn = odds of +20% / -20% raw; base 56-day 12.1% / 11.5%).
- Paid (56-day excess vs the median name, t on blocks, +20% / -20% odds): capitulation in cash makers (month -20%+, RSI <= 30, volume 1.5x+, FCF > 0) +9.69 (t 5.58, 30.1% / 6.4%, n 357, no live names today); quality in the bottom tenth of its 52-week range +9.58 (t 2.80, 23.9% / 4.7%; ~0 in October); cash-backed quality 25%+ under the high +6.42 (t 4.48, 22.5% / 7.8%, positive in every labelled month at 56 days); small cheap cash-backed quality +5.99 (t 9.17); buyback 3%+ with FCF yield 6%+ +4.96 (t 5.23); low bar into a print inside six weeks +4.41 (t 7.71; negative inside the AI cluster).
- Did not pay: EPS estimates +10% with the price down 5%+ over 3 months -0.59 (-20% odds 20.1%); revenue-estimate version -1.53; 12-1 momentum top tenth with rising estimates -3.93 (-20% odds 26.1%); de-rated growth +7.63 overall but -5.06 / -1.78 for the September / October formations (the AI unwind).
- Avoid: story past the street (FCF < 0, +30% in 3 months, street <= 5% over) -8.20 (-20% odds 34.7%) but t -0.75 (it swings by month); accrual trap -4.71 (negative every formation month May-November).
- Basket lab (13 Dec run): accrual_quality REPLICATED HIGH LONG (19.1% a year excess at 56 days, t 6.08, months +7/-1) and shareholder_yield (21.0%, holdout 30.1%) past the 15%-a-year hurdle; insider_buy_small, officer_buy, insider_cluster and activist (13D) baskets noise or negative (activist -20.9% a year at 56 days, REPLICATED HIGH SHORT); mined baskets lost on the month-by-month re-pick (-16.1% a year at 28 days).
- Reading: in a correction with rates rising (OUTSIDE: 9 Dec hike, January hike odds about 80%, core PPI +0.4%) the store's mispricing is cash the market sold: de-rated software / travel with FCF margins 20-40% and estimates still rising (NYSE:HUBS, NYSE:FICO, NASDAQ:EXPE, NASDAQ:TEAM), not stories, momentum or insider flow. In-sample, one regime; 91-day labels end mid-September (direction only). Re-read on 11 Jan (28-day labels of today) and after NASDAQ:MU's 17 Dec print.

## 2026-12-15 (close, 16:25 ET scan): a retest of the November low with the largest weights distributed; not classic tax-loss selling

Run `focused_intraday_20261215_2125_utc_4d1c6b14` against `..._1453_utc_f4a56f86` (09:53 ET), US $2B+; pack `briefing_pack_20261215_2135_utc_d577014a`; ETF scans (SPY, QQQ, RSP, KRE, XLF, XETR:VUAA, LSE:VUAA) for the index path.
- Session: cap-weighted +0.44% at 09:53 ET, -1.06% at the close (median -1.44%, 21.5% up; 838 of 1,937 names reversed down, 15% drifted up after 09:53). Third faded morning (11, 14, 15 Dec). Held: beverages, telecoms, software (41% drifted up), pharma; worst: recreational products, building products, specialty stores, apparel, hotels, homebuilders.
- Index path (last ETF run per day): SPY 688.57 is 0.35% under its 20 Nov washout close (691.02, -3.5% on 1.88x volume) on lighter volume (1.43x); RSP 0.37% under; QQQ 2.4% over its November low; KRE 12.2% under (RSI 16) and XLF 3.6% under: the new lows are banks. XETR:VUAA 125.42 EUR vs 124.47 / 123.67 (20 / 25 Nov closes) and its 200-day 125.05; EUR/USD implied 1.0754 vs 1.099 on 20 Nov.
- Year-end test (US $2B+, Perf.YTD quintiles): this year's biggest losers (median -31.8% YTD) fell 1.58% (median), the -11% quintile fell most (1.70%, most heavy-volume declines), the biggest winners (+51.9% YTD) held best (-0.16% cap-weighted, 35% up). Not a classic tax-loss signature; a macro de-risking with winners held.
- Volume: up-dollar-volume 32%, volume 1.02x the 10-day average (no capitulation). Up/down volume (GMV lens window): NASDAQ:GOOG 0.34 (bottom 5%), NASDAQ:MSFT / NASDAQ:NVDA 0.36, NYSE:TSM 0.47, NASDAQ:AMZN 0.51; banks NYSE:C 0.34, NYSE:GS 0.38, NYSE:COF 0.45; accumulation in NASDAQ:BKNG / NYSE:V 1.32, NASDAQ:PLTR 1.23, NASDAQ:AVGO 1.16, NYSE:ANET 1.06.
- Sentiment patterns (store): distribution_cluster live (21-session lift -1.02 pp, 9 episodes); follow_through days failed (-1.65 pp at 10 sessions, 5 days); the one thrust day (23 Nov, 87% of names / 86% of volume up) led +4.5 pp at 10 and +10.0 at 21 sessions (n 1-2); a 5-session up arrow on volume pace. Breadth vs the 20 Nov low: net new lows -8.1 (vs -10.0), 30% over the 50-day (vs 35%), 14% of names under RSI 30 (vs 13%).
- Reading: the market sits on its November low with tech holding and banks breaking; the measured turn on this store came from a breadth thrust, not from a follow-through day, so a single green session is not the signal. Re-read after NASDAQ:MU (17 Dec AMC) and quad witching (18 Dec).

## 2026-12-16 (09:45 UTC scan): how the 2026 IPOs traded, and what precedes the big up moves

- IPO cohort (panel store, `tv_scan_cli.py focus` on the store with TradingView IPO dates; 55 US listings of 2026 at $500M+ with store rows from their first week; scan `ipo_paths` in the 16 Dec judgment): the post-IPO low closes about session 16 (IQR 5-27), median 13.5% under the first close; the median 2026 listing sits 15.5% under its first close today (18 of 53 above). Excess = 28 / 56-day return minus the median store name's from the same day.
  - Buy the first close: -3.8 pp at 28 days (20 of 51 beat), -9.2 pp at 56 days (14 of 47).
  - Buy the first close back over the first-day close after the post-IPO low: +7.4 pp at 28 days (20 of 27), +6.6 pp at 56 days (14 of 25). NASDAQ:ANT fired it 27-30 Nov at about 92-102 and ran to 129.22.
  - Buy +20% off the low: +3.9 pp at 28 days (20 of 33), -5.2 pp at 56 days. Buying the 30-session low in hindsight: +7.3 pp (not a rule).
  - $5B+ at the first store row (9 names): first close -7.5 pp at 28 days (3 of 8), reclaim +8.9 pp (3 of 4). NASDAQ:SPCX (-43%, +60% off the low, never reclaimed) and NASDAQ:CBRS (-72% from its high) are the common path.
- Winners anatomy (15 Dec pack, 176 days, 402k name-days, top / bottom 5% of later movers): at 28 days, 73% of the up tail had a print or an industry wave in the window (all days 47%); industry-wave names were 49% of the up tail vs 18% of all days and 8% of the down tail (+8.9 pp mean excess, 78% beat the median). Neither print nor wave: 53% of days, 27% of the up tail. Static reads lift both tails about equally (high rvol_20 up 2.1x / down 2.8x; cheap-to-target pt_up 1.9x / 1.9x; low forward earnings yield 1.95x / 2.4x): they size a move, the catalyst gives its direction.
- Reading: on a name without history the substitutes are the cohort base rate, the analogs (nearest name-days by state; NASDAQ:ANT's software analogs +6.4 pp at 28 days, 72% of 60) and the dated mechanical calendar (reclaim, index fast entry, quiet-period initiations, lock-up tranches). Our bounce bands sit under trending names (the 14 Dec ANT event band 104.86-117.09 never filled): the entry type should follow the calendar, strength on a trigger while demand dates lie ahead, the band once supply dates lead.

## 2026-12-16 (call audit): our own calls 1 Sep - 16 Dec, Cursor agent vs Claude Code agent

`tv_scan_cli.py call-audit --pack briefing_pack_20261216_0959_utc_eec5aaf7` (generic_utils/call_audit.py; recipe config/generic_utils/call_audit.json): 2,427 journal calls in 1,242 episodes (116 Cursor era 1 Sep - 21 Oct, 1,082 Claude era from 22 Oct), excess over the median US $2B+ store name per (start, end) pair, closes only; page `logs/canvases/20261216/1454_ide/call-audit-20261216.html`. One regime (the November AI unwind) dominates; 28-day labels end 18 Nov.
- Calls: longs -1.6 pp to the episode end (Claude, n 131; 28 days -3.4, 13 of 131 held); watches -0.7 (WAIT names -7.1 at 28: waiting was right on them); PASS +3.7 pp at 28 days signed (n 186), EXIT +3.8 (n 11), SHORT_WAIT +4.3 (n 26). Cursor-era longs -5.5 (n 38). Worst longs: NASDAQ:TTMI, NASDAQ:NVDA, NASDAQ:STRL, NASDAQ:MNDY (-25 to -31 at 28 days, AI build-out bought late October); the best long calls never filled (NASDAQ:APP +77, NASDAQ:CHTR +26).
- Entries: limits 1-5% under the call filled on the names that kept falling (filled -3.5 to -6.8 from the mark) and missed the ones that ran (unfilled +7 to +9.5); the limit ticket trailed buying the mark by 0.9 pp (long, n 82) and 3.1 pp at a 2-5% gap (n 42); 5-10% gaps beat the mark (+5.1, n 5). 50 episodes RAN_AWAY (median +13 pp to today).
- Kills and targets: long kills under 5% below the fill closed 74% of the time and were mostly right (whipsaw 21%, path -7.3% 28 days on); watch-band kills 10-15% / 15%+ under whipsawed 40% / 50%. Long episodes lasted a median 7 days (83 of 168 ended inside a week); no target 10%+ away was reached inside an episode (0 of 61).
- Discovery: pack ADD -6.4 pp at 7 days (t -3.1), pack HOLD -4.3, radar50 -4.3 at 28 (n 1,199), leaders lists -1.0 to -1.3 at 7, 5D / week laggards +1.2; lane book oversold_quality +1.8 at 28 (the only positive long lane), ai_quality_dip -6.8, quality_repair_thrust -10.5, discount_turn -4.0; avoid lanes right (cash_burn_mover -6.4, chase_big_day -4.1). Our long picks beat their list on pack WAIT (+8.1 at 28, n 18), pack NEW (+1.6) and earn W0 (+3.0 at 7, n 23); lost to the lane on discount_turn (-6.4) and street_deep_value (-3.2).
- Missed movers ($500M+ store, top 60 by best 28-day window): held 0 at the start, bought late 2, watched 3, stood aside 8 (NYSE:MOD +138% sat on laggard and avoid lanes), listed before 3, seen only after the run 27, never seen 17 (15 of them $0.5-2B). Pre-move profile: washed out (r_1m 12th pct, vs50 9th, RSI 20th), ATR 91st, street upside 88th, opm 12th, a print just behind (since_print 9th), p_cont 15th; pharma / biotech 18 of 60, software 6; 47% in an industry wave. Down movers share the volatility, margins and street upside but were not washed out (r_1m 30th, vs50 40th) and carried more beta (84th); we held none at the start.
- Reads: on covered names high beta lagged (-10.1 pp top vs bottom fifth at 28 days, t -2.0), cheaper-than-peers and forward-value upside lagged (t -2.5 / -2.0); alpha decile 10 -1.2 pp at 28 days (hit 40%) vs deciles 2-3 +4.2. Inside our calls the print set-up cell separated winners (+7.2 pp at 28 days top vs bottom tercile, n 108) and the 3-month EPS revision top tercile lagged (-4.1).
- Reading: the vetoes worked and the buys did not. The fixable parts are mechanical: shallow limits (adverse selection), targets that outlive their courses, and discovery that sees the right tail after it runs. Proposals (unconfirmed) on the page's Audit tab: split tickets (half at the mark when catalyst and pointers agree, half 5%+ under at a real support), review dates matched to targets, a washed-out + recent-print + street-upside lane tested on the lane book, beta capped while breadth is down.
- Re-run the same evening (`briefing_pack_20261216_1601_utc_7bb50877`, 2,446 calls): episodes now also end when the judgment stops carrying the name (the journal writes no call for a drop; coverage = the courses of each session's judgment or priors file, absent two coverage days in a row) and re-open when it comes back with the same course. 619 of 1,319 episodes ended that way, 11 re-opened; 125 calls are open (in the newest judgment), not 333. Fixed-horizon reads did not move (Claude longs -3.5 pp at 28 days, n 133; PASS +3.7, n 193); the limit-vs-call read runs to the newest close and is now -3.7 at a 2-5% gap (n 42, was -3.1). Reads to the episode end moved: Cursor-era longs -3.1 (was -5.5) and Cursor-era avoids -0.6 (was +14.5: old passes had been measured to today), long episodes a median 4.5 days, watches 15. Operator rulings (16 Dec): a projected preferred entry with guidance (not a rule on limit depth), no downsizing by kill distance (a buy keeps about 15% room; average down or kill and re-enter at a better projection), timing / targets, the right-tail lane and the falling-breadth rules each go to their own focused request.

## 2026-12-17 (intraday lab): what intraday states did next, 375 runs / 108 session days

`tv_scan_cli.py intraday-lab --pack briefing_pack_20261217_1722_utc_a6cbbfcb` (generic_utils/intraday_lab.py; recipe config/generic_utils/intraday_lab.json): every all-fields run since 29 Mar on the US $2B+ floor (392 cached, 375 usable: premarket, session, after-hours), official closes recovered from later runs (168 days), targets in excess of the run's floor median; arrows only where t on days, both halves and the hit rate agree.
- After hours overshoots: 5%+ after-hours rises opened 4.2 pp under their mark (24 nights, t -6.6) and closed 4.9 under; 5%+ drops opened 2.1 pp and closed 4.4 pp over (22 nights). Top fifth of after-hours moves -0.47 pp to the open, -0.63 to the close (33 days, halves equal). Use: decide held lines at the cash close; cover hedges into after-hours drops.
- Premarket extremes revert by the close: top fifth -1.19 pp, bottom fifth +1.25 (78 days, t about 7.8), but halves about 2.0 vs 0.4 pp: the edge shrank.
- Session reversion is small and stable: first hour under-VWAP fifth +0.36 pp to the close, over-VWAP fifth -0.30 (54 days); the day's top fifth -0.15, bottom fifth +0.14 (103 days). Gap-down names that turn green +0.50 pp next session (94 days, t 2.2); gap-down names still falling 1%+ from the open -0.68 (t -2.3).
- Nothing carries an arrow at 5 sessions on the pooled session; market-level readings (one a day) are context. The call audit (16 Dec) found deep limits adversely selected: the VWAP rule times a fill by tenths of a point, it does not license a deeper limit.

## 2026-12-17 (laggard lanes): who the relief rally left behind, and whether that pays

`tv_scan_cli.py lane-book --recipe logs/canvases/20261217/lane_laggards.json` on pack `briefing_pack_20261217_1841_utc_ecf7f6f0` (day fields: industry / AI-cluster / market month medians, the 15-file rebound off the low). 28 days vs the median name:
- Quality-cash names lagging their industry's month by 8+ pp: +3.0 pp (t 2.8, hit 55%, both halves), positive in every month Mar-Nov; outside AI +3.1 (t 2.6), inside +2.3.
- Strong, cheap, estimates-up laggards: outside AI +3.3 (t 2.2, hit 59%), inside AI -3.0. AI names lagging the AI cluster's month: -2.9 (both halves).
- 30%+ under the high and 20%+ off the low: outside AI +5.0 (hit 66%), inside AI -8.4 (hit 25%, 56% odds of -10%); the AI state by month Apr +21, Jun -27, Sep -21, Oct -31, Nov -3.
- Thrust days (lane_thrust.json, 18 days): after the four washout thrusts the median stock rose 7 sessions on every time; AI names with room bought on a thrust lagged by 4.6 pp at 28 days (t -5.2), +3 to +18 in Mar-May, -3 to -11 from June.
- Reading: in this regime the catch-up happens outside the AI cluster; inside it, bounces and laggards both faded. In-sample, one regime.

## 2026-12-17 (AI space): the AI and related cluster after the October meltdown

`tv_scan_cli.py lane-book --recipe logs/canvases/20261217/lane_ai_space.json` on pack `briefing_pack_20261217_2002_utc_e6d1f4aa` (cluster widened to AI build-out industries, hyperscalers, data-center infra, chips + semicap, AI power build, memory, plus space / neocloud / AI-platform ids: 289 names). Page `logs/canvases/20261217/*/ai-space-20261217.html`.
- Path: the cluster (cap-weighted) peaked on 5 Oct, fell about 24% to 19 Nov and stands 17% under the high on 17 Dec, while the rest of the floor is +10.8% since mid-July. Share of the drop recovered (median): semicap 18%, space 19%, EMS / servers 23%, DC builders 24%, power and cooling 29%, chips 33%; memory 42%, software 49%, power generation 46%.
- Lanes inside the cluster, 28 days vs the median name: none of the 12 long lanes was positive (top revisions with price confirming -11.7, growth with rising estimates -8.3, near the high with estimates up -4.9, quality pullback -2.8, reclaim of the 50-day -4.4); every second half (Aug-Nov) negative. Hot momentum (top 5% month, RSI 75+) +10.6 in the first half, -8.6 in the second. November start days sat near zero (base +0.5, near-high +0.6, hot +4.1); deep bouncers still fade in December (-3.6 at 7 days). Outside the cluster the quality pullback (+1.5, t 2.5) and the 50-day reclaim (+1.6, t 2.8) paid.
- Reading: inside AI the cluster's direction swamped selection in this store's one cycle; selection there rests on fundamentals checked outside (raised guidance, cheap multiples), price discipline (bands), and split size for beta 2+, not on a measured lane.
- Data finding: `eps_rev_3m` (panel store, `(eps_nfy now / eps_nfy 91 days ago - 1)`) has no fiscal-year-roll guard. When a September-November year-end company reports its fourth quarter, next-FY flips a year and the field jumps by a year of growth: 19 cluster names on 17 Dec (NASDAQ:AMAT +52% -> +1.9% without the 13 Nov step, NASDAQ:AVGO +69% -> +0.8%, NASDAQ:MU +140% -> +2.6%, NYSE:CIEN +78% -> +6.9%, NYSE:HPE +39% -> +3.4%). The signature is one day with next-FY EPS +15% or more and revenue +8% or more. It reaches every reader of the field (lanes, signal lab, alpha model, board, deterioration letter E masking, focus book); a roll-clean companion field is a candidate (additive), not made.

## 2026-12-18 (cybersecurity timing; revisions roll-clean)

- **Store revisions are fiscal-year-roll clean from this date** (panel store `fy_roll`): 5.4% of 3-month EPS revisions on the store
  were a year of growth booked at a fiscal-year report (NASDAQ:MU +141.9% raw vs +2.7%). Lane, signal-lab and alpha-model records read
  before 18 Dec that used `eps_rev_*` / `rev_rev_*` carried those rows; re-read a revision lane before citing an old number.
- **Cyber cluster (theme cyber + NYSE:RBRK, NASDAQ:NTSK, NASDAQ:SAIL, NASDAQ:FFIV; 17 names on the US $2B+ store, day-local lane recipe
  `logs/canvases/20261218/lane_cyber.json`):** +10.2 pp over the median name at 28 days all year (t 3.4, hit 70%); rich (forward
  earnings yield in the bottom fifth vs its industry) +11.0 (t 3.3). The premium is fading: rich + month in the top fifth +4.4 (halves
  +6.2 / +1.9); rich + extended + estimates rising -0.2 (recent half -1.9); rich and within 5% of the 52-week high -0.9 overall and
  **-5.5 pp in the recent half** (p of -10% in 28 days 17%). Extended 4-15 days after a print kept running (+12.7, t 2.0, 75% hit).
  Floor-wide, extended names into a print lost 4.2 pp in the recent half.
- **The December cyber move is a re-rating:** multiple change vs next-FY EPS forecast change over the 7-month window: NASDAQ:PANW +182% vs
  +16% (richest multiple of the window, 8.8% over the street), NYSE:S +157% vs +1.5%, NASDAQ:OKTA +183% vs +5%, NASDAQ:CRWD +154% vs +4%,
  NASDAQ:TENB +187% vs +17%; NASDAQ:KLAC the opposite (-35% vs +51%). No cyber print before NASDAQ:FFIV (26 Jan); the cluster prints
  early Feb to mid-Mar. Read: the reckoning is a timing short for the February prints with a trigger (a close under the band low),
  not a short into a leading group; one store year, 17 names: direction, not proof.
- OUTSIDE 23 Nov: NASDAQ:CRWD agreed to buy NASDAQ:ZS (1.135 CRWD per ZS, about $43.9B, close in the second half of CRWD's FY2028); on
  18 Dec the spread was 1.5% (less than cash to the close).

## 2026-12-22 (dips, catch-up, sell-and-rebuy, missed winners, own execution)

Store 2026-03-29..12-22, US $2B+ (575k name-days; 28-day labels to 24 Nov, 56-day to 27 Oct); depth = close vs the 60-file high (one split_seq); AI = ai_buildout + hyperscalers (+ chips_semicap in the dip lab). Excess = vs the day's floor median; t over non-overlapping calendar blocks. In-sample, two AI drawdowns (April, October-November): direction, not proof.
- **Depth by cluster (dip lab `cells`, AI incl. chips_semicap):** AI 15-40% under the high -3.1 to -5.7 pp at 28 days and -7.0 to -10.0 at 56 (0-2 of 7 months positive at 56), still -1.2 to -3.6 with estimates rising; with estimates rising 40-50% under +2.0 and 50%+ under +14.9 at 28 days (n 462, thin). Lane book (shared cluster, no semicap): `ai_deep_dip_rev` (40%+ under, estimates up) +5.3 at 28 days, 27% of its rows top-decile winners (lift 2.7). Outside AI 15-25% / 25-35% under with estimates rising +2.1 / +3.1 (t 3.3 / 3.7, 6 of 6 months) and +3.7 / +5.8 at 56; small caps $0.5-2B the same (+1.7, t 3.8).
- **Entry plans (AI episodes, first close 20% under):** one buy -10.0% at 56 days (31% up); an equal-dollar ladder at 20/30/40% -4.9% on the dollars deployed (44% filled every rung); the knife at -40% -7.0%; the confirmed bounce (first 10-file high while 25% under, about 17% off the low) -14.0% (21% up). Outside AI one buy +2.3%, the ladder +5.1%.
- **Sell and rebuy vs hold (`rebuy`):** an AI bounce in a downtrend (20%+ under, 12% off the 20-file low) held -9.9% over 28 days; selling with a rebuy 10% lower beat holding by +5.2 points (filled 74%), 15% lower +7.4 (59%), 6 of 8 months; at 56 days +6.4 / +9.3 (filled 89% / 80%); it failed in April 2026 (V-shaped: the rebuy did not fill, misses of 30%+). Outside AI selling a 12% loser cost 1.5-2.6 points against holding (the dip recovered).
- **Peer catch-up (lane `peer_catchup`):** outside AI, a cash-positive name 5-15 points behind its industry on the month, in an industry in the top 40% of the day's industries, revisions at least as good as peers: +2.2 pp at 28 days (t 3.9, both halves), +3.3 to +3.8 at 56; cheaper than peers +2.5 (t 4.6). The effect grows with the industry's heat and fades past a 15-point lag; laggards that burn cash lost -2.9 / -6.8; inside AI laggards kept lagging (-3.7). Confirms the 17 Dec laggard-lane read with the standing recipe.
- **Estimates turning up** (3-month revision positive, negative 10 files earlier) 10-20% under the high: +2.3 (60% hit, 5 of 5 months); 20%+ under +4.3 at 28 days (thin).
- **Short side:** AI bounce 25%+ off the 60-file low while still 25%+ under the high: -9.9 pp at 28 days, -15.4 at 56 (estimates cut -14.9 / -21.2; estimates up still -5.5 / -5.6); richer than peers with estimates cut and a +5% month -2.7 at 56 (0 of 5 months); a hot-industry laggard burning cash -6.8 at 56.
- **Missed winners** (top 10% of 28-day excess per day): the existing long lanes flagged 35.6% of them before the move at 12.5% precision (9.4% of their names became bottom-decile losers, base 10%); the new candidates flagged 12.3% at 15.6% precision with 8.5% losers; together 37.7%. The 62% nobody flagged were higher-volatility (rvol 3.1 vs 2.2), more often cash burners (39% vs 23%) and rarely had estimates rising (14% vs 34%): chasing that profile (big days, cash-burn movers) lifted losers as much as winners.
- **Neocloud basket (downside `baskets`):** NASDAQ:MU 0.60 and NASDAQ:SNDK 0.73 basket beta with the market held; the Book's median on the basket's worst 5-file windows -$7.4k (-4.9% of NAV), worst -$9.8k.
- **Own execution (execution ledger, 157 fills since 1 Sep):** buys 35%+ under the 60-file high +4.1% at 28 days and +6.6% to now; 0-35% under -5.6 to -10.2 at 28 days; on-plan buys 21% of buy dollars; buys against the call (PASS / EXIT / NO_ADD) -9.3% at 28 days; sales were followed by a median rise.

Changed: lane book frame fields (`window_fields`, `row_fields`, `industry`), the `state` lane side and ten lanes; the dip lab (`dip-lab`, refresh suite, page, board `dip_*` columns); the execution ledger (`execution-ledger`, refresh suite, dip-lab Execution tab); downside `baskets` (neocloud theme); focus-book right-tail legs (`tail +20% at the mark`); board cycle columns (`cyc_*`); `deterioration_playbook.md` section 6.

## 2026-12-22 15:41 UTC update (day state, the outside-AI case, token audit)

Store 2026-03-29..2026-12-22 (181 files; the 22 Dec file is the 15:15 UTC in-session scan), US $2B+, excess over the median floor name. In-sample.

- **Not a global down day:** at 15:15 UTC the median US name -0.1% (cap-weighted -0.7%), the AI cluster's median -2.06%, Europe +0.48% (76% of names up), Asia -0.69% (TWSE -2.4%, KRX -2.5%, TSE +0.3%). Semiconductors fell in every region (US -4.8%, Europe -3.7%, Asia -3.6%): a global chip day on the export bill (OUTSIDE), with oil, insurers, staples, managed care and defense holding up.
- **Day state (dip lab `day_cells`, new):** 21 `ai_rotation` days (AI median <= -2%, the rest >= -0.6%): the AI names that fell most (tercile 1 within the cluster) led the next 7 days by +5.01 pp (t 2.96, 70% of days), +5.45 on heavy relvol (t 3.41); 28 days +1.65 (t 1.43, 50%). The AI names that fell least: +0.19 / -0.13. Outside AI, the names that fell most +0.80 at 7 days (t 2.84). 9 `mkt_down` days (median -1.0 to -1.5%): the AI names that fell most on heavy volume -4.0 at 7 days and -12.1 at 28 (0 of 9 days positive). 5 `mkt_sharp_down` days: the AI names that fell most +5.9 / +18.3 (5 of 5 days; too few days for a t). The research pass (quintiles) agreed in sign: what "holds up" on a sharp down day lagged afterwards; on a moderate down day the heavy-volume losers kept falling.
- **Depth cells re-read (cluster now includes chips_semicap):** AI 15-25% under the 60-file high -3.1 / -7.1 pp at 28 / 56 days; 25-35% -5.7 / -9.8; 35-40% -4.4 / -10.1; 40-50% -0.1 / -6.5; 50%+ +6.6 / -2.9 (1 of 6 months positive at 56). No AI depth bucket paid at 56 days.
- **Outside-AI case:** the lanes peer_catchup_cheap (+2.51 pp at 28 days, t 4.58), peer_catchup (+2.23, t 3.88), quality_cash (+1.82, t 3.70) and dip_rising_estimates (+2.03, t 3.46) hold in both store halves; their large-cap names move against the AI cluster (correlation -0.16 to -0.39 over 120 files; the Book's AI lines 0.66-0.85) with market betas near 0. The single-name tickets on the same names are flat to negative against cash (-$5 to -$11 per $2.5k at 28 days): the edge is the lane held with wide kills, not a swing.
- **Book AI risk:** AI-beta dollars (mark x beta to the AI median, 120 files) about $128.9k: a -10% AI-cluster move costs about $12.9k (8.6% of NAV); NASDAQ:MU (beta 1.97), NASDAQ:SNDK (2.51), NASDAQ:AMAT (1.79) and NASDAQ:KLAC (1.74) carry two thirds. The cap-weighted floor's beta to the AI median is 0.38.
- **Data checks:** NYSE:HEI.A's street price (393.8) matches NYSE:HEI's target (HEI 353.05): the class-A upside is overstated about 4x. The alpha model ranks nearly every large cap decile 10 (weights are size): not evidence for a name.
- **Token audit (transcripts):** 21 Dec Daily 56 calls at a 449-609k context (29.2M cache-read tokens) on an uncompacted session; 22 Dec Daily 109 calls at 118-352k (24.9M); outputs were mostly tool inputs (a 62k-character judgment write). Shipped: `tv_scan_cli.py digest` (48 KB for 18 suites + 70 update lines, one read) and `judgment-merge` (a 39 KB patch instead of a 211 KB rewrite).

Changed: dip lab `day_state` (recipe, `day_states` / `day_cells` tables, `day_*` live columns, highlights, page tab Day state, tests); new `pack_digest` (CLI `digest`, recipe, refresh suite) and `json_merge` (CLI `judgment-merge`) with tests.

## 2026-12-22 19:55 UTC update (rotation-day cell x the bounce zone)

Store 2026-03-29..2026-12-22 (181 files), dip lab cluster and day classes; read-only check on the dip lab's own frame. On the 21 ai_rotation days (20 with 7-day labels), AI names that fell most (bottom third of the day's AI moves):

- not in the lane book's ai_bounce_zone (20%+ under the 60-file high and 12%+ off the 20-file low): +5.20 pp over the floor median at 7 days (t 3.15, 70% of days), +5.50 on heavy volume (t 3.45, 75%); 28 days +1.84 / +2.48 (t 1.5 / 1.6).
- in the bounce zone: +1.66 at 7 days (t 0.82, 39% of days), +0.26 at 28. The rebound edge belongs to names that have not already bounced.
- by depth at 7 days: 50%+ +8.30 (t 3.4; 28 days +7.78, t 1.53), 40-50% +5.48 (t 1.95), 35-40% +4.42 (t 2.05), 25-35% +3.10 (t 1.43), 15-25% +4.06 (t 2.43); at 28 days 25-40% turns negative (-1.69 / -5.20).

Reading: a 7-session swing in the not-bounced fell-most names, not a build; exit by the 7th close. Applied on 22 Dec to NASDAQ:TER and NASDAQ:LRCX (focus book, Chip rebound tab, scan `ai_rotation_swing`).

Data note: the 19:41 UTC holdings run marked XETR:VUAA at 169.19 GBP from another listing ($180.86) because the ETF price lookup falls back to a bare-ticker match (`trading_view_holdings_scoring_analysis.py` near line 2290) when the session scan holds no XETR row; NAV read about $6.3k high on that run. Fixed the same evening on the operator's request: both ETF queries (`_fetch_etf_book_rows`, `_fetch_etf_raw_close_rows`) now rank the exact EXCHANGE:TICKER first and take another exchange's listing only for a line with no exchange and one such listing (`_listing_match_sql`, test `TestEtfListingMatch`). The 15:22 run had also taken EURONEXT:VUAA (same currency, so it went unseen); the 20:40 re-mark reads XETR:VUAA at 132.255 EUR.
