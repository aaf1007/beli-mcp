"""Tables. Every key includes the dataset, so demo and personal records cannot reference each other."""

from datetime import date, datetime

from sqlalchemy import ARRAY, CheckConstraint, DateTime, Double, ForeignKey, ForeignKeyConstraint, Index, Text, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, validates

from restaurant_api.fields import fold

# Byte order keeps "ascending record ID" identical on every PostgreSQL host.
RecordIdText = Text(collation="C")


class Base(DeclarativeBase):
    type_annotation_map = {str: Text, float: Double, datetime: DateTime(timezone=True)}


class Dataset(Base):
    """The latest successful import of one dataset."""

    __tablename__ = "datasets"
    __table_args__ = (CheckConstraint("name IN ('demo', 'personal')", name="datasets_name_check"),)

    name: Mapped[str] = mapped_column(primary_key=True)
    source: Mapped[str]
    imported_at: Mapped[datetime]


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (CheckConstraint("personal_score BETWEEN 0 AND 10", name="restaurants_personal_score_check"),)

    dataset: Mapped[str] = mapped_column(ForeignKey("datasets.name"), primary_key=True)
    id: Mapped[str] = mapped_column(RecordIdText, primary_key=True)
    name: Mapped[str]
    city: Mapped[str]
    city_key: Mapped[str]
    cuisines: Mapped[list[str]] = mapped_column(ARRAY(Text))
    cuisine_keys: Mapped[list[str]] = mapped_column(ARRAY(Text))
    personal_score: Mapped[float | None]
    note: Mapped[str | None]

    # The folded keys follow their source fields, so no writer can leave them stale.
    @validates("city")
    def _set_city_key(self, _field: str, city: str) -> str:
        self.city_key = fold(city)
        return city

    @validates("cuisines")
    def _set_cuisine_keys(self, _field: str, cuisines: list[str]) -> list[str]:
        self.cuisine_keys = [fold(cuisine) for cuisine in cuisines]
        return cuisines


class Visit(Base):
    __tablename__ = "visits"
    __table_args__ = (
        ForeignKeyConstraint(["dataset", "restaurant_id"], ["restaurants.dataset", "restaurants.id"]),
        Index("visits_restaurant_idx", "dataset", "restaurant_id"),
    )

    dataset: Mapped[str] = mapped_column(primary_key=True)
    id: Mapped[str] = mapped_column(RecordIdText, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(RecordIdText)
    visited_on: Mapped[date]
    is_public: Mapped[bool] = mapped_column(server_default=false())


class Bookmark(Base):
    __tablename__ = "bookmarks"
    __table_args__ = (
        ForeignKeyConstraint(["dataset", "restaurant_id"], ["restaurants.dataset", "restaurants.id"]),
    )

    dataset: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(RecordIdText, primary_key=True)
    saved_on: Mapped[date]
