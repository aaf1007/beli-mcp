"""The import-snapshot command."""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import get_args

from sqlalchemy.orm import Session

from restaurant_api.models import Bookmark, Dataset, Restaurant, Visit
from restaurant_api.settings import DatasetName, create_database_engine
from restaurant_api.snapshot import Snapshot


def import_snapshot(session: Session, dataset: DatasetName, snapshot: Snapshot) -> None:
    imported_at = datetime.now(UTC).replace(microsecond=0)
    session.merge(Dataset(name=dataset, source=snapshot.source, imported_at=imported_at))
    session.flush()
    for model, records in (
        (Restaurant, snapshot.restaurants),
        (Visit, snapshot.visits),
        (Bookmark, snapshot.bookmarks),
    ):
        for record in records:
            session.merge(model(dataset=dataset, **record.model_dump()))
        session.flush()


def main() -> int:
    parser = argparse.ArgumentParser(prog="import-snapshot", description="Import a snapshot into one dataset.")
    parser.add_argument("--dataset", required=True, choices=get_args(DatasetName))
    parser.add_argument("file", help="path to the snapshot, or - to read standard input")
    arguments = parser.parse_args()

    content = sys.stdin.buffer.read() if arguments.file == "-" else Path(arguments.file).read_bytes()
    snapshot = Snapshot.model_validate_json(content)
    with Session(create_database_engine()) as session, session.begin():
        import_snapshot(session, arguments.dataset, snapshot)
    print(f"Imported into {arguments.dataset}.")
    return 0
