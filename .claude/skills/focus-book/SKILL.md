---
name: focus-book
description: Focus book - the operator's working page for the next two weeks and the month. One tool (tv_scan_cli.py focus-book) builds the data - a wide table of every US $3B+ name and the Book with segment, lens / stretch letters and progression; the day's lanes found from the data (AI kept in its own lane beside everything outside it, industries the market is pricing up and why on fundamentals or technicals, revisions the tape has not paid, the lane book's measured lanes, custom lanes); a focus set with levels, swing / house tickets and their measured odds; the plan joined to those odds - and the focus_book template renders it as Plan, Lanes, one tab per lane, Catalysts first, Key levels, Swing lab, Quality upside, Shorts, Wide ranking, Progression, Outside with screens on every grid. Use when the user asks for a focus book, a focus / key-levels page, where the opportunity is now (AI or outside it), what the market is pricing up and why, swing tickets with levels and odds, or a custom lane / idea page with filters; also on a full Daily that renders the focus book. Not the Daily budget, not a 0-100.
---

# Focus book

**Where is the opportunity now (AI and outside it), why is the market pricing it, at what level do I act, and what did tickets like that pay against cash?**

The model page is `logs/canvases/20261201/1935_update/focus-book-20261201.html` (Plan with the budget's tickets priced by odds; one tab per lane; key levels with supports / resistances / swing record / tickets; screens on every grid). Pages that grew one-off scan tabs (2 Dec, 17 tabs of Global / Intraday / Rebound ...) are what this skill replaces: one-off scans go to `extra_tabs` or the on-demand `focus_book_scans` template, never into the default page.

## Commands

```powershell
python src/generic_utils/tv_scan_cli.py focus-book --pack PACK --line                               # all steps (about 7 min: levels + odds), lane tabs + summary
python src/generic_utils/tv_scan_cli.py focus-book --pack PACK --steps plan --page --run-dir RUN_DIR --strict   # after editing the judgment: re-join the plan, render
python src/generic_utils/tv_scan_cli.py focus-book --pack PACK --lane "rev_q|Revisions up, quality|lens LIKE '%R%' AND lens LIKE '%Q%'" --ids NYSE:X --line
python src/generic_utils/tv_scan_cli.py page --template focus_book_scans --day D --judgment J --out-dir RUN_DIR   # the old one-off scan tabs, on demand
```

The refresh runs it as the optional suite `focus_book` (after board, lane_book, journal); `page-all --set all` renders the page. Code `generic_utils/focus_book.py`, recipe `config/generic_utils/focus_book.json` (segments, profile, letters, store windows, lane discovery, set rules, ticket legs, odds frames), SQL `config/generic_utils/focus_book_sql/*.sql`, template `config/generic_utils/pages/focus_book.json`. Read `PACK/focus_book/highlights.log` first (about 2 KB); never print `wide` rows.

`PACK/focus_book/focus_book.duckdb`: `wide` (1.7k names: seg, oil, lens, stretch, qv_lane, progression deltas, the journal's last call, levels, catalysts, `lanes` tags `[key]`), `lanes` (kind, why letters, tape / fundamental medians, record, `why_text`, `tab`, `lane_no`), `screens` (one Lane screen per tabbed lane and the next few per kind), `set` (role, lane, rule), `view` (the set with supports, resistances, swing record, `play`, the tickets' $ over cash per frame), `plan`, `tickets`, `odds`, `swing_lab`, `swing_names`, `short_lab`.

## Default direction (no prompt needed)

1. **Catalysts first.** This fortnight's reporters (role catalyst), the beat bar, print night; dated OUTSIDE events in `pages.focus_book.blocks.events`.
2. **Lanes from the data, AI kept in.** Two segment tabs always (AI: chips, data centers, hyperscalers, with the AI leaders as core names; Outside chips & DC). Then the day's lanes, each with its why:
   - PRICED_UP: an industry whose month beats the floor's with most names over the 50-day (T) and a supporting letter (R estimates, M model, Q quality, V cheaper than peers, C catalysts). That is "where the market prices up and why".
   - MEASURED: the lane book's long lanes with a record (xs_28, t) live today.
   - UNPRICED: estimates rising while the price lags: the fundamentals lead.
   - A lane mostly inside the AI tab is listed, not tabbed; oil-linked lanes never get a tab (profile no_oil).
3. **Levels before opinions.** Every set name has supports (bounce band, 20 / 50 / 200-day, 4-week low, washout close), resistances (4-week high, T1, 52-week high, street) and a `play` label; buy in the band or at entry_lvl, never above the band.
4. **Odds on every ticket.** Swing at the mark / resting at support, house legs to T1 / street: p_win, p_loss and $ over cash per frame (same-vol, recent, before / since the regime split). Frames are separate columns; a ticket that only works before the split is read with `sm_p_need`.
5. **Shorts stretched, measured.** S+E, (S or H)+X+A, structural bottom-3 quality-value; the short lab beside them; 0-1 short per Daily.

## Flex it (custom asks)

- A theme, an idea, a rule: `--lane 'key|label|SQL on wide'` (repeatable) or the judgment's `pages.focus_book.lanes` `[{key, label, where | ids | theme, top?, filter?: basic | quality, why?}]`. Custom lanes get the first tabs and their screens; the judgment form replays on UPDATE.
- Named names: `--ids` / `--theme` or `pages.focus_book.ids` (role plan).
- A one-off scan the operator asked for (intraday path, a crash study): run it with `tv_scan_cli.py focus ... --out PACK/analysis_scans/<name>.csv`, record it in the judgment `scans`, and list it in `pages.focus_book.extra_tabs` `[{label, read_title, read_text, title, csv: "{PACK}/analysis_scans/<name>.csv"}]`: one extra tab, no template edit.
- Knobs that are profile, not judgment (segments, the AI core list, lane counts, filters, ticket legs, the regime split): `config/generic_utils/focus_book.json`.

## Judgment (`pages.focus_book`)

Fill only what the page shows; a missing block drops out.

| Key | Shape | Where |
|---|---|---|
| `blocks.stats` | list of `{value, label, tone}` (4-6) | Plan |
| `blocks.read` | callout: the day in 3-5 sentences (what to do, why, cash) | Plan |
| `blocks.howto` | `{headers: [Play, What to do, Record (swing lab, US $3B+), Focus names now, Size and stop], rows}` | Plan |
| `blocks.plan_rows` | `{rows: [[ord, symbol, near ticket label, far ticket label, course, size_usd, entry text, group, reason]], tones}`; group in `today hold catalyst queue ai short watch` | Plan tables (joined to odds by the tool) |
| `blocks.cash`, `blocks.profile` | callouts (cash from `capital-plan`, never a hand sum) | Plan |
| `blocks.caveats` | list | Plan |
| `blocks.lanes_read` | callout: which lanes lead and why, which you act on | Lanes |
| `lane_reads.<lane_key>` | callout per lane tab (optional; the data line shows anyway) | lane tabs |
| `blocks.catalyst_read`, `blocks.events` | callout; `{rows: [[Date, Symbol, Event, Course, Band, Kill, Bar / odds, Why (data)]]}` | Catalysts first |
| `blocks.levels_read`, `swing_read`, `quality_read`, `wide_read`, `progression_read` | callouts | their tabs |
| `blocks.short_read`, `blocks.shorts` | callout; `{rows: [[#, Symbol, Course, Entry, Cover, Stop, Size, Cell, Why]]}` | Shorts |
| `blocks.outside_read`, `blocks.outside` | callout; `{rows: [[Item, Read, Data check, Source]]}` (OUTSIDE: timing / grade only) | Outside |
| `extra_tabs`, `lanes`, `ids` | see Flex | |

Ticket labels for `plan_rows`: `mark to T1`, `band to T1`, `mark to street`, `hold to T1`, `hold to street`, `swing +10% at the mark`, `swing +10% at support`, `short swing at the mark`, `short at the 4-week high`, `short to the 50-day (+10% stop)`, `tail +20% at the mark` (recipe `tickets.tail_legs`: +20% before a -12% stop; the view's `tail_*` columns, group 'Right tail', price the upside tail the house targets miss). Held lines use the course's kill (`Kill` field or "Kill 123.45" in the Reason).

## Work order

1. `focus-book --pack PACK --line` (or the refresh suite) -> read `highlights.log`: lane tabs, plays, best swings.
2. Decide: per lane tab, the one or two names that take capital (one budget: 0-2 NEW, 0-2 ADD, 0-2 TRIM/EXIT, 0-2 event, 0-1 short; split $2.5k tickets allowed). Courses in `courses`; plan rows in `blocks.plan_rows`; capital through `capital-plan`.
3. Write the reads (short: numbers from the tables, OUTSIDE tagged). Stock ids `EXCHANGE:TICKER` everywhere.
4. `focus-book --steps plan --page --run-dir RUN_DIR --strict` -> fix every warning (a new header -> a standing Ledger row in `canvas_ledger.json`, group Focus book).
5. Chat: the lanes and why, today's tickets with odds, cash, the link.

UPDATE: the refresh suite rebuilds everything on the new pack; after editing plan rows run step 4 again. When starting a day from `judgment-skeleton --carry-from`, drop the old scratch scans this tool replaces (`focus_wide`, `progression_panel`, `journal_prev`, `swing_lab`, `swing_names`, `levels_set`, `ticket_odds`, `levels_view`, `qv_live`, `short_lab`) from `scans`.

## Do not

- Hand-write the focus page spec or add one-off tabs to the template (use `extra_tabs`).
- Blend columns: `why` letters are counted, frames are separate, `play` is a label; no 0-100.
- Let a lane tab stand in for the budget: lanes say where to look; the Plan says what to do.

## Generic vs domain

Segments, letters, lane discovery, set rules and ticket legs are recipe knobs; the SQL and joins are generic (`focus_book.py`). Courses, sizes, which lane gets capital, and the reads are judgment.
