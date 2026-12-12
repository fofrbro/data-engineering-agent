"""Ouverture SQLite durable et privée avec verrou exclusif sous Linux."""

from collections.abc import Iterator
from contextlib import closing, contextmanager
import errno
import fcntl
import os
from pathlib import Path
import re
import sqlite3
import stat


class PrivateSqliteError(RuntimeError):
    """La base privée est absente ou verrouillée."""


_FILENAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
_AUXILIARY_SUFFIXES = ("-journal", "-wal", "-shm")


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
        raise PermissionError("L’état local doit appartenir à l’utilisateur et être privé.")


def _open_private_file(name: str, directory: int, flags: int) -> int:
    try:
        descriptor = os.open(
            name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=directory,
        )
    except FileNotFoundError:
        raise PrivateSqliteError("L’état local n’a pas été préparé.") from None
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise PermissionError("Les fichiers de l’état local doivent être des fichiers directs.") from None
        raise
    try:
        _check_private(os.fstat(descriptor))
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


@contextmanager
def open_private_sqlite(
    directory: Path,
    *,
    database_name: str,
    lock_name: str,
    create: bool = False,
) -> Iterator[sqlite3.Connection]:
    """Ouvre la base après vérification des fichiers et acquisition du verrou."""

    if not _FILENAME.fullmatch(database_name) or not _FILENAME.fullmatch(lock_name):
        raise ValueError("Nom de fichier SQLite invalide.")
    auxiliary_names = tuple(database_name + suffix for suffix in _AUXILIARY_SUFFIXES)
    if lock_name in (database_name, *auxiliary_names):
        raise ValueError("Le fichier de verrou doit être distinct des fichiers SQLite.")
    if create:
        directory.mkdir(mode=0o700, exist_ok=True)
    try:
        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        raise PrivateSqliteError("Le répertoire de l’état local n’a pas été préparé.") from None
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.ENOTDIR):
            raise PermissionError("L’état local requiert un répertoire privé direct.") from None
        raise
    try:
        _check_private(os.fstat(directory_fd), directory=True)
        flags = os.O_RDWR | (os.O_CREAT if create else 0)
        lock_fd = _open_private_file(lock_name, directory_fd, flags)
        try:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise PrivateSqliteError("Une autre exécution détient le verrou de l’état local.") from None
            yield from _open_database(directory_fd, database_name, auxiliary_names, flags)
        finally:
            os.close(lock_fd)
    finally:
        os.close(directory_fd)


def _open_database(
    directory_fd: int,
    database_name: str,
    auxiliary_names: tuple[str, ...],
    flags: int,
) -> Iterator[sqlite3.Connection]:
    database_fd = _open_private_file(database_name, directory_fd, flags)
    try:
        for name in auxiliary_names:
            try:
                info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            _check_private(info)
        location = f"file:/proc/self/fd/{directory_fd}/{database_name}?mode=rw"
        with closing(sqlite3.connect(location, uri=True)) as connection:
            connection.execute("PRAGMA trusted_schema = OFF")
            connection.execute("PRAGMA journal_mode = DELETE")
            connection.execute("PRAGMA synchronous = EXTRA")
            os.fsync(directory_fd)
            yield connection
    finally:
        os.close(database_fd)
