from alembic import context

from restaurant_api.models import Base
from restaurant_api.settings import create_database_engine

with create_database_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
