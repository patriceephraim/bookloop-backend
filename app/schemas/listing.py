import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.db.models.listing import ListingCondition, ListingStatus
from app.schemas.book import BookPublic
from app.schemas.common import GeoPoint
from app.schemas.user import UserPublic


class ListingCreate(BaseModel):
    """Create a new listing for a book the user already knows about."""
    book_id: uuid.UUID
    location: GeoPoint
    condition: ListingCondition = ListingCondition.good
    notes: str | None = Field(None, max_length=500)


class ListingUpdate(BaseModel):
    """Partial update — change condition, status, location, or notes."""
    location: GeoPoint | None = None
    condition: ListingCondition | None = None
    status: ListingStatus | None = None
    notes: str | None = Field(None, max_length=500)


class ListingPublic(BaseModel):
    """A listing as seen by other users on the map or in search."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    book: BookPublic
    user: UserPublic
    condition: ListingCondition
    status: ListingStatus
    location: GeoPoint
    notes: str | None
    created_at: datetime


class ListingNearby(ListingPublic):
    """A listing returned by the geo-search endpoint, with distance included."""
    distance_meters: float