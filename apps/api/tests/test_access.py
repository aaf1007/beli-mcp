"""Requests that must be refused before any query runs."""

import pytest
from conftest import authorized_client
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

PRIVATE_ROUTES = ["/v1/visits", "/v1/restaurants/top", "/v1/bookmarks", "/v1/restaurants/r1"]


@pytest.fixture
def api() -> TestClient:
    """An API whose database fails the test on first contact."""

    def refuse_connection() -> None:
        raise AssertionError("the request reached the database")

    return authorized_client(create_engine("postgresql+psycopg://", creator=refuse_connection))


@pytest.mark.parametrize("path", PRIVATE_ROUTES)
@pytest.mark.parametrize(
    "authorization", ["", "Bearer", "Bearer wrong", "Bearer " + "é" * 32, "Basic " + "t" * 32, "t" * 32]
)
def test_missing_or_invalid_token(api: TestClient, path: str, authorization: str) -> None:
    # An invalid parameter must not change the answer: access is checked first.
    response = api.get(f"{path}?limit=0", headers={"Authorization": authorization.encode()})
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json() == {"detail": "Missing or invalid bearer token"}


@pytest.mark.parametrize(
    ("path", "field"),
    [
        ("/v1/visits?limit=0", "limit"),
        ("/v1/visits?limit=51", "limit"),
        ("/v1/visits?limit=1.5", "limit"),
        ("/v1/visits?limit=ten", "limit"),
        ("/v1/visits?offset=-1", "offset"),
        ("/v1/visits?offset=99999999999999999999", "offset"),
        ("/v1/visits?city=", "city"),
        ("/v1/visits?city=%20", "city"),
        ("/v1/visits?city=a%00b", "city"),
        ("/v1/visits?from_date=0", "from_date"),
        ("/v1/visits?from_date=20261218", "from_date"),
        ("/v1/visits?from_date=2026-02-30", "from_date"),
        ("/v1/visits?from_date=2026-12-18T00:00:00", "from_date"),
        ("/v1/visits?from_date=2026-12-18&to_date=2026-12-17", "to_date"),
        ("/v1/visits?restaurant_id=../r1", "restaurant_id"),
        ("/v1/visits?citty=Burnaby", "citty"),
        ("/v1/restaurants/top?from_date=2026-12-18", "from_date"),
        ("/v1/restaurants/top?limit=0", "limit"),
        ("/v1/restaurants/top?cuisine=", "cuisine"),
        ("/v1/bookmarks?unvisited_only=maybe", "unvisited_only"),
        ("/v1/bookmarks?offset=x", "offset"),
        ("/v1/restaurants/r%201", "restaurant_id"),
        ("/v1/restaurants/r1?include_notes=maybe", "include_notes"),
        ("/v1/restaurants/r1?limit=1", "limit"),
    ],
)
def test_bad_input_names_the_field(api: TestClient, path: str, field: str) -> None:
    response = api.get(path)
    assert response.status_code == 422
    assert [error["loc"][-1] for error in response.json()["detail"]] == [field]


def test_unreachable_database_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    unreachable = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/none")
    response = authorized_client(unreachable).get("/v1/visits")
    assert response.status_code == 503
    assert response.json() == {"detail": "The restaurant database is unavailable"}


def test_dataset_without_an_import_is_reported(engine, load) -> None:
    response = authorized_client(engine, "personal").get("/v1/visits")
    assert response.status_code == 409
    assert response.json() == {"detail": "Nothing has been imported into the personal dataset yet"}
