"""REST parameters and response shapes, published through OpenAPI."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from restaurant_api.settings import DatasetName


class PageParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(10, ge=1, le=50)


class RestaurantSummary(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisines: list[str]
    personal_score: float | None = Field(
        description="The owner's current score for the restaurant, 0 to 10. Null when unrated."
    )


class VisitItem(RestaurantSummary):
    visit_id: str
    visited_on: date


class PrivateResponse(BaseModel):
    dataset: DatasetName
    imported_at: datetime


class VisitPage(PrivateResponse):
    items: list[VisitItem]
    next_offset: int | None
