"""Configuration from the environment. Nothing has a default, so a missing value stops startup."""

import os
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import URL, Engine, create_engine

DatasetName = Literal["demo", "personal"]


class Settings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    api_token: SecretStr = Field(alias="API_TOKEN", min_length=32)
    dataset: DatasetName = Field(alias="DATASET")

    @classmethod
    def from_environment(cls) -> Self:
        return cls.model_validate(dict(os.environ))


def create_database_engine() -> Engine:
    url = URL.create(
        "postgresql+psycopg",
        host=os.environ["PGHOST"],
        username=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"],
        database=os.environ["PGDATABASE"],
    )
    return create_engine(
        url,
        hide_parameters=True,  # Parameters can hold notes, which must stay out of logs.
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3, "options": "-c timezone=UTC"},
    )
