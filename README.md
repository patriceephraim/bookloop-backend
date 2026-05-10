# Bookloop

A community book exchange backend. Neighbors list books they're willing to lend or trade; a mobile app shows them on a map and lets people request to borrow.

Built as a portfolio project to explore geo + vector search, multimodal AI, and modern async Python patterns in one app.

## What makes it interesting

Most "AI app" portfolio projects pick one trick — a chat wrapper, a RAG pipeline, an image classifier. Bookloop combines three things in one Postgres query:

1. **Geographic filtering** — find listings within X meters of the user (PostGIS, GiST-indexed, sphere-aware distance math)
2. **Semantic vector search** — match natural-language queries like *"thriller set in Italy, not too violent"* against book descriptions (Voyage AI embeddings + pgvector cosine distance)
3. **Status filtering + sorting** — only show available books, sorted by distance or similarity

All three execute together in a single SQL statement. No application-side filtering, no in-memory sorting, no N+1 queries.

## Stack

- **Web framework** — FastAPI (async)
- **Database** — Postgres 17 with two extensions: PostGIS (geo) and pgvector (embeddings)
- **ORM** — SQLAlchemy 2.0 async with `asyncpg`
- **Migrations** — Alembic
- **Auth** — Clerk JWTs verified via JWKS public keys (no shared secrets, no passwords stored)
- **AI** — Claude Opus 4.7 with vision (book cover identification via tool-use); Voyage `voyage-3` (text embeddings)
- **External** — Google Books API for canonical book metadata
- **Local dev** — Docker Compose for the database

## Architecture

```
app/
├── main.py                  FastAPI app + router registration
├── api/routes/
│   ├── me.py               GET/PATCH /api/me
│   ├── books.py            POST /api/books/identify
│   └── listings.py         POST/GET listings + geo + semantic search
├── core/
│   ├── config.py           Pydantic settings from .env
│   └── auth.py             Clerk JWT verifier + auto-create-user
├── db/
│   ├── session.py          Async SQLAlchemy engine + session factory
│   ├── base.py             DeclarativeBase
│   └── models/             User, Book, Listing
├── schemas/                Pydantic request/response models
├── services/
│   ├── ai_service.py       Claude vision tool-use for book identification
│   ├── google_books.py     Google Books API client
│   └── embedding_service.py  Voyage embedding client
└── alembic/                Migrations
```

The service layer is the only place that knows about external APIs (Claude, Voyage, Google Books). Routes call services, services call providers. Swap a provider and only one file changes.

## Endpoints

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| `GET` | `/health` | — | Liveness probe |
| `GET` | `/health/db` | — | Database + extension health |
| `GET` | `/api/me` | ✓ | Current user profile |
| `PATCH` | `/api/me` | ✓ | Update username / avatar |
| `POST` | `/api/books/identify` | ✓ | Photo → Claude vision → Google Books → canonical row |
| `POST` | `/api/listings` | ✓ | Create a listing for an existing book |
| `GET` | `/api/listings/{id}` | — | Get a single listing |
| `GET` | `/api/listings/nearby/search` | — | Listings within a radius, sorted by distance |
| `GET` | `/api/listings/search/semantic` | — | Listings ranked by semantic match + filtered by location |

## How a few key flows work

### Photo → book in the catalog

```
mobile uploads cover photo
   ↓
POST /api/books/identify (multipart)
   ↓
Claude vision (forced tool call → {title, author, isbn?, confidence})
   ↓
Google Books API ('intitle:"X" inauthor:"Y"' → canonical metadata)
   ↓
Voyage embed_document(description) → 1024-d vector
   ↓
INSERT or reuse existing Books row (deduped by ISBN)
   ↓
return BookPublic
```

If `confidence == "low"` (e.g., the user uploaded something that isn't a book cover), the endpoint returns 422 with a helpful message instead of fabricating a title.

### Semantic + geo search

```
user query "cozy mystery, snowy place"
   ↓
Voyage embed_query → 1024-d vector
   ↓
SELECT listings.*, ST_Distance(...), embedding <=> :query_vec
FROM listings JOIN books
WHERE ST_DWithin(location, :user_point, :radius_m)
  AND status = 'available'
  AND books.embedding IS NOT NULL
ORDER BY embedding <=> :query_vec
LIMIT :limit
```

One round-trip. Postgres uses the GiST index for the geo prefilter, then computes cosine distance only on the candidates that survive.

### Authentication

Clerk issues short-lived JWTs to the mobile app. The backend never sees a password, never stores a hash, never holds a Clerk secret. It only fetches Clerk's public JWKS keys (cached) and uses them to verify signatures.

The first time a verified `clerk_id` hits any authenticated endpoint, the backend lazily creates the matching `users` row — no separate sign-up endpoint, no frontend coordination required.

## Database design

Three tables, designed to deduplicate aggressively:

- `users` — keyed by `clerk_id` from the auth provider
- `books` — canonical metadata, one row per unique title (deduped by ISBN). Has a `vector(1024)` `embedding` column for semantic search.
- `listings` — a *physical copy* held by a user. References `books` (canonical) + `users` (owner). Has a `geography(Point, 4326)` `location` column with a GiST index for fast geo queries.

If five neighbors all own *Project Hail Mary*, there is one `books` row and five `listings` rows. Embeddings live on the canonical book, so adding it to the catalog once makes every copy of it semantically searchable.

## Running locally

### Prerequisites
- Python 3.11+
- Docker Desktop
- Anthropic API key
- Voyage AI API key (free tier works)
- Clerk application (Frontend API URL + JWKS URL)

### Setup

```bash
# Clone and enter
git clone <your-repo-url>
cd bookloop-backend

# Python env
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Config
cp .env.example .env
# Then edit .env and fill in:
#   DATABASE_URL (default works for local Docker Postgres)
#   ANTHROPIC_API_KEY
#   VOYAGE_API_KEY
#   CLERK_JWT_ISSUER
#   CLERK_JWKS_URL

# Database (Postgres + PostGIS + pgvector)
docker compose up -d --build

# Run migrations
alembic upgrade head

# Start the server
uvicorn app.main:app --reload
```

Then open http://127.0.0.1:8000/docs for interactive API docs.

### Health check

```bash
curl http://127.0.0.1:8000/health/db
# Returns the loaded Postgres extensions — should include postgis and vector.
```

## Some things I'd do differently / future work

- **Backfill embeddings job** — currently if Voyage hiccups during book creation, the book is saved without an embedding. Need a CLI command to scan for books with `embedding IS NULL` and populate them.
- **Rate limiting** — the `/identify` endpoint calls Claude vision; without limits a malicious user could rack up costs. Per-user quota next.
- **The pickup-coordination agent** — when two users open a chat about a borrow, an agent reads the conversation and proposes meeting times/places. Designed-for but deliberately not built in v1 — chat needs real users sending real messages first.
- **Loans + chat tables** — designed during planning but deferred until the borrow flow is being actively used. Schema is ready in the design doc.
- **Tests** — the architecture is testable (service layer is isolated) but the test suite is minimal right now. Pytest + httpx async client is the next stop.

## Project scope

This is a portfolio project, not a business. The goal is to demonstrate competence in:

- Modern async Python with FastAPI + SQLAlchemy 2.0
- Multimodal AI (vision + embeddings) used in service of specific UX improvements rather than as decoration
- Combining geo and vector search in a single optimized query
- Clean separation of concerns (routes / services / models / schemas)
- Production-shaped patterns (migrations, JWT auth, structured AI outputs) from day one

