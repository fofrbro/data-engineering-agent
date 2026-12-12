"""Private, durable notebook submission history for a single Fabric target."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from threading import Lock

from src.fabric.notebook_orchestration import NotebookBusyError
from src.fabric.notebook_simulation import NotebookTarget
from src.fabric.private_sqlite import PrivateSqliteError, open_private_sqlite
from src.fabric.simulation import RunEvent, _validate_segment

_DATABASE = "notebook.sqlite3"
_LOCK = "notebook.lock"
_SCHEMA_VERSION = 2


class NotebookJournalError(RuntimeError):
    """Le journal durable est indisponible ou incompatible."""


class DurableNotebookJournal:
    """Journal SQLite liant chaque tentative à un notebook et un run."""

    def __init__(self, connection: sqlite3.Connection, target: NotebookTarget) -> None:
        self._connection = connection
        self._target = target
        self._lock = Lock()

    def _authorize(self, target: NotebookTarget) -> None:
        if target != self._target:
            raise PermissionError("Opération hors du notebook journalisé.")

    @contextmanager
    def exclusive(self, target: NotebookTarget) -> Iterator[None]:
        self._authorize(target)
        if not self._lock.acquire(blocking=False):
            raise NotebookBusyError("Une autre exécution détient le journal du notebook.")
        try:
            yield
        finally:
            self._lock.release()

    def record(self, target: NotebookTarget, event: RunEvent) -> None:
        self._authorize(target)
        _validate_segment(event.run_id)
        with self._connection:
            self._connection.execute(
                "INSERT INTO events (run_id, stage, job_id, poll_not_before) VALUES (?, ?, ?, ?)",
                (event.run_id, event.stage, event.job_id, event.poll_not_before),
            )

    def history(self, target: NotebookTarget, run_id: str) -> tuple[RunEvent, ...]:
        self._authorize(target)
        _validate_segment(run_id)
        rows = self._connection.execute(
            "SELECT stage, job_id, poll_not_before FROM events WHERE run_id = ? ORDER BY id",
            (run_id,),
        )
        return tuple(
            RunEvent(run_id, stage, job_id, poll_not_before)
            for stage, job_id, poll_not_before in rows
        )


def _check_schema(connection: sqlite3.Connection, target: NotebookTarget, *, create: bool) -> None:
    target_json = json.dumps(asdict(target), sort_keys=True, separators=(",", ":"))
    (version,) = connection.execute("PRAGMA user_version").fetchone()
    if version == 0:
        if not create:
            raise NotebookJournalError("Le journal du notebook doit d’abord être préparé.")
        with connection:
            connection.execute("BEGIN")
            connection.execute(
                "CREATE TABLE journal_target (id INTEGER PRIMARY KEY CHECK(id = 1), "
                "target TEXT NOT NULL)"
            )
            connection.execute(
                "CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, "
                "stage TEXT NOT NULL, job_id TEXT, poll_not_before REAL)"
            )
            connection.execute("CREATE INDEX events_by_run ON events (run_id, id)")
            connection.execute("INSERT INTO journal_target VALUES (1, ?)", (target_json,))
            connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
        return
    if version not in (1, _SCHEMA_VERSION):
        raise NotebookJournalError("Version du journal du notebook incompatible.")
    saved = connection.execute("SELECT target FROM journal_target WHERE id = 1").fetchone()
    if saved is None:
        raise NotebookJournalError("Le journal du notebook est incomplet.")
    if saved[0] != target_json:
        raise PermissionError("Ce journal appartient à un autre notebook ou périmètre.")
    if version == 1:
        with connection:
            connection.execute("BEGIN")
            connection.execute("ALTER TABLE events ADD COLUMN poll_not_before REAL")
            connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")


@contextmanager
def open_notebook_journal(
    directory: Path, *, allowed_target: NotebookTarget, create: bool = False,
) -> Iterator[DurableNotebookJournal]:
    """Ouvre le journal préparé et conserve son verrou jusqu’à fermeture."""
    try:
        with open_private_sqlite(
            directory, database_name=_DATABASE, lock_name=_LOCK, create=create,
        ) as connection:
            _check_schema(connection, allowed_target, create=create)
            yield DurableNotebookJournal(connection, allowed_target)
    except PrivateSqliteError as error:
        raise NotebookJournalError(str(error)) from None
