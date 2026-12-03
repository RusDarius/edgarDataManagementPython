-- The journal's last snapshot and last call per name before the scan day {DAY_ISO}.
WITH s AS (
  SELECT * FROM snaps WHERE day < DATE '{DAY_ISO}'
  QUALIFY row_number() OVER (PARTITION BY symbol ORDER BY day DESC, ts DESC) = 1
), c AS (
  SELECT * FROM calls WHERE day < DATE '{DAY_ISO}'
  QUALIFY row_number() OVER (PARTITION BY symbol ORDER BY day DESC, ts DESC) = 1
)
SELECT coalesce(s.symbol, c.symbol) AS symbol, s.day AS snap_day, s.dec_28d AS dec_prev, s.peer_gap_pct AS gap_prev,
  c.day AS call_day, c.course AS call_course, c.px AS call_px, c.kill AS call_kill, c.target AS call_target
FROM s FULL JOIN c ON c.symbol = s.symbol
