"""TPSC — Team Productivity Score Card API (mounted at /api/tpsc).

Access rules live in app.utils.tpsc_access, business rules in the tpsc_* services; this
module only routes. See docs/TPSC_IMPLEMENTATION_PLAN.md for the endpoints still to come.
"""
import io
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.controllers.auth_controller import get_current_user
from app.db.mongodb import get_collection
from app.models.tpsc import (
    ActivateIn, ApplyTemplateIn, ConfigDraftIn, CopyFromIn, EntriesIn, NewDraftIn, PublishIn,
    ReopenIn, TemplateIn, TemplateUpdateIn, valid_period,
)
from app.services import tpsc_config_service as cfgsvc
from app.services import tpsc_entry_service as entrysvc
from app.services import tpsc_excel
from app.services import tpsc_period_service as periodsvc
from app.utils import tpsc_access
from app.utils.master_department import company_departments

router = APIRouter(prefix="/tpsc", tags=["TPSC"])


def _require_staff(user: dict) -> None:
    if not tpsc_access.is_staff(user):
        raise HTTPException(status_code=403, detail="Only Sparsh admins manage TPSC templates")


async def _draft_payload(company_id: str, draft: Optional[dict]) -> dict:
    if not draft:
        return {"draft": None, "validation": None}
    return {"draft": cfgsvc.public(draft),
            "validation": await cfgsvc.validate_full(company_id, cfgsvc._structure(draft))}


# ─── Access ───────────────────────────────────────────────────
@router.get("/access")
async def get_access(company_id: Optional[str] = None,
                     current_user: dict = Depends(get_current_user)):
    """What the caller may do in TPSC. Staff may pass a company_id; client users always
    get the answer for their own company. Never raises for a lack of access: the flags
    say so, which is what the sidebar and route guards need."""
    return await tpsc_access.access_flags(current_user, company_id)


# ─── Company references for the setup screens ─────────────────
@router.get("/departments")
async def get_departments(company_id: Optional[str] = None,
                          current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_configure")
    return {"departments": await company_departments(flags["company_id"])}


@router.get("/people")
async def get_people(company_id: Optional[str] = None,
                     current_user: dict = Depends(get_current_user)):
    """Active people of the company, for assigning metrics to entry users."""
    flags = await tpsc_access.require(current_user, company_id, "can_configure")
    people = []
    for coll in ("staff", "learners"):
        rows = await get_collection(coll).find(
            {"company_id": flags["company_id"], "is_active": {"$ne": False}},
            {"full_name": 1, "first_name": 1, "last_name": 1, "email": 1, "department_name": 1,
             "department_id": 1, "governance_role": 1, "designation": 1}).to_list(5000)
        for u in rows:
            name = (u.get("full_name") or " ".join(filter(None, [u.get("first_name"), u.get("last_name")])).strip()
                    or u.get("email") or "Unknown")
            people.append({"id": str(u["_id"]), "name": name, "email": u.get("email"),
                           "department_id": u.get("department_id"), "department": u.get("department_name"),
                           "governance_role": u.get("governance_role"), "designation": u.get("designation")})
    people.sort(key=lambda p: p["name"].lower())
    return {"people": people}


# ─── Configuration ────────────────────────────────────────────
@router.get("/config")
async def get_config(company_id: Optional[str] = None, period: Optional[str] = None,
                     current_user: dict = Depends(get_current_user)):
    """The configuration governing `period` (or the active one)."""
    flags = await tpsc_access.require(current_user, company_id, "can_view")
    if period and not valid_period(period):
        raise HTTPException(status_code=422, detail="period must be a month as YYYY-MM")
    cid = flags["company_id"]
    config = cfgsvc.public(await cfgsvc.config_for_period(cid, period))
    draft = await cfgsvc.get_draft(cid) if flags.get("can_configure") else None
    if config and not flags.get("can_configure"):
        # Who is assigned to enter what is setup information, not something an entry user
        # or an HOD needs to read about their colleagues.
        config["metrics"] = [{k: v for k, v in m.items() if k != "entry_user_ids"}
                             for m in config.get("metrics") or []]
    return {"company_id": cid, "period": period, "config": config,
            "has_draft": bool(draft), "draft_version": (draft or {}).get("version")}


@router.get("/config/versions")
async def get_versions(company_id: Optional[str] = None,
                       current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_configure")
    return {"versions": await cfgsvc.list_versions(flags["company_id"])}


@router.get("/config/draft")
async def get_draft(company_id: Optional[str] = None,
                    current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_configure")
    return await _draft_payload(flags["company_id"], await cfgsvc.get_draft(flags["company_id"]))


@router.post("/config/draft")
async def new_draft(body: NewDraftIn, company_id: Optional[str] = None,
                    current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_configure")
    draft = await cfgsvc.create_draft(flags["company_id"], current_user, body.source, body.replace)
    return await _draft_payload(flags["company_id"], draft)


@router.put("/config/draft")
async def save_draft(body: ConfigDraftIn, company_id: Optional[str] = None,
                     current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_configure")
    structure = body.model_dump(include={"verticals", "metrics", "nodes", "rules"})
    draft = await cfgsvc.save_draft(flags["company_id"], current_user, structure,
                                    body.expected_updated_at, body.note)
    return await _draft_payload(flags["company_id"], draft)


@router.delete("/config/draft")
async def discard_draft(company_id: Optional[str] = None,
                        current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_configure")
    if not await cfgsvc.discard_draft(flags["company_id"], current_user):
        raise HTTPException(status_code=404, detail="There is no draft")
    return {"message": "Draft discarded"}


@router.post("/config/draft/validate")
async def validate_draft(company_id: Optional[str] = None,
                         current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_configure")
    draft = await cfgsvc.get_draft(flags["company_id"])
    if not draft:
        raise HTTPException(status_code=404, detail="There is no draft")
    return await cfgsvc.validate_full(flags["company_id"], cfgsvc._structure(draft))


@router.post("/config/draft/activate")
async def activate_draft(body: ActivateIn, company_id: Optional[str] = None,
                         current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_configure")
    config = await cfgsvc.activate_draft(flags["company_id"], current_user,
                                         body.effective_from, body.note)
    return {"config": cfgsvc.public(config)}


@router.post("/config/copy-from")
async def copy_from(body: CopyFromIn, company_id: Optional[str] = None,
                    current_user: dict = Depends(get_current_user)):
    """Staff only: it reads another company's configuration."""
    flags = await tpsc_access.require(current_user, company_id, "can_manage_templates")
    draft, unmatched = await cfgsvc.copy_from_company(
        flags["company_id"], current_user, body.source_company_id, body.replace)
    return {**await _draft_payload(flags["company_id"], draft), "unmatched_departments": unmatched}


@router.post("/config/apply-template")
async def apply_template(body: ApplyTemplateIn, company_id: Optional[str] = None,
                         current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_configure")
    draft, unmatched = await cfgsvc.apply_template(
        flags["company_id"], current_user, body.template_id, body.replace)
    return {**await _draft_payload(flags["company_id"], draft), "unmatched_departments": unmatched}


# ─── Values ───────────────────────────────────────────────────
@router.get("/entries")
async def get_entries(period: str, company_id: Optional[str] = None,
                      current_user: dict = Depends(get_current_user)):
    """The entry grid for a month: metrics × verticals, each cell with value, status,
    origin and whether the caller may edit it."""
    flags = await tpsc_access.require(current_user, company_id, "can_view")
    return await entrysvc.grid(flags["company_id"], period, flags)


@router.put("/entries")
async def put_entries(body: EntriesIn, company_id: Optional[str] = None,
                      current_user: dict = Depends(get_current_user)):
    """Save a batch of cells. All-or-nothing: a 422 lists every problem and saves none."""
    flags = await tpsc_access.require(current_user, company_id, "can_enter")
    return await entrysvc.save_cells(flags["company_id"], body.period, current_user, flags,
                                     [c.model_dump() for c in body.cells])


@router.post("/entries/sync")
async def sync_entries(period: str, company_id: Optional[str] = None,
                       current_user: dict = Depends(get_current_user)):
    """Refresh module-fed cells (COLA forms, Leadership) for a month. Staff and the MD only:
    it touches every vertical. Overridden cells keep their value."""
    flags = await tpsc_access.require(current_user, company_id, "can_enter")
    if not (flags.get("is_staff") or flags.get("is_md")):
        raise HTTPException(status_code=403, detail="Only the MD or a Sparsh admin can refresh TPSC values")
    return await entrysvc.sync(flags["company_id"], period, current_user)


def _xlsx(data: bytes, filename: str) -> StreamingResponse:
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})


async def _company_name(company_id: str) -> str:
    try:
        doc = await get_collection("companies").find_one({"_id": ObjectId(company_id)}, {"name": 1})
    except Exception:
        doc = None
    return (doc or {}).get("name") or "Company"


@router.get("/entries/template.xlsx")
async def entries_template(period: str, company_id: Optional[str] = None,
                           current_user: dict = Depends(get_current_user)):
    """An import file pre-filled with the cells the caller may edit for that month."""
    flags = await tpsc_access.require(current_user, company_id, "can_enter")
    grid = await entrysvc.grid(flags["company_id"], period, flags)
    if not grid.get("config_version"):
        raise HTTPException(status_code=409, detail="No TPSC configuration governs this month yet")
    return _xlsx(tpsc_excel.build_template(grid), f"TPSC_values_{period}.xlsx")


@router.post("/entries/import")
async def entries_import(file: UploadFile = File(...), dry_run: bool = Form(True),
                         company_id: Optional[str] = Form(None),
                         current_user: dict = Depends(get_current_user)):
    """Import values from the template format. dry_run (default) previews; dry_run=false
    saves. Every month in the file is validated before anything is written."""
    flags = await tpsc_access.require(current_user, company_id, "can_enter")
    data = await file.read()
    return await tpsc_excel.import_file(flags["company_id"], current_user, flags, data, dry_run)


@router.get("/export.xlsx")
async def export_xlsx(company_id: Optional[str] = None, period: Optional[str] = None,
                      start: Optional[str] = None, end: Optional[str] = None,
                      current_user: dict = Depends(get_current_user)):
    """The scorecard in the client's workbook layout: Company sheet + one per vertical."""
    flags = await tpsc_access.require(current_user, company_id, "can_view")
    first = period or start
    if not first:
        raise HTTPException(status_code=422, detail="Give period, or start and end")
    last = period or end or first
    sc = await entrysvc.scorecard(flags["company_id"], flags, first, last)
    data = tpsc_excel.build_export(await _company_name(flags["company_id"]), sc)
    name = f"TPSC_{first}" + (f"_to_{last}" if last != first else "") + ".xlsx"
    return _xlsx(data, name)


# ─── Scorecard ────────────────────────────────────────────────
@router.get("/scorecard")
async def get_scorecard(company_id: Optional[str] = None, period: Optional[str] = None,
                        start: Optional[str] = None, end: Optional[str] = None,
                        current_user: dict = Depends(get_current_user)):
    """Scores for one month (`period`) or a range (`start`..`end`, at most 24 months).
    Months not yet published are computed live and flagged provisional."""
    flags = await tpsc_access.require(current_user, company_id, "can_view")
    first = period or start
    if not first:
        raise HTTPException(status_code=422, detail="Give period, or start and end")
    return await entrysvc.scorecard(flags["company_id"], flags, first, end if not period else period)


# ─── Month lifecycle ──────────────────────────────────────────
@router.get("/periods")
async def get_periods(company_id: Optional[str] = None,
                      current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_view")
    return {"periods": await periodsvc.list_periods(flags["company_id"])}


@router.post("/periods/{period}/publish")
async def publish_period(period: str, body: PublishIn, company_id: Optional[str] = None,
                         current_user: dict = Depends(get_current_user)):
    """Sync, check required values, freeze a snapshot and lock the month."""
    flags = await tpsc_access.require(current_user, company_id, "can_publish")
    return await periodsvc.publish(flags["company_id"], period, current_user,
                                   body.allow_incomplete, body.reason)


@router.post("/periods/{period}/reopen")
async def reopen_period(period: str, body: ReopenIn, company_id: Optional[str] = None,
                        current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_publish")
    return await periodsvc.reopen(flags["company_id"], period, current_user, body.reason)


@router.get("/periods/{period}/snapshots")
async def get_snapshots(period: str, company_id: Optional[str] = None,
                        current_user: dict = Depends(get_current_user)):
    flags = await tpsc_access.require(current_user, company_id, "can_publish")
    if not valid_period(period):
        raise HTTPException(status_code=422, detail="period must be a month as YYYY-MM")
    return {"period": period, "snapshots": await periodsvc.list_snapshots(flags["company_id"], period)}


@router.get("/periods/{period}/snapshots/{revision}")
async def get_snapshot(period: str, revision: int, company_id: Optional[str] = None,
                       current_user: dict = Depends(get_current_user)):
    """The full frozen record of one publish: configuration, every cell and the result."""
    flags = await tpsc_access.require(current_user, company_id, "can_publish")
    return await periodsvc.get_snapshot(flags["company_id"], period, revision)


# ─── Templates (global) ───────────────────────────────────────
@router.get("/templates")
async def get_templates(company_id: Optional[str] = None,
                        current_user: dict = Depends(get_current_user)):
    if not tpsc_access.is_staff(current_user):
        await tpsc_access.require(current_user, company_id, "can_configure")
    return {"templates": await cfgsvc.list_templates()}


@router.post("/templates")
async def create_template(body: TemplateIn, current_user: dict = Depends(get_current_user)):
    _require_staff(current_user)
    return await cfgsvc.create_template(current_user, body.name, body.description,
                                        body.source_company_id)


@router.put("/templates/{template_id}")
async def update_template(template_id: str, body: TemplateUpdateIn,
                          current_user: dict = Depends(get_current_user)):
    _require_staff(current_user)
    return await cfgsvc.update_template(current_user, template_id, body.name, body.description)


@router.delete("/templates/{template_id}")
async def delete_template(template_id: str, current_user: dict = Depends(get_current_user)):
    _require_staff(current_user)
    await cfgsvc.delete_template(current_user, template_id)
    return {"message": "Template deleted"}
