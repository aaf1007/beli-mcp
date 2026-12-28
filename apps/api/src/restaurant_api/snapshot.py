"""The project's own snapshot format: one JSON file holding a complete dataset."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from restaurant_api.fields import CalendarDate, Label, RecordId


class SnapshotModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SnapshotRestaurant(SnapshotModel):
    id: RecordId
    name: Label
    city: Label
    cuisines: list[Label]
    personal_score: Annotated[float, Field(ge=0, le=10, allow_inf_nan=False)] | None = None
    note: str | None = None


class SnapshotVisit(SnapshotModel):
    id: RecordId
    restaurant_id: RecordId
    visited_on: CalendarDate
    is_public: bool = False


class SnapshotBookmark(SnapshotModel):
    restaurant_id: RecordId
    saved_on: CalendarDate


class Snapshot(SnapshotModel):
    schema_version: Literal[1]
    source: Label
    restaurants: list[SnapshotRestaurant]
    visits: list[SnapshotVisit]
    bookmarks: list[SnapshotBookmark]
