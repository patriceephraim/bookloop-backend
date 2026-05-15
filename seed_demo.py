#!/usr/bin/env python3
"""
Seed demo listings for the investor demo.
Run from the bookloop-backend directory:
  source venv/bin/activate && python seed_demo.py
"""
import asyncio
import uuid

import asyncpg

DATABASE_URL = "postgresql://bookloop:bookloop@localhost:5432/bookloop"

DEMO_BOOKS = [
    {
        "isbn": "9780593135204",
        "title": "Project Hail Mary",
        "author": "Andy Weir",
        "description": "A lone astronaut must save the earth from disaster in this propulsive, gripping tale — perfect for science fiction fans who want big ideas and heart.",
    },
    {
        "isbn": "9780679731726",
        "title": "The Remains of the Day",
        "author": "Kazuo Ishiguro",
        "description": "A dignified English butler reflects on decades of service and the quiet tragedy of a life devoted to duty over feeling. Deeply moving literary fiction.",
    },
    {
        "isbn": "9780399590504",
        "title": "Educated",
        "author": "Tara Westover",
        "description": "A remarkable memoir about a young woman who grew up in a survivalist family in the mountains of Idaho and eventually earned a PhD from Cambridge University.",
    },
    {
        "isbn": "9781984880963",
        "title": "The Thursday Murder Club",
        "author": "Richard Osman",
        "description": "Four retirees meet weekly to investigate cold cases in their peaceful English village — until a real murder lands on their doorstep. Cozy mystery at its best.",
    },
    {
        "isbn": "9781635575637",
        "title": "Piranesi",
        "author": "Susanna Clarke",
        "description": "A man lives alone in a mysterious house of infinite halls and tidal statues, with no memory of who he was before. Strange, beautiful, and utterly original.",
    },
    {
        "isbn": "9780385545136",
        "title": "Tomorrow, and Tomorrow, and Tomorrow",
        "author": "Gabrielle Zevin",
        "description": "A sweeping story about love, friendship, and the video games two collaborators create together over thirty years. Moving, funny, and surprisingly profound.",
    },
]

# Scattered within ~500m of the user's actual location for testing
LOCATIONS = [
    {"lat": 45.44247, "lng": -75.66455, "condition": "good"},
    {"lat": 45.44320, "lng": -75.66200, "condition": "like_new"},
    {"lat": 45.44120, "lng": -75.66600, "condition": "good"},
    {"lat": 45.44400, "lng": -75.66550, "condition": "worn"},
    {"lat": 45.44150, "lng": -75.66300, "condition": "like_new"},
    {"lat": 45.44280, "lng": -75.66800, "condition": "good"},
]

SEED_CLERK_ID = "demo_seed_investor"
SEED_USERNAME = "maya_glebe"


async def seed():
    conn = await asyncpg.connect(DATABASE_URL)

    # ── User ──────────────────────────────────────────────────────────────────
    existing = await conn.fetchrow(
        "SELECT id FROM users WHERE clerk_id = $1", SEED_CLERK_ID
    )
    if existing:
        user_id = str(existing["id"])
        print(f"✓ Using existing demo user ({SEED_USERNAME})")
    else:
        user_id = str(uuid.uuid4())
        await conn.execute(
            """
            INSERT INTO users (id, clerk_id, username, created_at, updated_at)
            VALUES ($1, $2, $3, NOW(), NOW())
            """,
            user_id, SEED_CLERK_ID, SEED_USERNAME,
        )
        print(f"✓ Created demo user: @{SEED_USERNAME}")

    # ── Books + listings ──────────────────────────────────────────────────────
    seeded = 0
    for book_data, loc in zip(DEMO_BOOKS, LOCATIONS):
        # Upsert book by ISBN
        existing_book = await conn.fetchrow(
            "SELECT id FROM books WHERE isbn = $1", book_data["isbn"]
        )
        if existing_book:
            book_id = str(existing_book["id"])
        else:
            book_id = str(uuid.uuid4())
            await conn.execute(
                """
                INSERT INTO books (id, isbn, title, author, description, cover_url, created_at, updated_at)
                VALUES ($1, $2, $3, $4, $5, NULL, NOW(), NOW())
                """,
                book_id, book_data["isbn"], book_data["title"],
                book_data["author"], book_data["description"],
            )

        # Skip if this demo user already has a listing for this book
        existing_listing = await conn.fetchrow(
            "SELECT id FROM listings WHERE user_id = $1 AND book_id = $2",
            user_id, book_id,
        )
        if existing_listing:
            print(f"  – Already listed: {book_data['title']}")
            continue

        wkt = f"POINT({loc['lng']} {loc['lat']})"
        await conn.execute(
            """
            INSERT INTO listings (id, user_id, book_id, condition, status, location, created_at, updated_at)
            VALUES ($1, $2, $3, $4, 'available', ST_GeogFromText($5), NOW(), NOW())
            """,
            str(uuid.uuid4()), user_id, book_id, loc["condition"], wkt,
        )
        print(f"  ✓ {book_data['title']} by {book_data['author']}")
        seeded += 1

    print(f"\n✅ Done — {seeded} new listing(s) seeded in Glebe, Ottawa")
    await conn.close()


if __name__ == "__main__":
    asyncio.run(seed())
