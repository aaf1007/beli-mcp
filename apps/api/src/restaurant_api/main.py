"""REST API over the active dataset."""

import secrets
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from restaurant_api import queries
from restaurant_api.schemas import PageParams, VisitPage
from restaurant_api.settings import DatasetName, Settings, create_database_engine

BearerCredentials = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def require_token(request: Request, credentials: BearerCredentials) -> None:
    supplied = credentials.credentials if credentials else ""
    expected = request.app.state.settings.api_token.get_secret_value()
    if not secrets.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def read_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


def active_dataset(request: Request) -> DatasetName:
    return request.app.state.settings.dataset


ReadSession = Annotated[Session, Depends(read_session)]
ActiveDataset = Annotated[DatasetName, Depends(active_dataset)]

private = APIRouter(prefix="/v1", dependencies=[Depends(require_token)])


@private.get("/visits")
def list_visits(params: Annotated[PageParams, Query()], session: ReadSession, dataset: ActiveDataset) -> VisitPage:
    return queries.list_visits(session, dataset, params)


def create_app(settings: Settings, engine: Engine) -> FastAPI:
    app = FastAPI(title="Restaurant API", version="0.1.0")
    app.state.settings = settings
    # One read-only snapshot per request: requests cannot write, and an import cannot land halfway through one.
    app.state.engine = engine.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
    app.include_router(private)
    return app


def app_from_environment() -> FastAPI:
    return create_app(Settings.from_environment(), create_database_engine())
