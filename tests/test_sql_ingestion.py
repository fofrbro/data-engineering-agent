from contextlib import closing
import sqlite3
import subprocess
import sys

import pytest

from src.sql_ingestion import BatchReceipt, SqlPilotError, append_late_sale, load_batch, prepare


@pytest.fixture
def state(tmp_path):
    directory = tmp_path / "de06"
    prepare(directory)
    return directory


def test_window_is_frozen_until_finished_and_reopens_without_duplicates(state):
    assert load_batch(state) == BatchReceipt(0, 3, 6, 2, 1_000)
    assert append_late_sale(state)
    assert not append_late_sale(state)
    prepare(state)

    assert load_batch(state) == BatchReceipt(3, 6, 6, 2, 7_000)
    assert load_batch(state) == BatchReceipt(6, 9, 9, 1, 5_000)
    assert load_batch(state) == BatchReceipt(9, 9, 9, 0, 0)
    with closing(sqlite3.connect(state / "de06.sqlite3")) as database:
        assert database.execute("SELECT seq FROM loaded_sales ORDER BY seq").fetchall() == [
            (1,), (3,), (4,), (6,), (9,),
        ]
        assert database.execute("SELECT COUNT(*) FROM batch_receipts").fetchone() == (3,)


@pytest.mark.parametrize("mutation", [
    "DELETE FROM loaded_sales WHERE seq = NEW.seq;",
    "UPDATE loaded_sales SET amount_cents = amount_cents + 1 WHERE seq = NEW.seq;",
    "UPDATE loaded_sales SET sale_date = '2026-01-01' WHERE seq = NEW.seq;",
])
def test_target_divergence_rolls_back_entire_batch(state, mutation):
    assert load_batch(state) == BatchReceipt(0, 3, 6, 2, 1_000)
    with closing(sqlite3.connect(state / "de06.sqlite3")) as database:
        database.execute(f"""
            CREATE TRIGGER change_target AFTER INSERT ON loaded_sales
            WHEN NEW.seq = 6 BEGIN {mutation} END
        """)
        with pytest.raises(SqlPilotError, match="Contrôle du lot en échec"):
            load_batch(state)
        assert database.execute("SELECT MAX(seq) FROM loaded_sales").fetchone() == (3,)
        assert database.execute("SELECT MAX(cursor) FROM batch_receipts").fetchone() == (3,)
        database.execute("DROP TRIGGER change_target")

    assert load_batch(state) == BatchReceipt(3, 6, 6, 2, 7_000)


def test_process_exit_before_commit_rolls_back_rows_and_receipt(state):
    assert load_batch(state) == BatchReceipt(0, 3, 6, 2, 1_000)
    result = subprocess.run(
        [sys.executable, "-c", """
from contextlib import contextmanager
import os
from pathlib import Path
import sys

from src import sql_ingestion

open_state = sql_ingestion._open_state

@contextmanager
def interrupted_state(directory):
    with open_state(directory) as database:
        def exit_before_commit(statement):
            if statement == 'COMMIT':
                os._exit(17)
        database.set_trace_callback(exit_before_commit)
        yield database

sql_ingestion._open_state = interrupted_state
sql_ingestion.load_batch(Path(sys.argv[1]))
""", str(state)],
        check=False, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 17, result.stderr

    assert load_batch(state) == BatchReceipt(3, 6, 6, 2, 7_000)
    assert load_batch(state) == BatchReceipt(6, 6, 6, 0, 0)


def test_batch_ceiling_and_exact_total(state):
    assert load_batch(state, 1_000) == BatchReceipt(0, 6, 6, 4, 8_000)
    with closing(sqlite3.connect(state / "de06.sqlite3")) as database, database:
        database.executemany(
            "INSERT INTO source_sales VALUES (?, '2026-01-03', 'PAID', 1000000000)",
            ((seq,) for seq in range(10, 1_011)),
        )
    assert load_batch(state, 1_000) == BatchReceipt(6, 1_009, 1_010, 1_000, 10**12)
    assert load_batch(state, 1_000) == BatchReceipt(1_009, 1_010, 1_010, 1, 10**9)


@pytest.mark.parametrize("size", [0, 1_001, True, 1.5])
def test_rejects_invalid_batch_size(state, size):
    with pytest.raises(ValueError, match="taille du lot"):
        load_batch(state, size)
