from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.embedding_service import embed_document

from app.core.auth import get_current_user
from app.db.models.book import Book
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.book import BookPublic
from app.services import google_books
from app.services.ai_service import identify_book_from_image

router = APIRouter(prefix="/books", tags=["books"])

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_MEDIA_TYPES = {"image/jpeg", "image/png", "image/webp"}


class IdentifyResponse(BaseModel):
    """Response from the photo-identify endpoint."""
    book: BookPublic
    confidence: str
    new_book: bool  # True if we just created this Book row, False if it already existed


@router.post("/identify", response_model=IdentifyResponse)
async def identify_book(
    image: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Photograph -> identified book.

    Pipeline:
      1. Read the uploaded image bytes
      2. Ask Claude (vision) to extract title + author + ISBN
      3. Look up canonical metadata in Google Books
      4. Insert into our books table if it doesn't exist yet, else return the existing row
    """
    if image.content_type not in ALLOWED_MEDIA_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported image type. Allowed: {sorted(ALLOWED_MEDIA_TYPES)}",
        )

    image_bytes = await image.read()
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Image too large (max 10 MB)",
        )

    # Step 1: Claude vision identifies the book
    identified = await identify_book_from_image(image_bytes, image.content_type)
    if identified.confidence == "low" or not identified.title:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Could not identify a book in the image. Try a clearer photo of the cover.",
        )

    # Step 2: Google Books for canonical metadata
    canonical = await google_books.best_match(identified.title, identified.author)

    isbn = (canonical.isbn if canonical else None) or identified.isbn
    title = canonical.title if canonical else identified.title
    author = canonical.author_str if canonical else identified.author
    cover_url = canonical.cover_url if canonical else None
    description = canonical.description if canonical else None

    # Step 3: De-duplicate via ISBN if available
    book: Book | None = None
    new_book = False

    if isbn:
        result = await db.execute(select(Book).where(Book.isbn == isbn))
        book = result.scalar_one_or_none()

    if book is None:
        # Generate an embedding so this book is searchable semantically
        embedding = None
        if description:
            try:
                embedding = await embed_document(description)
            except Exception:
                # Don't fail book creation if Voyage hiccups — we can backfill later
                pass

        book = Book(
            isbn=isbn,
            title=title,
            author=author,
            cover_url=cover_url,
            description=description,
            embedding=embedding,
        )
        db.add(book)
        await db.commit()
        await db.refresh(book)
        new_book = True

    return IdentifyResponse(
        book=BookPublic.model_validate(book),
        confidence=identified.confidence,
        new_book=new_book,
    )