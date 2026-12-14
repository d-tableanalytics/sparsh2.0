"""TPSC access control: which company a request acts on, and what the caller may do there.

Two rules decide everything:

  * Company scope. Client-side users (clientadmin / clientuser) are pinned to their own
    company whatever they pass. Sparsh staff (superadmin / admin) administer every company
    and must name one. Anyone else is refused.
  * Capability. Staff may do everything. A client MD (clientadmin, or governance role MD)
    views, enters and publishes for their company, and configures it unless the company's
    rules switch that off. Other client users may enter only the metrics assigned to them,
    and an HOD sees verticals only as far as the company's `hod_visibility` rule allows.

TPSC is opt-in per company (`companies.tpsc_enabled`, missing means OFF). A client user of
a disabled company can do nothing; staff still can, so they can set a company up before
switching it on.
"""
from typing import Optional

from bson import ObjectId
from fastapi import HTTPException

from app.controllers.auth_controller import CLIENT_RANK, client_rank
from app.db.mongodb import get_collection

STAFF_ROLES = {"superadmin", "admin"}
CLIENT_ROLES = {"clientadmin", "clientuser"}
# Only these roles may switch TPSC on or off for a company.
TOGGLE_ROLES = STAFF_ROLES

CAPABILITIES = ("can_view", "can_configure", "can_enter", "can_publish", "can_manage_templates")


def _role(user: dict) -> str:
    return (user.get("role") or "").lower()


def is_staff(user: dict) -> bool:
    return _role(user) in STAFF_ROLES


def is_client(user: dict) -> bool:
    return _role(user) in CLIENT_ROLES


def is_md(user: dict) -> bool:
    return is_client(user) and client_rank(user) >= CLIENT_RANK["MD"]


def is_hod(user: dict) -> bool:
    return is_client(user) and client_rank(user) == CLIENT_RANK["HOD"]


async def is_tpsc_enabled(company_id: Optional[str]) -> bool:
    """Whether TPSC is switched on for a company. A missing flag means OFF."""
    if not company_id:
        return False
    try:
        company = await get_collection("companies").find_one({"_id": ObjectId(str(company_id))})
    except Exception:
        return False
    return bool(company and company.get("tpsc_enabled", False))


async def tpsc_enabled_company_ids() -> set:
    docs = await get_collection("companies").find(
        {"tpsc_enabled": True}, {"_id": 1}).to_list(5000)
    return {str(d["_id"]) for d in docs}


def resolve_company(user: dict, company_id: Optional[str]) -> str:
    """The company this request may act on. Client-side users are pinned to their own,
    whatever they passed; staff must name one explicitly."""
    if is_client(user):
        own = str(user.get("company_id") or "")
        if not own:
            raise HTTPException(status_code=400, detail="Your account is not linked to a company")
        return own
    if is_staff(user):
        cid = str(company_id or "").strip()
        if not cid:
            raise HTTPException(status_code=400, detail="company_id is required")
        try:
            ObjectId(cid)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid company_id")
        return cid
    raise HTTPException(status_code=403, detail="Not authorized to access TPSC")


def _no_access(company_id: Optional[str], enabled: bool, reason: str) -> dict:
    flags = {c: False for c in CAPABILITIES}
    flags.update({"company_id": company_id, "enabled": enabled, "is_staff": False,
                  "is_md": False, "assigned_metrics": [], "visible_verticals": [],
                  "reason": reason})
    return flags


async def access_flags(user: dict, company_id: Optional[str] = None) -> dict:
    """What `user` may do in TPSC for a company.

    For staff, `company_id` is optional: without one the answer is about the module in
    general (used to show the sidebar entry before a company is picked).
    `visible_verticals` is "all" or a list of vertical ids.
    """
    from app.services.tpsc_config_service import config_for_period

    if is_staff(user):
        cid = str(company_id or "").strip() or None
        flags = {c: True for c in CAPABILITIES}
        flags.update({
            "company_id": cid,
            "enabled": (await is_tpsc_enabled(cid)) if cid else None,
            "is_staff": True, "is_md": False,
            "assigned_metrics": [], "visible_verticals": "all", "reason": None,
        })
        return flags

    if not is_client(user):
        return _no_access(None, False, "TPSC is available to company users and Sparsh admins")

    cid = str(user.get("company_id") or "") or None
    if not cid:
        return _no_access(None, False, "Your account is not linked to a company")
    enabled = await is_tpsc_enabled(cid)
    if not enabled:
        return _no_access(cid, False, "TPSC is not enabled for this company")

    config = await config_for_period(cid) or {}
    rules = config.get("rules") or {}
    uid = str(user.get("_id") or user.get("id") or "")
    assigned = [m.get("key") for m in (config.get("metrics") or [])
                if m.get("active", True) and uid and uid in [str(x) for x in (m.get("entry_user_ids") or [])]]

    md = is_md(user)
    visible = []
    if md:
        visible = "all"
    elif is_hod(user):
        rule = rules.get("hod_visibility", "none")
        if rule == "all":
            visible = "all"
        elif rule == "own_vertical":
            dept = str(user.get("department_id") or "")
            visible = [v.get("id") for v in (config.get("verticals") or [])
                       if v.get("active", True) and dept
                       and dept in [str(d) for d in (v.get("department_ids") or [])]]

    return {
        "company_id": cid,
        "enabled": True,
        "is_staff": False,
        "is_md": md,
        "can_view": md or bool(assigned) or bool(visible),
        "can_configure": md and bool(rules.get("client_can_configure", True)),
        "can_enter": md or bool(assigned),
        "can_publish": md,
        "can_manage_templates": False,
        "assigned_metrics": assigned,
        "visible_verticals": visible,
        "reason": None,
    }


async def require(user: dict, company_id: Optional[str], capability: str) -> dict:
    """Resolve the company, check the capability, and return the caller's flags.

    Raises 400/403 exactly as resolve_company does, and 403 when the company has TPSC
    switched off (client users) or the caller lacks `capability`.
    """
    if capability not in CAPABILITIES:
        raise ValueError(f"Unknown TPSC capability '{capability}'")
    cid = resolve_company(user, company_id)
    flags = await access_flags(user, cid)
    if not is_staff(user) and not flags.get("enabled"):
        raise HTTPException(status_code=403,
                            detail="TPSC is not enabled for this company. Contact your administrator.")
    if not flags.get(capability):
        raise HTTPException(status_code=403, detail="You do not have permission for this TPSC action")
    return flags
