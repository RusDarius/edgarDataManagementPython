# Edge and risk profile: what the data pays for, what risk it carries, what data to add (14 Dec 2026)

Follows `data_integrity_and_edge_20261212.md` (sections 6 and 7: the store fields, outside flow and basket lab). The question here is the operator's: **active management, not trading.** Returns are mostly paid for risk taken. Which risks pay, how much of each does the Book carry, and what risk profile can a better-built book aim for? Then: how to develop edge with the data we have and the data we can reach.

Status: research. Nothing here changes the daily flow. Section 8 lists the decisions.

## 0. Short answer

1. **The Book today is mostly one bet.**
   - The 11 store-covered stock lines (63% of NAV) moved with the AI cluster factor month by month: +39% in April and +34% in May, −14.5% in July and −18% in October.
   - Backcast with today's weights, the stock lines had 57.5% volatility, beta 2.6 to the cap-weighted US market and a −44% drawdown. At NAV level (cash 37%): 36% volatility, beta 1.6, −29.5% drawdown.
   - NASDAQ:MU (19% of NAV) carries 47% of the Book's risk, and NASDAQ:SNDK (7.5%) another 21%.
2. **What paid per unit of risk in 2026** was cash-backed quality and funded buybacks.
   - About +35% annualised against +12% for the market, with lower volatility (15–16%), beta 0.5–0.7 and drawdowns of −8% to −10%.
   - After a factor regression they show no significant stock-specific alpha (t about 1). They are the quality / value / low-volatility premia, which have 60 years of evidence behind them.
3. **2026 had one axis.** AI / momentum / high beta stood against value / quality / low volatility, with factor correlations of 0.8–0.9. The quality core and the AI sleeve are negatively correlated (−0.77). That makes the core the natural diversifier of the conviction sleeve.
4. **Long-run calibration.**
   - The 2026 numbers are a regime outcome, not a forecast.
   - Fama-French 1963 – Oct 2026: a quality tilt on the market lifted the Sharpe ratio over cash from 0.47 to 0.71 and cut the longest underwater stretch from 72 to 41 months. The long/short factor premia alone are 2–4% a year, with decade-long droughts. After publication they shrink by roughly a third to a half.
   - Leverage on the market (2×) kept the Sharpe ratio at 0.47 and had a −79% drawdown.
5. **A better profile is within reach.** Keep the conviction sleeve, but size it by a risk budget, and put the core in cash-backed quality.
   - In this window, 30% of NAV in today's lines + 50% in a quality core + 20% cash would have earned the same return as the Book (36% vs 35%), with 21% volatility instead of 36%, a −15% drawdown instead of −30%, and beta 1.1 instead of 1.6.
   - Long-run, the honest target is a Sharpe ratio of 0.8–1.0, with drawdowns about half the Book's. It is not a 15–35% alpha.

## 1. Method and caveats

- **Data.** The panel store, US NASDAQ / NYSE / AMEX stocks and DRs at $500M+ (about 2,750 names a day), 29 Mar – 9 Dec 2026: 171 daily returns from the store's 1-day labels, clipped at −50 / +100%, spike closes skipped.
- **Portfolios.** Formed on the first store day of each month and held through the month. Equal weight, except the cap-weighted market. Basket rules are the basket lab's own (`config/generic_utils/basket_lab.json`, via `basket_lab.build_frame`).
- **Factors.** Top 30% minus bottom 30% on the floor:
  - size (market cap);
  - value (earnings, sales and FCF yield ranks);
  - momentum (12-1 month);
  - quality (gross margin, ROE, FCF margin, low accruals and F-score ranks);
  - low volatility (ATR%);
  - AI (the lane book's AI cluster minus the rest).
- **Regression.** Daily returns over cash (4.75% a year, the operator's brokerage rate) on the factors and the cap-weighted market, with Newey-West t (5 lags).
- **The Book.** Today's weights from pack `briefing_pack_20261211_1816_utc_12f87743`: 11 of 13 lines are on the store (63% of NAV). This is a backcast, so **the return is flattered by hindsight**: the lines and weights are today's, and they include the winners' growth. The risk figures (volatility, beta, factor loads, risk shares) are the reliable read.
- **Limits.** One window, mostly one regime: an AI rally in April–May, then two AI sell-offs in July and October. No costs. Names that left the store drop out (slight survivorship).
- **Long-run.** Fama-French monthly factors July 1963 – October 2026 (Kenneth French data library): market, SMB, HML, RMW (profitability, the academic quality factor), CMA (conservative investment) and momentum.
- **Scripts.** `risk_profile.py` and `ff_longrun.py` were read-only scratch studies. Promoting them into a tool is decision 1.

## 2. The Book's risk today

| | Stock lines (today's weights, 100%) | NAV (lines 63% + cash 37%) |
|---|---|---|
| Volatility (annualised) | 57.5% | 36.3% |
| Beta to the cap-weighted market | 2.59 | 1.63 |
| Max drawdown in the window | −44.4% | −29.5% |
| Worst month | −18.4% | −11.7% |
| Sharpe over cash | 0.88 | 0.88 |
| Share of daily variance explained by factors | 81% | |
| Alpha after factors | +34% a year, t 1.3 (not significant; hindsight weights) | |
| Factor loads (t) | AI 0.56 (4.0), low volatility −0.90 (−2.8), momentum 0.83, market 0.96 | |

**Risk share per line** (each line's contribution to the Book's variance, daily covariance over the window):

| Line | % of NAV | % of Book risk | Volatility | AI load |
|---|---|---|---|---|
| NASDAQ:MU | 19.0 | 47.0 | 95% | 0.85 |
| NASDAQ:SNDK | 7.5 | 21.4 | 117% | 0.47 |
| NYSE:ANET | 8.0 | 9.1 | 62% | 0.96 |
| NASDAQ:MCHP | 4.6 | 5.5 | 60% | 0.67 |
| NYSE:RDDT | 5.0 | 4.3 | 80% | −0.13 |
| NASDAQ:FSLR | 4.8 | 3.4 | 54% | 0.37 |
| NASDAQ:NXPI | 3.3 | 3.3 | 58% | 0.80 |
| NASDAQ:NVDA | 2.6 | 2.6 | 59% | 0.58 |
| NASDAQ:GOOG | 6.2 | 2.1 | 40% | 0.02 |
| NASDAQ:BIDU | 1.4 | 0.7 | 47% | −0.26 |
| NYSE:DY | 0.7 | 0.7 | 65% | 0.77 |

**Month by month** (% per month; the factors are long / short spreads):

| Month | Market (cap-weighted) | AI factor | Quality factor | Quality core (`long_union`) | Book's lines |
|---|---|---|---|---|---|
| Apr | +9.8 | +15.1 | −3.7 | +7.3 | +39.4 |
| May | +5.0 | +12.2 | −1.6 | +3.7 | +34.3 |
| Jun | −1.8 | −6.4 | +3.0 | +3.8 | −0.2 |
| Jul | −0.2 | −12.0 | +6.8 | +3.5 | −14.5 |
| Aug | +1.0 | −5.6 | +0.3 | +1.3 | +6.8 |
| Sep | −0.4 | +6.0 | +2.2 | −2.7 | +1.4 |
| Oct | −1.8 | −16.3 | +8.6 | +6.8 | −18.4 |
| Nov | −2.1 | +0.6 | −0.4 | −2.2 | −6.7 |
| Dec (to 9th) | −4.5 | −3.3 | +1.8 | −3.4 | −6.6 |

**Reading.**
- The Book's return is an exposure, not a pick: four fifths of its daily moves are the AI factor, momentum and high volatility. That is a legitimate conviction, but it is one bet.
- Two memory lines are two thirds of its risk. Their volatility is 95% and 117% a year, so a normal bad month for them moves NAV more than every other line together.
- The long-run analog of a beta-2.6 line set is worse than 2× the market, which had a −79% drawdown and 155 months underwater since 1963.

The standing rules stay. There are no sales at a loss on NASDAQ:MU / NASDAQ:GOOG (kill = exit), and the hedge engine is the tool for insuring a held line without selling it. What changes is how new money is sized: by risk share, not by dollars (section 5).

## 3. What paid per unit of risk in 2026 (store, $500M+ floor)

| Basket (monthly, equal weight) | Names | Return a year | Volatility | Sharpe over cash | Max drawdown | Beta | Excess vs EW floor | Alpha after factors (t) | Excess 1st / 2nd half |
|---|---|---|---|---|---|---|---|---|---|
| Market, cap-weighted | all | 11.7 | 16.6 | 0.46 | −13.5 | 1.00 | −0.7 | | −3.9 / +2.4 |
| Quality core `long_union` (accrual quality or funded buybacks) | 764 | 34.6 | 15.6 | 1.68 | −9.0 | 0.66 | +17.7 | +10.0 (1.2) | +11.9 / +23.5 |
| Shareholder yield | 598 | 36.9 | 15.5 | 1.79 | −8.2 | 0.52 | +19.4 | +8.6 (1.0) | +12.5 / +26.3 |
| Lane `quality_cash` | 274 | 40.2 | 18.8 | 1.64 | −9.4 | 0.74 | +22.3 | +3.7 (0.4) | +16.6 / +28.0 |
| Magic formula | 206 | 28.8 | 14.4 | 1.50 | −9.0 | 0.58 | +13.2 | +5.7 (0.7) | +4.1 / +22.2 |
| Value + quality | 546 | 28.0 | 14.4 | 1.45 | −8.2 | 0.52 | +12.5 | +5.3 (0.8) | +9.5 / +15.5 |
| Accrual quality | 253 | 32.1 | 20.0 | 1.26 | −12.7 | 0.97 | +16.6 | +8.9 (1.0) | +16.6 / +16.7 |
| Low volatility + quality | 527 | 12.7 | 11.4 | 0.69 | −6.1 | 0.35 | −0.6 | +3.3 (0.4) | −13.0 / +11.6 |
| S&P 500-like eligible | 388 | 15.2 | 13.6 | 0.76 | −8.8 | 0.74 | +1.9 | +3.6 (0.5) | −14.0 / +17.7 |
| Red flags `short_union` (accrual trap, offerings and new 13D under $10B, late filers) | 270 | −18.6 | 28.5 | −0.75 | −34.5 | 1.47 | −29.7 | −10.1 (−1.3) | −8.8 / −50.3 |
| Long core − red flags | | 56.5 | 22.7 | 1.88 | −12.0 | −0.81 | +34.2 | +15.3 (2.3) | −30.0 / +97.7 |
| Same, beta-neutral (0.45 short per 1 long) | | 45.4 | 12.9 | 2.61 | −3.8 | 0.00 | +25.1 | +12.4 (1.9) | −7.0 / +56.9 |

Factor premia in the window: quality +25% a year (t 1.3), value +21%, market +12.5%, size −5%, momentum −5%, low volatility 0, AI −15% (34.5% volatility). Quality, value and low volatility correlate 0.8–0.9 with each other and −0.8 with AI.

**Reading.**

- **The long baskets beat the market mainly on risk, not on alpha.** Their excess over the floor is about 80% explained by factor loads. Their gain for an active manager is the same or a higher return with half the drawdown and beta well under 1. That is "risk-adjusted and consistent", which is what the operator asks for.
- **The long/short spread is regime-dependent.** It lost in the AI rally (first half −30% a year) and made everything in the two AI sell-offs (+11% in July, +20% in October). The short side has beta 1.5 and sits in small and mid caps. It is a hedge for an AI-heavy book more than a standalone edge.
- **Concentration matters.**
  - Random 20-name books drawn each month from the quality core: median excess +17% a year, but the 10th–90th percentile spread ran from 0% to +35%. Volatility rose from 15.6% to about 19%.
  - The 20 largest quality names earned only +10% (excess −2.4%). The effect sat in mid caps, not mega caps.
  - The top 20 by quality composite earned +35% with 22.6% volatility. The top 20 by buyback + FCF yield earned +52% with 23.6% volatility.
  - Monthly turnover: 14% of names (core), 19% (top 20).
- **The S&P-like eligibility basket** tracked the market. Index rules are not an edge.

## 4. Long-run calibration (Fama-French, July 1963 – October 2026, monthly)

| Series | Period | Return a year | Volatility | Sharpe over cash | Max drawdown | Worst 12 months | Longest underwater (months) | 12-month windows positive |
|---|---|---|---|---|---|---|---|---|
| Market | 1963– | 11.5 | 15.4 | 0.47 | −50.3 | −42.6 | 72 | 78% |
| Market + ½ RMW + ½ CMA (quality / conservative tilt) | 1963– | 14.5 | 14.2 | 0.71 | −43.1 | −35.5 | 41 | 83% |
| Market + ⅓ (RMW + HML + momentum) | 1963– | 16.1 | 14.6 | 0.80 | −43.0 | −38.1 | 52 | 86% |
| 2× market | 1963– | 18.7 | 30.8 | 0.47 | −79.0 | −70.3 | 155 | 73% |
| RMW (profitability, long / short) | 1963– | 2.9 | 8.0 | 0.37 | −41.8 | −37.7 | 141 | 67% |
| HML (value) | 1963– | 3.6 | 10.3 | 0.35 | −57.8 | −35.2 | 238 | 60% |
| Momentum | 1963– | 7.1 | 14.6 | 0.49 | −57.8 | −56.5 | 215 | 73% |
| Market | 2015– | 13.8 | 15.4 | 0.76 | −24.8 | −19.8 | 23 | 78% |
| Market + ½ RMW + ½ CMA | 2015– | 14.5 | 15.5 | 0.81 | −23.4 | −10.5 | 12 | 84% |
| RMW | 2015– | 1.8 | 9.0 | 0.21 | −30.8 | −24.8 | 36 | 65% |
| HML | 2015– | −0.2 | 12.7 | −0.02 | −51.4 | −35.2 | 118 | 46% |

(Sharpe on long / short factors is mean over volatility; on long-only rows it is over cash.)

**What this says for the target.**

- Factor premia are real but small and patient: 2–4% a year long / short, with 10–20 year droughts.
- Published anomalies lose 26% of their return out of sample and 58% after publication (McLean and Pontiff, 97 predictors). Outside the US the post-publication decline is less clear (Jacobs and Müller, 241 anomalies, 39 markets).
- The quality factor had its worst US relative run in decades through 2025 and Q1 2026, while a narrow tech and semiconductor group led. It rebounded in Q2 2026 (Eastspring, Morningstar). Our store saw the same turn in July and October.
- The durable gain of a quality / value / momentum tilt is **consistency**: a Sharpe ratio over cash of 0.7–0.8 instead of 0.47, about half the longest underwater stretch, and more positive years.
- Excess return from tilts alone is a few percent a year long-run. A 15–35% excess is what 2026's regime paid, and it should not be budgeted.
- Picking can add on top. Managers' highest-conviction overweights beat the market and their own other holdings by about 2.8–4.5% a year (Cohen, Polk, Silli, "Best Ideas", gross of costs). They were small, high-beta, high-volatility growth names, which is the same risk family as the conviction sleeve.
- **Volatility timing is not the fix.** Volatility-managed versions of 103 equity strategies did not beat the unmanaged ones out of sample (Cederburg, O'Doherty, Wang and Yan, 2020). A multifactor conditional design held up net of costs (DeMiguel, Martín-Utrera and Uppal, 2024). The usable lesson is to size by risk, not to time factors.

## 5. The risk profile to aim for

**Three sleeves, sized by risk, not by dollars.**

| Sleeve | What it holds | Role | Risk budget (share of Book variance) |
|---|---|---|---|
| Core | Cash-backed quality and funded buybacks: `long_union` / lane `quality_cash` names, 20–30 of them in mid caps (or a quality / buyback fund as the cheap version; mega-cap-heavy quality indexes did not carry the 2026 effect) | The paid premia: lower beta, shorter drawdowns. In 2026 it rose in the AI sell-off months | 30–40% |
| Conviction | AI and catalyst names with a deep dive, bands and kills (today's lines) | The operator's edge and view; the return engine in an AI up-cycle | 50–60%, no single line above 20–25% of Book risk |
| Cash and hedges | Cash at the 4.75% hurdle; hedge engine plans (INSURE / HEDGE) on lines above their risk share | Drawdown control without selling at a loss | n/a |

**Target numbers (NAV).**

| Profile | Return a year | Volatility | Max drawdown | Beta | Sharpe over cash |
|---|---|---|---|---|---|
| Today (lines 63% + cash 37%), backcast | 35 | 36 | −29.5 | 1.6 | 0.88 |
| 30% today's lines + 50% core + 20% cash, backcast | 36 | 21 | −15 | 1.1 | 1.35 |
| 20% today's lines + 60% core + 20% cash, backcast | 34 | 17 | −11 | 0.9 | 1.53 |
| **Aim (long-run, honest)** | market + 3–8 | 18–22 | −20 in a 2026-like year, −35 in a 2008 | 0.9–1.2 | 0.8–1.0 |

**Rules the tools can check** (thresholds are the operator's; these are proposals):

1. **Size new money by risk share.** Use the line's volatility (store `rvol_20` or ATR%, implied volatility once collected) and its 5-session bad case (the `downside` / `event_risk` stress). A $5,000 starter in a 100%-volatility name carries the risk of $15,000 in a 33%-volatility name.
2. **Cap each line's risk share,** e.g. no line above 20–25% of Book variance. Today NASDAQ:MU is at 47%: no adds, and an INSURE / HEDGE plan from the hedge engine until its share falls. This is not a sale at a loss.
3. **Rebalance sleeves monthly to their risk budgets.** No timing of factor volatility.
4. **Red flags are an avoid list first.** Accrual trap, late filers, small-company offerings, new 13Ds under $10B and diluters: never a NEW / ADD on the long side. As shorts, they are a hedge for the AI sleeve once borrow is checked (decision 6), never a standalone budget.
5. **Treat the drawdown budget as a review trigger, not a forced sale.** At −10% NAV from the high, review sleeve risk shares. At −15%, the conviction sleeve goes to its floor via hedges and no new risk.
6. **Breadth vs concentration.** By the fundamental law, information ratio ≈ IC × √(independent bets) × transfer.
   - A 13-line book with about 156 bets a year needs a per-name IC of about 0.06–0.07 for an information ratio of 0.5.
   - Broad signals such as accruals and buybacks have cross-sectional ICs of 0.05–0.08 over 2,700 names. They are best harvested broadly, in the core sleeve.
   - Concentration needs per-name insight: catalysts, deep dives, print reads. That is what the conviction sleeve is for.

## 6. Developing the edge: data we have, data we can reach

Ranked by value for cost. "Evidence" is the published record; ours is the store test still to run.

### 6.1 With the data already here (no new source)

| # | What | Why | Cost |
|---|---|---|---|
| 1 | **Factor risk in `pathway`.** Daily factor returns on the store (the six above); each Book line's betas from returns, its risk share, sleeve risk shares; blends of today's Book with the core; the month table | The Book's risk in factor terms on every refresh, beside the tilt percentiles `pathway` already has | One module change, about 10 s a run (the study took 11 s) |
| 2 | **A core sleeve in the Daily:** `long_union` / `quality_cash` names with band, kill and the board's levels as the core candidates; the Daily budget's NEW slots can fill the core | The paid premia get a place in the plan, not only in research | Recipe and template work; no new data |
| 3 | **Avoid flags on every name row:** accrual trap, late filer, offering under $10B, new 13D under $10B, diluter (from `outside_flow` + store fields) in `stance` / `lookup` and as `event_risk` letters | The strongest store result was on the bad side (−20% to −55% a year) | Small |
| 4 | Monthly re-run of `basket-lab` and this study; a findings_log line | A mined basket earns trust only when the walk-forward turns; quality's regime turns show up month by month | Minutes |

### 6.2 Free, reachable by API

`holder_base_and_flow_plan.md` (Nov 2026, not built) already designs the holder side: 13F / N-PORT holders with an OpenFIGI CUSIP map, Bushee investor types, FINRA short interest on its settlement dates. `outside_flow` now covers that plan's Form 4, 13D / 13G and Reg SHO short-volume parts. Row 4 below is that plan's FINRA collector, and it belongs in `outside_flow` rather than a second store.

| # | Source | What it adds | Evidence | Notes |
|---|---|---|---|---|
| 1 | **SEC XBRL** (`data.sec.gov` companyfacts / frames, nightly `companyfacts.zip`; no key, descriptive user agent) | Fundamentals since about 2009 with filing dates: accruals (computed without TradingView's capex quirk), profitability, buybacks, investment, issuance | Accruals (Sloan), profitability (Novy-Marx; RMW), investment (CMA) | Frames keep the latest filed value. For point-in-time, use companyfacts' `filed` per fact. **Turns the one-year store into a 15-year test, once prices exist (6.3 #2)** |
| 2 | **EDGAR submissions API** (per company; the 8-K `items` field) | 8-K item codes: 4.02 non-reliance, 4.01 auditor change, 5.02 officer change, 2.06 impairment, 3.01 listing notice, 1.01 material agreement | Restatements and auditor changes are classic red flags | Fetch only the day's 8-K filers from the full index already read; check the `items` field on the first fetch |
| 3 | **SEC insider data sets back to 2015** (already parsed by `outside_flow`) | Three years of each insider's history, so trades can be classed routine vs opportunistic | Cohen, Malloy, Pomorski: opportunistic trades +82 bp a month, routine about 0. Our insider test used unclassified trades | About 40 quarterly zips, once |
| 4 | **FINRA equity short interest** (twice monthly, free files / API) | Short interest % of float, days to cover | Aggregate short interest is among the strongest market predictors (Rapach, Ringgenberg, Zhou); high-short-interest names underperform in the cross-section | Better than the daily short-volume share we have, which tested near zero |
| 5 | **FRED** (free key) | Credit spreads, curve, financial conditions | Context for when quality / defensive premia pay | A regime column beside the lanes, tested before any switch |
| 6 | **Kenneth French / AQR factor files** (free) | Long-run factor history, monthly refresh | Calibration (section 4) | Used here once |
| 7 | **Wikipedia pageviews** (free REST API, history since 2015) and **GDELT** (free news events, since 2015) | Attention and news volume / tone per company, with history (unlike TradingView headlines) | Attention spikes are followed by reversal | Company to article / entity mapping is the work |

### 6.3 With the operator's accounts or a paid tier

| # | Source | What it adds | Notes |
|---|---|---|---|
| 1 | **IBKR borrow data** (TWS API generic tick 236 shortable shares, fee rate tick; historical `FEE_RATE`; IBKR's daily short-stock file) | The borrow check before any short; fee rate as a signal (expensive-to-borrow names underperform) | Daily, forward collection. The account exists; the short-stock FTP file is a third-party report, to check |
| 2 | **Survivorship-free daily prices 2009+** (an EOD vendor tier that keeps delisted names; compare price and coverage before buying) | Lets 6.2 #1 test the core across 2009–2026 (GFC recovery, 2018, 2020, 2022) instead of one year | The single most valuable addition for the core's evidence |
| 3 | **Option implied volatility and skew** (IBKR market data subscription; historical `OPTION_IMPLIED_VOLATILITY`) | Forward-looking risk per line for sizing (rule 1); skew and IV spread as signals | The volatility smirk predicts returns up to six months (Xing, Zhang, Zhao); the IV spread is stronger than skew in later work |
| 4 | **LLM reading of 8-K press releases and headlines** (Claude API on Exhibit 99 text and the headline stream) | A news tone per event, with history where 8-K text exists (EDGAR, free) | LLM headline scores predicted next-day returns, more so in small stocks and after bad news (Lopez-Lira and Tang). Forward test about 3 months; cost per document |

## 7. What not to do

- Mine more combinations: the walk-forward lost 16% a year at 28 days.
- Read 2026's +17–35% as a forecast.
- Time factor volatility.
- Add leverage for return: 2× the market kept the Sharpe ratio and doubled the drawdown.
- Day-trade. No raw field passed field mining's tests at 7 days, and costs grow with turnover.
- Treat a red-flag short as a budget of its own before borrow is known.

## 8. Decisions for the operator

1. Add factor risk to `pathway` (6.1 #1): factor betas, line risk shares, sleeve blends.
2. A core sleeve in the Daily (6.1 #2) and its risk budget (section 5: 30–40% of Book risk?).
3. The line risk-share cap (rule 2): 20 or 25% of Book variance? Today NASDAQ:MU is at 47%.
4. Avoid flags on every name row (6.1 #3).
5. Data, in order: XBRL fundamentals + 8-K items + insider history (free, 6.2 #1–3); FINRA short interest (6.2 #4); IBKR borrow data (6.3 #1); a survivorship-free price source (6.3 #2, paid: compare vendors first).
6. The borrow check before any red-flag short (6.3 #1).

## Sources

- AQR, Quality Minus Junk factor data: https://www.aqr.com/Insights/Datasets/Quality-Minus-Junk-Factors-Monthly
- Eastspring, quality under pressure (2026): https://www.eastspring.com/insights/deep-dives/factor-narratives-quality-under-pressure-but-the-investment-case-remains-intact
- Morgan Stanley IM, factor investing endures: https://www.morganstanley.com/im/it-it/institutional-investor/insights/articles/factor-investing-endures.html
- McLean and Pontiff, Does academic research destroy stock return predictability?: https://Www.Gwern.net/doc/economics/2016-mclean.pdf
- Jacobs and Müller, anomalies across 39 markets: https://www.wiwi.hu-berlin.de/en/Professorships/bwl/finance/seminars/papers-fin-acc-res-seminars/17s/jacobs.pdf
- Cederburg et al., volatility-managed portfolios out of sample (summary): https://alphaarchitect.com/does-portfolio-timing-based-on-volatility-signals-outperform-buy-and-hold/
- DeMiguel, Martín-Utrera, Uppal, a multifactor perspective on volatility-managed portfolios: https://lbsresearch.london.edu/id/eprint/3716
- Rapach, Ringgenberg, Zhou, short interest and aggregate stock returns: https://econpapers.repec.org/RePEc:eee:jfinec:v:121:y:2016:i:1:p:46-65
- Xing, Zhang, Zhao, the individual option volatility smirk: https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/what-does-the-individual-option-volatility-smirk-tell-us-about-future-equity-returns/ECFD16BA9ACBDC8D577D1BD866FBEA72
- Volatility spread vs skew (Journal of Portfolio Management): https://repository.essex.ac.uk/11215/1/JPM_LIU.PDF
- Cohen, Polk, Silli, Best Ideas: https://personal.lse.ac.uk/polk/research/BestIdeas.pdf
- Cohen, Malloy, Pomorski, Decoding Inside Information: https://www.nber.org/papers/w16454
- Lopez-Lira and Tang, LLMs and return predictability: https://arxiv.org/abs/2304.07619v4
- Kenneth French data library: https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html
- SEC EDGAR APIs: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- FINRA equity short interest data: https://www.finra.org/finra-data/browse-catalog/equity-short-interest/data
- FINRA API catalog: https://developer.finra.org/catalog
- IBKR historical fee rate: https://www.interactivebrokers.com/docs/tws-api/doc/market-data-historical/historical-bar-what-to-show/fee-rate
- IBKR tick types: https://interactivebrokers.github.io/tws-api/tick_types.html
- Free news and attention sources (GDELT, Wikipedia pageviews): https://uufinance.github.io/data/other-sources/news-media/news/
