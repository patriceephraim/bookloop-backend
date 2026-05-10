import base64
import json
from typing import Literal

from anthropic import AsyncAnthropic
from pydantic import BaseModel, Field

from app.core.config import get_settings

settings = get_settings()
client = AsyncAnthropic(api_key=settings.anthropic_api_key)

MODEL = "claude-opus-4-7"


class IdentifiedBook(BaseModel):
    """Structured output from the vision cataloger."""
    title: str = Field(..., description="Book title as printed on the cover")
    author: str = Field(..., description="Author name as printed on the cover")
    isbn: str | None = Field(None, description="ISBN if visible on cover or back")
    confidence: Literal["high", "medium", "low"] = Field(
        ..., description="How confident the model is in the identification"
    )


_IDENTIFY_TOOL = {
    "name": "report_identified_book",
    "description": "Report a single book identified from a photograph of its cover.",
    "input_schema": {
        "type": "object",
        "properties": {
            "title": {
                "type": "string",
                "description": "Book title as printed on the cover. Use the exact wording.",
            },
            "author": {
                "type": "string",
                "description": "Author name as printed on the cover.",
            },
            "isbn": {
                "type": ["string", "null"],
                "description": "ISBN if visible on the cover or back. Otherwise null.",
            },
            "confidence": {
                "type": "string",
                "enum": ["high", "medium", "low"],
                "description": (
                    "high = clear cover, all text legible. "
                    "medium = mostly legible, minor uncertainty. "
                    "low = blurry, partial, or unsure."
                ),
            },
        },
        "required": ["title", "author", "confidence"],
    },
}


async def identify_book_from_image(
    image_bytes: bytes,
    media_type: str = "image/jpeg",
) -> IdentifiedBook:
    """
    Send a book-cover photo to Claude, get back structured book metadata.
    Raises ValueError if the image doesn't show a book or can't be identified.
    """
    image_b64 = base64.standard_b64encode(image_bytes).decode("utf-8")

    response = await client.messages.create(
        model=MODEL,
        max_tokens=512,
        tools=[_IDENTIFY_TOOL],
        tool_choice={"type": "tool", "name": "report_identified_book"},
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": image_b64,
                        },
                    },
                    {
                        "type": "text",
                        "text": (
                            "Identify the book in this photograph. "
                            "Use the report_identified_book tool to return its details. "
                            "If the image does not show a book cover, set confidence to 'low' "
                            "and use empty strings for title and author."
                        ),
                    },
                ],
            }
        ],
    )

    # Extract the tool_use block from the response
    for block in response.content:
        if block.type == "tool_use" and block.name == "report_identified_book":
            return IdentifiedBook(**block.input)

    raise ValueError("Claude did not return a tool call")