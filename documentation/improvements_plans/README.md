# Improvements Plans

Active-manager research and refinement plans for the TradingView move-prediction system.

## Documents

| Document | Purpose |
|----------|---------|
| [active_manager_profile_and_pattern_discovery_plan.md](active_manager_profile_and_pattern_discovery_plan.md) | Profile improvements, new opportunity lenses, and skeptical pattern-discovery strategy |
| [holder_base_and_flow_plan.md](holder_base_and_flow_plan.md) | Who holds / trades a stock (13F, N-PORT, Form 4, 13D/G, FINRA short interest and short volume) and the volume-flow profile, tested against print reactions (Nov 2026, not built) |
| [hedge_engine_plan.md](hedge_engine_plan.md) | Hedge engine: general-purpose short-CFD hedges for any long line (units / dollars, ratio with error, coverage targets, margin + buffer, path record, daily page and agent wiring), first enhancement of swing_hedge (Dec 2026; phases 0-3 built 6 Dec, section 10) |
| [data_integrity_and_edge_20261212.md](data_integrity_and_edge_20261212.md) | Raw-data and derivation diagnosis (dead / never-filled fields with live substitutes, split guard misses, refresh and pack checks), the field-mining search for new edge with its first results, the edge roadmap and the operator's decision list (Dec 2026; tools `data-health`, `field-mining`) |
| [edge_and_risk_profile_20261214.md](edge_and_risk_profile_20261214.md) | The Book's risk in factor terms (AI-cluster exposure, line risk shares), what paid per unit of risk on the store (cash-backed quality, funded buybacks; red flags as hedges), long-run calibration on Fama-French 1963-2026, a three-sleeve risk profile sized by risk share, and the data roadmap (XBRL, 8-K items, insider history, FINRA short interest, IBKR borrow / implied volatility, survivorship-free prices) with the operator's decision list (Dec 2026) |
| [implementation_todos.md](implementation_todos.md) | Prioritized code/process implementation backlog derived from the plan |
| [active_manager_implementation_usage.md](../active_manager_implementation_usage.md) | June 2026 implementation guide — signals, profiles, weekly workflow |
| [tradingview_move_prediction_pattern_discovery_reference.md](../tradingview_move_prediction_pattern_discovery_reference.md) | Pattern discovery methods, SQL blocks, calibration gates |

## Related references

- [Profile weighting reference](../tradingview_move_prediction_profile_weighting_reference.md)
- [Pre-earnings profile analysis](../pre_earnings_profile_analysis.md)
- [Position sizing framework](../position_sizing_distribution_framework.md)
- [History aggregation workflow](../move_prediction_history_duckdb_weekly_workflow_guide.md)
- [Investment SQL blocks](../../sql_connections_space/investment_opportunity_queries.session.sql)
- [All-fields DuckDB session](../../sql_connections_space/tradingview_all_view_data_duckdb.session.sql)
