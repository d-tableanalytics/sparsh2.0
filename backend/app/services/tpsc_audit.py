"""TPSC audit trail — who changed what, per company.

The platform activity log carries no company_id, and TPSC's MD needs to see their own
company's history, so TPSC keeps its own collection. Writing an audit row must never
break the action being audited.
"""
import logging
from datetime import datetime, timezone
from typing import List, Optional

from app.db.mongodb import get_collection
from app.models.tpsc import COLL_TPSC_AUDIT

logger = logging.getLogger(__name__)


def actor_of(user: Optional[dict]) -> dict:
    user = user or {}
    return {
        "id": str(user.get("_id") or user.get("id") or ""),
        "name": (user.get("full_name") or user.get("name") or user.get("email") or ""),
        "role": user.get("role") or "",
    }


async def audit(company_id: Optional[str], user: Optional[dict], action: str,
                entity: str = "", detail: Optional[dict] = None,
                changes: Optional[List[dict]] = None) -> None:
    try:
        await get_collection(COLL_TPSC_AUDIT).insert_one({
            "company_id": str(company_id or ""),
            "actor": actor_of(user),
            "action": action,
            "entity": entity,
            "detail": detail or {},
            "changes": changes or [],
            "at": datetime.now(timezone.utc),
        })
    except Exception as e:  # never fail the caller over its audit row
        logger.warning("TPSC audit write failed (%s / %s): %s", company_id, action, e)
