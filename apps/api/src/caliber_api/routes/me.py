"""Protected /api/me endpoint proving Better Auth JWT verification end-to-end."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from caliber_api.auth import CurrentUserDep

router = APIRouter(prefix="/api", tags=["auth"])


class MeResponse(BaseModel):
    user_id: str
    email: str | None = None
    name: str | None = None


@router.get("/me")
async def read_current_user(user: CurrentUserDep) -> MeResponse:
    """Return the verified user claims from the incoming Better Auth Bearer JWT."""
    return MeResponse(user_id=user.user_id, email=user.email, name=user.name)
