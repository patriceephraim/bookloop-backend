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
        # Google Books serves cover images over http://. iOS App Transport Security
        # blocks insecure image loads, so rewrite to https:// before storing.
        if self.cover_url and self.cover_url.startswith("http://"):
            self.cover_url = self.cover_url.replace("http://", "https://", 1)

    @property
    def author_str(self) -> str:
        return ", ".join(self.authors)


async def search_books(query: str, max_results: int = 5) -> list[GoogleBooksMatch]:
    """Search Google Books by free-text query. Returns up to `max_results` matches."""
    url = f"{settings.google_books_base_url}/volumes"
    params = {"q": query, "maxResults": max_results, "printType": "books"}
    if settings.google_books_api_key:
        params["key"] = settings.google_books_api_key

    async with httpx.AsyncClient(timeout=10.0) as http:
        response = await http.get(url, params=params)
        response.raise_for_status()
        data = response.json()
    return [GoogleBooksMatch(item) for item in data.get("items", [])]


def _score(match: GoogleBooksMatch) -> int:
    """Rank a match: prefer entries with cover, description, and ISBN."""
    score = 0
    if match.cover_url:
        score += 10
    if match.description:
        score += 5
    if match.isbn:
        score += 3
    return score


async def best_match(title: str, author: str) -> GoogleBooksMatch | None:
    """Find the richest Google Books match for a title + author."""
    query = f'intitle:"{title}" inauthor:"{author}"'
    matches = await search_books(query, max_results=5)
    if not matches:
        # Fallback: free-text search
        matches = await search_books(f"{title} {author}", max_results=5)
    if not matches:
        return None
    return max(matches, key=_score)