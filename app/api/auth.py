"""Staff authentication & mock Task 5 RBAC token endpoints (Shared Contract v1)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.db.models import StaffAccount
from app.schemas.contracts import StaffAccountDTO, StaffTokenRequest, StaffTokenResponse
from app.security.auth import AppError, StaffPrincipal, StaffRole, create_staff_jwt, require_staff

router = APIRouter(prefix="/auth", tags=["Authentication & RBAC (Mock Task 5)"])


@router.get("/demo-accounts", response_model=list[StaffAccountDTO])
async def list_demo_accounts(
    session: AsyncSession = Depends(get_db),
) -> list[StaffAccountDTO]:
    """List seeded synthetic staff accounts (for PC admin demo role switching & dual-review testing)."""
    rows = (
        await session.execute(select(StaffAccount).where(StaffAccount.active.is_(True)).order_by(StaffAccount.user_id))
    ).scalars().all()
    return [
        StaffAccountDTO(
            user_id=r.user_id,
            display_name=r.display_name,
            role=r.role,  # type: ignore[arg-type]
            cities=json.loads(r.cities_json),
            stations=json.loads(r.stations_json),
            active=r.active,
        )
        for r in rows
    ]


@router.post("/staff/token", response_model=StaffTokenResponse)
async def issue_staff_token(
    body: StaffTokenRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> StaffTokenResponse:
    """Issue a Contract v1 Staff Bearer JWT (compatible with Task 5 rider-privacy-vault)."""
    settings = request.app.state.settings
    account = (
        await session.execute(select(StaffAccount).where(StaffAccount.user_id == body.user_id))
    ).scalar_one_or_none()

    if account is not None:
        if not account.active:
            raise AppError(403, "ACCOUNT_DISABLED", f"Account '{body.user_id}' is disabled.")
        role = body.role or account.role
        cities = body.cities if body.cities is not None else json.loads(account.cities_json)
        stations = body.stations if body.stations is not None else json.loads(account.stations_json)
        display_name = account.display_name
    else:
        if not settings.allow_demo_login or body.role is None:
            raise AppError(404, "ACCOUNT_NOT_FOUND", f"Staff account '{body.user_id}' not found.")
        role = body.role
        cities = body.cities if body.cities is not None else ["*"]
        stations = body.stations if body.stations is not None else ["*"]
        display_name = body.user_id

    # Validate role enum
    StaffRole(role)

    token = create_staff_jwt(
        secret=settings.jwt_secret,
        user_id=body.user_id,
        role=role,
        cities=cities,
        stations=stations,
        exp_minutes=settings.jwt_exp_minutes,
        algorithm=settings.jwt_algorithm,
    )
    return StaffTokenResponse(
        access_token=token,
        expires_in_seconds=settings.jwt_exp_minutes * 60,
        user_id=body.user_id,
        display_name=display_name,
        role=role,
        cities=cities,
        stations=stations,
    )


@router.get("/me", response_model=StaffAccountDTO)
async def get_current_staff(
    principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> StaffAccountDTO:
    account = (
        await session.execute(select(StaffAccount).where(StaffAccount.user_id == principal.user_id))
    ).scalar_one_or_none()
    return StaffAccountDTO(
        user_id=principal.user_id,
        display_name=account.display_name if account else principal.user_id,
        role=principal.role.value,  # type: ignore[arg-type]
        cities=sorted(principal.cities),
        stations=sorted(principal.stations),
        active=account.active if account else True,
    )
