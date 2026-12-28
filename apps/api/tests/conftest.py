from collections.abc import Callable, Iterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from restaurant_api.importer import import_snapshot
from restaurant_api.main import create_app
from restaurant_api.settings import DatasetName, Settings, create_database_engine
from restaurant_api.snapshot import Snapshot

TOKEN = "t" * 32

type LoadSnapshot = Callable[..., None]
type ApiFor = Callable[[DatasetName], TestClient]


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """Migrate a scratch database, so tests never read or change the configured one."""
    name = f"test_{uuid4().hex}"
    server = create_database_engine().execution_options(isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    with pytest.MonkeyPatch.context() as environment:
        environment.setenv("PGDATABASE", name)
        command.upgrade(Config(toml_file="pyproject.toml"), "head")
        scratch = create_database_engine()
        yield scratch
        scratch.dispose()
    with server.connect() as connection:
        connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))


@pytest.fixture
def load(engine: Engine) -> LoadSnapshot:
    """Return a function that imports records into a dataset, starting from an empty database."""
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE datasets CASCADE"))

    def load_records(
        restaurants: list[dict], visits: list[dict] = [], bookmarks: list[dict] = [], dataset: DatasetName = "personal"
    ) -> None:
        snapshot = Snapshot(
            schema_version=1, source="test", restaurants=restaurants, visits=visits, bookmarks=bookmarks
        )
        with Session(engine) as session, session.begin():
            import_snapshot(session, dataset, snapshot)

    return load_records


@pytest.fixture
def api_for(engine: Engine) -> ApiFor:
    return lambda dataset: authorized_client(engine, dataset)


@pytest.fixture
def api(api_for: ApiFor) -> TestClient:
    return api_for("personal")


def authorized_client(engine: Engine, dataset: DatasetName = "personal") -> TestClient:
    app = create_app(Settings(API_TOKEN=TOKEN, DATASET=dataset), engine)
    return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})


def restaurant(id: str, **fields: object) -> dict:
    return {"id": id, "name": f"Place {id}", "city": "Burnaby", "cuisines": ["Ramen"], **fields}


def visit(id: str, restaurant_id: str, visited_on: str, **fields: object) -> dict:
    return {"id": id, "restaurant_id": restaurant_id, "visited_on": visited_on, **fields}


def bookmark(restaurant_id: str, saved_on: str) -> dict:
    return {"restaurant_id": restaurant_id, "saved_on": saved_on}
