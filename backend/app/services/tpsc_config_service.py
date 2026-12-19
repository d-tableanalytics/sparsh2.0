"""TPSC configuration: versions, drafts, activation, templates and copy-between-companies.

A configuration VERSION is one document: verticals, metrics, score tree and rules. Its
lifecycle is

    draft  ──activate(effective_from)──▶  active  ──(a later version activates)──▶  superseded

Only a draft is ever edited. Activating a draft with `effective_from` makes it govern that
month onward; the previous active version is superseded but keeps governing the months
before. So "which configuration applies" is always answered BY PERIOD (config_for_period).

Departments are per company (hrms_departments), so anything that moves a configuration
between companies — templates, copy-from — carries department NAMES and maps them back onto
the target company's ids, reporting what it could not match.
"""
import copy
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from bson import ObjectId
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from app.db.mongodb import get_collection
from app.models.tpsc import (
    COLL_TPSC_CONFIGS, COLL_TPSC_PERIODS, COLL_TPSC_TEMPLATES, CONFIG_ACTIVE, CONFIG_DRAFT,
    CONFIG_SUPERSEDED, PERIOD_PUBLISHED, SCOPE_COMPANY, valid_period,
)
from app.services import tpsc_defaults
from app.services.tpsc_audit import audit
from app.services.tpsc_engine import validate_config
from app.utils.master_department import company_departments

BUILTIN_TEMPLATE_ID = "default"
PERSON_COLLECTIONS = ("staff", "learners")
STRUCTURE_FIELDS = ("verticals", "metrics", "nodes", "rules")


# ─────────────────────────────────────────────────────────────
# Serialisation
# ─────────────────────────────────────────────────────────────
def _now():
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def public(doc: Optional[dict]) -> Optional[dict]:
    """A stored document as the API returns it: string id, ISO datetimes."""
    if not doc:
        return None
    out = {k: _iso(v) for k, v in doc.items() if k != "_id"}
    out["id"] = str(doc.get("_id")) if doc.get("_id") is not None else None
    return out


def _structure(doc: dict) -> dict:
    return {k: copy.deepcopy(doc.get(k) or ([] if k != "rules" else {})) for k in STRUCTURE_FIELDS}


# ─────────────────────────────────────────────────────────────
# Reads
# ─────────────────────────────────────────────────────────────
async def config_for_period(company_id: str, period: Optional[str] = None) -> Optional[dict]:
    """The configuration governing `period` for a company, or None if it has none.

    Without a period, the currently active version. With one, the version with the latest
    `effective_from` on or before that month among active and superseded versions (drafts
    never govern anything); ties go to the higher version number.
    """
    coll = get_collection(COLL_TPSC_CONFIGS)
    cid = str(company_id or "")
    if not cid:
        return None
    if not period:
        # At most a handful of versions per company: sorted here rather than in the query.
        docs = await coll.find({"company_id": cid, "status": CONFIG_ACTIVE}).to_list(500)
        return max(docs, key=lambda d: int(d.get("version") or 0)) if docs else None
    if not valid_period(period):
        raise ValueError(f"Invalid period '{period}', expected YYYY-MM")
    docs = await coll.find({
        "company_id": cid,
        "status": {"$in": [CONFIG_ACTIVE, CONFIG_SUPERSEDED]},
        "effective_from": {"$lte": period},
    }).to_list(500)
    if not docs:
        return None
    docs.sort(key=lambda d: (str(d.get("effective_from") or ""), int(d.get("version") or 0)),
              reverse=True)
    return docs[0]


async def get_draft(company_id: str) -> Optional[dict]:
    return await get_collection(COLL_TPSC_CONFIGS).find_one(
        {"company_id": str(company_id), "status": CONFIG_DRAFT})


async def list_versions(company_id: str) -> List[dict]:
    docs = await get_collection(COLL_TPSC_CONFIGS).find({"company_id": str(company_id)}).to_list(500)
    docs.sort(key=lambda d: int(d.get("version") or 0), reverse=True)
    return [{
        "version": d.get("version"), "status": d.get("status"),
        "effective_from": d.get("effective_from"), "note": d.get("note"),
        "based_on_version": d.get("based_on_version"),
        "verticals": len(d.get("verticals") or []), "metrics": len(d.get("metrics") or []),
        "created_by": d.get("created_by"), "created_at": _iso(d.get("created_at")),
        "activated_by": d.get("activated_by"), "activated_at": _iso(d.get("activated_at")),
    } for d in docs]


async def last_published_period(company_id: str) -> Optional[str]:
    docs = await get_collection(COLL_TPSC_PERIODS).find(
        {"company_id": str(company_id), "status": PERIOD_PUBLISHED}, {"period": 1}).to_list(1000)
    periods = [str(d.get("period")) for d in docs if d.get("period")]
    return max(periods) if periods else None


# ─────────────────────────────────────────────────────────────
# Normalisation and validation
# ─────────────────────────────────────────────────────────────
def normalize(structure: dict) -> dict:
    """Canonical form of a structure coming from a request (already type-checked by
    Pydantic): vertical ids generated where missing, codes upper-cased, lists de-duplicated,
    rules merged over the defaults so an omitted rule never means "no rule"."""
    out = copy.deepcopy(structure)
    verticals = []
    for v in out.get("verticals") or []:
        v = dict(v)
        v["id"] = str(v.get("id") or "").strip() or uuid.uuid4().hex[:12]
        v["code"] = str(v.get("code") or "").strip().upper()
        v["name"] = str(v.get("name") or "").strip()
        v["department_ids"] = list(dict.fromkeys(str(d) for d in v.get("department_ids") or [] if d))
        verticals.append(v)
    out["verticals"] = verticals

    metrics = []
    for m in out.get("metrics") or []:
        m = dict(m)
        m["label"] = str(m.get("label") or "").strip()
        m["department_id"] = str(m["department_id"]) if m.get("department_id") else None
        if isinstance(m.get("applies_to"), list):
            m["applies_to"] = list(dict.fromkeys(str(a) for a in m["applies_to"]))
        elif m.get("applies_to") in (None, ""):
            m["applies_to"] = "all"
        if m.get("scope") == SCOPE_COMPANY:
            m["applies_to"] = "all"
        m["entry_user_ids"] = list(dict.fromkeys(str(u) for u in m.get("entry_user_ids") or [] if u))
        m["source"] = {"type": (m.get("source") or {}).get("type") or "manual",
                       "params": dict((m.get("source") or {}).get("params") or {})}
        metrics.append(m)
    out["metrics"] = metrics

    out["nodes"] = [dict(n, children=list(n.get("children") or []),
                         weights=dict(n.get("weights") or {})) for n in out.get("nodes") or []]

    rules = copy.deepcopy(tpsc_defaults.DEFAULT_RULES)
    rules.update({k: v for k, v in (out.get("rules") or {}).items() if v is not None})
    if not rules.get("flat_rows"):
        rules["flat_rows"] = copy.deepcopy(tpsc_defaults.DEFAULT_RULES["flat_rows"]) \
            if rules.get("root") == tpsc_defaults.DEFAULT_RULES["root"] else []
    if not rules.get("bands"):
        rules["bands"] = copy.deepcopy(tpsc_defaults.DEFAULT_RULES["bands"])
    out["rules"] = rules
    return out


async def _company_person_ids(company_id: str) -> set:
    ids = set()
    for coll in PERSON_COLLECTIONS:
        rows = await get_collection(coll).find({"company_id": str(company_id)}, {"_id": 1}).to_list(10000)
        ids.update(str(u["_id"]) for u in rows)
    return ids


async def company_checks(company_id: str, structure: dict) -> dict:
    """References to the company's own records: departments and people."""
    errors: List[str] = []
    warnings: List[str] = []
    depts = {d["id"]: d["name"] for d in await company_departments(company_id)}

    dept_verticals: Dict[str, List[str]] = {}
    for v in structure.get("verticals") or []:
        unknown = [d for d in v.get("department_ids") or [] if d not in depts]
        if unknown:
            errors.append(f"Vertical '{v.get('name')}' lists department(s) not in this company's "
                          f"department list: {unknown}")
        if v.get("active", True):
            for d in v.get("department_ids") or []:
                dept_verticals.setdefault(d, []).append(v.get("name") or v.get("id"))
    for d, names in dept_verticals.items():
        if len(names) > 1 and d in depts:
            warnings.append(f"Department '{depts[d]}' is in several verticals ({', '.join(names)}): "
                            "its people count towards each of them in automatic COLA scores")

    vertical_depts = {v.get("id"): set(v.get("department_ids") or [])
                      for v in structure.get("verticals") or []}
    people = None
    for m in structure.get("metrics") or []:
        d = m.get("department_id")
        if d:
            if d not in depts:
                errors.append(f"Metric '{m.get('key')}' names a department not in this company's list")
            else:
                applies = m.get("applies_to", "all")
                vids = list(vertical_depts) if applies == "all" else applies
                if not any(d in vertical_depts.get(vid, set()) for vid in vids):
                    warnings.append(f"Metric '{m.get('key')}' is for department '{depts[d]}', "
                                    "which none of its verticals contains")
        if m.get("entry_user_ids"):
            if people is None:
                people = await _company_person_ids(company_id)
            strangers = [u for u in m["entry_user_ids"] if u not in people]
            if strangers:
                errors.append(f"Metric '{m.get('key')}' is assigned to people outside this company: {strangers}")
    return {"errors": errors, "warnings": warnings}


async def validate_full(company_id: str, structure: dict) -> dict:
    base = validate_config(structure)
    comp = await company_checks(company_id, structure)
    return {"errors": base["errors"] + comp["errors"],
            "warnings": base["warnings"] + comp["warnings"],
            "valid": not (base["errors"] or comp["errors"])}


# ─────────────────────────────────────────────────────────────
# Drafts
# ─────────────────────────────────────────────────────────────
def _actor_id(user: dict) -> str:
    return str(user.get("_id") or user.get("id") or "")


async def _next_version(company_id: str) -> int:
    docs = await get_collection(COLL_TPSC_CONFIGS).find(
        {"company_id": str(company_id)}, {"version": 1}).to_list(1000)
    return max([int(d.get("version") or 0) for d in docs] or [0]) + 1


async def _insert_draft(company_id: str, user: dict, structure: dict, *, replace: bool,
                        based_on: Optional[int], origin: str, note: Optional[str] = None) -> dict:
    coll = get_collection(COLL_TPSC_CONFIGS)
    existing = await get_draft(company_id)
    if existing:
        if not replace:
            raise HTTPException(status_code=409,
                                detail="A draft already exists. Edit it, discard it, or pass replace=true.")
        await coll.delete_many({"company_id": str(company_id), "status": CONFIG_DRAFT})
    now = _now()
    doc = {
        "company_id": str(company_id),
        "version": await _next_version(company_id),
        "status": CONFIG_DRAFT,
        "effective_from": None,
        **normalize(structure),
        "note": note,
        "origin": origin,
        "based_on_version": based_on,
        "created_by": _actor_id(user),
        "created_at": now,
        "updated_by": _actor_id(user),
        "updated_at": now,
    }
    try:
        res = await coll.insert_one(doc)
    except DuplicateKeyError:
        # Someone else created a draft (or took this version number) at the same moment.
        raise HTTPException(status_code=409, detail="A draft was just started by someone else. Reload to edit it.")
    doc["_id"] = res.inserted_id
    await audit(company_id, user, "config_draft_created", "config",
                {"version": doc["version"], "origin": origin, "based_on_version": based_on})
    return doc


async def create_draft(company_id: str, user: dict, source: str = "active",
                       replace: bool = False) -> dict:
    """A new draft from the active configuration (falling back to the default structure
    when the company has none yet), or from the default structure."""
    base = await config_for_period(company_id) if source == "active" else None
    structure = _structure(base) if base else tpsc_defaults.default_structure()
    return await _insert_draft(company_id, user, structure, replace=replace,
                               based_on=(base or {}).get("version"),
                               origin="active" if base else "default")


async def save_draft(company_id: str, user: dict, structure: dict,
                     expected_updated_at: Optional[str] = None, note: Optional[str] = None) -> dict:
    """Replace the draft's structure. Creates the draft when there is none. A draft may be
    saved with validation errors (work in progress); activation refuses them."""
    coll = get_collection(COLL_TPSC_CONFIGS)
    draft = await get_draft(company_id)
    if not draft:
        active = await config_for_period(company_id)
        return await _insert_draft(company_id, user, structure, replace=False,
                                   based_on=(active or {}).get("version"), origin="edit", note=note)
    if expected_updated_at and str(_iso(draft.get("updated_at"))) != str(expected_updated_at):
        raise HTTPException(status_code=409,
                            detail="The draft was changed by someone else. Reload it and apply your edits again.")
    update = {**normalize(structure), "updated_by": _actor_id(user), "updated_at": _now()}
    if note is not None:
        update["note"] = note
    await coll.update_one({"_id": draft["_id"], "status": CONFIG_DRAFT}, {"$set": update})
    await audit(company_id, user, "config_draft_saved", "config", {"version": draft.get("version")})
    return await get_draft(company_id)


async def discard_draft(company_id: str, user: dict) -> bool:
    draft = await get_draft(company_id)
    if not draft:
        return False
    await get_collection(COLL_TPSC_CONFIGS).delete_many(
        {"company_id": str(company_id), "status": CONFIG_DRAFT})
    await audit(company_id, user, "config_draft_discarded", "config", {"version": draft.get("version")})
    return True


async def activate_draft(company_id: str, user: dict, effective_from: str,
                         note: Optional[str] = None) -> dict:
    """Make the draft the active configuration from `effective_from` onward.

    Refused when the draft has validation errors, when the month is malformed, when it is
    on or before a published month (reopen that month first), or when it is earlier than
    the current active version's own effective month (which would leave that version
    governing nothing and silently rewrite the months in between).
    """
    if not valid_period(effective_from):
        raise HTTPException(status_code=422, detail="effective_from must be a month as YYYY-MM")
    draft = await get_draft(company_id)
    if not draft:
        raise HTTPException(status_code=404, detail="There is no draft to activate")
    check = await validate_full(company_id, _structure(draft))
    if not check["valid"]:
        raise HTTPException(status_code=422, detail={"message": "The draft has errors",
                                                     "errors": check["errors"]})
    published = await last_published_period(company_id)
    if published and effective_from <= published:
        raise HTTPException(status_code=409, detail=(
            f"{published} is published. A new configuration can take effect from the month "
            f"after it at the earliest; reopen {published} first to change it."))
    active = await config_for_period(company_id)
    if active and effective_from < str(active.get("effective_from") or ""):
        raise HTTPException(status_code=409, detail=(
            f"The active configuration (v{active.get('version')}) takes effect from "
            f"{active.get('effective_from')}; a new one cannot start before that."))

    coll = get_collection(COLL_TPSC_CONFIGS)
    now = _now()
    res = await coll.update_one(
        {"_id": draft["_id"], "status": CONFIG_DRAFT},
        {"$set": {"status": CONFIG_ACTIVE, "effective_from": effective_from,
                  "activated_by": _actor_id(user), "activated_at": now,
                  "note": note if note is not None else draft.get("note")}})
    if not getattr(res, "matched_count", 1):
        raise HTTPException(status_code=409, detail="The draft changed while activating. Try again.")
    # Activate first, then supersede: an interruption between the two leaves two active
    # versions, and config_for_period already resolves that to the newer one.
    for old in await coll.find({"company_id": str(company_id), "status": CONFIG_ACTIVE}).to_list(100):
        if old["_id"] != draft["_id"]:
            await coll.update_one({"_id": old["_id"], "status": CONFIG_ACTIVE},
                                  {"$set": {"status": CONFIG_SUPERSEDED, "superseded_at": now,
                                            "superseded_by_version": draft.get("version")}})
    await audit(company_id, user, "config_activated", "config", {
        "version": draft.get("version"), "effective_from": effective_from,
        "previous_version": (active or {}).get("version"),
        "verticals": len(draft.get("verticals") or []), "metrics": len(draft.get("metrics") or []),
        "warnings": check["warnings"],
    })
    return await coll.find_one({"_id": draft["_id"]})


# ─────────────────────────────────────────────────────────────
# Moving a configuration between companies
# ─────────────────────────────────────────────────────────────
def to_portable(structure: dict, dept_names: Dict[str, str]) -> dict:
    """Replace department ids with names; drop company-specific assignments."""
    out = _structure(structure)
    for v in out["verticals"]:
        v["department_names"] = [dept_names[d] for d in v.pop("department_ids", []) or [] if d in dept_names]
    for m in out["metrics"]:
        d = m.pop("department_id", None)
        m["department_name"] = dept_names.get(d) if d else None
        m["entry_user_ids"] = []
    return out


def from_portable(portable: dict, target_depts: List[dict]) -> Tuple[dict, List[str]]:
    """Map department names onto a company's ids. Returns (structure, unmatched names)."""
    by_name = {d["name"].strip().lower(): d["id"] for d in target_depts}
    unmatched: List[str] = []
    out = copy.deepcopy(portable)
    for v in out.get("verticals") or []:
        ids = []
        for name in v.pop("department_names", []) or []:
            did = by_name.get(str(name).strip().lower())
            if did:
                ids.append(did)
            elif name not in unmatched:
                unmatched.append(name)
        v["department_ids"] = ids
    for m in out.get("metrics") or []:
        name = m.pop("department_name", None)
        m["department_id"] = by_name.get(str(name).strip().lower()) if name else None
        if name and not m["department_id"] and name not in unmatched:
            unmatched.append(name)
        m["entry_user_ids"] = []
    return out, unmatched


async def _dept_names(company_id: str) -> Dict[str, str]:
    return {d["id"]: d["name"] for d in await company_departments(company_id)}


async def copy_from_company(target_company_id: str, user: dict, source_company_id: str,
                            replace: bool = False) -> Tuple[dict, List[str]]:
    """A draft in the target company made from the source company's active configuration.
    Vertical ids are kept (they are opaque); departments are matched by name; metric
    assignments are cleared because people belong to one company."""
    if str(source_company_id) == str(target_company_id):
        raise HTTPException(status_code=400, detail="Source and target are the same company")
    source = await config_for_period(source_company_id)
    if not source:
        raise HTTPException(status_code=404, detail="The source company has no active TPSC configuration")
    portable = to_portable(_structure(source), await _dept_names(source_company_id))
    structure, unmatched = from_portable(portable, await company_departments(target_company_id))
    draft = await _insert_draft(target_company_id, user, structure, replace=replace, based_on=None,
                                origin=f"copy:{source_company_id}:v{source.get('version')}")
    return draft, unmatched


# ─────────────────────────────────────────────────────────────
# Templates
# ─────────────────────────────────────────────────────────────
def _builtin_template() -> dict:
    return {"id": BUILTIN_TEMPLATE_ID, "name": "Default (concept note)", "builtin": True,
            "description": "KPI, COLA, ORM, Other and TPSC as in the TPSC concept note. "
                           "No verticals or departments.",
            **to_portable(tpsc_defaults.default_structure(), {})}


async def list_templates() -> List[dict]:
    docs = await get_collection(COLL_TPSC_TEMPLATES).find({}).to_list(500)
    docs.sort(key=lambda d: str(d.get("name") or "").lower())
    return [_builtin_template()] + [dict(public(d), builtin=False) for d in docs]


async def get_template(template_id: str) -> dict:
    if template_id == BUILTIN_TEMPLATE_ID:
        return _builtin_template()
    try:
        doc = await get_collection(COLL_TPSC_TEMPLATES).find_one({"_id": ObjectId(str(template_id))})
    except Exception:
        doc = None
    if not doc:
        raise HTTPException(status_code=404, detail="Template not found")
    return dict(public(doc), builtin=False)


async def _name_taken(name: str, except_id=None) -> bool:
    wanted = name.strip().lower()
    for d in await get_collection(COLL_TPSC_TEMPLATES).find({}, {"name": 1}).to_list(500):
        if str(d.get("name") or "").strip().lower() == wanted and d["_id"] != except_id:
            return True
    return False


async def create_template(user: dict, name: str, description: Optional[str] = None,
                          source_company_id: Optional[str] = None) -> dict:
    name = name.strip()
    if await _name_taken(name):
        raise HTTPException(status_code=409, detail="A template with this name already exists")
    if source_company_id:
        source = await config_for_period(source_company_id)
        if not source:
            raise HTTPException(status_code=404, detail="That company has no active TPSC configuration")
        portable = to_portable(_structure(source), await _dept_names(source_company_id))
        origin = f"company:{source_company_id}:v{source.get('version')}"
    else:
        portable = to_portable(tpsc_defaults.default_structure(), {})
        origin = "default"
    now = _now()
    doc = {"name": name, "description": description, **portable, "origin": origin,
           "created_by": _actor_id(user), "created_at": now, "updated_at": now}
    res = await get_collection(COLL_TPSC_TEMPLATES).insert_one(doc)
    doc["_id"] = res.inserted_id
    await audit(None, user, "template_created", "template", {"name": name, "origin": origin})
    return dict(public(doc), builtin=False)


async def update_template(user: dict, template_id: str, name: Optional[str] = None,
                          description: Optional[str] = None) -> dict:
    if template_id == BUILTIN_TEMPLATE_ID:
        raise HTTPException(status_code=400, detail="The built-in template cannot be changed")
    current = await get_template(template_id)
    oid = ObjectId(current["id"])
    update = {"updated_at": _now()}
    if name is not None:
        if await _name_taken(name, except_id=oid):
            raise HTTPException(status_code=409, detail="A template with this name already exists")
        update["name"] = name.strip()
    if description is not None:
        update["description"] = description
    await get_collection(COLL_TPSC_TEMPLATES).update_one({"_id": oid}, {"$set": update})
    await audit(None, user, "template_updated", "template", {"id": current["id"], **{
        k: v for k, v in update.items() if k != "updated_at"}})
    return await get_template(template_id)


async def delete_template(user: dict, template_id: str) -> None:
    if template_id == BUILTIN_TEMPLATE_ID:
        raise HTTPException(status_code=400, detail="The built-in template cannot be deleted")
    current = await get_template(template_id)
    await get_collection(COLL_TPSC_TEMPLATES).delete_many({"_id": ObjectId(current["id"])})
    await audit(None, user, "template_deleted", "template", {"id": current["id"], "name": current.get("name")})


async def apply_template(company_id: str, user: dict, template_id: str,
                         replace: bool = False) -> Tuple[dict, List[str]]:
    tpl = await get_template(template_id)
    structure, unmatched = from_portable({k: tpl.get(k) for k in STRUCTURE_FIELDS},
                                         await company_departments(company_id))
    draft = await _insert_draft(company_id, user, structure, replace=replace, based_on=None,
                                origin=f"template:{tpl['id']}")
    return draft, unmatched
