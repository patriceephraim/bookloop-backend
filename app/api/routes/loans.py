import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from geoalchemy2.shape import to_shape
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.auth import get_current_user
from app.db.models.listing import Listing, ListingStatus
from app.db.models.loan import Loan, LoanStatus, Message
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.common import GeoPoint
from app.schemas.listing import ListingPublic
from app.schemas.loan import LoanCreate, LoanPublic, MessageCreate, MessagePublic

router = APIRouter(prefix="/loans", tags=["loans"])

_LOAN_OPTIONS = [
    selectinload(Loan.borrower),
    selectinload(Loan.lender),
    selectinload(Loan.listing).selectinload(Listing.book),
    selectinload(Loan.listing).selectinload(Listing.user),
]


def _listing_pub(listing: Listing) -> ListingPublic:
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


def _loan_pub(loan: Loan) -> LoanPublic:
    return LoanPublic(
        id=loan.id,
        listing=_listing_pub(loan.listing),
        borrower=loan.borrower,
        lender=loan.lender,
        status=loan.status,
        message=loan.message,
        requested_at=loan.requested_at,
        accepted_at=loan.accepted_at,
        returned_at=loan.returned_at,
    )


async def _load_loan(loan_id: uuid.UUID, db: AsyncSession) -> Loan:
    stmt = select(Loan).options(*_LOAN_OPTIONS).where(Loan.id == loan_id)
    result = await db.execute(stmt)
    loan = result.scalar_one_or_none()
    if loan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Loan not found")
    return loan


@router.post("", response_model=LoanPublic, status_code=status.HTTP_201_CREATED)
async def create_loan(
    payload: LoanCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    listing = await db.get(Listing, payload.listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found")
    if listing.status != ListingStatus.available:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Listing is not available")
    if listing.user_id == user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot borrow your own book")

    loan = Loan(
        listing_id=listing.id,
        borrower_id=user.id,
        lender_id=listing.user_id,
        message=payload.message,
    )
    db.add(loan)
    await db.commit()
    return _loan_pub(await _load_loan(loan.id, db))


@router.get("", response_model=list[LoanPublic])
async def list_loans(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Loan)
        .options(*_LOAN_OPTIONS)
        .where(or_(Loan.borrower_id == user.id, Loan.lender_id == user.id))
        .order_by(Loan.requested_at.desc())
    )
    result = await db.execute(stmt)
    return [_loan_pub(loan) for loan in result.scalars().all()]


@router.get("/{loan_id}", response_model=LoanPublic)
async def get_loan(
    loan_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    loan = await _load_loan(loan_id, db)
    if loan.borrower_id != user.id and loan.lender_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your loan")
    return _loan_pub(loan)


@router.post("/{loan_id}/accept", response_model=LoanPublic)
async def accept_loan(
    loan_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    loan = await _load_loan(loan_id, db)
    if loan.lender_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the lender can accept")
    if loan.status != LoanStatus.requested:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Loan is already {loan.status}")

    loan.status = LoanStatus.active
    loan.accepted_at = datetime.now(timezone.utc)
    listing = await db.get(Listing, loan.listing_id)
    if listing:
        listing.status = ListingStatus.on_loan
    await db.commit()
    return _loan_pub(await _load_loan(loan_id, db))


@router.post("/{loan_id}/decline", response_model=LoanPublic)
async def decline_loan(
    loan_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    loan = await _load_loan(loan_id, db)
    if loan.lender_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the lender can decline")
    if loan.status != LoanStatus.requested:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Loan is already {loan.status}")

    loan.status = LoanStatus.declined
    await db.commit()
    return _loan_pub(await _load_loan(loan_id, db))


@router.post("/{loan_id}/return", response_model=LoanPublic)
async def return_loan(
    loan_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    loan = await _load_loan(loan_id, db)
    if loan.borrower_id != user.id and loan.lender_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your loan")
    if loan.status != LoanStatus.active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Loan is not active")

    loan.status = LoanStatus.returned
    loan.returned_at = datetime.now(timezone.utc)
    listing = await db.get(Listing, loan.listing_id)
    if listing:
        listing.status = ListingStatus.available
    await db.commit()
    return _loan_pub(await _load_loan(loan_id, db))


@router.get("/{loan_id}/messages", response_model=list[MessagePublic])
async def get_messages(
    loan_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    loan = await _load_loan(loan_id, db)
    if loan.borrower_id != user.id and loan.lender_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your loan")

    stmt = (
        select(Message)
        .options(selectinload(Message.sender))
        .where(Message.loan_id == loan_id)
        .order_by(Message.created_at)
    )
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/{loan_id}/messages", response_model=MessagePublic, status_code=status.HTTP_201_CREATED)
async def send_message(
    loan_id: uuid.UUID,
    payload: MessageCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    loan = await _load_loan(loan_id, db)
    if loan.borrower_id != user.id and loan.lender_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your loan")

    msg = Message(loan_id=loan_id, sender_id=user.id, content=payload.content)
    db.add(msg)
    await db.commit()

    stmt = select(Message).options(selectinload(Message.sender)).where(Message.id == msg.id)
    result = await db.execute(stmt)
    return result.scalar_one()
