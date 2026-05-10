import httpx

from app.core.config import get_settings

settings = get_settings()


class GoogleBooksMatch:
    """A canonical book record from Google Books."""

    def __init__(self, raw: dict):
        info = raw.get("volumeInfo", {})
        identifiers = info.get("industryIdentifiers", [])

        self.isbn: str | None = next(
            (i["identifier"] for i in identifiers if i["type"] == "ISBN_13"),
            None,
        ) or next(
            (i["identifier"] for i in identifiers if i["type"] == "ISBN_10"),
            None,
        )
        self.title: str = info.get("title", "")
        self.authors: list[str] = info.get("authors", [])
        self.description: str | None = info.get("description")
        self.cover_url: str | None = (
            info.get("imageLinks", {}).get("thumbnail")
            or info.get("imageLinks", {}).get("smallThumbnail")
        )

    @property
    def author_str(self) -> str:
        return ", ".join(self.authors)


async def search_books(query: str, max_results: int = 5) -> list[GoogleBooksMatch]:
    """Search Google Books by free-text query. Returns up to `max_results` matches."""
    url = f"{settings.google_books_base_url}/volumes"
    params = {"q": query, "maxResults": max_results, "printType": "books"}

    async with httpx.AsyncClient(timeout=10.0) as http:
        response = await http.get(url, params=params)
        response.raise_for_status()
        data = response.json()

    return [GoogleBooksMatch(item) for item in data.get("items", [])]


async def best_match(title: str, author: str) -> GoogleBooksMatch | None:
    """Find the most likely Google Books match for a title + author."""
    query = f'intitle:"{title}" inauthor:"{author}"'
    matches = await search_books(query, max_results=3)
    if matches:
        return matches[0]

    # Fallback: free-text search
    matches = await search_books(f"{title} {author}", max_results=3)
    return matches[0] if matches else None