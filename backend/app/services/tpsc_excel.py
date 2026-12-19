"""TPSC Excel: entry template, import (preview, then commit) and scorecard export.

Import format — one row per cell, any number of months in one file:

    Period | Vertical | Metric key | Metric | Value | Status | Note

  * Period: YYYY-MM (an Excel date is accepted too).
  * Vertical: the vertical CODE (e.g. MLD); "Company" or blank for company-wide metrics.
  * Metric key: as in the configuration; when blank, the Metric label is matched instead.
  * Value: a number, or NA / N/A / - for "no score"; blank with a blank Status = skip row.
  * Status: ok / na / pending (optional; inferred from Value).
  * Note: required when overriding a module-fed metric.

Every month is validated by the same code that saves cells from the screen
(tpsc_entry_service.save_cells), so an import can never store what the screen would refuse.
A file is all-or-nothing across all its months: any error, and nothing is written.

Export follows the client's workbook: a Company sheet and one sheet per vertical, rows in
score-tree order (metrics, then the score they feed), one column per month.
"""
import io
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException

from app.models.tpsc import SCOPE_COMPANY, VALUE_NA, VALUE_OK, VALUE_PENDING, valid_period

HEADERS = ["Period", "Vertical", "Metric key", "Metric", "Value", "Status", "Note"]
COMPANY_LABEL = "Company"
NA_TOKENS = {"na", "n/a", "-", "--", "nil", "not applicable"}
MAX_IMPORT_ROWS = 5000
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def month_label(period: str) -> str:
    """'2026-06' -> "Jun'26", as the client's sheet heads its columns."""
    return f"{MONTH_ABBR[int(period[5:]) - 1]}'{period[2:4]}"


# ─────────────────────────────────────────────────────────────
# Template
# ─────────────────────────────────────────────────────────────
def build_template(grid: dict) -> bytes:
    """An import file pre-filled with the caller's editable cells and their current values."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "TPSC values"
    ws.append(HEADERS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E78")
    vcode = {v["id"]: v.get("code") or v.get("name") for v in grid.get("verticals") or []}
    metrics = {m["key"]: m for m in grid.get("metrics") or []}
    for cell in grid.get("cells") or []:
        m = metrics.get(cell["metric_key"])
        if not m or not m.get("editable"):
            continue
        status = cell.get("status") or VALUE_PENDING
        value = cell.get("value") if status == VALUE_OK else ("NA" if status == VALUE_NA else None)
        ws.append([grid["period"], vcode.get(cell["vertical_id"], COMPANY_LABEL) if cell["vertical_id"] else COMPANY_LABEL,
                   m["key"], m.get("label"), value, None if status == VALUE_PENDING else status,
                   cell.get("note")])
    dv = DataValidation(type="list", formula1='"ok,na,pending"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"F2:F{max(ws.max_row, 2) + 500}")
    for col, width in zip("ABCDEFG", (10, 12, 22, 40, 10, 10, 40)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"

    info = wb.create_sheet("How to fill")
    for line in (
        "One row per value. Do not change Period, Vertical or Metric key.",
        "Value: a number. Write NA (or N/A, -) when there is no score this month.",
        "Status (optional): ok / na / pending. Leave Value and Status blank to skip a row.",
        f"Vertical: the vertical code; '{COMPANY_LABEL}' for company-wide metrics.",
        "Note: required when you override a value that comes from a module (COLA, Leadership).",
        "Upload: TPSC ▸ Data entry ▸ Import. You will see a preview before anything is saved.",
    ):
        info.append([line])
    info.column_dimensions["A"].width = 100
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ─────────────────────────────────────────────────────────────
# Import
# ─────────────────────────────────────────────────────────────
def _norm(v) -> str:
    return str(v if v is not None else "").strip()


def _period_of(v) -> Optional[str]:
    if isinstance(v, (datetime, date)):
        return f"{v.year:04d}-{v.month:02d}"
    s = _norm(v)
    return s if valid_period(s) else None


def parse_rows(data: bytes) -> Tuple[List[dict], List[str]]:
    """Rows of the first sheet as dicts keyed by header, plus format errors."""
    from openpyxl import load_workbook

    if len(data) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 5 MB")
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception:
        raise HTTPException(status_code=422, detail="This is not a readable .xlsx file")
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise HTTPException(status_code=422, detail="The file is empty")
    header = [_norm(h).lower() for h in rows[0]]
    need = [h.lower() for h in ("Period", "Vertical", "Value")]
    missing = [h for h in need if h not in header]
    if missing or ("metric key" not in header and "metric" not in header):
        raise HTTPException(status_code=422, detail=(
            "The first row must be the headers: " + ", ".join(HEADERS)))
    out = []
    for i, r in enumerate(rows[1:], start=2):
        if not any(_norm(x) for x in r):
            continue
        out.append({"_row": i, **{header[j]: r[j] for j in range(min(len(header), len(r))) if header[j]}})
    if len(out) > MAX_IMPORT_ROWS:
        raise HTTPException(status_code=422, detail=f"At most {MAX_IMPORT_ROWS} rows per file")
    return out, []


def rows_to_cells(rows: List[dict], configs: Dict[str, Optional[dict]]) -> Tuple[Dict[str, List[dict]], List[str]]:
    """Group rows into {period: [cell, …]} for save_cells, resolving vertical codes and
    metric labels against each month's governing configuration."""
    by_period: Dict[str, List[dict]] = {}
    errors: List[str] = []
    for r in rows:
        where = f"Row {r['_row']}"
        period = _period_of(r.get("period"))
        if not period:
            errors.append(f"{where}: Period must be YYYY-MM")
            continue
        cfg = configs.get(period)
        if not cfg:
            errors.append(f"{where}: no TPSC configuration governs {period}")
            continue
        raw_value, raw_status = r.get("value"), _norm(r.get("status")).lower()
        if _norm(raw_value) == "" and raw_status == "":
            continue  # untouched row
        metrics = [m for m in cfg.get("metrics") or [] if m.get("active", True)]
        key = _norm(r.get("metric key"))
        label = _norm(r.get("metric")).lower()
        m = next((x for x in metrics if x["key"] == key), None) if key else \
            next((x for x in metrics if _norm(x.get("label")).lower() == label), None)
        if not m:
            errors.append(f"{where}: unknown metric '{key or r.get('metric')}'")
            continue
        vtext = _norm(r.get("vertical"))
        if m.get("scope") == SCOPE_COMPANY:
            if vtext and vtext.lower() != COMPANY_LABEL.lower():
                errors.append(f"{where}: '{m.get('label')}' is company-wide; write {COMPANY_LABEL} as the vertical")
                continue
            vid = None
        else:
            v = next((x for x in cfg.get("verticals") or []
                      if _norm(x.get("code")).lower() == vtext.lower() or _norm(x.get("name")).lower() == vtext.lower()), None)
            if not v:
                errors.append(f"{where}: unknown vertical '{vtext}'")
                continue
            vid = v["id"]

        value = None
        if isinstance(raw_value, bool):
            errors.append(f"{where}: Value must be a number or NA")
            continue
        if isinstance(raw_value, (int, float)):
            value = float(raw_value)
        elif _norm(raw_value).lower() in NA_TOKENS:
            raw_status = raw_status or VALUE_NA
        elif _norm(raw_value):
            try:
                value = float(_norm(raw_value).replace(",", ""))
            except ValueError:
                errors.append(f"{where}: Value '{raw_value}' is not a number (write NA for no score)")
                continue
        status = raw_status or (VALUE_OK if value is not None else VALUE_PENDING)
        if status not in (VALUE_OK, VALUE_NA, VALUE_PENDING):
            errors.append(f"{where}: Status must be ok, na or pending")
            continue
        by_period.setdefault(period, []).append({
            "vertical_id": vid, "metric_key": m["key"],
            "value": value if status == VALUE_OK else None, "status": status,
            "note": _norm(r.get("note")) or None, "_row": r["_row"]})
    return by_period, errors


async def import_file(company_id: str, user: dict, flags: dict, data: bytes,
                      dry_run: bool = True) -> dict:
    """Preview (dry_run) or apply an import. All months are validated before any is
    written; errors name the Excel row."""
    import re

    from app.services.tpsc_audit import audit
    from app.services.tpsc_config_service import config_for_period
    from app.services.tpsc_entry_service import save_cells

    rows, _ = parse_rows(data)
    periods = sorted({p for p in (_period_of(r.get("period")) for r in rows) if p})
    configs = {p: await config_for_period(company_id, p) for p in periods}
    by_period, errors = rows_to_cells(rows, configs)
    if errors:
        raise HTTPException(status_code=422, detail={"message": "Nothing was imported", "errors": errors})
    if not by_period:
        raise HTTPException(status_code=422, detail="The file has no values to import")

    def strip(cells):
        return [{k: v for k, v in c.items() if k != "_row"} for c in cells]

    previews = []
    for p in sorted(by_period):
        cells = by_period[p]
        try:
            res = await save_cells(company_id, p, user, flags, strip(cells), dry_run=True)
        except HTTPException as e:
            detail = e.detail if isinstance(e.detail, dict) else {"errors": [str(e.detail)]}
            for msg in detail.get("errors") or [detail.get("message") or str(e.detail)]:
                m = re.match(r"cell (\d+) \(([^)]*)\): (.*)", str(msg))
                errors.append(f"Row {cells[int(m.group(1)) - 1]['_row']} ({p}): {m.group(3)}" if m else f"{p}: {msg}")
            continue
        previews.append({"period": p, **res})
    if errors:
        raise HTTPException(status_code=422, detail={"message": "Nothing was imported", "errors": errors})
    if dry_run:
        return {"dry_run": True, "rows": len(rows), "periods": previews,
                "would_save": sum(x["would_save"] for x in previews)}

    saved = []
    for p in sorted(by_period):
        res = await save_cells(company_id, p, user, flags, strip(by_period[p]))
        saved.append({"period": p, "saved": res["saved"], "unchanged": res["unchanged"]})
    await audit(company_id, user, "values_imported", "values",
                {"rows": len(rows), "periods": saved})
    return {"dry_run": False, "rows": len(rows), "periods": saved,
            "saved": sum(x["saved"] for x in saved)}


# ─────────────────────────────────────────────────────────────
# Export
# ─────────────────────────────────────────────────────────────
def build_export(company_name: str, scorecard: dict) -> bytes:
    """Company sheet + one sheet per vertical, months as columns, rows in tree order."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    months = [m for m in scorecard.get("months") or [] if m.get("result")]
    wb = Workbook()
    wb.remove(wb.active)
    if not months:
        ws = wb.create_sheet("TPSC")
        ws.append(["No TPSC results for the selected months."])
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_fill = PatternFill("solid", fgColor="1F4E78")
    node_fill = PatternFill("solid", fgColor="DDEBF7")
    root_fill = PatternFill("solid", fgColor="FFE699")
    # Row order and labels from the most recent month's configuration.
    rows_meta = months[-1]["result"]["rows"]
    root = months[-1]["result"]["root"]

    def sheet(title: str, results_by_month: List[Optional[dict]], score_by_month: List[Optional[float]],
              band_by_month: List[Optional[str]]):
        ws = wb.create_sheet(title[:31])
        ws.append([f"TEAM PRODUCTIVITY SCORE CARD — {company_name}"])
        ws["A1"].font = Font(bold=True, size=14)
        ws.append([title])
        ws["A2"].font = Font(bold=True, size=12)
        ws.append(["Metric / Score"] + [month_label(m["period"]) for m in months])
        ws.append(["Status"] + [("Published r%s" % m["revision"]) if not m["provisional"] else "Provisional"
                                for m in months])
        for r in (3, 4):
            for c in ws[r]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = head_fill
                c.alignment = Alignment(horizontal="center")
                c.border = border
        for meta in rows_meta:
            label = ("    " * max(0, 2 - meta["depth"])) + str(meta["label"])
            line = [label]
            for res in results_by_month:
                cell = (res or {}).get(meta["key"]) if res else None
                if not cell or cell.get("status") == "not_applicable":
                    line.append(None)
                elif cell.get("status") != "ok":
                    line.append("NA")
                else:
                    line.append(cell.get("value"))
            if all(v is None for v in line[1:]):
                continue  # a row that does not apply to this vertical at all
            ws.append(line)
            row = ws.max_row
            for c in ws[row]:
                c.border = border
                if c.column > 1 and isinstance(c.value, (int, float)):
                    c.number_format = "0.00"
                    c.alignment = Alignment(horizontal="center")
                elif c.column > 1:
                    c.alignment = Alignment(horizontal="center")
            if meta["kind"] == "node":
                for c in ws[row]:
                    c.font = Font(bold=True)
                    c.fill = root_fill if meta["key"] == root else node_fill
        ws.append(["Band"] + [b or "" for b in band_by_month])
        ws.column_dimensions["A"].width = 52
        for i in range(len(months)):
            ws.column_dimensions[chr(ord("B") + i) if i < 25 else "Z"].width = 14
        ws.freeze_panes = "B5"

    if all(m["result"].get("company") for m in months):
        sheet("Company",
              [m["result"]["company"]["results"] for m in months],
              [m["result"]["company"]["score"] for m in months],
              [m["result"]["company"]["band"] for m in months])
    vids = []
    for m in months:
        for v in m["result"]["verticals"]:
            if v["id"] not in [x[0] for x in vids]:
                vids.append((v["id"], v.get("code") or v.get("name")))
    for vid, code in vids:
        per = [next((v for v in m["result"]["verticals"] if v["id"] == vid), None) for m in months]
        sheet(f"{code} TPSC", [p["results"] if p else None for p in per],
              [p["score"] if p else None for p in per], [p["band"] if p else None for p in per])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
