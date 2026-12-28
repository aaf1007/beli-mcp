"""REST parameters and response shapes, published through OpenAPI."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

from restaurant_api.fields import CalendarDate, Label, RecordId
from restaurant_api.settings import DatasetName

LARGEST_JSON_INTEGER = 2**53 - 1


class QueryParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PageParams(QueryParams):
    limit: int = Field(10, ge=1, le=50)
    offset: int = Field(0, ge=0, le=LARGEST_JSON_INTEGER)


class VisitParams(PageParams):
    city: Label | None = None
    from_date: CalendarDate | None = Field(None, description="First day to include, YYYY-MM-DD")
    to_date: CalendarDate | None = Field(None, description="Last day to include, YYYY-MM-DD")
    restaurant_id: RecordId | None = None

    @field_validator("to_date")
    @classmethod
    def _follows_from_date(cls, to_date: date | None, info: ValidationInfo) -> date | None:
        from_date = info.data.get("from_date")
        if from_date and to_date and to_date < from_date:
            raise PydanticCustomError("reversed_range", "Input should not be earlier than from_date")
        return to_date


class TopRestaurantParams(PageParams):
    city: Label | None = None
    cuisine: Label | None = None


class BookmarkParams(PageParams):
    city: Label | None = None
    cuisine: Label | None = None
    unvisited_only: bool = Field(True, description="Leave out places that have a recorded visit")


class RestaurantParams(QueryParams):
    include_notes: bool = Field(False, description="Return the owner's note")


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


class BookmarkItem(RestaurantSummary):
    saved_on: date


class RestaurantDetail(RestaurantSummary):
    visit_count: int
    last_visited_on: date | None
    bookmarked: bool
    note: str | None = Field(None, description="Present only when include_notes is true")


class PrivateResponse(BaseModel):
    dataset: DatasetName
    imported_at: datetime


class Page[Item](PrivateResponse):
    items: list[Item]
    next_offset: int | None


class RestaurantResponse(PrivateResponse):
    restaurant: RestaurantDetail


class PublicVisit(BaseModel):
    """Everything the public may see about a visit. Adding a field here publishes it."""

    name: str
    city: str
    visited_on: date
    personal_score: float | None


class PublicFeed(BaseModel):
    items: list[PublicVisit]
