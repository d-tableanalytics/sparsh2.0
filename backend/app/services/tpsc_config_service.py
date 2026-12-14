"""TPSC configuration: which version of a company's configuration governs a month.

A configuration version is one document carrying verticals, metrics, score tree and rules.
Activating a new version with `effective_from` supersedes the previous one from that month
on; the previous version keeps governing the months before it. That is why resolution is
by period and not simply "the active one".
"""
from typing import Optional

from app.db.mongodb import get_collection
from app.models.tpsc import (
    COLL_TPSC_CONFIGS, CONFIG_ACTIVE, CONFIG_SUPERSEDED, valid_period,
)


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
