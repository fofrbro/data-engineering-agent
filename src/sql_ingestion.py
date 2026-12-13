"""Pilote local d’un flux de ventes append-only avec curseur durable."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import sqlite3
from typing import Protocol

from src.fabric.private_sqlite import open_private_sqlite


MAX_BATCH_SIZE = 1_000
_SCHEMA_VERSION = 1
_SALE_COLUMNS = "seq, sale_date, status, amount_cents"
_SALE_SCHEMA = """
    seq INTEGER PRIMARY KEY CHECK (seq > 0),
    sale_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('PAID', 'CANCELLED')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents BETWEEN 0 AND 1000000000)
"""
_INITIAL_SALES = (
    (1, "2026-01-03", "PAID", 1_000),
    (3, "2026-01-03", "CANCELLED", 2_000),
    (4, "2026-01-03", "PAID", 3_000),
    (6, "2026-01-02", "PAID", 4_000),
)
_LATE_SALE = (9, "2026-01-01", "PAID", 5_000)


class SqlPilotError(RuntimeError):
    """L’état du pilote ou le contrôle d’un lot est invalide."""


@dataclass(frozen=True)
class BatchReceipt:
    previous_cursor: int
    cursor: int
    window_end: int
    row_count: int
    paid_cents: int


Sale = tuple[int, str, str, int]


@dataclass(frozen=True)
class SalesPage:
    rows: list[Sale]
    row_count: int
    paid_cents: int


class SalesSource(Protocol):
    def window_end(self) -> int: ...

    def page(self, after: int, through: int, limit: int) -> SalesPage: ...


class SqlSalesSource:
    def __init__(self, database: sqlite3.Connection):
        self.database = database

    def window_end(self) -> int:
        return self.database.execute("SELECT COALESCE(MAX(seq), 0) FROM source_sales").fetchone()[0]

    def page(self, after: int, through: int, limit: int) -> SalesPage:
        rows = self.database.execute(
            f"""SELECT {_SALE_COLUMNS} FROM source_sales
                WHERE seq > ? AND seq <= ? ORDER BY seq LIMIT ?""",
            (after, through, limit),
        ).fetchall()
        if not rows:
            return SalesPage([], 0, 0)
        count, paid_cents = self.database.execute(
            """SELECT COUNT(*), COALESCE(SUM(CASE WHEN status = 'PAID' THEN amount_cents ELSE 0 END), 0)
               FROM source_sales WHERE seq > ? AND seq <= ?""",
            (after, rows[-1][0]),
        ).fetchone()
        return SalesPage(rows, count, paid_cents)


def _open_state(directory: Path, *, create: bool = False):
    return open_private_sqlite(
        directory, database_name="de06.sqlite3", lock_name="de06.lock", create=create,
    )


def _schema_version(database: sqlite3.Connection) -> int:
    return database.execute("PRAGMA user_version").fetchone()[0]


def _require_schema(database: sqlite3.Connection) -> None:
    if _schema_version(database) != _SCHEMA_VERSION:
        raise SqlPilotError("Version de l’état DE-06 incompatible.")


def prepare(directory: Path, *, seed_demo: bool = True) -> None:
    """Crée le scénario une fois. La préparation est sans effet à la relance."""

    with _open_state(directory, create=True) as database, database:
        if _schema_version(database):
            _require_schema(database)
            return
        database.executescript(f"""
            BEGIN IMMEDIATE;
            CREATE TABLE source_sales ({_SALE_SCHEMA}) STRICT;
            CREATE TABLE loaded_sales ({_SALE_SCHEMA}) STRICT;
            CREATE TABLE batch_receipts (
                previous_cursor INTEGER NOT NULL CHECK (previous_cursor >= 0),
                cursor INTEGER PRIMARY KEY CHECK (cursor > previous_cursor),
                window_end INTEGER NOT NULL CHECK (window_end >= cursor),
                row_count INTEGER NOT NULL CHECK (row_count BETWEEN 1 AND {MAX_BATCH_SIZE}),
                paid_cents INTEGER NOT NULL CHECK (paid_cents >= 0)
            ) STRICT;
            PRAGMA user_version = {_SCHEMA_VERSION};
        """)
        if seed_demo:
            database.executemany("INSERT INTO source_sales VALUES (?, ?, ?, ?)", _INITIAL_SALES)


def append_late_sale(directory: Path) -> bool:
    """Ajoute la vente tardive du scénario. Retourne faux si elle existe déjà."""

    with _open_state(directory) as database, database:
        _require_schema(database)
        database.execute("BEGIN IMMEDIATE")
        latest = database.execute(
            f"SELECT {_SALE_COLUMNS} FROM source_sales ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        if latest == _LATE_SALE:
            return False
        if latest != _INITIAL_SALES[-1]:
            raise SqlPilotError("La source du scénario a changé.")
        database.execute("INSERT INTO source_sales VALUES (?, ?, ?, ?)", _LATE_SALE)
        return True


def _verify_batch(
    database: sqlite3.Connection, previous_cursor: int, page: SalesPage,
) -> None:
    target = database.execute(
        f"SELECT {_SALE_COLUMNS} FROM loaded_sales WHERE seq > ? ORDER BY seq LIMIT ?",
        (previous_cursor, len(page.rows) + 1),
    ).fetchall()
    count, paid_cents = database.execute(
        """SELECT COUNT(*), COALESCE(SUM(CASE WHEN status = 'PAID' THEN amount_cents ELSE 0 END), 0)
           FROM loaded_sales WHERE seq > ? AND seq <= ?""",
        (previous_cursor, page.rows[-1][0]),
    ).fetchone()
    expected_paid_cents = sum(amount for _, _, status, amount in page.rows if status == "PAID")
    expected = len(page.rows), expected_paid_cents
    if target != page.rows or (count, paid_cents) != expected or (page.row_count, page.paid_cents) != expected:
        raise SqlPilotError("Contrôle du lot en échec. Les lignes et le curseur sont annulés.")


def load_batch(
    directory: Path, batch_size: int = 2, *,
    source_factory: Callable[[sqlite3.Connection], SalesSource] = SqlSalesSource,
) -> BatchReceipt:
    """Charge et vérifie au plus un lot. Le reçu est le checkpoint durable."""

    if type(batch_size) is not int or not 1 <= batch_size <= MAX_BATCH_SIZE:
        raise ValueError(f"La taille du lot doit être un entier de 1 à {MAX_BATCH_SIZE}.")
    with _open_state(directory) as database, database:
        _require_schema(database)
        database.execute("BEGIN IMMEDIATE")
        last_receipt = database.execute(
            "SELECT cursor, window_end FROM batch_receipts ORDER BY cursor DESC LIMIT 1"
        ).fetchone()
        previous_cursor, window_end = last_receipt or (0, 0)
        source = source_factory(database)
        if previous_cursor == window_end:
            window_end = source.window_end()
        if window_end < previous_cursor:
            raise SqlPilotError("La borne de la source est inférieure au curseur validé.")
        if window_end == previous_cursor:
            return BatchReceipt(previous_cursor, previous_cursor, window_end, 0, 0)

        page = source.page(previous_cursor, window_end, batch_size)
        if not page.rows:
            raise SqlPilotError("La source ne contient plus les lignes attendues dans la fenêtre.")
        cursor = page.rows[-1][0]
        database.executemany("INSERT INTO loaded_sales VALUES (?, ?, ?, ?)", page.rows)
        _verify_batch(database, previous_cursor, page)
        database.execute(
            "INSERT INTO batch_receipts VALUES (?, ?, ?, ?, ?)",
            (previous_cursor, cursor, window_end, page.row_count, page.paid_cents),
        )
        return BatchReceipt(previous_cursor, cursor, window_end, page.row_count, page.paid_cents)
