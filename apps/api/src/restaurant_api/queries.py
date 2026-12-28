"""The query rules. Every client reads records through these functions."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from restaurant_api.models import Dataset, Restaurant, Visit
from restaurant_api.schemas import PageParams, VisitPage
from restaurant_api.settings import DatasetName

RESTAURANT_SUMMARY = (
    Restaurant.id.label("restaurant_id"),
    Restaurant.name,
    Restaurant.city,
    Restaurant.cuisines,
    Restaurant.personal_score,
)


def list_visits(session: Session, dataset: DatasetName, params: PageParams) -> VisitPage:
    imported = session.get_one(Dataset, dataset)
    rows = session.execute(
        select(Visit.id.label("visit_id"), *RESTAURANT_SUMMARY, Visit.visited_on)
        .join(Restaurant)
        .where(Visit.dataset == dataset)
        .order_by(Visit.visited_on.desc(), Visit.id)
        .limit(params.limit + 1)
    ).mappings().all()
    return VisitPage(
        dataset=dataset,
        imported_at=imported.imported_at,
        items=[dict(row) for row in rows[: params.limit]],
        next_offset=params.limit if len(rows) > params.limit else None,
    )
