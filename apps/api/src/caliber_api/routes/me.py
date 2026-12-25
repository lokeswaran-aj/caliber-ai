"""Protected /api/me endpoint proving Better Auth JWT verification end-to-end."""

from __future__ import annotations

from fastapi import APIRouter

from caliber_api.auth import AuthenticatedUser, CurrentUserDep

router = APIRouter(prefix="/api", tags=["auth"])


@router.get("/me")
async def read_current_user(user: CurrentUserDep) -> AuthenticatedUser:
    """Return the verified user claims from the incoming Better Auth Bearer JWT."""
    return user
