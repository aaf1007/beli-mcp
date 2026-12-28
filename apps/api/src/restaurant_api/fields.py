"""Value types shared by the REST parameters and the import format."""

import re
from datetime import date
from typing import Annotated

from pydantic import BeforeValidator, StringConstraints
from pydantic_core import PydanticCustomError


def parse_calendar_date(value: object) -> date:
    """Accept only YYYY-MM-DD. Pydantic alone would also read "0" as a Unix timestamp."""
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise PydanticCustomError("calendar_date", "Input should be a real calendar date in YYYY-MM-DD format")


def fold(value: str) -> str:
    """Return the form in which cities and cuisines are compared."""
    return value.strip().casefold()


CalendarDate = Annotated[date, BeforeValidator(parse_calendar_date)]

# IDs appear in URLs, so they are limited to characters that need no escaping.
RecordId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$", max_length=128)]

# One line of text: trimmed, not blank and free of control characters.
Label = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f-\x9f]*$"),
]
