import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UserCreate(BaseModel):
    """Payload for creating a user (called after Clerk sign-up)."""
    username: str = Field(..., min_length=2, max_length=50)
    avatar_url: str | None = Field(None, max_length=500)


class UserUpdate(BaseModel):
    """Partial update — all fields optional."""
    username: str | None = Field(None, min_length=2, max_length=50)
    avatar_url: str | None = Field(None, max_length=500)
    home_lat: float | None = Field(None)
    home_lng: float | None = Field(None)


class UserPublic(BaseModel):
    """User info safe to expose to other users (no clerk_id, no email)."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    avatar_url: str | None


class UserMe(UserPublic):
    """Extended profile shown only to the user themselves."""
    home_lat: float | None = None
    home_lng: float | None = None
    created_at: datetime