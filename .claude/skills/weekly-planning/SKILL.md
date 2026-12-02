---
name: weekly-planning
description: Use for the weekly family planning session — weekly report, bills, meal plan + shopping from inventory, goals, family accountability, scripture study — and for anything about the family Excel workbook (sheets, columns, template).
---

# Weekly planning

## Run it

In this Claude Code session, act as the orchestrator: delegate to `weekly-planner` (and to
`calendar-manager` for next week's events). Every workbook or file write comes up as a
permission prompt. Elsewhere: the launcher window's **Weekly planning** button, or
`uv run lifeassist weekly` on the LangGraph runtime (API key).

## The workbook

Path: `PLANNER_WORKBOOK` in `.env`, else `data/family_planner.xlsx`.
Create the template: `uv run lifeassist init-workbook`. Sheets and headers are defined in
`TEMPLATE` in `lib/lifeassist/tools/planner_tools.py`:

Bills · Meals · Inventory · Shopping · Goals · Accountability · ScriptureStudy · WeeklyReports

If the owner's existing spreadsheet uses different sheet/column names, **change `TEMPLATE`
and the `weekly_planner` spec together** — the agent reads headers live, but the spec names sheets.

## Outputs

- `data/reports/week-of-<monday>.md` + a `WeeklyReports` row
- Workbook rows (after approval)

## Rules

Family by first name; bills by payee/amount/date only; accountability notes encouraging.
