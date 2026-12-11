"""État SQLite du pilote DE-03, réservé à l’utilisateur courant."""

from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from uuid import uuid4

from src.fabric.simulation import FabricScope, RunEvent


class PilotStateError(RuntimeError):
    """L’état du pilote ne peut pas être utilisé ou repris."""


_DATABASE = "pilot.sqlite3"
_LOCK = "pilot.lock"
_RUN_ID = re.compile(r"run-[0-9a-f]{32}")


def _check_private(info: os.stat_result, *, directory: bool = False) -> None:
    if directory:
        valid = stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700
    else:
        valid = (
            stat.S_ISREG(info.st_mode)
            and stat.S_IMODE(info.st_mode) == 0o600
            and info.st_nlink == 1
        )
    if not valid or info.st_uid != os.geteuid():
        raise PermissionError("L’état du pilote doit appartenir à l’utilisateur et être privé.")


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


def _open_private_file(name: str, directory: int, flags: int) -> int:
    descriptor = os.open(
        name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=directory,
    )
    try:
        _check_private(os.fstat(descriptor))
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


@contextmanager
def open_pilot_state(
    directory: Path,
    scope: FabricScope,
    *,
    prepare_artifact: Callable[[], bytes] | None = None,
) -> Iterator[PilotState]:
    """Ouvre le run préparé et maintient son verrou jusqu’à la fin du contexte."""

    if prepare_artifact is not None:
        directory.mkdir(mode=0o700, exist_ok=True)
    try:
        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        raise PilotStateError("Le répertoire du pilote n’a pas été préparé.") from None
    try:
        _check_private(os.fstat(directory_fd), directory=True)
        try:
            lock_flags = os.O_RDWR | (os.O_CREAT if prepare_artifact is not None else 0)
            lock_fd = _open_private_file(_LOCK, directory_fd, lock_flags)
        except FileNotFoundError:
            raise PilotStateError("L’état local du pilote n’a pas été préparé.") from None
        try:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise PilotStateError("Une autre exécution détient le verrou du pilote.") from None
            yield from _open_database(directory_fd, scope, prepare_artifact)
        finally:
            os.close(lock_fd)
    finally:
        os.close(directory_fd)


def _open_database(
    directory_fd: int,
    scope: FabricScope,
    prepare_artifact: Callable[[], bytes] | None,
) -> Iterator[PilotState]:
    flags = os.O_RDWR | (os.O_CREAT if prepare_artifact is not None else 0)
    try:
        database_fd = _open_private_file(_DATABASE, directory_fd, flags)
    except FileNotFoundError:
        raise PilotStateError("L’état local du pilote n’a pas été préparé.") from None
    try:
        for suffix in ("-journal", "-wal", "-shm"):
            try:
                info = os.stat(_DATABASE + suffix, dir_fd=directory_fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            _check_private(info)
        location = f"file:/proc/self/fd/{directory_fd}/{_DATABASE}?mode=rw"
        with closing(sqlite3.connect(location, uri=True)) as connection:
            connection.execute("PRAGMA trusted_schema = OFF")
            connection.execute("PRAGMA journal_mode = DELETE")
            connection.execute("PRAGMA synchronous = EXTRA")
            state = _load(connection, scope, prepare_artifact)
            os.fsync(directory_fd)
            yield state
    finally:
        os.close(database_fd)
