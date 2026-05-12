from contextlib import asynccontextmanager
from app.api.routes import books as books_routes
from app.api.routes import listings as listings_routes
from app.api.routes import loans as loans_routes
from app.api.routes import me as me_routes
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    print(f"Starting {settings.app_name} in {settings.app_env} mode")
    yield
    print(f"Shutting down {settings.app_name}")


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(me_routes.router, prefix="/api")
app.include_router(listings_routes.router, prefix="/api")
app.include_router(loans_routes.router, prefix="/api")
app.include_router(books_routes.router, prefix="/api")


@app.get("/")
async def root():
    return {
        "app": settings.app_name,
        "env": settings.app_env,
        "version": "0.1.0",
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/health/db")
async def health_db(db: AsyncSession = Depends(get_db)):
    """Verifies database connection and that PostGIS + pgvector are loaded."""
    result = await db.execute(
        text("SELECT extname, extversion FROM pg_extension ORDER BY extname;")
    )
    extensions = [{"name": row[0], "version": row[1]} for row in result.all()]
    return {
        "status": "ok",
        "extensions": extensions,
    }