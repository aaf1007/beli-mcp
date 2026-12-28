"""The project's own snapshot format: one JSON file holding a complete dataset.

Run this module to print the JSON Schema kept in data/snapshot.schema.json.
"""

import json
from collections import Counter
from collections.abc import Iterator
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from pydantic_core import PydanticCustomError

from restaurant_api.fields import CalendarDate, Label, RecordId


def refuse_reserved_id(restaurant_id: str) -> str:
    if restaurant_id == "top":
        raise PydanticCustomError("reserved_id", '"top" is reserved, because /v1/restaurants/top is the ranking')
    return restaurant_id


class SnapshotModel(BaseModel):
    # Strict, so that "yes" never becomes a public visit and "8.6" never becomes a score.
    model_config = ConfigDict(extra="forbid", strict=True)


class SnapshotRestaurant(SnapshotModel):
    id: Annotated[RecordId, AfterValidator(refuse_reserved_id)] = Field(
        description='Stable and unique among restaurants. "top" is reserved.'
    )
    name: Label
    city: Label
    cuisines: list[Label]
    personal_score: Annotated[float, Field(ge=0, le=10, allow_inf_nan=False)] | None = Field(
        None, description="The owner's current score. Leave it null when unknown."
    )
    # PostgreSQL text cannot hold a NUL character.
    note: Annotated[str, StringConstraints(pattern=r"^[^\x00]*$")] | None = None


class SnapshotVisit(SnapshotModel):
    id: RecordId = Field(description="Stable and unique among visits.")
    restaurant_id: RecordId = Field(description="The id of a restaurant in this file.")
    visited_on: CalendarDate = Field(description="Local calendar day, YYYY-MM-DD.")
    is_public: bool = Field(False, description="Show this visit in the public feed. Private when left out.")


class SnapshotBookmark(SnapshotModel):
    restaurant_id: RecordId = Field(description="The id of a restaurant in this file, used by one bookmark at most.")
    saved_on: CalendarDate = Field(description="Local calendar day, YYYY-MM-DD.")


class Snapshot(SnapshotModel):
    """A complete restaurant history. Unique IDs and restaurant references are checked on import."""

    schema_version: Literal[1]
    source: Label = Field(description='Where the records came from, such as "manual".')
    restaurants: list[SnapshotRestaurant]
    visits: list[SnapshotVisit]
    bookmarks: list[SnapshotBookmark]


class InvalidSnapshot(Exception):
    """Lists every problem found, each starting with the path of the field at fault."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def parse_snapshot(content: bytes) -> Snapshot:
    try:
        # utf-8-sig drops the byte order mark that some editors add.
        fields = json.loads(content.decode("utf-8-sig"), object_pairs_hook=refuse_repeated_fields)
        snapshot = Snapshot.model_validate(fields)
    except UnicodeDecodeError:
        raise InvalidSnapshot(["snapshot: The file is not UTF-8 text"]) from None
    except json.JSONDecodeError as error:
        raise InvalidSnapshot([f"line {error.lineno}, column {error.colno}: {error.msg}"]) from None
    except ValidationError as error:
        # The rejected values stay out of the report, because they may be notes.
        raise InvalidSnapshot([f"{format_path(e['loc'])}: {e['msg']}" for e in error.errors()]) from None
    if problems := list(find_conflicts(snapshot)):
        raise InvalidSnapshot(problems)
    return snapshot


def refuse_repeated_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Stop a second "visits" list from silently replacing the first, as plain JSON parsing would."""
    fields = dict(pairs)
    if len(fields) < len(pairs):
        [(name, _)] = Counter(name for name, _ in pairs).most_common(1)
        raise InvalidSnapshot([f'snapshot: "{name}" appears more than once in one object'])
    return fields


def format_path(location: tuple[str | int, ...]) -> str:
    path = "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in location)
    return path.removeprefix(".") or "snapshot"


def find_conflicts(snapshot: Snapshot) -> Iterator[str]:
    restaurant_ids = [restaurant.id for restaurant in snapshot.restaurants]
    yield from find_repeats("restaurants", "id", restaurant_ids)
    yield from find_repeats("visits", "id", [visit.id for visit in snapshot.visits])
    yield from find_repeats("bookmarks", "restaurant_id", [bookmark.restaurant_id for bookmark in snapshot.bookmarks])

    known_ids = set(restaurant_ids)
    for table, records in (("visits", snapshot.visits), ("bookmarks", snapshot.bookmarks)):
        for position, record in enumerate(records):
            if record.restaurant_id not in known_ids:
                yield (
                    f'{table}[{position}].restaurant_id: No restaurant in this file has the ID "{record.restaurant_id}"'
                )


def find_repeats(table: str, field: str, record_ids: list[str]) -> Iterator[str]:
    first_positions: dict[str, int] = {}
    for position, record_id in enumerate(record_ids):
        first = first_positions.setdefault(record_id, position)
        if first != position:
            yield f'{table}[{position}].{field}: "{record_id}" is already used by {table}[{first}]'


if __name__ == "__main__":
    print(json.dumps(Snapshot.model_json_schema(), indent=2))
