"""TPSC — M7 Excel: entry template, import (preview -> commit), scorecard export.

In-memory collections; drives the route functions. Import files are built with openpyxl
from the sample workbook's values.
Run from backend/:   PYTHONPATH=. python tests/test_tpsc_excel.py
"""
import asyncio
import io
import os as _os
import sys
from datetime import datetime

from bson import ObjectId
from openpyxl import Workbook, load_workbook

from app.services.hrms.tests.test_phase2_employee import check, results, section

sys.path.insert(0, _os.path.dirname(__file__))
from test_inter_department_feedback import Coll  # noqa: E402
from test_tpsc_engine import cells as workbook_cells, workbook_config  # noqa: E402

HEADERS = ["Period", "Vertical", "Metric key", "Metric", "Value", "Status", "Note"]
CODES = {"mld": "MLD", "cbl": "CBL", "spm": "SPM", None: "Company"}


def _person(cid, name, **kw):
    return {"_id": ObjectId(), "company_id": cid, "role": "clientuser", "full_name": name,
            "email": f"{name.lower().replace(' ', '.')}@co.test", "is_active": True, **kw}


def xlsx(rows, headers=HEADERS):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def workbook_rows(month, period_cell=None):
    """The sample workbook's month as import rows, with a few spellings varied on purpose."""
    out = []
    for i, c in enumerate(workbook_cells(month)):
        na_token = ("NA", "-", "N/A")[i % 3]
        value = c["value"] if c["status"] == "ok" else na_token
        out.append([period_cell or month, CODES[c["vertical_id"]], c["metric_key"], None, value, None,
                    "Sample workbook"])
    return out


class Upload:
    def __init__(self, data):
        self._data = data

    async def read(self):
        return self._data


async def body_of(resp):
    return b"".join([chunk async for chunk in resp.body_iterator])


async def main():
    import app.db.mongodb as mongo
    store = {}
    mongo.get_collection = lambda name: store.setdefault(name, Coll())
    import app.routes.tpsc as T
    from app.models import tpsc as M
    for name, mod in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(mod, "get_collection"):
            mod.get_collection = mongo.get_collection

    CA = str(ObjectId())
    store["companies"] = Coll([{"_id": ObjectId(CA), "name": "Sample Co", "tpsc_enabled": True}])
    D_TOOL = str(ObjectId())
    store["hrms_departments"] = Coll([{"_id": ObjectId(D_TOOL), "company_id": CA, "name": "Tool Room", "active": True}])
    MD = _person(CA, "Md Sample", role="clientadmin")
    TRAINER = _person(CA, "Trainer", governance_role="HR")
    HOD = _person(CA, "Tool Head", governance_role="HOD", department_id=D_TOOL)
    store["learners"] = Coll([MD, TRAINER, HOD])

    cfg = workbook_config()
    cfg["verticals"][0]["department_ids"] = [D_TOOL]
    cfg["rules"]["hod_visibility"] = "own_vertical"
    for m in cfg["metrics"]:
        if m["key"] == "team_development":
            m["entry_user_ids"] = [str(TRAINER["_id"])]
    await T.save_draft(M.ConfigDraftIn(**{k: cfg[k] for k in ("verticals", "metrics", "nodes", "rules")}), None, MD)
    await T.activate_draft(M.ActivateIn(effective_from="2026-06"), None, MD)

    async def imp(data, user=MD, dry_run=True):
        return await T.entries_import(Upload(data), dry_run, None, user)

    async def imp_errors(data, user=MD):
        try:
            await imp(data, user, dry_run=False)
            return None
        except Exception as e:
            d = getattr(e, "detail", "")
            return (getattr(e, "status_code", 0), d.get("errors", [d.get("message")]) if isinstance(d, dict) else [str(d)])

    section("Template")
    resp = await T.entries_template("2026-06", None, MD)
    wb = load_workbook(io.BytesIO(await body_of(resp)))
    ws = wb["TPSC values"]
    rows = list(ws.iter_rows(values_only=True))
    check("template headers", list(rows[0]) == HEADERS)
    check("one row per editable cell (51 for the MD)", len(rows) - 1 == 51)
    check("download named for the month", "TPSC_values_2026-06.xlsx" in resp.headers["content-disposition"])
    check("status column offers ok / na / pending", any('"ok,na,pending"' in (dv.formula1 or "") for dv in ws.data_validations.dataValidation))
    check("instructions sheet included", "How to fill" in wb.sheetnames)
    resp = await T.entries_template("2026-06", None, TRAINER)
    rows_t = list(load_workbook(io.BytesIO(await body_of(resp)))["TPSC values"].iter_rows(values_only=True))[1:]
    check("entry user's template holds only their metric", {r[2] for r in rows_t} == {"team_development"} and len(rows_t) == 3)

    section("Preview, then commit, June and July in one file")
    rows = workbook_rows("2026-06") + workbook_rows("2026-07", period_cell=datetime(2026, 7, 1))
    # One row by metric LABEL instead of key, and one untouched (blank) row to skip.
    rows[0][2], rows[0][3] = None, "Customer Satisfaction Index"
    rows.append(["2026-06", "MLD", "kpi_csi", None, None, None, None])
    data = xlsx(rows)
    pv = await imp(data)
    check("preview: both months, every value would be saved",
          pv["dry_run"] and [p["period"] for p in pv["periods"]] == ["2026-06", "2026-07"]
          and pv["would_save"] == len(rows) - 1)
    check("preview writes nothing", not store.get("tpsc_values") or not store["tpsc_values"].docs)
    check("preview lists each change", pv["periods"][0]["changes"][0]["new"]["status"] in ("ok", "na"))
    r = await imp(data, dry_run=False)
    check("commit saves them all", not r["dry_run"] and r["saved"] == len(rows) - 1)
    sc = await T.get_scorecard(None, None, "2026-06", "2026-07", MD)
    got = [m["result"]["company"]["score"] for m in sc["months"]]
    check(f"imported months reproduce the Company sheet 66.55 / 81.98 (got {got})", got == [66.55, 81.98])
    g = await T.get_entries("2026-06", None, MD)
    c = next(x for x in g["cells"] if x["metric_key"] == "kpi_cost" and x["vertical_id"] == "cbl")
    check("NA / - / N/A all import as NA", c["status"] == "na" and c["value"] is None)
    r = await imp(data, dry_run=False)
    check("importing the same file again changes nothing", r["saved"] == 0)

    section("Errors name the row; nothing is written")
    before = len(store["tpsc_values"].docs)
    err = await imp_errors(b"not an excel file")
    check("unreadable file -> 422", err and err[0] == 422)
    err = await imp_errors(xlsx([["2026-08", "MLD", 5]], headers=["Period", "Vertical", "Score"]))
    check("wrong headers -> 422", err and err[0] == 422 and "headers" in err[1][0])
    bad = [
        ["2026-08", "MLD", "kpi_csi", None, 9, None, None],               # row 2 fine
        ["2026-08", "XYZ", "kpi_csi", None, 9, None, None],               # row 3 unknown vertical
        ["2026-08", "MLD", "kpi_tei", None, "nine", None, None],          # row 4 text value
        ["2026-08", "MLD", "ghost", None, 9, None, None],                 # row 5 unknown metric
        ["2026-05", "MLD", "kpi_csi", None, 9, None, None],               # row 6 month before config
        ["13/2026", "MLD", "kpi_csi", None, 9, None, None],               # row 7 bad period
        ["2026-08", "MLD", "drm_it", None, 9, None, None],                # row 8 company metric with vertical
    ]
    err = await imp_errors(xlsx(bad))
    msgs = " | ".join(err[1]) if err else ""
    for frag in ("Row 3: unknown vertical", "Row 4: Value 'nine'", "Row 5: unknown metric",
                 "Row 6: no TPSC configuration", "Row 7: Period", "Row 8: 'IT DRM Score (Common)' is company-wide"):
        check(f"reported: {frag}", frag in msgs)
    err = await imp_errors(xlsx([["2026-08", "MLD", "kpi_csi", None, 9, None, None],
                                 ["2026-08", "MLD", "cola_culture", None, 70, None, None],
                                 ["2026-08", "CBL", "kpi_csi", None, -1, None, None]]))
    msgs = " | ".join(err[1]) if err else ""
    check("save-time rules come back with the Excel row: override without reason (row 3)",
          "Row 3 (2026-08): this value comes from a module" in msgs)
    check("…negative value (row 4)", "Row 4 (2026-08): a value cannot be negative" in msgs)
    check("nothing written by any failed import", len(store["tpsc_values"].docs) == before)

    section("Entry user and published months")
    r = await imp(xlsx([["2026-08", "MLD", "team_development", None, 90, None, None]]), TRAINER, dry_run=False)
    check("entry user imports their own metric", r["saved"] == 1)
    err = await imp_errors(xlsx([["2026-08", "MLD", "kpi_csi", None, 9, None, None]]), TRAINER)
    check("…but not someone else's", err and "not assigned to you" in " ".join(err[1]))
    await T.publish_period("2026-06", M.PublishIn(), None, MD)
    err = await imp_errors(xlsx([["2026-06", "MLD", "kpi_csi", None, 9, None, None]]))
    check("a published month in the file stops the import", err and "2026-06" in err[1][0] and "published" in err[1][0])

    section("Export")
    resp = await T.export_xlsx(None, None, "2026-06", "2026-07", MD)
    wb = load_workbook(io.BytesIO(await body_of(resp)))
    check("Company sheet + one sheet per vertical", wb.sheetnames == ["Company", "MLD TPSC", "CBL TPSC", "SPM TPSC"])
    ws = wb["Company"]
    rows = list(ws.iter_rows(values_only=True))
    check("month columns headed like the client's sheet", rows[2][1:] == ("Jun'26", "Jul'26"))
    check("status row: June published, July provisional", rows[3][1:] == ("Published r1", "Provisional"))
    tpsc = next(r for r in rows if r[0] and r[0].strip() == "Team Productivity Score")
    check(f"Company TPSC row = 66.55 / 81.98 (got {tpsc[1:]})", tpsc[1:] == (66.55, 81.98))
    cola = next(r for r in rows if r[0] and r[0].strip() == "COLA / OD Score")
    check("June COLA (no ratings) exported as NA", cola[1] == "NA")
    cbl_labels = [r[0].strip() for r in wb["CBL TPSC"].iter_rows(values_only=True) if r[0]]
    check("a vertical's sheet leaves out rows that do not apply to it", "Marketing" not in cbl_labels
          and "Quality" in cbl_labels)
    check("export file named for the range", "TPSC_2026-06_to_2026-07.xlsx" in resp.headers["content-disposition"])
    resp = await T.export_xlsx(None, None, "2026-06", "2026-07", HOD)
    wb = load_workbook(io.BytesIO(await body_of(resp)))
    check("HOD export: own vertical only, no Company sheet", wb.sheetnames == ["MLD TPSC"])
    resp = await T.export_xlsx(None, "2026-03", None, None, MD)
    wb = load_workbook(io.BytesIO(await body_of(resp)))
    check("a month with no results exports a note, not an error", wb.sheetnames == ["TPSC"])

    actions = [a["action"] for a in store["tpsc_audit"].docs]
    check("commits audited as imports", actions.count("values_imported") == 3)

    from main import app
    paths = {r.path for r in app.routes}
    for p in ("/api/tpsc/entries/template.xlsx", "/api/tpsc/entries/import", "/api/tpsc/export.xlsx"):
        check(f"mounted: {p}", p in paths)

    passed = sum(1 for r in results if r)
    print(f"\n=== {passed}/{len(results)} checks passed ===")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
