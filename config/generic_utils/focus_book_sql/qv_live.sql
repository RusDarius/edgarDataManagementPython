-- Today's quality-value lanes on the newest store file (US floor $2B+): quintiles of p_dvc, p_recov and fcf_yield, the count of
-- top / bottom quintiles and the depth under the 52-week high. Lane labels are positions, not scores.
WITH f AS (
  SELECT f.symbol, f.p_dvc, f.p_recov, f.fcf_yield, f."close" AS px_store, p.hi52
  FROM features f
  LEFT JOIN (SELECT as_of, symbol, max(hi52) AS hi52 FROM panel GROUP BY 1, 2) p ON p.as_of = f.as_of AND p.symbol = f.symbol
  WHERE f.as_of = (SELECT max(as_of) FROM features) AND f.exchange IN ({EXCH}) AND f.mcap >= 2e9
), q AS (
  SELECT *,
    CASE WHEN p_dvc IS NOT NULL THEN ntile(5) OVER (PARTITION BY p_dvc IS NULL ORDER BY p_dvc) END AS q_dvc,
    CASE WHEN p_recov IS NOT NULL THEN ntile(5) OVER (PARTITION BY p_recov IS NULL ORDER BY p_recov) END AS q_recov,
    CASE WHEN fcf_yield IS NOT NULL THEN ntile(5) OVER (PARTITION BY fcf_yield IS NULL ORDER BY fcf_yield) END AS q_fcf
  FROM f
), q2 AS (
  SELECT *,
    coalesce(q_dvc = 5, false)::INT + coalesce(q_recov = 5, false)::INT + coalesce(q_fcf = 5, false)::INT AS n_top,
    coalesce(q_dvc = 1, false)::INT + coalesce(q_recov = 1, false)::INT + coalesce(q_fcf = 1, false)::INT AS n_bot,
    CASE WHEN hi52 > 0 AND px_store / hi52 - 1 <= -0.30 THEN 'deep 30%+'
         WHEN hi52 > 0 AND px_store / hi52 - 1 <= -0.15 THEN 'mid 15-30%'
         WHEN hi52 > 0 THEN 'near <15%' ELSE 'n/a' END AS depth
  FROM q
)
SELECT symbol,
  CASE WHEN n_top >= 2 AND depth = 'deep 30%+' THEN 'LONG_DEEP_QV'
       WHEN n_top >= 2 AND depth = 'mid 15-30%' THEN 'LONG_MID_QV'
       WHEN n_top >= 2 THEN 'QV_NEAR_HIGH'
       WHEN n_bot = 3 THEN 'SHORT_BOTTOM_3'
       WHEN n_bot = 2 THEN 'SHORT_BOTTOM_2'
       ELSE 'OTHER' END AS qv_lane,
  n_top, n_bot, q_dvc, q_recov, q_fcf, depth, round(100 * (px_store / hi52 - 1), 1) AS dd_pct, round(fcf_yield, 2) AS fcf_yield
FROM q2
