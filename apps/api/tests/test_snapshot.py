"""The import format: every rule is checked before anything is written."""

import json
from pathlib import Path

import pytest
from conftest import bookmark, restaurant, visit

from restaurant_api.snapshot import InvalidSnapshot, Snapshot, parse_snapshot

DATA = Path("/data")


def encode(**changes: object) -> bytes:
    """Encode a valid two-restaurant snapshot with some top-level fields changed."""
    snapshot = {
        "schema_version": 1,
        "source": "manual",
        "restaurants": [restaurant("r1", personal_score=8.6), restaurant("r2")],
        "visits": [visit("v1", "r1", "2026-12-04")],
        "bookmarks": [bookmark("r2", "2026-12-01")],
    }
    return json.dumps(snapshot | changes).encode()


def find_problems(content: bytes) -> list[str]:
    with pytest.raises(InvalidSnapshot) as invalid:
        parse_snapshot(content)
    return invalid.value.problems


def test_optional_fields_default_to_unknown_and_private() -> None:
    snapshot = parse_snapshot(encode())
    assert (snapshot.restaurants[1].personal_score, snapshot.restaurants[1].note) == (None, None)
    assert snapshot.visits[0].is_public is False


@pytest.mark.parametrize("score", [0, 10, 8.65, None])
def test_accepted_scores(score: float | None) -> None:
    snapshot = parse_snapshot(encode(restaurants=[restaurant("r1", personal_score=score), restaurant("r2")]))
    assert snapshot.restaurants[0].personal_score == score


def test_byte_order_mark_is_accepted() -> None:
    assert parse_snapshot(b"\xef\xbb\xbf" + encode()).source == "manual"


def test_labels_are_trimmed() -> None:
    snapshot = parse_snapshot(encode(restaurants=[restaurant("r1", city=" Burnaby "), restaurant("r2")]))
    assert snapshot.restaurants[0].city == "Burnaby"


@pytest.mark.parametrize(
    ("changes", "path"),
    [
        pytest.param({"schema_version": 2}, "schema_version", id="other version"),
        pytest.param({"source": " "}, "source", id="blank source"),
        pytest.param({"extra": 1}, "extra", id="unknown top-level field"),
        pytest.param({"visits": None}, "visits", id="null list"),
        *[
            pytest.param(
                {"restaurants": [restaurant("r1", **fields), restaurant("r2")]}, f"restaurants[0].{path}", id=id
            )
            for id, path, fields in [
                ("misspelled field", "personal_scor", {"personal_scor": 8.6}),
                ("blank name", "name", {"name": ""}),
                ("line break in name", "name", {"name": "Juniper\nBowl"}),
                ("blank city", "city", {"city": "  "}),
                ("blank cuisine", "cuisines[1]", {"cuisines": ["Ramen", ""]}),
                ("score above ten", "personal_score", {"personal_score": 10.1}),
                ("negative score", "personal_score", {"personal_score": -0.1}),
                ("text score", "personal_score", {"personal_score": "8.6"}),
                ("boolean score", "personal_score", {"personal_score": True}),
                ("NaN score", "personal_score", {"personal_score": float("nan")}),
                ("NUL in note", "note", {"note": "a\0b"}),
            ]
        ],
        *[
            pytest.param(
                {"restaurants": [restaurant(id), restaurant("r1"), restaurant("r2")]},
                "restaurants[0].id",
                id=f"ID {id!r}",
            )
            for id in ["", "a b", "../r1", "r/1", "top"]
        ],
        *[
            pytest.param({"visits": [visit("v1", "r1", value)]}, "visits[0].visited_on", id=f"date {value!r}")
            for value in ["2026-02-30", "18/12/2026", "2026-12-18T09:00:00", "0", 0, None]
        ],
        *[
            pytest.param(
                {"visits": [visit("v1", "r1", "2026-12-04", is_public=value)]},
                "visits[0].is_public",
                id=f"public {value!r}",
            )
            for value in ["yes", "false", 1, None]
        ],
        pytest.param(
            {"visits": [visit("v1", "r9", "2026-12-04")]}, "visits[0].restaurant_id", id="visit without parent"
        ),
        pytest.param(
            {"bookmarks": [bookmark("r9", "2026-12-04")]}, "bookmarks[0].restaurant_id", id="save without parent"
        ),
        pytest.param(
            {"restaurants": [restaurant("r1"), restaurant("r2"), restaurant("r1", city="Vancouver")]},
            "restaurants[2].id",
            id="conflicting restaurant",
        ),
        pytest.param(
            {"visits": [visit("v1", "r1", "2026-12-04"), visit("v1", "r1", "2026-12-04")]},
            "visits[1].id",
            id="repeated visit",
        ),
        pytest.param(
            {"bookmarks": [bookmark("r2", "2026-12-01"), bookmark("r2", "2026-12-02")]},
            "bookmarks[1].restaurant_id",
            id="second bookmark",
        ),
    ],
)
def test_invalid_field_is_named(changes: dict, path: str) -> None:
    [problem] = find_problems(encode(**changes))
    assert problem.startswith(f"{path}: ")


@pytest.mark.parametrize("field", ["schema_version", "source", "restaurants", "visits", "bookmarks"])
def test_every_top_level_field_is_required(field: str) -> None:
    incomplete = json.loads(encode())
    del incomplete[field]
    assert find_problems(json.dumps(incomplete).encode()) == [f"{field}: Field required"]


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b'{"visits": [],\n "visits" []}', "line 2, column 11: Expecting ':' delimiter"),
        (b'{"visits": [], "visits": []}', 'snapshot: "visits" appears more than once in one object'),
        (b"[]", "snapshot: Input should be a valid dictionary or instance of Snapshot"),
        (b"\xff\xfe\x00", "snapshot: The file is not UTF-8 text"),
    ],
)
def test_unreadable_file(content: bytes, problem: str) -> None:
    assert find_problems(content) == [problem]


def test_all_problems_are_listed_without_quoting_notes() -> None:
    problems = find_problems(
        encode(restaurants=[restaurant("r1", name="", note={"secret": "miso"}), restaurant("r 2")])
    )
    assert [problem.split(":")[0] for problem in problems] == [
        "restaurants[0].name",
        "restaurants[0].note",
        "restaurants[1].id",
    ]
    assert "miso" not in "".join(problems)


def test_committed_demo_is_valid() -> None:
    assert parse_snapshot((DATA / "demo.json").read_bytes()).schema_version == 1


def test_committed_schema_matches_the_format() -> None:
    assert json.loads((DATA / "snapshot.schema.json").read_text()) == Snapshot.model_json_schema()
