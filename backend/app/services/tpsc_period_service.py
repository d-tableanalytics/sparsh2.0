"""TPSC month lifecycle: publish (freeze) and reopen.

    open ──publish──▶ published ──reopen(reason)──▶ open ──publish──▶ published (revision 2) …

Publishing a month:
  1. refreshes module-fed cells (sync), so the frozen numbers are current;
  2. refuses while REQUIRED cells are still pending, unless the publisher explicitly
     accepts an incomplete month and says why;
  3. freezes the governing configuration, every cell and the engine result into a new
     snapshot revision (snapshots are only ever added, never changed);
  4. locks the month: values, sync and configuration activation are refused for it.

Reopening needs a reason, unlocks the month and keeps every earlier snapshot; the next
publish creates the next revision.
"""
import copy
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from app.db.mongodb import get_collection
from app.models.tpsc import (
    COLL_TPSC_PERIODS, COLL_TPSC_SNAPSHOTS, PERIOD_OPEN, PERIOD_PUBLISHED, SCOPE_COMPANY,
    VALUE_PENDING, valid_period,
)
from app.services.tpsc_audit import audit
from app.services.tpsc_config_service import config_for_period
from app.services.tpsc_engine import compute

SNAPSHOT_CELL_FIELDS = ("vertical_id", "metric_key", "value", "status", "origin", "note",
                        "auto_value", "auto_status", "auto_detail", "updated_by", "updated_by_name",
                        "updated_at", "synced_at")
CONFIG_FIELDS = ("version", "effective_from", "verticals", "metrics", "nodes", "rules")


def _now():
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _actor_id(user: dict) -> str:
    return str(user.get("_id") or user.get("id") or "")


def _require_period(period: Optional[str]) -> str:
    if not valid_period(period):
        raise HTTPException(status_code=422, detail="period must be a month as YYYY-MM")
    return str(period)


async def _insert_snapshot(doc: dict) -> None:
    await get_collection(COLL_TPSC_SNAPSHOTS).insert_one(doc)


async def get_period(company_id: str, period: str) -> Optional[dict]:
    return await get_collection(COLL_TPSC_PERIODS).find_one(
        {"company_id": str(company_id), "period": str(period)})


async def list_periods(company_id: str) -> List[dict]:
    docs = await get_collection(COLL_TPSC_PERIODS).find({"company_id": str(company_id)}).to_list(1000)
    docs.sort(key=lambda d: str(d.get("period") or ""), reverse=True)
    return [{"period": d.get("period"), "status": d.get("status") or PERIOD_OPEN,
             "revision": d.get("revision") or 0, "config_version": d.get("config_version"),
             "published_by_name": d.get("published_by_name"), "published_at": _iso(d.get("published_at")),
             "incomplete": d.get("incomplete", False),
             "reopened": len(d.get("reopen_log") or [])} for d in docs]


async def latest_snapshot(company_id: str, period: str) -> Optional[dict]:
    docs = await get_collection(COLL_TPSC_SNAPSHOTS).find(
        {"company_id": str(company_id), "period": str(period)}).to_list(200)
    return max(docs, key=lambda d: int(d.get("revision") or 0)) if docs else None


async def list_snapshots(company_id: str, period: str) -> List[dict]:
    docs = await get_collection(COLL_TPSC_SNAPSHOTS).find(
        {"company_id": str(company_id), "period": str(period)}).to_list(200)
    docs.sort(key=lambda d: int(d.get("revision") or 0), reverse=True)
    return [{"revision": d.get("revision"), "config_version": d.get("config_version"),
             "company_score": ((d.get("result") or {}).get("company") or {}).get("score"),
             "incomplete": d.get("incomplete", False), "reason": d.get("reason"),
             "published_by_name": d.get("published_by_name"),
             "published_at": _iso(d.get("published_at"))} for d in docs]


async def get_snapshot(company_id: str, period: str, revision: int) -> dict:
    doc = await get_collection(COLL_TPSC_SNAPSHOTS).find_one(
        {"company_id": str(company_id), "period": str(period), "revision": int(revision)})
    if not doc:
        raise HTTPException(status_code=404, detail="No such snapshot")
    out = {k: _iso(v) for k, v in doc.items() if k != "_id"}
    out["values"] = [{k: _iso(v) for k, v in c.items()} for c in doc.get("values") or []]
    return out


def missing_required(config: dict, values: List[dict]) -> List[dict]:
    """Required cells still pending (or never entered). NA counts as answered."""
    stored = {((str(c["vertical_id"]) if c.get("vertical_id") not in (None, "") else None),
               str(c.get("metric_key"))): c for c in values}
    verticals = [v for v in config.get("verticals") or [] if v.get("active", True)]
    out = []
    for m in config.get("metrics") or []:
        if not (m.get("active", True) and m.get("required")):
            continue
        if m.get("scope") == SCOPE_COMPANY:
            targets = [(None, "Company")]
        else:
            applies = m.get("applies_to", "all")
            targets = [(v["id"], v.get("name")) for v in verticals
                       if applies == "all" or v["id"] in [str(a) for a in applies or []]]
        for vid, vname in targets:
            cell = stored.get((vid, m["key"]))
            if not cell or (cell.get("status") or VALUE_PENDING) == VALUE_PENDING:
                out.append({"metric_key": m["key"], "metric": m.get("label"),
                            "vertical_id": vid, "vertical": vname})
    return out


async def publish(company_id: str, period: str, user: dict, allow_incomplete: bool = False,
                  reason: Optional[str] = None) -> dict:
    from app.services.tpsc_entry_service import load_values, sync

    period = _require_period(period)
    current = await get_period(company_id, period)
    if (current or {}).get("status") == PERIOD_PUBLISHED:
        raise HTTPException(status_code=409, detail=f"{period} is already published")
    config = await config_for_period(company_id, period)
    if not config:
        raise HTTPException(status_code=409, detail="No TPSC configuration governs this month")

    sync_report = await sync(company_id, period, user)
    values = await load_values(company_id, period)
    missing = missing_required(config, values)
    reason = (reason or "").strip() or None
    if missing and not allow_incomplete:
        raise HTTPException(status_code=422, detail={
            "message": "Required values are still pending",
            "missing": missing,
            "hint": "Fill them, mark them NA, or publish with allow_incomplete and a reason."})
    if missing and not reason:
        raise HTTPException(status_code=422, detail="Publishing an incomplete month needs a reason")

    result = compute(config, values, period)
    revision = int((current or {}).get("revision") or 0) + 1
    now = _now()
    publisher = user.get("full_name") or user.get("email") or ""
    try:
        await _insert_snapshot({
            "company_id": str(company_id), "period": period, "revision": revision,
            "config_version": config.get("version"),
            "config": {k: copy.deepcopy(config.get(k)) for k in CONFIG_FIELDS},
            "values": [{k: c.get(k) for k in SNAPSHOT_CELL_FIELDS} for c in values],
            "result": result,
            "incomplete": bool(missing), "missing": missing, "reason": reason,
            "sync": sync_report.get("totals"),
            "published_by": _actor_id(user), "published_by_name": publisher, "published_at": now,
        })
    except DuplicateKeyError:
        # Two publishes of the same month at the same moment: the unique (company, period,
        # revision) index lets exactly one through.
        raise HTTPException(status_code=409, detail=f"{period} was just published by someone else")
    await get_collection(COLL_TPSC_PERIODS).update_one(
        {"company_id": str(company_id), "period": period},
        {"$set": {"status": PERIOD_PUBLISHED, "revision": revision,
                  "config_version": config.get("version"), "incomplete": bool(missing),
                  "published_by": _actor_id(user), "published_by_name": publisher,
                  "published_at": now, "updated_at": now},
         "$setOnInsert": {"company_id": str(company_id), "period": period, "created_at": now,
                          "reopen_log": []}},
        upsert=True)
    await audit(company_id, user, "period_published", "period", {
        "period": period, "revision": revision, "config_version": config.get("version"),
        "company_score": (result.get("company") or {}).get("score"),
        "incomplete": bool(missing), "missing": len(missing), "reason": reason})
    return {"period": period, "status": PERIOD_PUBLISHED, "revision": revision,
            "config_version": config.get("version"), "incomplete": bool(missing),
            "missing": missing, "company_score": (result.get("company") or {}).get("score")}


async def reopen(company_id: str, period: str, user: dict, reason: str) -> dict:
    period = _require_period(period)
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise HTTPException(status_code=422, detail="Reopening needs a reason")
    current = await get_period(company_id, period)
    if (current or {}).get("status") != PERIOD_PUBLISHED:
        raise HTTPException(status_code=409, detail=f"{period} is not published")
    now = _now()
    entry = {"by": _actor_id(user), "by_name": user.get("full_name") or user.get("email") or "",
             "at": now, "reason": reason, "revision": current.get("revision")}
    await get_collection(COLL_TPSC_PERIODS).update_one(
        {"company_id": str(company_id), "period": period, "status": PERIOD_PUBLISHED},
        {"$set": {"status": PERIOD_OPEN, "updated_at": now}, "$push": {"reopen_log": entry}})
    await audit(company_id, user, "period_reopened", "period",
                {"period": period, "revision": current.get("revision"), "reason": reason})
    return {"period": period, "status": PERIOD_OPEN, "revision": current.get("revision")}
