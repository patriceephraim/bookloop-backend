"""
Backfill embeddings for all books that don't have one yet.
Run once after adding Voyage payment method.
"""
import asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import AsyncSessionLocal
from app.db.models.book import Book
from app.services.embedding_service import embed_query


def book_to_text(book: Book) -> str:
    """Combine title + author + description for embedding."""
    parts = [book.title, book.author]
    if book.description:
        parts.append(book.description)
    return " · ".join(p for p in parts if p)


async def backfill():
    async with AsyncSessionLocal() as session:
        # Find all books with no embedding
        result = await session.execute(
            select(Book).where(Book.embedding.is_(None))
        )
        books = result.scalars().all()

        if not books:
            print("All books already have embeddings. Nothing to do.")
            return

        print(f"Found {len(books)} books without embeddings. Backfilling...")

        for i, book in enumerate(books, 1):
            text = book_to_text(book)
            try:
                vector = await embed_query(text)
                book.embedding = vector
                print(f"  [{i}/{len(books)}] ✓ {book.title}")
                await session.commit()
            except Exception as e:
                print(f"  [{i}/{len(books)}] ✗ {book.title} — {e}")
                await session.rollback()

        print(f"\nDone. Backfilled {len(books)} books.")


if __name__ == "__main__":
    asyncio.run(backfill())