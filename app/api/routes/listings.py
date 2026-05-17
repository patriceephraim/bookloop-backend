import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import Point
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.embedding_service import embed_query



from app.core.auth import get_current_user
from app.db.models.book import Book
from app.db.models.listing import Listing
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.common import GeoPoint
from app.schemas.listing import ListingCreate, ListingPublic

from typing import Annotated

from fastapi import Query
from geoalchemy2.functions import ST_Distance, ST_DWithin, ST_MakePoint
from sqlalchemy import cast
from geoalchemy2 import Geography

from app.db.models.listing import ListingStatus
from app.schemas.listing import ListingNearby

router = APIRouter(prefix="/listings", tags=["listings"])


# Cosine distance threshold for semantic search results.
# voyage-3 normalized embeddings: ~0.2-0.4 = strong match, ~0.4-0.6 = decent,
# >0.6 = noise. Adjust if results feel too strict or too loose.
SEMANTIC_THRESHOLD = 0.7


def _listing_to_public(listing: Listing) -> ListingPublic:
    """
    Convert a SQLAlchemy Listing to its API shape.
    The DB stores location as a PostGIS geography blob; we unpack it to {lat, lng} here.
    """
    point = to_shape(listing.location)
    return ListingPublic(
        id=listing.id,
        book=listing.book,
        user=listing.user,
        condition=listing.condition,
        status=listing.status,
        location=GeoPoint(lat=point.y, lng=point.x),
        notes=listing.notes,
        created_at=listing.created_at,
    )


@router.get("/mine", response_model=list[ListingPublic])
async def get_my_listings(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return all listings owned by the current user."""
    stmt = select(Listing).where(Listing.user_id == user.id).order_by(Listing.created_at.desc())
    result = await db.execute(stmt)
    return [_listing_to_public(listing) for listing in result.scalars().all()]


@router.post("", response_model=ListingPublic, status_code=status.HTTP_201_CREATED)
async def create_listing(
    payload: ListingCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new listing for an existing book."""
    # Confirm the book exists
    book = await db.get(Book, payload.book_id)
    if book is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Book not found",
        )

    listing = Listing(
        user_id=user.id,
        book_id=payload.book_id,
        condition=payload.condition,
        location=from_shape(Point(payload.location.lng, payload.location.lat), srid=4326),
        notes=payload.notes,
    )
    db.add(listing)
    await db.commit()
    # Refresh ALL attributes — without this, listing.location is still the Python
    # object we passed in, not the WKBElement GeoAlchemy2 returns from the DB.
    await db.refresh(listing)

    return _listing_to_public(listing)


@router.get("/{listing_id}", response_model=ListingPublic)
async def get_listing(
    listing_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get a single listing by ID. Public — no auth required to view."""
    listing = await db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Listing not found",
        )
    return _listing_to_public(listing)


@router.get("/nearby/search", response_model=list[ListingNearby])
async def listings_nearby(
    lat: Annotated[float, Query(ge=-90, le=90, description="User's latitude")],
    lng: Annotated[float, Query(ge=-180, le=180, description="User's longitude")],
    radius_m: Annotated[int, Query(ge=50, le=20000, description="Search radius in meters")] = 1000,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    db: AsyncSession = Depends(get_db),
):
    """
    Find listings within `radius_m` meters of (lat, lng).
    Returns up to `limit` results, sorted by distance ascending.
    Only 'available' listings are returned.
    """
    # User's location as a PostGIS geography point.
    # ST_MakePoint takes (lng, lat) — same order trap as WKT.
    user_point = cast(ST_MakePoint(lng, lat), Geography(srid=4326))

    distance_expr = ST_Distance(Listing.location, user_point).label("distance_meters")

    stmt = (
        select(Listing, distance_expr)
        .where(ST_DWithin(Listing.location, user_point, radius_m))
        .where(Listing.status == ListingStatus.available)
        .order_by(distance_expr)
        .limit(limit)
    )

    result = await db.execute(stmt)
    rows = result.all()

    return [
        ListingNearby(
            **_listing_to_public(listing).model_dump(),
            distance_meters=round(distance, 1),
        )
        for listing, distance in rows
    ]


@router.get("/search/semantic", response_model=list[ListingNearby])
async def semantic_search(
    q: Annotated[str, Query(min_length=3, max_length=300)],
    lat: Annotated[float, Query(ge=-90, le=90)],
    lng: Annotated[float, Query(ge=-180, le=180)],
    radius_m: Annotated[int, Query(ge=50, le=20000)] = 5000,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
    db: AsyncSession = Depends(get_db),
):
    """
    Semantic search over local listings.
    User's text query is embedded and matched against book embeddings.
    Filters out results above SEMANTIC_THRESHOLD cosine distance to keep noise out.
    """
    query_vector = await embed_query(q)

    user_point = cast(ST_MakePoint(lng, lat), Geography(srid=4326))
    distance_expr = ST_Distance(Listing.location, user_point).label("distance_meters")
    similarity_expr = Book.embedding.cosine_distance(query_vector).label("similarity")

    stmt = (
        select(Listing, distance_expr, similarity_expr)
        .join(Book, Listing.book_id == Book.id)
        .where(ST_DWithin(Listing.location, user_point, radius_m))
        .where(Listing.status == ListingStatus.available)
        .where(Book.embedding.isnot(None))
        .where(similarity_expr < SEMANTIC_THRESHOLD)
        .order_by(similarity_expr)
        .limit(limit)
    )

    result = await db.execute(stmt)
    rows = result.all()

    return [
        ListingNearby(
            **_listing_to_public(listing).model_dump(),
            distance_meters=round(distance, 1),
        )
        for listing, distance, _similarity in rows
    ]