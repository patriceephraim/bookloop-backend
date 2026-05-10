from functools import lru_cache

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models.user import User
from app.db.session import get_db

settings = get_settings()
bearer_scheme = HTTPBearer(auto_error=True)


@lru_cache
def _jwks_client() -> PyJWKClient:
    """Cached JWKS client — fetches Clerk's public keys once and reuses them."""
    if not settings.clerk_jwks_url:
        raise RuntimeError("CLERK_JWKS_URL is not configured")
    return PyJWKClient(settings.clerk_jwks_url, cache_keys=True)


def _verify_clerk_token(token: str) -> dict:
    """
    Verify a Clerk-issued JWT.
    Returns the decoded payload (claims) on success, raises HTTPException on failure.
    """
    try:
        signing_key = _jwks_client().get_signing_key_from_jwt(token).key
        payload = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            issuer=settings.clerk_jwt_issuer,
            options={"require": ["exp", "sub", "iss"]},
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expired",
        )
    except jwt.InvalidIssuerError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token issuer",
        )
    except jwt.InvalidTokenError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {e}",
        )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    FastAPI dependency. Extracts the Bearer token, verifies it with Clerk,
    looks up (or creates) the matching local user, and returns the User row.

    Use this on any endpoint that requires authentication:

        @app.get("/me")
        async def me(user: User = Depends(get_current_user)):
            ...
    """
    payload = _verify_clerk_token(credentials.credentials)
    clerk_id = payload.get("sub")
    if not clerk_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject",
        )

    # Look up the user in our DB by their Clerk ID
    result = await db.execute(select(User).where(User.clerk_id == clerk_id))
    user = result.scalar_one_or_none()

    if user is None:
        # First time we've seen this Clerk user — create a stub row.
        # Username will be set by the user later via PATCH /me.
        username_seed = payload.get("username") or payload.get("email") or clerk_id[:12]
        user = User(
            clerk_id=clerk_id,
            username=username_seed[:50],
            avatar_url=payload.get("picture"),
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

    return user