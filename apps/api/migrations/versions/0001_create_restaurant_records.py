"""Create restaurant records."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

record_id = sa.Text(collation="C")


def upgrade() -> None:
    op.create_table(
        "datasets",
        sa.Column("name", sa.Text, primary_key=True),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("name IN ('demo', 'personal')", name="datasets_name_check"),
    )
    op.create_table(
        "restaurants",
        sa.Column("dataset", sa.Text, sa.ForeignKey("datasets.name"), primary_key=True),
        sa.Column("id", record_id, primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("city", sa.Text, nullable=False),
        sa.Column("city_key", sa.Text, nullable=False),
        sa.Column("cuisines", sa.ARRAY(sa.Text), nullable=False),
        sa.Column("cuisine_keys", sa.ARRAY(sa.Text), nullable=False),
        sa.Column("personal_score", sa.Double),
        sa.Column("note", sa.Text),
        sa.CheckConstraint("personal_score BETWEEN 0 AND 10", name="restaurants_personal_score_check"),
    )
    op.create_table(
        "visits",
        sa.Column("dataset", sa.Text, primary_key=True),
        sa.Column("id", record_id, primary_key=True),
        sa.Column("restaurant_id", record_id, nullable=False),
        sa.Column("visited_on", sa.Date, nullable=False),
        sa.Column("is_public", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(["dataset", "restaurant_id"], ["restaurants.dataset", "restaurants.id"]),
    )
    op.create_index("visits_restaurant_idx", "visits", ["dataset", "restaurant_id"])
    op.create_table(
        "bookmarks",
        sa.Column("dataset", sa.Text, primary_key=True),
        sa.Column("restaurant_id", record_id, primary_key=True),
        sa.Column("saved_on", sa.Date, nullable=False),
        sa.ForeignKeyConstraint(["dataset", "restaurant_id"], ["restaurants.dataset", "restaurants.id"]),
    )


def downgrade() -> None:
    op.drop_table("bookmarks")
    op.drop_table("visits")
    op.drop_table("restaurants")
    op.drop_table("datasets")
