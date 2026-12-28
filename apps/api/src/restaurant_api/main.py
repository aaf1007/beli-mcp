"""REST API over the active dataset."""

import secrets
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from restaurant_api import queries
from restaurant_api.fields import RecordId
from restaurant_api.schemas import (
    BookmarkItem,
    BookmarkParams,
    Page,
    PublicFeed,
    RestaurantParams,
    RestaurantResponse,
    RestaurantSummary,
    TopRestaurantParams,
    VisitItem,
    VisitParams,
)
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

private = APIRouter(
    prefix="/v1",
    dependencies=[Depends(require_token)],
    responses={
        401: {"description": "Missing or invalid bearer token"},
        409: {"description": "The active dataset has never been imported"},
        503: {"description": "The database is unavailable"},
    },
)


@private.get("/visits")
def list_visits(
    params: Annotated[VisitParams, Query()], session: ReadSession, dataset: ActiveDataset
) -> Page[VisitItem]:
    """List visits, newest first. Repeat visits are separate items."""
    return queries.list_visits(session, dataset, params)


# Declared before the detail route, which would otherwise read "top" as an ID.
@private.get("/restaurants/top")
def list_top_restaurants(
    params: Annotated[TopRestaurantParams, Query()], session: ReadSession, dataset: ActiveDataset
) -> Page[RestaurantSummary]:
    """List restaurants that have a personal score, highest first."""
    return queries.list_top_restaurants(session, dataset, params)


@private.get("/bookmarks")
def list_bookmarks(
    params: Annotated[BookmarkParams, Query()], session: ReadSession, dataset: ActiveDataset
) -> Page[BookmarkItem]:
    """List saved places, newest save first."""
    return queries.list_bookmarks(session, dataset, params)


@private.get(
    "/restaurants/{restaurant_id}",
    response_model_exclude_unset=True,
    responses={404: {"description": "No restaurant has this ID"}},
)
def get_restaurant(
    restaurant_id: RecordId,
    params: Annotated[RestaurantParams, Query()],
    session: ReadSession,
    dataset: ActiveDataset,
) -> RestaurantResponse:
    """Describe one restaurant. The note is left out unless requested."""
    return queries.get_restaurant(session, dataset, restaurant_id, include_notes=params.include_notes)


public = APIRouter(prefix="/v1/public")


@public.get("/feed")
def get_public_feed(session: ReadSession, dataset: ActiveDataset) -> PublicFeed:
    """Preview the ten newest visits the owner marked public. No token is needed."""
    return queries.list_public_visits(session, dataset)


def create_app(settings: Settings, engine: Engine) -> FastAPI:
    app = FastAPI(title="Restaurant API", version="0.1.0")
    app.state.settings = settings
    # One read-only snapshot per request: requests cannot write, and an import cannot land halfway through one.
    app.state.engine = engine.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
    app.include_router(private)
    app.include_router(public)

    @app.exception_handler(queries.RestaurantNotFound)
    def report_not_found(_request: Request, error: queries.RestaurantNotFound) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status.HTTP_404_NOT_FOUND)

    @app.exception_handler(queries.DatasetNotImported)
    def report_not_imported(_request: Request, error: queries.DatasetNotImported) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status.HTTP_409_CONFLICT)

    @app.exception_handler(OperationalError)
    def report_database_unavailable(_request: Request, _error: OperationalError) -> JSONResponse:
        return JSONResponse({"detail": "The restaurant database is unavailable"}, status.HTTP_503_SERVICE_UNAVAILABLE)

    return app


def app_from_environment() -> FastAPI:
    return create_app(Settings.from_environment(), create_database_engine())
