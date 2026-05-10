from pydantic import BaseModel, Field


class GeoPoint(BaseModel):
    """A latitude/longitude pair. Used for both input and output of locations."""
    lat: float = Field(..., ge=-90, le=90, description="Latitude in degrees")
    lng: float = Field(..., ge=-180, le=180, description="Longitude in degrees")