import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class BookCreate(BaseModel):
    """
    Used internally when we need to create a new canonical book entry.
    Usually called after AI vision identifies a book the DB doesn't have yet.
    """
    isbn: str | None = Field(None, max_length=20)
    title: str = Field(..., min_length=1, max_length=500)
    author: str = Field(..., min_length=1, max_length=300)
    cover_url: str | None = Field(None, max_length=1000)
    description: str | None = None


class BookPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    isbn: str | None
    title: str
    author: str
    cover_url: str | None
    description: str | None
    created_at: datetime