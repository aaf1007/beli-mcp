"""The query rules. Every client reads records through these functions."""

from collections.abc import Iterator

from sqlalchemy import ColumnElement, Select, any_, exists, func, select
from sqlalchemy.orm import Session

from restaurant_api.fields import fold
from restaurant_api.models import Bookmark, Dataset, Restaurant, Visit
from restaurant_api.schemas import (
    BookmarkItem,
    BookmarkParams,
    Page,
    PageParams,
    PublicFeed,
    PublicVisit,
    RestaurantDetail,
    RestaurantResponse,
    RestaurantSummary,
    TopRestaurantParams,
    VisitItem,
    VisitParams,
)
from restaurant_api.settings import DatasetName

PUBLIC_FEED_SIZE = 10
RESTAURANT_SUMMARY = (
    Restaurant.id.label("restaurant_id"),
    Restaurant.name,
    Restaurant.city,
    Restaurant.cuisines,
    Restaurant.personal_score,
)


class DatasetNotImported(Exception):
    def __init__(self, dataset: DatasetName) -> None:
        super().__init__(f"Nothing has been imported into the {dataset} dataset yet")


class RestaurantNotFound(Exception):
    def __init__(self, restaurant_id: str) -> None:
        super().__init__(f"No restaurant has the ID {restaurant_id}")


def list_visits(session: Session, dataset: DatasetName, params: VisitParams) -> Page[VisitItem]:
    statement = (
        select(Visit.id.label("visit_id"), *RESTAURANT_SUMMARY, Visit.visited_on)
        .join(Restaurant)
        .where(Visit.dataset == dataset, *match_restaurant(params.city))
        .order_by(Visit.visited_on.desc(), Visit.id)
    )
    if params.from_date:
        statement = statement.where(Visit.visited_on >= params.from_date)
    if params.to_date:
        statement = statement.where(Visit.visited_on <= params.to_date)
    if params.restaurant_id:
        statement = statement.where(Visit.restaurant_id == params.restaurant_id)
    return Page[VisitItem](**fetch_page(session, dataset, statement, params))


def list_top_restaurants(
    session: Session, dataset: DatasetName, params: TopRestaurantParams
) -> Page[RestaurantSummary]:
    statement = (
        select(*RESTAURANT_SUMMARY)
        .where(Restaurant.dataset == dataset, *match_restaurant(params.city, params.cuisine))
        .where(Restaurant.personal_score.is_not(None))
        .order_by(Restaurant.personal_score.desc(), Restaurant.id)
    )
    return Page[RestaurantSummary](**fetch_page(session, dataset, statement, params))


def list_bookmarks(session: Session, dataset: DatasetName, params: BookmarkParams) -> Page[BookmarkItem]:
    statement = (
        select(*RESTAURANT_SUMMARY, Bookmark.saved_on)
        .join(Restaurant)
        .where(Bookmark.dataset == dataset, *match_restaurant(params.city, params.cuisine))
        .order_by(Bookmark.saved_on.desc(), Bookmark.restaurant_id)
    )
    if params.unvisited_only:
        # Only a visit record proves a visit. A score does not.
        statement = statement.where(~exists().where(Visit.dataset == dataset, Visit.restaurant_id == Restaurant.id))
    return Page[BookmarkItem](**fetch_page(session, dataset, statement, params))


def get_restaurant(
    session: Session, dataset: DatasetName, restaurant_id: str, *, include_notes: bool
) -> RestaurantResponse:
    statement = (
        select(
            *RESTAURANT_SUMMARY,
            func.count(Visit.id).label("visit_count"),
            func.max(Visit.visited_on).label("last_visited_on"),
            exists().where(Bookmark.dataset == dataset, Bookmark.restaurant_id == Restaurant.id).label("bookmarked"),
        )
        .outerjoin(Visit)
        .where(Restaurant.dataset == dataset, Restaurant.id == restaurant_id)
        .group_by(Restaurant.dataset, Restaurant.id)
    )
    if include_notes:
        statement = statement.add_columns(Restaurant.note)
    envelope = describe_import(session, dataset)
    row = session.execute(statement).mappings().one_or_none()
    if row is None:
        raise RestaurantNotFound(restaurant_id)
    return RestaurantResponse(**envelope, restaurant=RestaurantDetail(**row))


def list_public_visits(session: Session, dataset: DatasetName) -> PublicFeed:
    rows = session.execute(
        select(Restaurant.name, Restaurant.city, Visit.visited_on, Restaurant.personal_score)
        .join(Visit)
        .where(Visit.dataset == dataset, Visit.is_public)
        .order_by(Visit.visited_on.desc(), Visit.id)
        .limit(PUBLIC_FEED_SIZE)
    ).mappings()
    return PublicFeed(items=[PublicVisit(**row) for row in rows])


def match_restaurant(city: str | None, cuisine: str | None = None) -> Iterator[ColumnElement[bool]]:
    if city:
        yield Restaurant.city_key == fold(city)
    if cuisine:
        yield any_(Restaurant.cuisine_keys) == fold(cuisine)


def fetch_page(session: Session, dataset: DatasetName, statement: Select, params: PageParams) -> dict:
    envelope = describe_import(session, dataset)
    # One extra row shows whether another page exists.
    rows = session.execute(statement.limit(params.limit + 1).offset(params.offset)).mappings().all()
    has_more = len(rows) > params.limit
    return {
        **envelope,
        "items": [dict(row) for row in rows[: params.limit]],
        "next_offset": params.offset + params.limit if has_more else None,
    }


def describe_import(session: Session, dataset: DatasetName) -> dict:
    imported = session.get(Dataset, dataset)
    if imported is None:
        raise DatasetNotImported(dataset)
    return {"dataset": dataset, "imported_at": imported.imported_at}
