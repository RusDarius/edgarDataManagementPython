---
name: daily-update
description: UPDATE mode for today's operator pages (daily-focus, movers, playbook) - refresh the data, keep the day's judgment, and review only the names the delta report flags. Use when the user asks to update or refresh today's plan, brief, canvas or pages with the latest data, or pastes DAILY (update). Not a first Daily of the day (that is daily-operator-scan).
---

# Daily update (latest data, same judgment)

**Canvas = operator HTML page** rendered from a template + the day's judgment file (`.claude/skills/canvas-ledger/SKILL.md`). Not a Cursor `.canvas.tsx`.

The first Daily of the day wrote `logs/canvases/YYYYMMDD/judgment.json`. Each update gets its own run folder `logs/canvases/YYYYMMDD/HHMM_update/` (RUN_DIR below; `run_operator_day.py --agent` passes it in the prompt, `run_daily_refresh.py` prints it as `update.run_dir`). This mode keeps it, refreshes the data, and asks you to look only at what moved. Do not rebuild pages, re-rank Build-50, reread the whole pack, or rewrite unflagged reasons.

## Steps

1. `python src/run_daily_refresh.py --update-day YYYYMMDD`
   Producers → compile → suite dumps (parallel graph) → the judgment's capital plans and recorded scans replayed on the new pack → pages re-rendered with the existing judgment and an UPDATE banner → `RUN_DIR/update.md` (+ `update.json`, `judgment.prev.json`).
   Data already fresh: add `--no-producers`. Only re-diff and re-render: `--no-producers --no-compile --no-suites`.
2. Read `RUN_DIR/update.md` through the digest: `tv_scan_cli.py digest --pack PACK --extra RUN_DIR/update.md::70 --ids <names you will rule on> --print` (one read: the flags plus every suite's head and Book lines). That is the whole input. If a regime check is needed, read only the Regime block at the top of the new `briefing_pack.md` (line limit 40). Per-name detail: `example_entry.py stance SYM --brief`.
3. For each name under **Names to review**, keep or change `courses[symbol]` (Course, Grade, Reason, Horizon) in the judgment file:
   - `THROUGH_KILL`: that entry is finished. A NEW / WAIT becomes PASS, or a new band from entry-book on the new pack. A held line goes through the polar and thesis-kill rules (prior ADD/NEW cannot become EXIT without `thesis_kill`).
   - `band inside->above_band`: not a new fill; WAIT for the band. `->below_band` on a reclaim name: still WAIT.
   - `after-hours ±x% (printed after the close)` (post-close packs only): the cash close does not hold the print yet. Read the post-earn skill's step 6 (set-up x reaction, `rev_posted`) before changing a held line; the kill does not fire on the after-hours print.
   - `letters A->B` (deterioration letters beyond price changed, PACK/deterioration): a held line's new E / R / C / S is the review trigger (deterioration skill: 2+ letters under the bounce kill is a cut; a letter turning off can lift HOLD_NO_ADD, stated). Update `pages.deterioration.blocks.verdicts` for that row.
   - `warn A->B (letters)` (event-risk level changed, PACK/event_risk): a held line, a capital course or any new WARN_STRONG is reviewed. Read the line in `PACK/event_risk/highlights.log` (stress dollars, the event, the crowd's state); a held WARN_STRONG gets a Reason that says what it does about the event (event-risk skill).
   - `hedge A->B (status)` (the held line's hedge plan label changed, PACK/hedge): reviewed when either label asks for an order (HEDGE / HOLD_HEDGE / TAKE / LIFT / ROLL). Read the line with `tv_scan_cli.py hedge-plan --ids SYM`; TAKE = bank the cover (then `hedge-close --id SYM --px P --reason cover`), LIFT = the stop / time stop / a sold line, ROLL = time stop with a rule still live. INSURE / ARM flips are minor (insurance, not a trade).
   - Label flips (`up_class`, `down_class`, `peer`, `mix`, `mtp`, `mesh`): re-grade and cite the new value.
   - `close` / `left` / `rr` / `bo` / `rsi` moves: change the Reason only if the course or grade changes.
   - **List moves** `No course yet`: give a course only if the name would take capital; otherwise leave it blank.
   Budget, polar, MTP-is-climate, ~$5,000 starter / ~$1,000 add all still bind.
4. Write the course and block changes as one merge patch (`tv_scan_cli.py judgment-merge --judgment J --patch P.json --dry-run`, then without `--dry-run`); never rewrite the whole judgment. Edit only page blocks whose numbers moved (`pages.<page>.blocks.<id>`: Plan stats, actions table, callouts). Replace `update.banner` with a one-line reviewed note (tone `info`) and set `reviewed_pack` to `pack`.
5. If a course changed capital, edit `capital_plan.capital_plan` / `capital_plan_queue` rows in the judgment, then `python src/run_daily_refresh.py --no-producers --no-compile --no-suites --update-day YYYYMMDD --run-dir RUN_DIR` (replays capital-plan, re-renders into the same run). Otherwise re-render only:
   `python src/generic_utils/tv_scan_cli.py page-all --day YYYYMMDD --judgment logs/canvases/YYYYMMDD/judgment.json --out-dir RUN_DIR --strict` (the default pages: brief + board + movers; refresh `pages.movers.blocks` plan_0..plan_3 and the courses of movers that would take capital; add `--set all` only when the day's deep pages were rendered and their blocks changed).
   Focus book (when the day has one): the refresh suite `focus_book` already rebuilt its data on the new pack; after editing `pages.focus_book` (plan rows, cash, reads) run `tv_scan_cli.py focus-book --pack PACK --steps plan --page --run-dir RUN_DIR --strict` (skill `focus-book`). Never render it from a hand spec.
6. Priors: `python src/generic_utils/tv_scan_cli.py priors --day YYYYMMDD` (merges the judgment into the day's file; keys `EXCHANGE:TICKER`).
7. Optional OUTSIDE news: one search on the session or after-hours for flagged names only.
8. Chat: changed names and course flips, cash after (from `capital_plan/summary`), the update.md path, page links. A few lines.

## Do not

- Hand-write page spec JSON or retype table rows (templates own the layout and SQL).
- Read whole skills, `queries.txt`, or the full pack md in this mode.
- Spend a second NEW budget because the update found new names.
