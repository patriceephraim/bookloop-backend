import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.db.models.loan import LoanStatus
from app.schemas.listing import ListingPublic
from app.schemas.user import UserPublic


class LoanCreate(BaseModel):
    listing_id: uuid.UUID
    message: str | None = Field(None, max_length=500)


class LoanPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    listing: ListingPublic
    borrower: UserPublic
    lender: UserPublic
    status: LoanStatus
    message: str | None
    requested_at: datetime
    accepted_at: datetime | None
    returned_at: datetime | None


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)


class MessagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    loan_id: uuid.UUID
    sender: UserPublic
    content: str
    created_at: datetime
