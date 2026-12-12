"""État SQLite du pilote DE-03, réservé à l’utilisateur courant."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from src.fabric.private_sqlite import PrivateSqliteError, open_private_sqlite
from src.fabric.simulation import FabricScope, RunEvent


class PilotStateError(RuntimeError):
    """L’état du pilote ne peut pas être utilisé ou repris."""


_DATABASE = "pilot.sqlite3"
_LOCK = "pilot.lock"
_RUN_ID = re.compile(r"run-[0-9a-f]{32}")


def _scope_key(scope: FabricScope) -> str:
    return json.dumps([scope.tenant, scope.workspace, scope.lakehouse, scope.dataset])


@dataclass(frozen=True)
class PilotState:
    run_id: str
    content: bytes
    _scope: FabricScope
    _database: sqlite3.Connection

    def _authorize(self, scope: FabricScope, run_id: str) -> None:
        if scope != self._scope or run_id != self.run_id:
            raise PermissionError("Opération hors du run local du pilote.")

    def record(self, scope: FabricScope, event: RunEvent) -> None:
        self._authorize(scope, event.run_id)
        with self._database:
            self._database.execute(
                "INSERT INTO events (stage, job_id) VALUES (?, ?)",
                (event.stage, event.job_id),
            )

    def history(self, scope: FabricScope, run_id: str) -> tuple[RunEvent, ...]:
        self._authorize(scope, run_id)
        rows = self._database.execute("SELECT stage, job_id FROM events ORDER BY id")
        return tuple(RunEvent(run_id, stage, job_id) for stage, job_id in rows)


def _load(
    connection: sqlite3.Connection,
    scope: FabricScope,
    prepare_artifact: Callable[[], bytes] | None,
) -> PilotState:
    schema = connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE name = 'pilot' AND type = 'table'"
    ).fetchone()
    if schema is None:
        if prepare_artifact is None:
            raise PilotStateError("Préparez l’état local du pilote avant de l’exécuter.")
        content = prepare_artifact()
        if type(content) is not bytes:
            raise ValueError("La préparation du pilote doit retourner des octets.")
        with connection:
            connection.execute("BEGIN")
            connection.execute(
                "CREATE TABLE pilot (id INTEGER PRIMARY KEY CHECK(id = 1), "
                "scope TEXT NOT NULL, run_id TEXT NOT NULL, content BLOB NOT NULL)"
            )
            connection.execute(
                "CREATE TABLE events (id INTEGER PRIMARY KEY, stage TEXT NOT NULL, job_id TEXT)"
            )
            connection.execute(
                "INSERT INTO pilot VALUES (1, ?, ?, ?)",
                (_scope_key(scope), f"run-{uuid4().hex}", content),
            )
    saved = connection.execute(
        "SELECT scope, run_id, content FROM pilot WHERE id = 1"
    ).fetchone()
    if saved is None or not isinstance(saved[1], str) or not _RUN_ID.fullmatch(saved[1]):
        raise PilotStateError("L’état local du pilote est incomplet ou invalide.")
    if saved[0] != _scope_key(scope):
        raise PermissionError("L’état local du pilote appartient à un autre périmètre.")
    if type(saved[2]) is not bytes:
        raise PilotStateError("L’artefact local du pilote est invalide.")
    return PilotState(saved[1], saved[2], scope, connection)


@contextmanager
def open_pilot_state(
    directory: Path,
    scope: FabricScope,
    *,
    prepare_artifact: Callable[[], bytes] | None = None,
) -> Iterator[PilotState]:
    """Ouvre le run préparé et maintient son verrou jusqu’à la fin du contexte."""

    try:
        with open_private_sqlite(
            directory,
            database_name=_DATABASE,
            lock_name=_LOCK,
            create=prepare_artifact is not None,
        ) as connection:
            yield _load(connection, scope, prepare_artifact)
    except PrivateSqliteError as exc:
        raise PilotStateError(str(exc)) from exc
