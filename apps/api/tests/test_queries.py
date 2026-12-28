"""Query rules, checked through REST against real PostgreSQL."""

import pytest
from alembic import command
from alembic.config import Config
from conftest import LoadSnapshot, bookmark, restaurant, visit
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session


def get_ids(api: TestClient, path: str, field: str) -> list[str]:
    response = api.get(path)
    assert response.status_code == 200, response.text
    return [item[field] for item in response.json()["items"]]


@pytest.fixture
def visited_places(load: LoadSnapshot) -> None:
    load(
        restaurants=[
            restaurant("r1", city="Burnaby", cuisines=["Japanese", "Ramen"]),
            restaurant("r2", city="Straße", cuisines=["Café"]),
        ],
        visits=[
            visit("v2", "r1", "2026-12-04"),
            visit("v10", "r1", "2026-12-04"),
            visit("v3", "r2", "2026-12-10"),
            visit("v4", "r1", "2026-12-18"),
        ],
    )


@pytest.mark.usefixtures("visited_places")
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        pytest.param("", ["v4", "v3", "v10", "v2"], id="newest first, ties by ascending ID"),
        pytest.param("?city=Burnaby", ["v4", "v10", "v2"], id="city"),
        pytest.param("?city=%20bURNABY%20", ["v4", "v10", "v2"], id="city ignores case and outer spaces"),
        pytest.param("?city=STRASSE", ["v3"], id="city uses full case folding"),
        pytest.param("?city=Burn", [], id="city is not a prefix match"),
        pytest.param("?restaurant_id=r2", ["v3"], id="restaurant"),
        pytest.param("?restaurant_id=r9", [], id="unknown restaurant filter matches nothing"),
        pytest.param("?from_date=2026-12-10", ["v4", "v3"], id="from_date is inclusive"),
        pytest.param("?to_date=2026-12-10", ["v3", "v10", "v2"], id="to_date is inclusive"),
        pytest.param("?from_date=2026-12-10&to_date=2026-12-10", ["v3"], id="one-day range"),
        pytest.param("?city=Burnaby&from_date=2026-12-05&restaurant_id=r1", ["v4"], id="filters combine with AND"),
        pytest.param("?city=Burnaby&restaurant_id=r2", [], id="contradicting filters match nothing"),
    ],
)
def test_list_visits(api: TestClient, query: str, expected: list[str]) -> None:
    assert get_ids(api, f"/v1/visits{query}", "visit_id") == expected


@pytest.mark.usefixtures("visited_places")
@pytest.mark.parametrize("limit", [1, 2, 3, 4, 50])
def test_pages_cover_every_visit_once(api: TestClient, limit: int) -> None:
    seen, offset = [], 0
    while offset is not None:
        page = api.get("/v1/visits", params={"limit": limit, "offset": offset}).json()
        assert page["items"], "next_offset pointed past the last visit"
        seen += [item["visit_id"] for item in page["items"]]
        offset = page["next_offset"]
    assert seen == ["v4", "v3", "v10", "v2"]


def test_default_page_holds_ten(api: TestClient, load: LoadSnapshot) -> None:
    load([restaurant("r1")], [visit(f"v{day}", "r1", f"2026-12-{day}") for day in range(10, 22)])
    page = api.get("/v1/visits").json()
    assert (len(page["items"]), page["next_offset"]) == (10, 10)


@pytest.fixture
def scored_places(load: LoadSnapshot) -> None:
    load(
        restaurants=[
            restaurant("r1", personal_score=8.6, cuisines=["Japanese", "Ramen"]),
            restaurant("r2", personal_score=None),
            restaurant("r3", personal_score=9.1, city="Vancouver", cuisines=["Seafood"]),
            restaurant("r4", personal_score=0, cuisines=["Ramen bar"]),
            restaurant("r10", personal_score=8.6, city="Vancouver", cuisines=["ramen"]),
        ],
        visits=[visit("v1", "r1", "2026-12-04"), visit("v2", "r1", "2026-12-18"), visit("v3", "r2", "2026-12-18")],
    )


@pytest.mark.usefixtures("scored_places")
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        pytest.param("", ["r3", "r1", "r10", "r4"], id="highest first, ties by ID, zero kept, unrated left out"),
        pytest.param("?cuisine=%20RAMEN", ["r1", "r10"], id="cuisine matches a whole tag"),
        pytest.param("?cuisine=ramen&city=vancouver", ["r10"], id="filters combine with AND"),
        pytest.param("?limit=1&offset=1", ["r1"], id="second page"),
    ],
)
def test_list_top_restaurants(api: TestClient, query: str, expected: list[str]) -> None:
    assert get_ids(api, f"/v1/restaurants/top{query}", "restaurant_id") == expected


@pytest.fixture
def saved_places(load: LoadSnapshot) -> None:
    load(
        restaurants=[
            restaurant("visited-unrated"),
            restaurant("scored-unvisited", personal_score=7),
            restaurant("b", city="Vancouver", cuisines=["Thai"]),
            restaurant("a", city="Vancouver"),
            restaurant("not-saved"),
        ],
        visits=[visit("v1", "visited-unrated", "2026-12-04")],
        bookmarks=[
            bookmark("visited-unrated", "2026-12-20"),
            bookmark("scored-unvisited", "2026-12-01"),
            bookmark("b", "2026-12-05"),
            bookmark("a", "2026-12-05"),
        ],
    )


@pytest.mark.usefixtures("saved_places")
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        pytest.param("", ["a", "b", "scored-unvisited"], id="unvisited by default, whatever the score"),
        pytest.param("?unvisited_only=false", ["visited-unrated", "a", "b", "scored-unvisited"], id="all saves"),
        pytest.param("?city=vancouver&cuisine=thai", ["b"], id="filters combine with AND"),
        pytest.param("?limit=1&offset=2", ["scored-unvisited"], id="last page"),
    ],
)
def test_list_saved_restaurants(api: TestClient, query: str, expected: list[str]) -> None:
    assert get_ids(api, f"/v1/bookmarks{query}", "restaurant_id") == expected


def test_restaurant_detail_counts_visits(api: TestClient, load: LoadSnapshot) -> None:
    load(
        [restaurant("r1", personal_score=8.6, note="Window seat.")],
        [visit("v1", "r1", "2026-12-18"), visit("v2", "r1", "2026-12-04")],
        [bookmark("r1", "2026-12-01")],
    )
    assert api.get("/v1/restaurants/r1").json()["restaurant"] == {
        "restaurant_id": "r1",
        "name": "Place r1",
        "city": "Burnaby",
        "cuisines": ["Ramen"],
        "personal_score": 8.6,
        "visit_count": 2,
        "last_visited_on": "2026-12-18",
        "bookmarked": True,
    }


def test_restaurant_detail_keeps_unknowns_null(api: TestClient, load: LoadSnapshot) -> None:
    load([restaurant("r1")])
    detail = api.get("/v1/restaurants/r1?include_notes=true").json()["restaurant"]
    assert detail == {
        "restaurant_id": "r1",
        "name": "Place r1",
        "city": "Burnaby",
        "cuisines": ["Ramen"],
        "personal_score": None,
        "visit_count": 0,
        "last_visited_on": None,
        "bookmarked": False,
        "note": None,
    }


def test_note_needs_an_explicit_request(api: TestClient, load: LoadSnapshot) -> None:
    load([restaurant("r1", note="Window seat.")])
    assert "note" not in api.get("/v1/restaurants/r1").json()["restaurant"]
    assert "note" not in api.get("/v1/restaurants/r1?include_notes=false").json()["restaurant"]
    assert api.get("/v1/restaurants/r1?include_notes=true").json()["restaurant"]["note"] == "Window seat."


def test_unknown_restaurant_is_not_found(api: TestClient, load: LoadSnapshot) -> None:
    load([restaurant("r1")])
    response = api.get("/v1/restaurants/r9")
    assert response.status_code == 404
    assert "r9" in response.json()["detail"]


def test_requests_cannot_write(api: TestClient) -> None:
    with Session(api.app.state.engine) as session, pytest.raises(DBAPIError, match="read-only transaction"):
        session.execute(text("DELETE FROM datasets"))


def test_models_match_the_migrations(engine: object) -> None:
    command.check(Config(toml_file="pyproject.toml"))
