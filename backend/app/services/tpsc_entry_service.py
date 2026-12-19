"""TPSC values: the entry grid, saving cells, and the live scorecard.

A cell is one (company, period, vertical, metric) value in `tpsc_values`; a company-scope
metric has one cell with vertical_id None. Its status is ok / na / pending — NA is a real
answer and never the same as 0 (see tpsc_engine).

Who may write which cell:
  * staff and the company MD: every cell;
  * an assigned entry user: only cells of metrics assigned to them;
  * nobody, once the month is published (reopen it first).

A metric whose source is a module (cola_forms, leadership) is filled automatically; a
person writing such a cell OVERRIDES it and must give a reason. Manual metrics just
record who entered what.

Saving is all-or-nothing: every cell of a batch is checked before any is written.
"""
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from fastapi import HTTPException

from app.db.mongodb import get_collection
from app.models.tpsc import (
    COLL_TPSC_PERIODS, COLL_TPSC_VALUES, ORIGIN_AUTO, ORIGIN_MANUAL, ORIGIN_OVERRIDE, PERIOD_OPEN,
    PERIOD_PUBLISHED, SCOPE_COMPANY, SOURCE_MANUAL, VALUE_NA, VALUE_OK, VALUE_PENDING,
    VALUE_STATUSES, valid_period,
)
from app.services.tpsc_audit import audit
from app.services.tpsc_config_service import config_for_period
from app.services.tpsc_engine import compute

MAX_RANGE_MONTHS = 24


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


def months_between(start: str, end: str) -> List[str]:
    """Inclusive list of 'YYYY-MM' from start to end."""
    if not (valid_period(start) and valid_period(end)) or start > end:
        raise HTTPException(status_code=422, detail="from/to must be months as YYYY-MM, from <= to")
    y, m = int(start[:4]), int(start[5:])
    out = []
    while True:
        p = f"{y:04d}-{m:02d}"
        out.append(p)
        if p == end:
            return out
        if len(out) >= MAX_RANGE_MONTHS:
            raise HTTPException(status_code=422, detail=f"At most {MAX_RANGE_MONTHS} months at a time")
        m += 1
        if m == 13:
            y, m = y + 1, 1


async def period_status(company_id: str, period: str) -> dict:
    doc = await get_collection(COLL_TPSC_PERIODS).find_one(
        {"company_id": str(company_id), "period": str(period)})
    return {"status": (doc or {}).get("status") or PERIOD_OPEN,
            "revision": (doc or {}).get("revision") or 0,
            "published_at": _iso((doc or {}).get("published_at"))}


async def load_values(company_id: str, period: str) -> List[dict]:
    return await get_collection(COLL_TPSC_VALUES).find(
        {"company_id": str(company_id), "period": str(period)}).to_list(20000)


def _cell_key(vertical_id, metric_key) -> Tuple[Optional[str], str]:
    return (str(vertical_id) if vertical_id not in (None, "") else None, str(metric_key))


def _applies(metric: dict, vertical: dict) -> bool:
    applies = metric.get("applies_to", "all")
    return applies == "all" or str(vertical.get("id")) in [str(a) for a in applies or []]


def _full_access(flags: dict) -> bool:
    return bool(flags.get("is_staff") or flags.get("is_md"))


def _public_cell(doc: Optional[dict], vertical_id, metric: dict) -> dict:
    doc = doc or {}
    return {
        "vertical_id": vertical_id,
        "metric_key": metric["key"],
        "value": doc.get("value"),
        "status": doc.get("status") or VALUE_PENDING,
        "origin": doc.get("origin"),
        "note": doc.get("note"),
        "auto_value": doc.get("auto_value"),
        "auto_status": doc.get("auto_status"),
        "auto_detail": doc.get("auto_detail"),
        "synced_at": _iso(doc.get("synced_at")),
        "updated_by": doc.get("updated_by"),
        "updated_by_name": doc.get("updated_by_name"),
        "updated_at": _iso(doc.get("updated_at")),
    }


# ─────────────────────────────────────────────────────────────
# Grid
# ─────────────────────────────────────────────────────────────
async def grid(company_id: str, period: str, flags: dict) -> dict:
    """Metrics × verticals for a month, with each cell's value and whether the caller may
    edit it. Staff and the MD see everything; an entry user sees the metrics assigned to
    them; an HOD (per hod_visibility) sees their verticals read-only."""
    period = _require_period(period)
    config = await config_for_period(company_id, period)
    pstat = await period_status(company_id, period)
    if not config:
        return {"period": period, "config_version": None, "period_status": pstat,
                "verticals": [], "metrics": [], "cells": [],
                "message": "No TPSC configuration governs this month yet."}

    full = _full_access(flags)
    assigned = set(flags.get("assigned_metrics") or [])
    visible = flags.get("visible_verticals")
    sees_all = full or visible == "all"
    seen_v = set() if sees_all else set(visible or [])

    def can_see(metric_key: str, vertical_id: Optional[str]) -> bool:
        """An entry user sees their own metrics in every vertical; an HOD sees every metric
        of their verticals, including the company-wide ones that feed them."""
        if sees_all or metric_key in assigned:
            return True
        return bool(seen_v) and (vertical_id is None or vertical_id in seen_v)

    all_verticals = sorted([v for v in config.get("verticals") or [] if v.get("active", True)],
                           key=lambda v: (v.get("order", 0), str(v.get("name") or "")))
    all_metrics = sorted([m for m in config.get("metrics") or [] if m.get("active", True)],
                         key=lambda m: (m.get("order", 0), m.get("key")))

    locked = pstat["status"] == PERIOD_PUBLISHED
    stored = {_cell_key(d.get("vertical_id"), d.get("metric_key")): d
              for d in await load_values(company_id, period)}
    cells = []
    out_metrics = []
    used_verticals = set()
    for m in all_metrics:
        targets = [None] if m.get("scope") == SCOPE_COMPANY else \
            [v["id"] for v in all_verticals if _applies(m, v)]
        targets = [t for t in targets if can_see(m["key"], t)]
        if not targets:
            continue
        editable = (not locked) and bool(flags.get("can_enter")) and (full or m["key"] in assigned)
        out_metrics.append({
            "key": m["key"], "label": m.get("label"), "scope": m.get("scope"),
            "value_type": m.get("value_type"), "max": m.get("max"), "required": m.get("required", False),
            "source": (m.get("source") or {}).get("type", SOURCE_MANUAL),
            "department_id": m.get("department_id"), "applies_to": m.get("applies_to", "all"),
            "order": m.get("order", 0), "editable": editable,
        })
        for t in targets:
            cells.append(_public_cell(stored.get((t, m["key"])), t, m))
            if t is not None:
                used_verticals.add(t)
    verticals = [v for v in all_verticals if v["id"] in used_verticals or sees_all]

    pending_required = sum(1 for c in cells if c["status"] == VALUE_PENDING
                           and next((m for m in out_metrics if m["key"] == c["metric_key"]), {}).get("required"))
    return {
        "period": period,
        "config_version": config.get("version"),
        "period_status": pstat,
        "verticals": [{"id": v["id"], "code": v.get("code"), "name": v.get("name"),
                       "order": v.get("order", 0)} for v in verticals],
        "metrics": out_metrics,
        "cells": cells,
        "summary": {
            "cells": len(cells),
            "filled": sum(1 for c in cells if c["status"] == VALUE_OK),
            "na": sum(1 for c in cells if c["status"] == VALUE_NA),
            "pending": sum(1 for c in cells if c["status"] == VALUE_PENDING),
            "pending_required": pending_required,
        },
    }


# ─────────────────────────────────────────────────────────────
# Saving
# ─────────────────────────────────────────────────────────────
async def save_cells(company_id: str, period: str, user: dict, flags: dict,
                     cells: List[dict], dry_run: bool = False) -> dict:
    """Validate and save a batch. With dry_run, validate exactly the same way and report
    what would change without writing anything (used by the Excel import preview)."""
    period = _require_period(period)
    if not flags.get("can_enter"):
        raise HTTPException(status_code=403, detail="You do not have permission to enter TPSC values")
    config = await config_for_period(company_id, period)
    if not config:
        raise HTTPException(status_code=409, detail="No TPSC configuration governs this month yet")
    if (await period_status(company_id, period))["status"] == PERIOD_PUBLISHED:
        raise HTTPException(status_code=409, detail=f"{period} is published. Reopen it to change values.")

    full = _full_access(flags)
    assigned = set(flags.get("assigned_metrics") or [])
    metrics = {m["key"]: m for m in config.get("metrics") or [] if m.get("active", True)}
    verticals = {v["id"]: v for v in config.get("verticals") or [] if v.get("active", True)}
    coll = get_collection(COLL_TPSC_VALUES)
    stored = {_cell_key(d.get("vertical_id"), d.get("metric_key")): d
              for d in await load_values(company_id, period)}

    errors: List[str] = []
    warnings: List[str] = []
    plan = []
    seen = set()
    for i, c in enumerate(cells):
        where = f"cell {i + 1} ({c.get('metric_key')}/{c.get('vertical_id') or 'company'})"
        m = metrics.get(c.get("metric_key"))
        if not m:
            errors.append(f"{where}: unknown or inactive metric")
            continue
        key = _cell_key(c.get("vertical_id"), m["key"])
        if key in seen:
            errors.append(f"{where}: the same cell appears twice")
            continue
        seen.add(key)
        if m.get("scope") == SCOPE_COMPANY:
            if key[0] is not None:
                errors.append(f"{where}: a company-wide metric takes no vertical")
                continue
        else:
            v = verticals.get(key[0])
            if not v:
                errors.append(f"{where}: unknown or inactive vertical")
                continue
            if not _applies(m, v):
                errors.append(f"{where}: this metric does not apply to {v.get('name')}")
                continue
        if not full and m["key"] not in assigned:
            errors.append(f"{where}: this metric is not assigned to you")
            continue

        status = c.get("status") or VALUE_OK
        if status not in VALUE_STATUSES:
            errors.append(f"{where}: unknown status '{status}'")
            continue
        value = c.get("value")
        if status == VALUE_OK:
            if value is None:
                errors.append(f"{where}: a value is required (or mark it NA)")
                continue
            value = float(value)
            if value < 0:
                errors.append(f"{where}: a value cannot be negative")
                continue
            mx = float(m.get("max") or 100)
            if value > mx:
                warnings.append(f"{where}: {value:g} is above the maximum {mx:g}"
                                + (" and will be capped" if m.get("cap", True) else ""))
        else:
            value = None
        note = (c.get("note") or "").strip() or None

        current = stored.get(key)
        if c.get("expected_updated_at") and str(_iso((current or {}).get("updated_at"))) != str(c["expected_updated_at"]):
            errors.append(f"{where}: changed by someone else since you loaded it; reload")
            continue
        auto = (m.get("source") or {}).get("type", SOURCE_MANUAL) != SOURCE_MANUAL
        if auto and status != VALUE_PENDING and not note:
            errors.append(f"{where}: this value comes from a module; overriding it needs a reason (note)")
            continue
        unchanged = current and current.get("value") == value and current.get("status") == status \
            and (current.get("note") or None) == note
        if unchanged:
            continue
        plan.append((key, m, value, status, note, auto, current))

    if errors:
        raise HTTPException(status_code=422, detail={"message": "Nothing was saved", "errors": errors})
    if dry_run:
        return {"saved": 0, "would_save": len(plan), "unchanged": len(cells) - len(plan),
                "warnings": warnings,
                "changes": [{"vertical_id": vid, "metric_key": mkey,
                             "old": {"value": (cur or {}).get("value"), "status": (cur or {}).get("status")},
                             "new": {"value": value, "status": status}}
                            for (vid, mkey), _m, value, status, _n, _a, cur in plan]}

    now = _now()
    changes = []
    for (vid, mkey), m, value, status, note, auto, current in plan:
        origin = ORIGIN_OVERRIDE if auto and status != VALUE_PENDING else (
            ORIGIN_AUTO if auto else ORIGIN_MANUAL)
        if auto and status == VALUE_PENDING:
            # Clearing an override hands the cell back to its module's value, if any.
            value = (current or {}).get("auto_value")
            status = (current or {}).get("auto_status") or VALUE_PENDING
        await coll.update_one(
            {"company_id": str(company_id), "period": period, "vertical_id": vid, "metric_key": mkey},
            {"$set": {"value": value, "status": status, "origin": origin, "note": note,
                      "updated_by": _actor_id(user),
                      "updated_by_name": user.get("full_name") or user.get("email") or "",
                      "updated_at": now},
             "$setOnInsert": {"company_id": str(company_id), "period": period,
                              "vertical_id": vid, "metric_key": mkey, "created_at": now}},
            upsert=True)
        changes.append({"vertical_id": vid, "metric_key": mkey,
                        "old": {"value": (current or {}).get("value"), "status": (current or {}).get("status")},
                        "new": {"value": value, "status": status}, "origin": origin})
    if changes:
        await audit(company_id, user, "values_saved", "values",
                    {"period": period, "cells": len(changes)}, changes)
    return {"saved": len(changes), "unchanged": len(cells) - len(changes), "warnings": warnings}


# ─────────────────────────────────────────────────────────────
# Sync from modules
# ─────────────────────────────────────────────────────────────
async def sync(company_id: str, period: str, user: Optional[dict]) -> dict:
    """Refresh every module-fed cell of a month from its source adapter.

    Each cell's module value is stored in auto_value / auto_status / auto_detail. A cell a
    person overrode keeps its value (the new module value sits beside it for comparison);
    every other module-fed cell takes the module value. One adapter failing does not stop
    the others; its cells are left as they were and the failure is reported.
    """
    from app.services.tpsc_sources import SOURCES, SourceContext

    period = _require_period(period)
    config = await config_for_period(company_id, period)
    if not config:
        raise HTTPException(status_code=409, detail="No TPSC configuration governs this month yet")
    if (await period_status(company_id, period))["status"] == PERIOD_PUBLISHED:
        raise HTTPException(status_code=409, detail=f"{period} is published. Reopen it to refresh values.")

    verticals = [v for v in config.get("verticals") or [] if v.get("active", True)]
    rules = config.get("rules") or {}
    coll = get_collection(COLL_TPSC_VALUES)
    stored = {_cell_key(d.get("vertical_id"), d.get("metric_key")): d
              for d in await load_values(company_id, period)}
    people_cache: dict = {}
    now = _now()
    report = []
    totals = {"updated": 0, "overrides_kept": 0, "ok": 0, "pending": 0, "na": 0}

    for m in config.get("metrics") or []:
        stype = (m.get("source") or {}).get("type", SOURCE_MANUAL)
        if not m.get("active", True) or stype not in SOURCES:
            continue
        targets = [None] if m.get("scope") == SCOPE_COMPANY else \
            [v["id"] for v in verticals if _applies(m, v)]
        ctx = SourceContext(company_id=str(company_id), period=period, verticals=verticals,
                            rules=rules, targets=targets, _people=people_cache.get("people"))
        entry = {"metric_key": m["key"], "source": stype, "cells": len(targets),
                 "ok": 0, "pending": 0, "na": 0, "overrides_kept": 0, "error": None}
        try:
            fetched = await SOURCES[stype](ctx, (m.get("source") or {}).get("params") or {})
        except Exception as e:  # one bad adapter must not stop the rest
            entry["error"] = str(e)
            report.append(entry)
            continue
        if ctx._people is not None:
            people_cache["people"] = ctx._people
        for t in targets:
            got = fetched.get(t) or {"value": None, "status": VALUE_PENDING, "detail": {}}
            current = stored.get((t, m["key"])) or {}
            update = {"auto_value": got["value"], "auto_status": got["status"],
                      "auto_detail": got.get("detail") or {}, "synced_at": now}
            if current.get("origin") == ORIGIN_OVERRIDE:
                entry["overrides_kept"] += 1
            else:
                update.update({"value": got["value"], "status": got["status"], "origin": ORIGIN_AUTO,
                               "note": None, "updated_by": "system", "updated_by_name": "Sync",
                               "updated_at": now})
            await coll.update_one(
                {"company_id": str(company_id), "period": period, "vertical_id": t, "metric_key": m["key"]},
                {"$set": update,
                 "$setOnInsert": {"company_id": str(company_id), "period": period,
                                  "vertical_id": t, "metric_key": m["key"], "created_at": now}},
                upsert=True)
            entry[got["status"]] = entry.get(got["status"], 0) + 1
        for k in ("ok", "pending", "na", "overrides_kept"):
            totals[k] += entry[k]
        totals["updated"] += len(targets)
        report.append(entry)

    await audit(company_id, user, "values_synced", "values",
                {"period": period, **totals, "errors": [r["metric_key"] for r in report if r["error"]]})
    return {"period": period, "config_version": config.get("version"), "totals": totals,
            "metrics": report, "synced_at": _iso(now)}


# ─────────────────────────────────────────────────────────────
# Live scorecard
# ─────────────────────────────────────────────────────────────
def _filter_result(result: dict, flags: dict) -> dict:
    """Keep only the verticals the caller may see; drop company totals unless they see all."""
    visible = flags.get("visible_verticals")
    if _full_access(flags) or visible == "all":
        return result
    allowed = set(visible or [])
    result = dict(result)
    result["verticals"] = [v for v in result["verticals"] if v["id"] in allowed]
    result["company"] = None
    return result


async def live_result(company_id: str, period: str) -> Optional[dict]:
    config = await config_for_period(company_id, period)
    if not config:
        return None
    return compute(config, await load_values(company_id, period), period)


async def scorecard(company_id: str, flags: dict, start: str, end: Optional[str] = None) -> dict:
    """Engine results month by month. An entry user who sees no vertical gets nothing here:
    the scorecard is for the MD, staff and HODs allowed by hod_visibility."""
    if not (_full_access(flags) or flags.get("visible_verticals")):
        raise HTTPException(status_code=403, detail="You do not have access to the TPSC scorecard")
    from app.services.tpsc_period_service import latest_snapshot

    months = months_between(start, end or start)
    out = []
    for p in months:
        pstat = await period_status(company_id, p)
        published = pstat["status"] == PERIOD_PUBLISHED
        snap = await latest_snapshot(company_id, p) if published else None
        # A published month reads its frozen result, so a later configuration or module
        # change can never move a number that has been released.
        res = (snap or {}).get("result") if snap else await live_result(company_id, p)
        out.append({"period": p, "period_status": pstat, "provisional": not published,
                    "source": "snapshot" if snap else "live",
                    "revision": (snap or {}).get("revision"),
                    "result": _filter_result(res, flags) if res else None})
    return {"company_id": str(company_id), "months": out}
