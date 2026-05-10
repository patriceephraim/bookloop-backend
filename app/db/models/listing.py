import enum
import uuid
from datetime import datetime

from geoalchemy2 import Geography
from sqlalchemy import String, DateTime, ForeignKey, Enum, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class ListingStatus(str, enum.Enum):
    available = "available"
    on_loan = "on_loan"
    hidden = "hidden"


class ListingCondition(str, enum.Enum):
    like_new = "like_new"
    good = "good"
    worn = "worn"


class Listing(Base):
    """
    A specific physical copy of a book listed by a user.
    The 'bridge' between users and books, plus geo + condition + status.
    """
    __tablename__ = "listings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    book_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("books.id", ondelete="RESTRICT"), index=True
    )

    condition: Mapped[ListingCondition] = mapped_column(
        Enum(ListingCondition, name="listing_condition"), default=ListingCondition.good
    )
    status: Mapped[ListingStatus] = mapped_column(
        Enum(ListingStatus, name="listing_status"),
        default=ListingStatus.available,
        index=True,
    )

    # Geographic point — where the book can be picked up.
    # SRID 4326 = WGS84, the standard lat/lng coordinate system.
    location: Mapped[str] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False)
    )

    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user = relationship("User", lazy="selectin")
    book = relationship("Book", lazy="selectin")