import io
import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from PIL import Image as PILImage
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.models.book import Book
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.book import BookPublic
from app.services import google_books
from app.services.ai_service import identify_book_from_image
from app.services.embedding_service import embed_document

router = APIRouter(prefix="/books", tags=["books"])
logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_MEDIA_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}


class IdentifyResponse(BaseModel):
    book: BookPublic
    confidence: str
    new_book: bool


class BookCreateManual(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    author: str = Field(..., min_length=1, max_length=300)


def _sniff_content_type(image_bytes: bytes, filename: str, declared: str | None) -> str:
    """Best-effort content type from magic bytes, filename, or declared type."""
    if image_bytes[:4] == b'\xff\xd8\xff\xe0' or image_bytes[:3] == b'\xff\xd8\xff':
        return 'image/jpeg'
    if image_bytes[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png'
    if image_bytes[:4] in (b'ftyp', b'\x00\x00\x00\x18') or b'ftyp' in image_bytes[:12]:
        return 'image/heic'
    if image_bytes[:4] == b'RIFF' and image_bytes[8:12] == b'WEBP':
        return 'image/webp'
    # Fall back to declared or filename
    if declared and declared in ALLOWED_MEDIA_TYPES:
        return declared
    fn = (filename or '').lower()
    if fn.endswith(('.jpg', '.jpeg')): return 'image/jpeg'
    if fn.endswith('.png'): return 'image/png'
    if fn.endswith(('.heic', '.heif')): return 'image/heic'
    if fn.endswith('.webp'): return 'image/webp'
    return 'image/jpeg'  # default assumption


def _to_jpeg(image_bytes: bytes, media_type: str) -> tuple[bytes, str]:
    """Convert HEIC/HEIF → JPEG using Pillow. Pass through everything else."""
    if media_type not in ('image/heic', 'image/heif'):
        return image_bytes, media_type
    try:
        img = PILImage.open(io.BytesIO(image_bytes)).convert('RGB')
        buf = io.BytesIO()
        img.save(buf, format='JPEG', quality=85)
        return buf.getvalue(), 'image/jpeg'
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail='HEIC conversion failed — please use the camera directly or pick a JPEG/PNG image.',
        )


@router.post('/create', response_model=BookPublic, status_code=status.HTTP_201_CREATED)
async def create_book_manual(
    payload: BookCreateManual,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a book entry manually — used as fallback when photo scan fails."""
    title = payload.title.strip()
    author = (payload.author or 'Unknown').strip()

    result = await db.execute(
        select(Book).where(
            func.lower(Book.title) == title.lower(),
            func.lower(Book.author) == author.lower(),
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        return existing

    book = Book(title=title, author=author)
    db.add(book)
    await db.commit()
    await db.refresh(book)
    return book


@router.post('/identify', response_model=IdentifyResponse)
async def identify_book(
    image: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    image_bytes = await image.read()
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail='Image too large (max 10 MB)')

    # Detect real content type from bytes — don't trust what the client claims
    content_type = _sniff_content_type(image_bytes, image.filename or '', image.content_type)

    if content_type not in ALLOWED_MEDIA_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported image type '{content_type}'. Use JPEG, PNG, WebP, or HEIC.",
        )

    # Convert HEIC → JPEG so Claude can read it
    image_bytes, content_type = _to_jpeg(image_bytes, content_type)

    # Step 1: Claude vision — accept any confidence, we pre-fill and let user correct
    identified = await identify_book_from_image(image_bytes, content_type)
    if not identified.title:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail='Could not identify a book in the image. Try a clearer photo of the cover.',
        )

    # Step 2: Google Books for canonical metadata — optional enrichment only.
    # Rate-limits (429) and any other HTTP/network errors are non-fatal: we fall
    # back to Claude's detected data and still return a usable book to the client.
    canonical = None
    if identified.confidence in ('high', 'medium'):
        try:
            canonical = await google_books.best_match(identified.title, identified.author)
        except Exception as exc:
            logger.warning(
                "[identify] Google Books enrichment failed (%s: %s); proceeding with Claude data",
                type(exc).__name__, exc,
            )

    isbn = (canonical.isbn if canonical else None) or identified.isbn
    title = canonical.title if canonical else identified.title
    author = canonical.author_str if canonical else identified.author
    cover_url = canonical.cover_url if canonical else None
    description = canonical.description if canonical else None

    # Step 3: De-duplicate — ISBN first, then case-insensitive title+author fallback
    book: Book | None = None
    new_book = False

    if isbn:
        result = await db.execute(select(Book).where(Book.isbn == isbn))
        book = result.scalar_one_or_none()

    if book is None:
        result = await db.execute(
            select(Book).where(
                func.lower(Book.title) == title.lower(),
                func.lower(Book.author) == author.lower(),
            )
        )
        book = result.scalar_one_or_none()

    if book is None:
        embedding = None
        if description:
            try:
                embedding = await embed_document(description)
            except Exception:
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
