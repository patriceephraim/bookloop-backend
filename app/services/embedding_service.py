import voyageai

from app.core.config import get_settings

settings = get_settings()

_client: voyageai.AsyncClient | None = None


def _get_client() -> voyageai.AsyncClient:
    global _client
    if _client is None:
        if not settings.voyage_api_key:
            raise RuntimeError("VOYAGE_API_KEY is not configured")
        _client = voyageai.AsyncClient(api_key=settings.voyage_api_key)
    return _client


async def embed_document(text: str) -> list[float]:
    """Embed a book description for storage. Returns a 1024-d vector."""
    client = _get_client()
    result = await client.embed(
        texts=[text],
        model="voyage-3",
        input_type="document",
    )
    return result.embeddings[0]


async def embed_query(text: str) -> list[float]:
    """Embed a user search query. Returns a 1024-d vector."""
    client = _get_client()
    result = await client.embed(
        texts=[text],
        model="voyage-3",
        input_type="query",
    )
    return result.embeddings[0]