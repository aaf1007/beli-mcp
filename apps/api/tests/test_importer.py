"""The import-snapshot command against real PostgreSQL."""

import io
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
from conftest import ApiFor, LoadSnapshot, bookmark, restaurant, visit
from sqlalchemy import Engine, text

from restaurant_api.importer import main
from restaurant_api.settings import DatasetName

type RunImport = Callable[..., int]

BEFORE = {
    "restaurants": [restaurant("r1", personal_score=8.6, note="Window seat."), restaurant("r2")],
    "visits": [visit("v1", "r1", "2026-12-04"), visit("v2", "r2", "2026-12-05", is_public=True)],
    "bookmarks": [bookmark("r1", "2026-12-01"), bookmark("r2", "2026-12-02")],
}
# r1 changes, r2 and its records are missing, r3 is new and v1 moves to it.
AFTER = {
    "restaurants": [restaurant("r1", personal_score=9, note="Window seat."), restaurant("r3")],
    "visits": [visit("v1", "r3", "2026-12-04")],
    "bookmarks": [bookmark("r1", "2026-12-01")],
}


@pytest.fixture
def run_import(monkeypatch: pytest.MonkeyPatch, load: LoadSnapshot) -> RunImport:
    """Run the command on an emptied database, passing the records on standard input."""

    def run(records: dict, *flags: str, dataset: str = "personal") -> int:
        content = json.dumps({"schema_version": 1, "source": "manual", **records}).encode()
        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(content)))
        return main(["--dataset", dataset, *flags, "-"])

    return run


def read_everything(engine: Engine) -> dict[str, list[tuple]]:
    tables = ["datasets", "restaurants", "visits", "bookmarks"]
    with engine.connect() as connection:
        return {table: connection.execute(text(f"SELECT * FROM {table} ORDER BY 1, 2")).all() for table in tables}


@contextmanager
def temporary_constraint(engine: Engine, table: str, condition: str) -> Iterator[None]:
    """Make the database refuse some rows, to fail an import after validation has passed."""
    with engine.begin() as connection:
        connection.execute(text(f"ALTER TABLE {table} ADD CONSTRAINT refuse CHECK ({condition}) NOT VALID"))
    try:
        yield
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT refuse"))


def test_repeating_an_import_changes_nothing(run_import: RunImport, engine: Engine, capsys) -> None:
    assert run_import(BEFORE) == 0
    first = read_everything(engine)
    capsys.readouterr()
    assert run_import(BEFORE) == 0
    second = read_everything(engine)

    assert {**first, "datasets": None} == {**second, "datasets": None}
    assert capsys.readouterr().out.splitlines() == [
        "Imported into personal.",
        "restaurants: 0 added, 0 updated, 0 removed, 2 unchanged",
        "visits: 0 added, 0 updated, 0 removed, 2 unchanged",
        "bookmarks: 0 added, 0 updated, 0 removed, 2 unchanged",
    ]


def test_dry_run_lists_changes_and_writes_nothing(run_import: RunImport, engine: Engine, capsys) -> None:
    run_import(BEFORE)
    before = read_everything(engine)
    capsys.readouterr()

    assert run_import(AFTER, "--dry-run", "--replace") == 0
    assert read_everything(engine) == before
    assert capsys.readouterr().out.splitlines() == [
        "Dry run for personal. Nothing was written.",
        "restaurants: 1 added, 1 updated, 1 removed, 0 unchanged",
        "  + r3",
        "  ~ r1 (personal_score)",
        "  - r2",
        "visits: 0 added, 1 updated, 1 removed, 0 unchanged",
        "  ~ v1 (restaurant_id)",
        "  - v2",
        "bookmarks: 0 added, 0 updated, 1 removed, 1 unchanged",
        "  - r2",
    ]


def test_omitted_records_stay_without_replace(run_import: RunImport, api_for: ApiFor, capsys) -> None:
    run_import(BEFORE)
    assert run_import(AFTER) == 0

    assert "Stored records missing from this file and kept: 3. Use --replace to remove them." in capsys.readouterr().out
    assert api_for("personal").get("/v1/restaurants/r2").json()["restaurant"]["visit_count"] == 1


def test_replace_removes_omitted_records(run_import: RunImport, api_for: ApiFor) -> None:
    run_import(BEFORE)
    assert run_import(AFTER, "--replace") == 0

    api = api_for("personal")
    assert api.get("/v1/restaurants/r2").status_code == 404
    assert [(item["visit_id"], item["restaurant_id"]) for item in api.get("/v1/visits").json()["items"]] == [
        ("v1", "r3")
    ]
    assert [item["restaurant_id"] for item in api.get("/v1/bookmarks?unvisited_only=false").json()["items"]] == ["r1"]


def test_datasets_stay_apart(run_import: RunImport, api_for: ApiFor) -> None:
    """Both datasets use the ID r1 and disagree about everything else, so any mixing shows."""

    def describe(dataset: DatasetName) -> dict[str, object]:
        api = api_for(dataset)
        detail = api.get("/v1/restaurants/r1").json()["restaurant"]
        lists = {
            "visited": "/v1/visits",
            "scored": "/v1/restaurants/top",
            "saved": "/v1/bookmarks?unvisited_only=false",
            "to_try": "/v1/bookmarks",
        }
        return {
            **{name: [item["name"] for item in api.get(path).json()["items"]] for name, path in lists.items()},
            "detail": (detail["name"], detail["visit_count"], detail["bookmarked"]),
        }

    demo_place = restaurant("r1", name="Demo place", personal_score=9)
    run_import(
        {"restaurants": [demo_place], "visits": [visit("v1", "r1", "2026-12-04")], "bookmarks": []}, dataset="demo"
    )
    assert api_for("personal").get("/v1/visits").status_code == 409

    my_place = restaurant("r1", name="My place", personal_score=4)
    run_import({"restaurants": [my_place], "visits": [], "bookmarks": [bookmark("r1", "2026-12-01")]}, "--replace")

    assert describe("demo") == {
        "visited": ["Demo place"],
        "scored": ["Demo place"],
        "saved": [],
        "to_try": [],
        "detail": ("Demo place", 1, False),
    }
    assert describe("personal") == {
        "visited": [],
        "scored": ["My place"],
        "saved": ["My place"],
        "to_try": ["My place"],
        "detail": ("My place", 0, True),
    }


def test_leaving_out_the_public_flag_makes_a_visit_private(run_import: RunImport, api_for: ApiFor) -> None:
    def count_public() -> int:
        return len(api_for("personal").get("/v1/public/feed").json()["items"])

    run_import(BEFORE)
    assert count_public() == 1
    run_import({**BEFORE, "visits": [visit("v2", "r2", "2026-12-05")]})
    assert count_public() == 0


def test_updated_city_and_cuisines_are_searchable(run_import: RunImport, api_for: ApiFor) -> None:
    run_import({"restaurants": [restaurant("r1", personal_score=5)], "visits": [], "bookmarks": []})
    moved = restaurant("r1", personal_score=5, city="Vancouver", cuisines=["Thai"])
    run_import({"restaurants": [moved], "visits": [], "bookmarks": []})

    def count(query: str) -> int:
        return len(api_for("personal").get(f"/v1/restaurants/top?{query}").json()["items"])

    assert (count("city=burnaby"), count("cuisine=ramen"), count("city=vancouver&cuisine=thai")) == (0, 0, 1)


def test_invalid_file_leaves_the_dataset_alone(run_import: RunImport, engine: Engine, capsys) -> None:
    run_import(BEFORE)
    before = read_everything(engine)
    capsys.readouterr()

    assert run_import({**AFTER, "visits": [visit("v1", "r9", "2026-12-04")]}) == 1
    assert read_everything(engine) == before
    assert capsys.readouterr().err.splitlines() == [
        "The snapshot is invalid. Nothing was written.",
        '  visits[0].restaurant_id: No restaurant in this file has the ID "r9"',
    ]


def test_failure_partway_rolls_everything_back(run_import: RunImport, engine: Engine) -> None:
    run_import(BEFORE)
    before = read_everything(engine)

    # Bookmarks are written last, after the restaurants and visits of the same import.
    with temporary_constraint(engine, "bookmarks", "saved_on < '2026-12-03'"):
        late_bookmark = {**AFTER, "bookmarks": [bookmark("r3", "2026-12-20")]}
        assert run_import(late_bookmark, "--replace") == 1
    assert read_everything(engine) == before


def test_database_errors_do_not_quote_notes(run_import: RunImport, engine: Engine, capsys) -> None:
    with temporary_constraint(engine, "restaurants", "name <> 'Place r1'"):
        assert run_import(BEFORE) == 1
    output = "".join(capsys.readouterr())
    assert "Import failed" in output
    assert "Window seat" not in output

    # PostgreSQL's own log quotes a rejected row too, unless it is set to be terse.
    with engine.connect() as connection:
        assert connection.scalar(text("SHOW log_error_verbosity")) == "terse"


def test_missing_file_is_a_usage_error(engine: Engine, capsys) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["--dataset", "personal", "/no/such/file.json"])
    assert stopped.value.code == 2
    assert "/no/such/file.json" in capsys.readouterr().err
