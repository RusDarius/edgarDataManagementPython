-- Short lab: what stretched names did next on the panel store (US floor {MCAP_FLOOR}+), by stretch letters, with a software subset
-- and a "prints within 3 sessions" subset. S = RSI >= 70 or 20%+ over the 50-day, H = within 3% of the 52-week high, X = rich to its
-- industry (bottom fifth of the day on sales yield vs the industry), A = at or above the street target, E = 3-month EPS estimates cut,
-- B = 3-month run >= 40%. A short earns minus the return. Means and shares only.
WITH f AS (
  SELECT f.as_of, f.symbol, f.ind, f.rsi, f.vs50, f.r_3m, f.hi_prox, f.pt_up, f.eps_rev_3m, f.dte, f.sales_yield_ri,
    l.fwd_7d, l.fwd_28d, l.fwd_56d
  FROM features f JOIN labels l ON l.symbol = f.symbol AND l.as_of = f.as_of
  WHERE f.exchange IN ({EXCH}) AND f.mcap >= {MCAP_FLOOR}
), m AS (
  SELECT *, fwd_28d - median(fwd_28d) OVER (PARTITION BY as_of) AS xs_28d,
    (coalesce(rsi, 0) >= 70 OR coalesce(vs50, 0) >= 20) AS s, (coalesce(hi_prox, -99) >= -3) AS h,
    (percent_rank() OVER (PARTITION BY as_of ORDER BY sales_yield_ri) <= 0.2 AND sales_yield_ri IS NOT NULL) AS x,
    (pt_up IS NOT NULL AND pt_up <= 0) AS a, (coalesce(eps_rev_3m, 0) < 0) AS e, (coalesce(r_3m, 0) >= 40) AS b,
    ind IN ({SOFTWARE_INDS}) AS sw, (dte BETWEEN 0 AND 3) AS pp
  FROM f
), g AS (
  SELECT 'all names' AS bucket, * FROM m
  UNION ALL SELECT 'S or H (stretched or at the high)', * FROM m WHERE s OR h
  UNION ALL SELECT '(S or H) + X rich to industry', * FROM m WHERE (s OR h) AND x
  UNION ALL SELECT '(S or H) + X + A above street', * FROM m WHERE (s OR h) AND x AND a
  UNION ALL SELECT '(S or H) + A + E', * FROM m WHERE (s OR h) AND a AND e
  UNION ALL SELECT '(S or H) + X + A + E', * FROM m WHERE (s OR h) AND x AND a AND e
  UNION ALL SELECT '(S or H) + B 3m >= 40% + A', * FROM m WHERE (s OR h) AND b AND a
  UNION ALL SELECT 'software: all', * FROM m WHERE sw
  UNION ALL SELECT 'software: S or H', * FROM m WHERE sw AND (s OR h)
  UNION ALL SELECT 'software: (S or H) + X + A', * FROM m WHERE sw AND (s OR h) AND x AND a
  UNION ALL SELECT 'print in 0-3: all', * FROM m WHERE pp
  UNION ALL SELECT 'print in 0-3: S or H', * FROM m WHERE pp AND (s OR h)
  UNION ALL SELECT 'print in 0-3: (S or H) + (A or E)', * FROM m WHERE pp AND (s OR h) AND (a OR e)
)
SELECT bucket, count(fwd_28d) AS n_28d, count(DISTINCT as_of) FILTER (WHERE fwd_28d IS NOT NULL) AS n_days,
  count(DISTINCT symbol) FILTER (WHERE fwd_28d IS NOT NULL) AS n_names,
  round(avg(fwd_7d), 2) AS r_7d, round(avg(fwd_28d), 2) AS r_28d, round(median(fwd_28d), 2) AS med_28d, round(avg(xs_28d), 2) AS x_28d,
  round(avg(CASE WHEN fwd_28d < 0 THEN 1.0 ELSE 0.0 END) FILTER (WHERE fwd_28d IS NOT NULL), 3) AS p_down_28d,
  round(avg(CASE WHEN fwd_28d <= -10 THEN 1.0 ELSE 0.0 END) FILTER (WHERE fwd_28d IS NOT NULL), 3) AS p_dn10_28d,
  round(avg(CASE WHEN fwd_28d >= 10 THEN 1.0 ELSE 0.0 END) FILTER (WHERE fwd_28d IS NOT NULL), 3) AS p_up10_28d,
  round(avg(fwd_56d), 2) AS r_56d, count(fwd_56d) AS n_56d,
  round(avg(fwd_28d) FILTER (WHERE as_of < DATE '{REGIME_SPLIT}'), 2) AS r_28d_before,
  round(avg(fwd_28d) FILTER (WHERE as_of >= DATE '{REGIME_SPLIT}'), 2) AS r_28d_since
FROM g GROUP BY bucket ORDER BY min(CASE bucket WHEN 'all names' THEN 0 ELSE 1 END), bucket
