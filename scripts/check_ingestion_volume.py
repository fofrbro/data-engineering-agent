"""Vérifie les volumes et la minimisation des données du pilote DE-06."""

import argparse
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from src.api_ingestion import ApiSalesSource, SimulatedSalesApi
from src.fabric.private_sqlite import PrivateSqliteError
from src.sql_ingestion import (
    BatchReceipt, MAX_BATCH_SIZE, SalesSource, SqlPilotError, SqlSalesSource, load_batch, prepare,
)


MAX_VOLUME = 100_003
_PRIVATE_MARKER = "DE06_PRIVATE_"
_SALE_COLUMNS = ("seq", "sale_date", "status", "amount_cents")


@dataclass(frozen=True)
class VolumeResult:
    row_count: int
    paid_cents: int
    batches: int
    api_requests: int
    largest_api_body: int


def _create_source(database: sqlite3.Connection, row_count: int) -> None:
    database.execute("""
        CREATE TABLE source_sales (
            seq INTEGER PRIMARY KEY, customer_ref TEXT NOT NULL, sale_date TEXT NOT NULL,
            customer_name TEXT NOT NULL, status TEXT NOT NULL, email TEXT NOT NULL,
            amount_cents INTEGER NOT NULL, notes TEXT NOT NULL
        ) STRICT
    """)
    with database:
        database.executemany("INSERT INTO source_sales VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
            (
                2 * index, f"{_PRIVATE_MARKER}REF_{index}", f"2026-01-{index % 28 + 1:02}",
                f"{_PRIVATE_MARKER}NAME_{index}", "CANCELLED" if index % 5 == 0 else "PAID",
                f"{_PRIVATE_MARKER}MAIL_{index}@example.invalid", 100 + index,
                f"{_PRIVATE_MARKER}NOTE_{index}",
            )
            for index in range(1, row_count + 1)
        ))
    database.execute("PRAGMA query_only = ON")


def _paid_total(row_count: int) -> int:
    cancelled = row_count // 5
    gross = 100 * row_count + row_count * (row_count + 1) // 2
    cancelled_total = 100 * cancelled + 5 * cancelled * (cancelled + 1) // 2
    return gross - cancelled_total


def _check_path(
    state: Path, source: SalesSource, raw: sqlite3.Connection, row_count: int, batches: int,
) -> None:
    prepare(state, seed_demo=False)
    end = 2 * row_count
    for offset in range(0, row_count, MAX_BATCH_SIZE):
        size = min(MAX_BATCH_SIZE, row_count - offset)
        paid_cents = _paid_total(offset + size) - _paid_total(offset)
        receipt = load_batch(state, MAX_BATCH_SIZE, source_factory=lambda _: source)
        if receipt != BatchReceipt(2 * offset, 2 * (offset + size), end, size, paid_cents):
            raise SqlPilotError("Reçu de volume ou total payé incohérent avec le lot attendu.")
    if load_batch(state, MAX_BATCH_SIZE, source_factory=lambda _: source) != BatchReceipt(end, end, end, 0, 0):
        raise SqlPilotError("La relance n’a pas conservé le curseur final.")

    with closing(sqlite3.connect(state / "de06.sqlite3")) as target:
        if target.execute("SELECT COUNT(*) FROM batch_receipts").fetchone()[0] != batches:
            raise SqlPilotError("Nombre de reçus de volume inattendu.")
        rows = target.execute("SELECT * FROM loaded_sales ORDER BY seq")
        if tuple(column[0] for column in rows.description) != _SALE_COLUMNS:
            raise SqlPilotError("Le schéma cible dépasse la projection autorisée.")
        if target.execute("SELECT COUNT(*) FROM loaded_sales").fetchone()[0] != row_count:
            raise SqlPilotError("Nombre de lignes en cible inattendu.")
        expected = raw.execute("SELECT seq, sale_date, status, amount_cents FROM source_sales ORDER BY seq")
        if any(actual != original for actual, original in zip(rows, expected, strict=True)):
            raise SqlPilotError("Les lignes cibles diffèrent de la projection source.")


def check_volume(row_count: int = MAX_VOLUME) -> VolumeResult:
    if type(row_count) is not int or not 1 <= row_count <= MAX_VOLUME:
        raise ValueError(f"Le volume doit être compris entre 1 et {MAX_VOLUME} lignes.")
    batches = (row_count + MAX_BATCH_SIZE - 1) // MAX_BATCH_SIZE
    with TemporaryDirectory(prefix="de06-volume-") as temporary:
        root = Path(temporary)
        with closing(sqlite3.connect(root / "source.sqlite3")) as raw:
            _create_source(raw, row_count)
            sql = SqlSalesSource(raw)
            _check_path(root / "sql", sql, raw, row_count, batches)

            api = SimulatedSalesApi(sql)
            requests = 0
            largest_body = 0

            def observed_get(resource: str, params: dict[str, int]) -> tuple[int, bytes]:
                nonlocal requests, largest_body
                status, body = api.get(resource, params)
                if _PRIVATE_MARKER.encode() in body:
                    raise SqlPilotError("Une valeur exclue apparaît dans la réponse API.")
                requests += 1
                largest_body = max(largest_body, len(body))
                return status, body

            _check_path(root / "api", ApiSalesSource(observed_get), raw, row_count, batches)
            if requests != batches + 2:
                raise SqlPilotError("Nombre de requêtes différent du nombre de pages et de lectures de borne.")
    return VolumeResult(row_count, _paid_total(row_count), batches, requests, largest_body)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=MAX_VOLUME, help=f"Nombre de lignes, maximum {MAX_VOLUME}")
    args = parser.parse_args(argv)
    try:
        result = check_volume(args.rows)
    except (OSError, PrivateSqliteError, SqlPilotError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Pilote arrêté · {error}\n")
    print(
        f"VALIDÉ · SQL et API · {result.row_count} lignes par cible · {result.batches} lots par cible "
        f"· ventes payées {result.paid_cents} centimes\n"
        f"API · {result.api_requests} requêtes · réponse maximale {result.largest_api_body} octets\n"
        "Projection vérifiée · relance sans nouveau lot"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
