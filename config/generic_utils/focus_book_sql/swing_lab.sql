-- Swing lab: where +10% swings came from. Start states on the panel store (US floor, {MCAP_FLOOR}+), the +10% / -7% long
-- ticket and the -10% / +7% short ticket read on closes over 28 days. Splits: regime (starts before / since {REGIME_SPLIT}),
-- volatility band, the AI cluster vs the rest. Counts and means only: no ranking, no score.
WITH f AS (
  SELECT f.symbol, f.as_of, f."close" AS c, f.split_seq, f.atrp, f.rsi, f.vs20, f.vs50, f.vs200, f.r_1w, f.hi_prox, f.fcf_margin, f.opm,
    f.eps_rev_3m, f.pt_up, f.relvol, ({AI_CASE}) AS ai
  FROM features f
  WHERE f.exchange IN ({EXCH}) AND f.mcap >= {MCAP_FLOOR} AND f."close" > 0
), s AS (
  SELECT * FROM f WHERE as_of <= (SELECT max(as_of) FROM f) - INTERVAL 28 DAY
), p AS (
  SELECT s.symbol, s.as_of, (g.as_of - s.as_of) AS dd, g.c / s.c - 1 AS r, s.atrp
  FROM s JOIN f g ON g.symbol = s.symbol AND g.split_seq = s.split_seq AND g.as_of > s.as_of AND g.as_of <= s.as_of + INTERVAL 28 DAY
), t AS (
  SELECT symbol, as_of,
    min(dd) FILTER (WHERE r >= 0.10) AS d_up10,
    min(dd) FILTER (WHERE r <= -0.07) AS d_dn7,
    min(dd) FILTER (WHERE r <= -0.10) AS d_dn10,
    min(dd) FILTER (WHERE r >= 0.07) AS d_up7,
    min(dd) FILTER (WHERE r <= -2.5 * atrp / 100) AS d_atr,
    arg_max(r, dd) AS r_end, max(r) AS mfe, min(r) AS mae
  FROM p GROUP BY symbol, as_of
), m AS (
  SELECT s.*, t.d_up10, t.d_dn7, t.d_dn10, t.d_up7, t.d_atr, t.r_end, t.mfe, t.mae,
    CASE WHEN s.as_of < DATE '{REGIME_SPLIT}' THEN 'before' ELSE 'since' END AS regime,
    CASE WHEN s.atrp < 2.5 THEN 'vol <2.5' WHEN s.atrp < 4 THEN 'vol 2.5-4' ELSE 'vol 4+' END AS volb,
    (coalesce(s.fcf_margin, 0) >= 10 AND coalesce(s.opm, 0) >= 15) AS q,
    CASE WHEN d_up10 IS NOT NULL AND (d_dn7 IS NULL OR d_up10 < d_dn7) THEN 10.0
         WHEN d_dn7 IS NOT NULL AND (d_up10 IS NULL OR d_dn7 <= d_up10) THEN -7.0 ELSE 100 * r_end END AS long_ret,
    CASE WHEN d_dn10 IS NOT NULL AND (d_up7 IS NULL OR d_dn10 < d_up7) THEN 10.0
         WHEN d_up7 IS NOT NULL AND (d_dn10 IS NULL OR d_up7 <= d_dn10) THEN -7.0 ELSE -100 * r_end END AS short_ret
  FROM s JOIN t USING (symbol, as_of)
), g AS (
  SELECT 'all names' AS state, 'any' AS side, * FROM m
  UNION ALL SELECT 'dip in uptrend (under 20-day, over 50-day)', 'long', * FROM m WHERE vs20 < 0 AND vs50 > 0
  UNION ALL SELECT 'dip in uptrend + quality (Q)', 'long', * FROM m WHERE vs20 < 0 AND vs50 > 0 AND q
  UNION ALL SELECT 'dip in uptrend + estimates rising', 'long', * FROM m WHERE vs20 < 0 AND vs50 > 0 AND coalesce(eps_rev_3m, 0) >= 3
  UNION ALL SELECT 'at the 50-day (within 2%)', 'long', * FROM m WHERE abs(vs50) <= 2
  UNION ALL SELECT 'washout week (-8% or worse)', 'long', * FROM m WHERE r_1w <= -8
  UNION ALL SELECT 'washout week + quality (Q)', 'long', * FROM m WHERE r_1w <= -8 AND q
  UNION ALL SELECT 'washout week + estimates rising', 'long', * FROM m WHERE r_1w <= -8 AND coalesce(eps_rev_3m, 0) >= 3
  UNION ALL SELECT 'oversold (RSI under 35)', 'long', * FROM m WHERE rsi < 35
  UNION ALL SELECT 'trend: over 20 / 50 / 200-day, RSI under 70', 'long', * FROM m WHERE vs20 > 0 AND vs50 > 0 AND vs200 > 0 AND rsi < 70
  UNION ALL SELECT 'breakout: within 3% of the 52-week high, volume 1.5x', 'long', * FROM m WHERE hi_prox >= 0.97 AND relvol >= 1.5
  UNION ALL SELECT 'downtrend: under the 50- and 200-day', 'long', * FROM m WHERE vs50 < 0 AND vs200 < 0
  UNION ALL SELECT 'stretched (RSI 70+ or 20%+ over the 50-day)', 'short', * FROM m WHERE rsi >= 70 OR vs50 >= 20
  UNION ALL SELECT 'stretched + estimates cut', 'short', * FROM m WHERE (rsi >= 70 OR vs50 >= 20) AND coalesce(eps_rev_3m, 0) < 0
  UNION ALL SELECT 'stretched + estimates cut + above the street', 'short', * FROM m
    WHERE (rsi >= 70 OR vs50 >= 20) AND coalesce(eps_rev_3m, 0) < 0 AND pt_up IS NOT NULL AND pt_up <= 0
  UNION ALL SELECT 'stretched + estimates rising', 'short', * FROM m WHERE (rsi >= 70 OR vs50 >= 20) AND coalesce(eps_rev_3m, 0) >= 3
), cuts AS (
  SELECT state, side, regime, 'all' AS cut, * EXCLUDE (state, side, regime) FROM g
  UNION ALL SELECT state, side, regime, volb, * EXCLUDE (state, side, regime) FROM g
  UNION ALL SELECT state, side, regime, CASE WHEN ai THEN 'AI cluster' ELSE 'outside AI' END, * EXCLUDE (state, side, regime) FROM g
  UNION ALL SELECT state, side, 'all', 'all', * EXCLUDE (state, side, regime) FROM g
  UNION ALL SELECT state, side, 'all', volb, * EXCLUDE (state, side, regime) FROM g
  UNION ALL SELECT state, side, 'all', CASE WHEN ai THEN 'AI cluster' ELSE 'outside AI' END, * EXCLUDE (state, side, regime) FROM g
)
SELECT state, side, regime, cut, count(*) AS n, count(DISTINCT as_of) AS n_days, count(DISTINCT symbol) AS n_names,
  round(avg((d_up10 IS NOT NULL)::INT), 3) AS p_up10,
  round(avg((d_up10 IS NOT NULL AND d_up10 <= 14)::INT), 3) AS p_up10_14d,
  round(avg((d_up10 IS NOT NULL AND (d_dn7 IS NULL OR d_up10 < d_dn7))::INT), 3) AS p_up10_first,
  round(avg((d_dn7 IS NOT NULL AND (d_up10 IS NULL OR d_dn7 <= d_up10))::INT), 3) AS p_dn7_first,
  round(avg((d_up10 IS NOT NULL AND (d_atr IS NULL OR d_up10 < d_atr))::INT), 3) AS p_up10_before_atr,
  round(avg((d_atr IS NOT NULL)::INT), 3) AS p_atr_stop,
  round(median(d_up10), 0) AS days_up10_med,
  round(avg(long_ret), 2) AS long_ret, round(avg(short_ret), 2) AS short_ret,
  round(100 * avg(r_end), 2) AS r_28d, round(100 * median(mfe), 1) AS mfe_med, round(100 * median(mae), 1) AS mae_med,
  round(avg((d_dn10 IS NOT NULL)::INT), 3) AS p_dn10,
  round(avg((d_dn10 IS NOT NULL AND (d_up7 IS NULL OR d_dn10 < d_up7))::INT), 3) AS p_dn10_first
FROM cuts GROUP BY state, side, regime, cut
ORDER BY side, state, regime, cut
