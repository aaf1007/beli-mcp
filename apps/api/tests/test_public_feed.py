"""The unauthenticated preview shows explicitly public visits and nothing else."""

import pytest
from conftest import ApiFor, LoadSnapshot, bookmark, restaurant, visit
from fastapi.testclient import TestClient


@pytest.fixture
def anonymous(api: TestClient) -> TestClient:
    del api.headers["Authorization"]
    return api


def test_feed_is_empty_before_any_import(anonymous: TestClient, load: LoadSnapshot) -> None:
    response = anonymous.get("/v1/public/feed")
    assert (response.status_code, response.json()) == (200, {"items": []})


def test_feed_holds_only_allowlisted_fields_of_public_visits(anonymous: TestClient, load: LoadSnapshot) -> None:
    load(
        [restaurant("r1", personal_score=8.6, note="Window seat."), restaurant("r2")],
        [visit("v1", "r1", "2026-12-18", is_public=True), visit("v2", "r2", "2026-12-19", is_public=False)],
        [bookmark("r2", "2026-12-01")],
    )
    assert anonymous.get("/v1/public/feed").json() == {
        "items": [{"name": "Place r1", "city": "Burnaby", "visited_on": "2026-12-18", "personal_score": 8.6}]
    }


def test_feed_stops_at_the_ten_newest(anonymous: TestClient, load: LoadSnapshot) -> None:
    load([restaurant("r1")], [visit(f"v{day}", "r1", f"2026-12-{day}", is_public=True) for day in range(10, 22)])
    days = [item["visited_on"][-2:] for item in anonymous.get("/v1/public/feed").json()["items"]]
    assert days == [str(day) for day in range(21, 11, -1)]


def test_feed_follows_the_active_dataset(api_for: ApiFor, load: LoadSnapshot) -> None:
    load([restaurant("r1")], [visit("v1", "r1", "2026-12-18", is_public=True)], dataset="demo")
    assert api_for("personal").get("/v1/public/feed").json() == {"items": []}
