-- Per name on the newest store file: support / resistance levels from closes (20 / 50 / 200-day, 4-week low and high, the
-- market's washout-day close {LOW_DAY}) and the name's own swing record (+10% / -10% within 14 days of starts since {OWN_FROM};
-- swings of 10% from the 10-file low / high since {REGIME_SPLIT}). Closes only, current split segment only.
WITH f AS (
  SELECT f.symbol, f.as_of, f."close" AS c, f.split_seq, f.vs20, f.vs50, f.vs200
  FROM features f
  WHERE f.exchange IN ({EXCH}) AND f.mcap >= 2e9 AND f."close" > 0 AND f.as_of >= DATE '{SWING_FROM}'
), d AS (SELECT max(as_of) AS d_now FROM f),
cur AS (
  SELECT f.symbol, f.split_seq FROM f, d WHERE f.as_of = d.d_now
), w AS (
  SELECT f.*, min(c) OVER (PARTITION BY f.symbol, f.split_seq ORDER BY as_of ROWS BETWEEN 10 PRECEDING AND 1 PRECEDING) AS low10,
    max(c) OVER (PARTITION BY f.symbol, f.split_seq ORDER BY as_of ROWS BETWEEN 10 PRECEDING AND 1 PRECEDING) AS high10
  FROM f JOIN cur ON cur.symbol = f.symbol AND cur.split_seq = f.split_seq
), e AS (
  SELECT *, (c >= 1.10 * low10) AS up_on, (c <= 0.90 * high10) AS dn_on,
    lag(c >= 1.10 * low10) OVER (PARTITION BY symbol ORDER BY as_of) AS up_prev,
    lag(c <= 0.90 * high10) OVER (PARTITION BY symbol ORDER BY as_of) AS dn_prev
  FROM w
), fw AS (
  SELECT s.symbol, s.as_of, max(g.c / s.c - 1) AS mfe14, min(g.c / s.c - 1) AS mae14
  FROM w s JOIN w g ON g.symbol = s.symbol AND g.as_of > s.as_of AND g.as_of <= s.as_of + INTERVAL 14 DAY, d
  WHERE s.as_of >= DATE '{OWN_FROM}' AND s.as_of <= d.d_now - INTERVAL 14 DAY
  GROUP BY s.symbol, s.as_of
), own AS (
  SELECT symbol, count(*) AS own_n, round(avg((mfe14 >= 0.10)::INT), 3) AS own_p_up10_14d, round(avg((mae14 <= -0.10)::INT), 3) AS own_p_dn10_14d,
    round(100 * median(mfe14), 1) AS own_mfe14_med, round(100 * median(mae14), 1) AS own_mae14_med
  FROM fw GROUP BY symbol
), ep AS (
  SELECT symbol,
    count(*) FILTER (WHERE up_on AND NOT coalesce(up_prev, false) AND as_of >= DATE '{REGIME_SPLIT}') AS swings_up10_since,
    count(*) FILTER (WHERE dn_on AND NOT coalesce(dn_prev, false) AND as_of >= DATE '{REGIME_SPLIT}') AS swings_dn10_since,
    max(as_of) FILTER (WHERE up_on AND NOT coalesce(up_prev, false)) AS last_up10_day,
    round(100 * max(c / low10 - 1) FILTER (WHERE as_of >= DATE '{REGIME_SPLIT}'), 1) AS max_rally10_since
  FROM e GROUP BY symbol
), lv AS (
  SELECT w.symbol,
    round(max(CASE WHEN as_of = d.d_now THEN c / (1 + vs20 / 100) END), 2) AS sma20,
    round(max(CASE WHEN as_of = d.d_now THEN c / (1 + vs50 / 100) END), 2) AS sma50,
    round(max(CASE WHEN as_of = d.d_now THEN c / (1 + vs200 / 100) END), 2) AS sma200,
    round(min(c) FILTER (WHERE as_of > d.d_now - INTERVAL 28 DAY), 2) AS low_4w,
    round(max(c) FILTER (WHERE as_of > d.d_now - INTERVAL 28 DAY), 2) AS high_4w,
    round(max(c) FILTER (WHERE as_of = (SELECT max(as_of) FROM f WHERE as_of <= DATE '{LOW_DAY}')), 2) AS close_low_day
  FROM w, d GROUP BY w.symbol
)
SELECT lv.*, own.own_n, own.own_p_up10_14d, own.own_p_dn10_14d, own.own_mfe14_med, own.own_mae14_med,
  ep.swings_up10_since, ep.swings_dn10_since, ep.last_up10_day, ep.max_rally10_since
FROM lv LEFT JOIN own USING (symbol) LEFT JOIN ep USING (symbol)
