from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.user import UserMe, UserUpdate

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=UserMe)
async def read_me(user: User = Depends(get_current_user)):
    """Returns the current authenticated user's profile."""
    return user


@router.patch("", response_model=UserMe)
async def update_me(
    payload: UserUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update the current user's profile (username, avatar)."""
    if payload.username is not None:
        user.username = payload.username
    if payload.avatar_url is not None:
        user.avatar_url = payload.avatar_url
    if payload.home_lat is not None:
        user.home_lat = payload.home_lat
    if payload.home_lng is not None:
        user.home_lng = payload.home_lng

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already taken",
        )

    await db.refresh(user)
    return user