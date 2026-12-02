"""Excel workbook tools for the weekly_planner (openpyxl, local file).

The workbook path is PLANNER_WORKBOOK in .env, else data/family_planner.xlsx.
`lifeassist init-workbook` creates a template with the sheets below if none exists.
Reads are free; writes (workbook_write_rows) require the owner's approval.
"""
from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import tool

from ..settings import paths
from .common import now_local

TEMPLATE: dict[str, list[str]] = {
    "Bills": ["Payee", "Amount", "Due Date", "Autopay", "Paid", "Notes"],
    "Meals": ["Week Of", "Day", "Breakfast", "Lunch", "Dinner", "Notes"],
    "Inventory": ["Item", "Location", "Quantity", "Unit", "Restock At", "Last Updated"],
    "Shopping": ["Week Of", "Item", "Quantity", "For Meal", "Bought"],
    "Goals": ["Week Of", "Person", "Goal", "Measure", "Status", "Notes"],
    "Accountability": ["Week Of", "Person", "Commitment", "Check-in", "Done"],
    "ScriptureStudy": ["Week Of", "Day", "Time", "Reading", "Who Leads", "Done"],
    "WeeklyReports": ["Week Of", "Summary", "Wins", "Misses", "Next Week Focus"],
}


def create_template(force: bool = False) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    path = paths().workbook
    if path.exists() and not force:
        return f"Workbook already exists at {path}"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)
    for name, headers in TEMPLATE.items():
        ws = wb.create_sheet(name)
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        ws.freeze_panes = "A2"
    wb.save(path)
    return f"Created {path}"


def _load(read_only: bool):
    from openpyxl import load_workbook

    path = paths().workbook
    if not path.exists():
        raise FileNotFoundError("Workbook not found. Run `uv run lifeassist init-workbook` "
                                "or set PLANNER_WORKBOOK in .env.")
    return load_workbook(path, read_only=read_only, data_only=True)


def _cell(v: Any) -> Any:
    return v.isoformat() if hasattr(v, "isoformat") else v


@tool
def workbook_list_sheets() -> str:
    """List sheets in the family planning workbook with their header row and row count."""
    wb = _load(read_only=True)
    out = {}
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        out[ws.title] = {"headers": list(rows[0]) if rows else [], "rows": max(0, len(rows) - 1)}
    wb.close()
    return json.dumps(out, indent=1)


@tool
def workbook_read_sheet(sheet: str, last_n_rows: int = 50) -> str:
    """Read a sheet as a list of {header: value} rows (most recent last_n_rows)."""
    wb = _load(read_only=True)
    if sheet not in wb.sheetnames:
        return f"No sheet '{sheet}'. Sheets: {wb.sheetnames}"
    rows = list(wb[sheet].iter_rows(values_only=True))
    wb.close()
    if not rows:
        return "[]"
    headers = [str(h) for h in rows[0]]
    data = [dict(zip(headers, map(_cell, r), strict=False)) for r in rows[1:] if any(c is not None for c in r)]
    return json.dumps(data[-max(1, min(last_n_rows, 500)):], indent=1, default=str)


@tool
def workbook_write_rows(sheet: str, rows: list[dict[str, Any]],
                        match_column: str = "") -> str:
    """Append rows to a sheet (keys = header names). If match_column is given, a row whose
    value in that column already exists is UPDATED instead of appended (e.g. Inventory by
    'Item'). Requires owner approval."""
    wb = _load(read_only=False)
    if sheet not in wb.sheetnames:
        return f"No sheet '{sheet}'. Sheets: {wb.sheetnames}"
    ws = wb[sheet]
    headers = [c.value for c in ws[1]]
    unknown = {k for r in rows for k in r} - set(headers)
    if unknown:
        return f"Unknown columns {sorted(unknown)}. Headers are {headers}."
    index: dict[Any, int] = {}
    if match_column:
        if match_column not in headers:
            return f"match_column '{match_column}' not in headers {headers}"
        col = headers.index(match_column)
        for i, r in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if r[col] is not None:
                index[str(r[col]).strip().lower()] = i
    added = updated = 0
    for row in rows:
        key = str(row.get(match_column, "")).strip().lower() if match_column else ""
        if key and key in index:
            for k, v in row.items():
                ws.cell(row=index[key], column=headers.index(k) + 1, value=v)
            updated += 1
        else:
            ws.append([row.get(h) for h in headers])
            added += 1
    wb.save(paths().workbook)
    return f"{sheet}: {added} added, {updated} updated"


@tool
def save_weekly_report(markdown: str) -> str:
    """Save the weekly report to data/reports/week-of-<monday>.md."""
    p = paths()
    p.reports.mkdir(parents=True, exist_ok=True)
    d = now_local().date()
    monday = d.fromordinal(d.toordinal() - d.weekday())
    f = p.reports / f"week-of-{monday.isoformat()}.md"
    f.write_text(markdown, encoding="utf-8")
    return f"Saved data/reports/{f.name}"


TOOLS = [workbook_list_sheets, workbook_read_sheet, workbook_write_rows, save_weekly_report]
