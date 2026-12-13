from contextlib import closing
import sqlite3

import pytest

from scripts.run_eventstream_pilot import PilotError, _query, submit_once
from src.fabric.private_sqlite import PrivateSqliteError


_FAKE_CONNECTION = (
    "Endpoint=sb://eventstream-test.servicebus.windows.net/;"
    "SharedAccessKeyName=fictive;SharedAccessKey=fiction==;EntityPath=es_pilote"
)


def test_preview_is_separate_from_eight_deliveries(tmp_path):
    state = tmp_path / "de07"
    calls = []

    def submit(phase):
        return submit_once(state, phase, read_connection=lambda: _FAKE_CONNECTION,
                           prepare_sender=lambda _: calls.append)

    preview = submit("preview")
    batch = submit("send")
    assert len(calls) == 2
    assert len(calls[0]) == 1 and calls[0][0]["event_id"] == "schema-preview"
    assert len(calls[1]) == 8 and len({row["event_id"] for row in calls[1]}) == 6
    assert {row["batch_id"] for row in calls[1]} == {batch}
    assert calls[0][0].keys() == calls[1][0].keys()
    query = _query(state)
    assert f'where batch_id == "{batch}"' in query
    assert preview not in query and _FAKE_CONNECTION not in query
    assert b"fiction==" not in (state / "eventstream.sqlite3").read_bytes()


def test_uncertain_attempt_cannot_be_resent(tmp_path, capsys):
    state = tmp_path / "de07"
    calls = []

    def uncertain(records):
        calls.append(records)
        raise TimeoutError(_FAKE_CONNECTION)

    with pytest.raises(PilotError, match="SUBMISSION_UNKNOWN") as stopped:
        submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION,
                    prepare_sender=lambda _: uncertain)
    assert _FAKE_CONNECTION not in str(stopped.value) + capsys.readouterr().out
    with pytest.raises(PilotError, match="déjà enregistrée"):
        submit_once(state, "preview", read_connection=pytest.fail)
    assert len(calls) == 1
    with closing(sqlite3.connect(state / "eventstream.sqlite3")) as database:
        assert database.execute("SELECT status FROM attempts").fetchall() == [("SUBMISSION_UNKNOWN",)]


def test_parallel_attempt_is_blocked_by_local_lock(tmp_path):
    state = tmp_path / "de07"

    def send(records):
        with pytest.raises(PrivateSqliteError, match="verrou"):
            submit_once(state, "preview", read_connection=pytest.fail)

    submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION, prepare_sender=lambda _: send)


def test_bad_endpoint_is_refused_before_reserving_attempt(tmp_path):
    state = tmp_path / "de07"
    with pytest.raises(PilotError, match="format inattendu"):
        submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION.replace("windows.net", "example.invalid"),
                    prepare_sender=pytest.fail)
    sent = []
    submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION,
                prepare_sender=lambda _: sent.append)
    assert len(sent) == 1
