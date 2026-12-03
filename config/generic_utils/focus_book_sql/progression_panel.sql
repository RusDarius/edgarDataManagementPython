-- Progression per name on the panel store: the newest file against the previous file, the market's washout day {LOW_DAY}
-- and the file about a month back (close, RSI, vs50, 3-month EPS revision, street upside).
WITH d AS (
  SELECT max(as_of) AS d_now,
         max(as_of) FILTER (WHERE as_of < (SELECT max(as_of) FROM features)) AS d_prev,
         max(as_of) FILTER (WHERE as_of <= DATE '{LOW_DAY}') AS d_low,
         max(as_of) FILTER (WHERE as_of <= (SELECT max(as_of) FROM features) - INTERVAL 30 DAY) AS d_1m
  FROM (SELECT DISTINCT as_of FROM features)
), f AS (
  SELECT f.symbol, f.as_of, f."close" AS px, f.rsi, f.vs20, f.vs50, f.atrp, f.eps_rev_3m, f.pt_up
  FROM features f, d WHERE f.as_of IN (d.d_now, d.d_prev, d.d_low, d.d_1m) AND f.exchange IN ({EXCH})
)
SELECT f.symbol,
  max(CASE WHEN f.as_of = d.d_now THEN f.vs20 END) AS vs20,
  max(CASE WHEN f.as_of = d.d_now THEN f.atrp END) AS atrp_now,
  max(CASE WHEN f.as_of = d.d_prev THEN f.px END) AS close_prev,
  max(CASE WHEN f.as_of = d.d_prev THEN f.rsi END) AS rsi_prev,
  max(CASE WHEN f.as_of = d.d_prev THEN f.vs50 END) AS vs50_prev,
  max(CASE WHEN f.as_of = d.d_low THEN f.px END) AS close_low,
  max(CASE WHEN f.as_of = d.d_1m THEN f.px END) AS close_1m,
  max(CASE WHEN f.as_of = d.d_1m THEN f.rsi END) AS rsi_1m,
  max(CASE WHEN f.as_of = d.d_1m THEN f.eps_rev_3m END) AS eps_rev_3m_1m,
  max(CASE WHEN f.as_of = d.d_1m THEN f.pt_up END) AS pt_up_1m,
  max(d.d_prev) AS d_prev, max(d.d_low) AS d_low, max(d.d_1m) AS d_1m
FROM f, d GROUP BY f.symbol
