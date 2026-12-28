"""The import-snapshot command: the only code that writes restaurant records."""

import argparse
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import get_args

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from restaurant_api.models import Bookmark, Dataset, Restaurant, Visit
from restaurant_api.settings import DatasetName, create_database_engine
from restaurant_api.snapshot import InvalidSnapshot, Snapshot, SnapshotModel, parse_snapshot

type Record = Restaurant | Visit | Bookmark


@dataclass
class TableChanges:
    """What an import does to one table, by record ID."""

    table: str
    added: list[str] = field(default_factory=list)
    updated: dict[str, list[str]] = field(default_factory=dict)
    unchanged: list[str] = field(default_factory=list)
    omitted: dict[str, Record] = field(default_factory=dict)


def import_snapshot(
    session: Session, dataset: DatasetName, snapshot: Snapshot, *, replace: bool = False
) -> list[TableChanges]:
    """Write a snapshot into one dataset. The caller commits, or rolls back for a dry run."""
    imported = {"source": snapshot.source, "imported_at": datetime.now(UTC).replace(microsecond=0)}
    # Written first: the row lock makes imports into the same dataset take turns.
    session.execute(
        insert(Dataset)
        .values(name=dataset, **imported)
        .on_conflict_do_update(index_elements=[Dataset.name], set_=imported)
    )
    changes = [
        upsert(session, dataset, Restaurant, "id", snapshot.restaurants),
        upsert(session, dataset, Visit, "id", snapshot.visits),
        upsert(session, dataset, Bookmark, "restaurant_id", snapshot.bookmarks),
    ]
    if replace:
        # Restaurants go last, once nothing refers to them.
        for table in reversed(changes):
            for record in table.omitted.values():
                session.delete(record)
            session.flush()
    return changes


def upsert(
    session: Session, dataset: DatasetName, model: type[Record], id_field: str, incoming: Sequence[SnapshotModel]
) -> TableChanges:
    stored = {getattr(row, id_field): row for row in session.scalars(select(model).where(model.dataset == dataset))}
    changes = TableChanges(model.__tablename__)
    for values in (record.model_dump() for record in incoming):
        record_id = values[id_field]
        current = stored.pop(record_id, None)
        if current is None:
            session.add(model(dataset=dataset, **values))
            changes.added.append(record_id)
            continue
        changed_fields = [name for name, value in values.items() if getattr(current, name) != value]
        for name in changed_fields:
            setattr(current, name, values[name])
        if changed_fields:
            changes.updated[record_id] = changed_fields
        else:
            changes.unchanged.append(record_id)
    changes.omitted = stored  # Every record in the file has been taken out by now.
    session.flush()
    return changes


def describe_changes(changes: list[TableChanges], *, list_records: bool, replace: bool) -> Iterator[str]:
    for table in changes:
        removed = table.omitted if replace else {}
        yield (
            f"{table.table}: {len(table.added)} added, {len(table.updated)} updated, "
            f"{len(removed)} removed, {len(table.unchanged)} unchanged"
        )
        if list_records:
            yield from (f"  + {record_id}" for record_id in table.added)
            yield from (f"  ~ {record_id} ({', '.join(names)})" for record_id, names in table.updated.items())
            yield from (f"  - {record_id}" for record_id in removed)

    omitted = sum(len(table.omitted) for table in changes)
    if omitted and not replace:
        yield f"Stored records missing from this file and kept: {omitted}. Use --replace to remove them."


def read_snapshot(path: str) -> bytes:
    return sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="import-snapshot", description="Validate a complete snapshot and import it into one dataset."
    )
    parser.add_argument("--dataset", required=True, choices=get_args(DatasetName))
    parser.add_argument("--dry-run", action="store_true", help="list the changes without writing them")
    parser.add_argument("--replace", action="store_true", help="also remove stored records that the file leaves out")
    parser.add_argument("file", help="path to the snapshot, or - for standard input")
    options = parser.parse_args(arguments)

    try:
        snapshot = parse_snapshot(read_snapshot(options.file))
    except OSError as error:
        parser.error(f"cannot read {options.file}: {error.strerror}")
    except InvalidSnapshot as error:
        print("The snapshot is invalid. Nothing was written.", file=sys.stderr)
        print("\n".join(f"  {problem}" for problem in error.problems), file=sys.stderr)
        return 1

    try:
        with Session(create_database_engine()) as session:
            changes = import_snapshot(session, options.dataset, snapshot, replace=options.replace)
            if options.dry_run:
                session.rollback()
            else:
                session.commit()
    except DBAPIError as error:
        # Later lines of a PostgreSQL error can quote the row, and with it the owner's note.
        reason = str(error.orig).partition("\n")[0]
        print(f"Import failed. Nothing was written. {reason}", file=sys.stderr)
        return 1

    if options.dry_run:
        print(f"Dry run for {options.dataset}. Nothing was written.")
    else:
        print(f"Imported into {options.dataset}.")
    print("\n".join(describe_changes(changes, list_records=options.dry_run, replace=options.replace)))
    return 0
