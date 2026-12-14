"""TPSC — Team Productivity Score Card API (mounted at /api/tpsc).

Access rules live in app.utils.tpsc_access; this module only routes. See
docs/TPSC_IMPLEMENTATION_PLAN.md for the full endpoint list being built milestone by
milestone.
"""
from typing import Optional

from fastapi import APIRouter, Depends

from app.controllers.auth_controller import get_current_user
from app.utils import tpsc_access

router = APIRouter(prefix="/tpsc", tags=["TPSC"])


@router.get("/access")
async def get_access(company_id: Optional[str] = None,
                     current_user: dict = Depends(get_current_user)):
    """What the caller may do in TPSC. Staff may pass a company_id; client users always
    get the answer for their own company. Never raises for a lack of access: the flags
    say so, which is what the sidebar and route guards need."""
    return await tpsc_access.access_flags(current_user, company_id)
