# edgarDataManagementPython — Claude Code guide

Personal active-management research platform: TradingView scans → move-prediction / edge / MTP / projection DuckDBs → a compiled **briefing pack** → operator judgment (Book actions, Build-50, movers, risk). The operator (repo owner) runs a real book. Deterministic tools do the data work; the agent does judgment on top. README.md has the architecture.

## Environment

- Windows. Python 3.11 at the system path (no venv in use). `PYTHONPATH=src;.` is set by `.claude/settings.json`, so commands run from the repo root without a prefix. Skill text still shows `$env:PYTHONPATH='src;.'` for Cursor; it is harmless.
- Tests: `python -m pytest src/tests -q` (unittest-style classes, imports inside test methods). Run the relevant test file after any generic_utils / operator_briefing change.
- Outputs live under `logs/` (gitignored): `logs/tradingview_analysis/...` run folders and `logs/canvases/` operator pages.
- `.vscode/settings.json` holds DB connection settings. Do not read it or copy it anywhere.

## Skills (`.claude/skills/`) — pick by the question

| Ask | Skill |
|---|---|
| Daily briefing, radar, leftover, Build-50, Top 100 unpaid, DAILY paste | `daily-operator-scan` |
| Update / refresh today's plan or pages with the latest data, DAILY (update) paste | `daily-update` |
| Movers / groovers / is the tape supported (day, 5D, 1M; 3M recipe) | `price-movers` |
| Market sentiment, breadth, volume patterns (distribution / accumulation), is the tape healthy, fear / greed and other outside sentiment readings | `daily-operator-scan` (Regime step; `tv_scan_cli.py sentiment`) |
| Loss tolerance, trim vs add, NAV risk, how far the market / Book can fall (market beta, store drawdowns), RISK paste | `book-risk` |
| Hedge a held line without selling it (XTB / IBKR units, ratio, cost, cash), open hedges against their stop / cover / time stop, which hedge rules paid as insurance, HEDGE paste | `hedge` |
| Asymmetric payoff / conviction rank, analysis style | `analysis-style` |
| Week/month plan from backtest IC, HORIZON paste | `backtest-horizon` |
| Weekly point-in-time pick → score loops, BACKTRACK | `backtracking` |
| Whole-book capture, buy-in-red, capture replay | `capture-book` |
| How prior briefs held up (digest) | `brief-history` |
| Did the published top 100 capture later closes (KEEP/CHANGE) | `decision-review` |
| How past calls / recommendations / covered names played, what was decided on a name and why, log a news or sentiment note on a name, track record and lessons, how my own fills did (execution ledger), JOURNAL paste | `journal` |
| Street vs pack vs model price, PE fwd, FORWARD / value-tech / WISDOM dumps, what a price assumes about a boom / chip cycle ending | `forward-value` |
| Premium or discount to industry peers, whether growth / quality is priced against what peers get, nearest competitors | `forward-value` (Peer value section) |
| Buy band, trim, kill prices for a catalog; bounce band / margin of safety for named ids (`name-levels`) | `entry-book` |
| Custom canvas on named themes or tickers (discount, bounce, kill, add, trim) | `watchlist-deep-dive` |
| Growth companies, revenue vs earnings lanes | `growth-radar` |
| Growth / momentum / volume / value lenses on the day history, which lens is working, GMV paste | `gmv-lens` |
| Trading movement, expected move, 1–10 up/down | `movement-opportunity` |
| Intraday moves, the session's swing, gap and fade, premarket / after-hours moves and whether they hold, when inside the day to buy or sell (fill timing), INTRADAY LAB paste | `intraday-lab` |
| Who reports this week / next, pre-earnings event plays, names reporting tonight, EARNINGS WEEK paste | `earnings-week` |
| Plays for the rest of the week, short-term earnings trades with band / kill / financial risk, week verdicts on the Book, how yesterday's plays did, month leaders as a regime guide, WEEK PLAYS paste | `earnings-week` (Week plays section) |
| Earnings + other catalysts today / this week / next week, build-up trades, overlooked names, positioning for the next 4-6 weeks, catalyst calendar, CATALYST OUTLOOK paste | `catalyst-outlook` |
| Broad scan of the month for the free capital: lanes of opportunity tested on history, which names are in them, catalysts forming by week, premium vs discount by catalyst timing, rotation, best trades for this / next week, a custom month book, LANE BOOK paste | `lane-book` |
| Deep dive on tonight's reporters, pre-earnings decision matrix (which pointers point up / down), digesting a print, a written brief per reporter (print-brief page), PRINT NIGHT paste | `catalyst-outlook` (Print night section) |
| What an election / policy vote / tariff / regulation / macro event does to the Book, which holdings to WARN on, what crashed with a theme and whether it continues, the sell / buy side of an event, EVENT RISK paste | `event-risk` |
| Deteriorating positions, structural risk, cut losses vs hold for a recovery, double-down candidates, a downturn plan for the Book, ladder rungs / average down vs wait, trim into a bounce and rebuy lower, DETERIORATION paste | `deterioration` (Dip lab section) |
| Overall investing path from here, factor / style tilt vs what pays, picking vs industry attribution, rebalancing and diversifiers, when to lean back into a theme, PATHWAY paste | `pathway` |
| Backtest / what works / which signal or screener predicts, post-earnings drift, how pack lists performed, SIGNAL LAB paste | `signal-lab` |
| Wide, evidence-graded opportunity scan (every source read with its own record, CONTRA reads, quality checks, the knowledge base), the best opportunities now, a scan that was too thin | `opportunity-scan` |
| Custom baskets (S&P-like eligibility, factor screens, groupings that predict returns, is the alpha big enough), insider buying / selling, SEC filing flow (8-Ks, offerings, 13D, late filings), short volume, BASKET LAB paste | `signal-lab` (Basket lab and Outside flow sections) |
| Markets outside the US (Europe / STOXX 600, Japan, China, Korea, Taiwan, India, EM), regional rotation, an industry abroad that ran, non-US value or growth, is coverage wide enough / are we missing something non-US, REGION RADAR paste | `region-radar` |
| Predictive model, expected return per horizon, positioning bands, model view on named / Book names, ALPHA MODEL paste | `alpha-model` |
| Post-earn path, premarket after a print | `post-earn` |
| Lookup / compare / stance on named tickers | `scan-evidence` |
| Deep research on one name, a suite or a question over them (an IPO, a theme), a proposed trade vetted with data and online context, the best trades among a list, trajectory / price path per horizon, DEEP DIVE paste, `deep_dive_analysis_agent(...)` | `deep-dive-agent` |
| Generic TV dataset interrogation (schema, group, history, span, focus) | `tv-dataset-analysis` |
| Top-N / industry cap with no cutoffs | `generic-ranking` |
| Any operator page ("canvas output") and its one Ledger | `canvas-ledger` |
| About to write SQL / a script / a new cutoff | `generic-vs-domain` (also run after every DAILY and MOVERS) |
| Review staged / uncommitted changes, document a commit, patch notes, changelog, what changed since a commit, what the project can already do (capability map), which existing tool to reuse | `patch-notes` |

Paste blocks live in `src/research_prompt/agent_copy_paste.txt` (index `00_index.txt`, commands `run_catalog.txt`). Their `@.claude/skills/...` lines are file mentions. Layer map: `src/generic_utils/specs/`. Coding-only tasks (refactors, tests, loaders) skip the operator skills.

## Output modes (the paste's Output line)

- `duckdb output` (default): stop at the suite folder. Before any SQL, Grep its `queries.txt` for the table or field (the pack one is ~130 KB; never read it whole).
- `canvas output`: also write the operator page: spec in the run folder (or `logs/canvases/YYYYMMDD/` outside a run) as `<name>-YYYYMMDD.json` → `python src/generic_utils/tv_scan_cli.py page --spec ...` → HTML beside it + `logs/canvases/index.html`. Tables point at the suite CSV/DuckDB as `source`; never retype rows. Fix every Ledger warning. Chat = short snapshot + link to the HTML.
- `data lists`: put name tables on that page. Wisdom always gets a page (`wisdom-YYYYMMDD`) with the Ledger.
- Never announce a page and stop. If rendering fails, finish in the suite's `.md` fallback.

## Refresh and update

- **Daily outputs (one fire, three pages).** The refresh runs every suite (data in the pack), but renders three pages by default (`daily_refresh.json` `templates`): **brief** (`brief-YYYYMMDD`, the quick scan: Highlights with industries and model state, Moves, Book update with cash, Earnings this week with the bar each print faces, Projections from the model / forward value / factor month) **board** (`board-YYYYMMDD`, the deep page: Plan, Catalyst book, Timing, Earnings bar, Safe park, Value, All names, Book) and **movers** (`movers-YYYYMMDD`, the tape: day / week / 5D / 1M Top 25 up and punished BOUNCE vs CONTINUE_DOWN, Plan tab from `pages.movers.blocks` plan_0..plan_3, Course / Reason from `courses`). Each read lives in one place: the brief never repeats the board's plan or the movers tape, and the 13 older pages (daily_focus, playbook, gmv, wisdom, earnings_week, alpha_model, signal_lab, week_plays, outlook, print_brief, deterioration, pathway, peer_value) are deep dives rendered on demand: `page-all --set all`, or `--templates outlook,print_brief` on a print night, `deterioration,pathway` in a drawdown, `alpha_model,signal_lab` on a model review. The full Daily (`daily_full.txt`) still fills and renders every page (`--set all`); baseline and UPDATE fill brief + board + movers.
- **One command:** `python src/run_operator_day.py` (manual brief + data-only pages) or `python src/run_operator_day.py --agent` (refresh, then a headless Claude run: full Daily if today has no judgment file, else UPDATE; `--print-prompt` to paste instead; UPDATE skips the agent when nothing moved). Prompts: `src/research_prompt/agent_runs/`.

- Standing evidence and regime notes: `documentation/market_insights/` (regime_playbook, earnings_playbook, interpretation_guide, findings_log). Read `regime_playbook.md` section 3 before a Daily; append a dated `findings_log.md` entry after a signal-lab re-run.
- Manual brief (no agent): `python src/run_daily_refresh.py` (producers → compile → all dumps, parallel graph from `config/generic_utils/daily_refresh.json`; `--pages` adds data-only pages, `--no-producers` reuses scans, `--serial` for the old order).
- Agent UPDATE: `python src/run_daily_refresh.py --update-day YYYYMMDD`, then follow `daily-update` (review only the `update.md` flags in the run folder it prints; edit the judgment file; re-render with `--out-dir` that folder).
- Post-close (print night): one focused all-fields scan (the `allfields` producer, about 3 minutes), then `run_daily_refresh.py --update-day D --no-producers`; `update.md` flags after-hours moves on tonight's prints, and the `post-earn` skill builds the page (session diff + week-plays print-night cells `setrx_*` / `ah_q_*`, `rev_posted`). Decide held lines at the cash close (earnings_playbook "How to use" 4-7).
- Pages = template (`config/generic_utils/pages/`) + day judgment (`logs/canvases/YYYYMMDD/judgment.json`). Never hand-write spec JSON for daily / movers / playbook / gmv / wisdom / earnings_week / alpha_model / signal_lab. A template with `requires` (gmv, wisdom, earnings_week, alpha_model, signal_lab) is skipped on a pack without that folder. Start the judgment from `tv_scan_cli.py judgment-skeleton` (full-mode runs write `RUN_DIR/judgment.skeleton.json`), preview cash with `capital-plan --judgment J --pack PACK/briefing_pack.json`, render everything with `tv_scan_cli.py page-all --day D --judgment J --out-dir RUN_DIR --strict`.
- Layout: `logs/canvases/YYYYMMDD/judgment.json` (the day's live judgment) and one folder per run, `logs/canvases/YYYYMMDD/HHMM_<full|update|manual|ide>/` (UTC start: pages, `run.json`, `prompt.txt`, `agent.log`, `judgment.json` as that run left it, `judgment.prev.json`, `update.md`). `logs/canvases/index.html` lists every day → run → page. A runner prompt gives `{RUN_DIR}`; an IDE paste opens one with `tv_scan_cli.py page-run --day YYYYMMDD --mode full` and passes `--out-dir` to every render (`generic_utils/canvas_runs.py`).

### Tool map

Each tool writes `PACK/<suite>/` (DuckDB + `overview.log` + `queries.txt`, most a `highlights.log`: read that first). The facts per tool (tables, fields, how to read it, limits, measured caveats) are in `.claude/reference/tools.md`: **Grep its `## <Tool>` heading before using a tool you have not used this session; never read the file whole.** The skill holds the work order.

| Tool | Command | Skill |
|---|---|---|
| Storage prune | `python src/run_storage_prune.py` (estimate; `--apply` only on the user's word, paste STORAGE PRUNE) | - |
| Research trim | `python src/data_analysis_scripts/research_trim.py` (estimate; `--apply` only on RESEARCH TRIM) | - |
| Decision journal | `python src/run_journal.py`; `tv_scan_cli.py journal note|history|review` | journal |
| Call audit (every recommendation against what followed: fills at the published level, kills, ran-away entries, discovery, the movers we missed) | `tv_scan_cli.py call-audit --pack PACK` (refresh suite `call_audit`; page `call_audit`) | journal |
| Earnings week | `tv_scan_cli.py earnings-week --pack PACK --ids A,B --line` | earnings-week |
| Week plays, play review | `tv_scan_cli.py week-plays|play-review --pack PACK --line` | earnings-week |
| Catalyst outlook (and page grid behaviour, page-assets) | `tv_scan_cli.py outlook --pack PACK --ids A,B --line`; `page-assets` | catalyst-outlook, canvas-ledger |
| Print night, print brief | `tv_scan_cli.py print-night|print-brief --pack PACK --line` | catalyst-outlook |
| Deterioration, recovery ladder, recovery clock | `tv_scan_cli.py deterioration|recovery|recovery-clock --pack PACK --line` | deterioration |
| Dip lab (depth under the 60-file high x AI / other x estimates: what adds, ladders, the knife vs the bounce and sell-and-rebuy paid; Book rungs, trigger, rebuy prices) | `tv_scan_cli.py dip-lab --pack PACK --ids A,B --line` | deterioration |
| Execution ledger (own fills from the Book history vs the call in force, depth, what followed) | `tv_scan_cli.py execution-ledger --pack PACK --line` | journal |
| Pack digest (the first read of a Daily / UPDATE: every suite's highlights head + Book / named id lines, file ages) | `tv_scan_cli.py digest --pack PACK --ids A,B --extra RUN_DIR/update.md --print` (refresh suite `digest`) | daily-operator-scan, daily-update |
| Judgment merge (edit a day judgment by RFC 7396 patch, never a whole-file rewrite) | `tv_scan_cli.py judgment-merge --judgment J --patch P.json [--dry-run]` | daily-update |
| Event risk (core warning field) | `tv_scan_cli.py event-risk --pack PACK --ids A,B --line` (read `highlights.log`, never `names.csv`) | event-risk |
| Deep-dive agent (name dossier) | `python src/run_deep_dive.py --ids A,B [--agent|--print-prompt]` | deep-dive-agent |
| Market sentiment | `tv_scan_cli.py sentiment --pack PACK --line`; `sentiment-add` for OUTSIDE readings | daily-operator-scan |
| Global tape (one all-fields run by region: US premarket / session, Europe live, Asia closed, region x industry cells) | `tv_scan_cli.py global-tape --pack PACK` (refresh suite `global_tape`) | daily-operator-scan |
| Intraday lab (every run of every day file: the session's path and what each intraday state did next) | `tv_scan_cli.py intraday-lab --pack PACK --ids A,B --line` (refresh suite `intraday_lab`; page `intraday_lab`) | intraday-lab |
| Downside | `tv_scan_cli.py downside --pack PACK --line` | book-risk |
| Hedge engine (plan label per held line, XTB / IBKR sizing, open-hedge ledger, rule path record) | `tv_scan_cli.py hedge --pack PACK --line`; `hedge-calc`, `hedge-open`, `hedge-close`, `hedge-plan` | hedge |
| Forward value, cycle scenarios | `python src/run_financial_projection.py`; `tv_scan_cli.py cycle --pack PACK --ids A,B --line` | forward-value |
| Peer value | `tv_scan_cli.py peer-value --pack PACK --ids A,B --line` | forward-value |
| Opportunity board and Catalyst book (fill on every Daily and UPDATE) | `tv_scan_cli.py board --pack PACK --ids A,B --line` | daily-operator-scan |
| Focus book | `tv_scan_cli.py focus-book --pack PACK --line`; `page --template focus_book` | focus-book |
| Lane book, rotation pairs | `tv_scan_cli.py lane-book|rotation-pairs --pack PACK --line` | lane-book |
| Region radar (every region and market, cells vs the US industry, building cells, regional record, non-US names with levels, coverage per layer) | `tv_scan_cli.py region-radar --pack PACK --line` (on demand) | region-radar |
| Pathway | `tv_scan_cli.py pathway --pack PACK --ids A,B --line` | pathway |
| Raw-data health | `tv_scan_cli.py data-health --line` (on demand; refresh `--with data_health`) | - |
| Field discovery | `tv_scan_cli.py field-discovery --line` (`--augment` appends new fields) | - |
| Field substitutes (dead TradingView fields) | `config/generic_utils/field_substitutes.json` | - |
| Outside flow (SEC filings, insiders, short volume) | `tv_scan_cli.py outside-flow [--form4] --quiet` | signal-lab |
| Basket lab | `tv_scan_cli.py basket-lab --line` | signal-lab |
| Field mining | `tv_scan_cli.py field-mining --line` | signal-lab |
| Panel store, signal lab, alpha model | `tv_scan_cli.py panel-store --quiet`; `python src/run_signal_lab.py`; `python src/run_alpha_model.py --ids A,B` | signal-lab, alpha-model |
| Evidence scan (every US floor name by every measured source, each read with its own record, a class per horizon) | `tv_scan_cli.py evidence-scan --pack PACK --ids A,B` (refresh suite `evidence_scan`; page `evidence_scan`) | opportunity-scan |
| Winners anatomy | `tv_scan_cli.py anatomy --pack PACK --line` | signal-lab |
| Beat bar | `tv_scan_cli.py beat-bar --pack PACK --ids A,B --line` | earnings-week |
| Print pointers (fields on every tape row) | `generic_utils/print_pointers.py` | daily-operator-scan |
| GMV lens | `python src/run_gmv_lens.py` | gmv-lens |

## Token budget

- First read: `PACK/digest/digest.md` (refresh suite `digest`; with `--extra RUN_DIR/update.md` on an UPDATE): one read instead of a highlights.log per suite (22 Dec: 48 KB for 18 suites + the update flags, about 20 reads saved). Open a suite's full highlights.log only for the section the digest cuts. Edit the day judgment with `judgment-merge` patches (22 Dec: a 39 KB patch instead of a 211 KB rewrite). Start a Daily in a fresh session: the 21 Dec Daily ran at a 450-610k context on an uncompacted session (29M cache-read tokens for 56 calls) against 118-352k after a compaction.
- Any table rows: `tv_scan_cli.py named --csv|--db ... --fields ... --ids ... --line` (one line per row) or `--quiet` with `--out`; `history --quiet`. Levels for named ids or a theme in one call: `name-levels --pack PACK --theme ... --ids ... --quiet` (themes: `config/generic_utils/themes.json`); theme candidates: `theme-slice --theme ai_buildout --line`.
- Name details: `example_entry.py stance|lookup SYM ... --line` (one line, about 300 bytes per name; `--brief` is the same fields as JSON, about 1 KB; full dossier about 8 KB); runs: `compare ... --brief`; sources: `inspect --sources`.
- A name that is not in the pack (outside nomination, peer): `tv_scan_cli.py named --csv PACK/movers/us2b_tape.csv --fields ... --ids A,B` (bare tickers match), then `entry-book --csv` on that CSV for band / kill / street target. Record both in the judgment `scans`.
- `queries.txt` (pack ~130 KB, playbook ~60 KB): Grep for the table or field; never read whole. `briefing_pack.md` (~22 KB): read once per Daily; in UPDATE read only `update.md`.
- `generic-vs-domain`: read the short SKILL.md, then grep `reference.md` for the one row you need.
- Never print data rows to stdout to "look"; write a CSV with the CLI and point a page table at it, or `--quiet`.
- Record any extra deterministic scan in the judgment `scans` list so UPDATE replays it instead of re-deriving it.

## Invariants (do not renegotiate)

- **No invented 0–100 composites.** `rr`, `bo`, `band_payoff`, Support, ras, IC are separate columns and separate orders. Never add `rr` and `bo`. The alpha model's `pred_<h>` is a fitted forecast in percent with an out-of-sample record and a `state`: its own order, never summed with `rr` / `bo` / `left`, never a gate or a size.
- **No `logs/_tmp_*.py`, no one-off extract scripts, no `SELECT *` on `all_fields_rows` (~3.5k cols) or `raw_scan_rows`.** Use the CLIs (`tv_scan_cli.py`, `rank_cli.py`, `example_entry.py`, `run_operator_suites.py`). Third time the same SQL is needed → promote it into `generic_utils` first.
- **Generic vs domain:** formulas, fetch, aggregate, top-N with zero cutoffs live in `generic_utils`. Eligibility, ADD/WAIT/PASS, polar continuity, High/Med/Low stay in `operator_briefing` or on the page. Never put thresholds in `ranking.py`.
- Leftover `left` = max(street PT upside, edge forward upside). Quote the DuckDB column as `"left"` (reserved word). Street, pack, and model (`fp_*`) prices stay separate. `edge_only` does not get a NEW.
- Quote `val_field` (the setup's native multiple), not EV/Rev for every name. Never fill `pe_fwd` with EV/Rev. A bin label (ABOVE/DISCOUNT/PAID…) always sits beside its percent.
- **Polar rule:** yesterday's ADD/NEW cannot become EXIT unless `thesis_kill`. `avoid_value_trap` on a live-leftover Book line → HOLD_NO_ADD. DERISK sticks while dte ≤ 7; TRIM sticks until tape repairs.
- MTP ENTER_SMALL/ENTER_PROBE is climate, not a buy list. Backtest IC is support, never a leftover gate. Catalyst PASS-all is not a filter.
- Capital recycle (EXIT/TRIM cash into starters, industry NAV % after) is `tv_scan_cli.py capital-plan`, never a hand sum. Mesh letters are `tv_scan_cli.py mesh`; mover leader classes are `up_class` from `sleeves.classify_up_tape`.
- Budget per Daily: 0–2 NEW, 0–2 ADD, 0–2 TRIM/EXIT, 0–2 event, 0–1 short. One budget only; other suites never publish a second NEW/ADD budget. Starter ≈ $5,000, add to a held line ≈ $1,000 (advice, not a cutoff).
- **Stock ids are always `EXCHANGE:TICKER`** (`NASDAQ:MU`, `XETR:VUAA`, `OMXCOP:NOVO_B`) in every output: scan tables, CSV / DuckDB, md, page tables and text, judgment `courses`, priors keys, capital plans, and chat. A bare `ticker` column may sit beside `symbol`; it is never the only id. Bare tickers are an input convenience only (CLIs resolve them). Code: `generic_utils.symbol_identity` (`qualify`, `display_id`, `qualify_rows`); an id that is missing or listed on two exchanges stays bare and is reported, never guessed.
- **Ids that go missing or old (one resolver, every area):** TradingView's primary listing moves (Alphabet flipped NASDAQ:GOOG → GOOGL on 2 Nov 2026) and tickers get renamed (NYSE:SQ → NYSE:XYZ). Scans keep US secondary share classes / ADRs (`with_us_secondary_listings`: all-fields and move-prediction). Any code that cannot find a held or named id in its own run resolves it with `generic_utils.symbol_resolver` in this order:
  1. `config/generic_utils/symbol_aliases.json` (old id → current; written by hand).
  2. The caller's own run.
  3. The newest all-fields day DuckDB, newest run.
  4. The panel store's last row (with `age_days`).
  5. Otherwise it is reported. The holdings scorer marks such lines (`close_source = symbol_resolver.*`, `match_note = not_in_source_run`) so the Book and NAV keep them, and compile adds `book_missing` plus a pack note for any config line still off the Book.

  Never substitute a sibling class (GOOG is not GOOGL) or another exchange. `tv_scan_cli.py symbol-check [--ids ...] [--flagged]` lists ids that look old with candidates (same company under another id, same ticker on another US exchange); a confirmed one goes into the alias file. Run it when a pack note says a held line is missing.
- DAILY compare uses `compare --session --exchanges NASDAQ,NYSE,AMEX`. `history`/`span` take full `EXCHANGE:TICKER` ids.
- Outside news only after the deterministic orders exist, tagged `OUTSIDE`; it can change timing or Grade, never a sort key or size.
- After publishing a Daily, write priors with `python src/generic_utils/tv_scan_cli.py priors --day YYYYMMDD --notes "..."` (from the judgment, keys `EXCHANGE:TICKER`, merges on UPDATE). Do not hand-write the priors JSON.
- Do not rerun multi-hour producers (`run_backtests.py`, scan producers) unless asked; prefer `run_operator_suites.py sources` / existing folders.

## Code conventions

- Match the surrounding module: `from __future__ import annotations`, type hints, short module docstring stating what it does *not* do (no cutoffs, no 0–100), recipes/knobs in `config/generic_utils/*.json`, no-arg defaults in a `*_local_main` function.
- Do **not** add `=== AI GENERATED CODE ===` markers; `AI_CODE_DOCUMENTATION_RULES.md` is retired for Claude work.
- New CLI procedures go in `tv_scan_cli.py` as `_cmd_<name>` + subparser, writing a run folder with DuckDB + `overview.log` + `queries.txt` via `run_export`.
- Git: ask before commit, push, reset, clean, rebase. Read-only git and `git mv` are fine.
- **Patch notes (`documentation/patch_notes/`, skill `patch-notes`).** Before building: Grep `capability_index.md` (generated: every runner, CLI subcommand with its help, module with purpose / recipe / test, refresh step, skill) for the verb or noun, then `feature_register.md` (generated: per feature its status, entry points, the commit it arrived in, the last change and the patch numbers that changed it; first-seen and removed lists) and the numbered patch files it names; never read a generated file whole, and do not build on a feature whose status is `deprecated`. Before a commit of more than a few files: `python src/generic_utils/patch_scan.py scan` (staged; `--worktree`, `--commit SHA`, `--range A..B`) writes `logs/patch_notes/<stamp>/inventory.md` (areas, features touched, anything removed with the files that still refer to it, deprecation wording in added lines, functions added / changed, CLI and recipe changes, wiring of new modules, lint, guards); review the code it points at, measure (refresh timings in `refresh.json`, a before / after on real data), run the tests, then write `NNNN_YYYYMMDD_<slug>.md` from the skeleton (what the operator can do now, a Feature changes table with added / updated / renamed / on_demand / deprecated / removal_requested / removed, technical changes, numbered findings with status, follow-ups) and run `patch_scan.py regen`. A review fix stays unstaged until the user takes it. **Deprecating or removing a feature happens only on the user's request or when the change set does it**: record it in `documentation/patch_notes/lifecycle.json` in that patch, remove all six parts of the tool together, and commit no `removed but still referenced` finding without a sentence that explains it; a candidate the user has not decided on goes into the patch's Follow-ups. `0000_baseline_*.md` is the starting point; its section 10 and each patch's Follow-ups list the known debt.

## Cursor coexistence

`.claude/skills/` is the single source of truth. `.cursor/rules/*.mdc` stay as thin Cursor triggers pointing at those skills; edit the skill, not the rule. Old Cursor `.canvas.tsx` pages (≈250) remain in `~/.cursor/projects/d-FinanceProjects-edgarDataManagementPython/canvases/` for history.
