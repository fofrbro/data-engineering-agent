from contextlib import closing, contextmanager
from importlib.metadata import PackageNotFoundError
import sqlite3

import pytest

from scripts.run_eventstream_pilot import PilotError, _query, main, probe_connection, submit_once
from src.fabric.private_sqlite import PrivateSqliteError


_FAKE_CONNECTION = (
    "Endpoint=sb://eventstream-test.servicebus.windows.net/;"
    "SharedAccessKeyName=fictive;SharedAccessKey=fiction==;EntityPath=es_pilote"
)


def _sender(send):
    @contextmanager
    def prepare(connection, records, transport):
        yield lambda: send(records)

    return prepare


def test_preview_is_separate_from_eight_deliveries(tmp_path):
    state = tmp_path / "de07"
    calls = []

    def submit(phase):
        return submit_once(state, phase, read_connection=lambda: _FAKE_CONNECTION,
                           prepare_sender=_sender(calls.append))

    preview = submit("preview")
    batch = submit("send")
    assert len(calls) == 2
    assert len(calls[0]) == 1 and calls[0][0]["event_id"] == "schema-preview"
    assert len(calls[1]) == 8 and len({row["event_id"] for row in calls[1]}) == 6
    assert {row["batch_id"] for row in calls[1]} == {batch}
    assert calls[0][0].keys() == calls[1][0].keys()
    query = _query(state)
    assert f'where tostring(batch_id) == "{batch}"' in query
    for column in ("delivery_index", "seq", "amount_cents"):
        assert query.count(f"{column} = tostring({column})") == 2
    for column in ("sale_date", "event_time", "received_at"):
        assert f"{column} = todatetime({column})" in query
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
                    prepare_sender=_sender(uncertain))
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

    submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION, prepare_sender=_sender(send))


def test_bad_endpoint_is_refused_before_reserving_attempt(tmp_path):
    state = tmp_path / "de07"
    with pytest.raises(PilotError, match="format inattendu"):
        submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION.replace("windows.net", "example.invalid"),
                    prepare_sender=pytest.fail)
    sent = []
    submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION,
                prepare_sender=_sender(sent.append))
    assert len(sent) == 1


def test_preparation_failure_leaves_no_submission_to_reconcile(tmp_path):
    state = tmp_path / "de07"

    def refuse(connection, records, transport):
        raise PilotError("Préparation arrêtée avant envoi · TIMEOUT.")

    with pytest.raises(PilotError, match="avant envoi"):
        submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION, prepare_sender=refuse)
    with closing(sqlite3.connect(state / "eventstream.sqlite3")) as database:
        assert database.execute("SELECT status FROM attempts").fetchall() == []

    def send(records):
        with closing(sqlite3.connect(state / "eventstream.sqlite3")) as database:
            assert database.execute("SELECT status FROM attempts").fetchall() == [("SUBMISSION_UNKNOWN",)]

    submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION, prepare_sender=_sender(send))


def test_probe_opens_an_empty_batch_without_sending():
    calls = []

    @contextmanager
    def prepare(connection, records, transport):
        calls.append((records, transport))
        yield pytest.fail
        calls.append("closed")

    probe_connection("amqp", read_connection=lambda: _FAKE_CONNECTION, prepare_sender=prepare)
    assert calls == [([], "amqp"), "closed"]


def test_missing_websocket_dependency_is_reported_before_preparation(tmp_path, monkeypatch):
    state = tmp_path / "de07"

    def missing(package):
        assert package == "websocket-client"
        raise PackageNotFoundError(package)

    monkeypatch.setattr("scripts.run_eventstream_pilot.version", missing)
    with pytest.raises(PilotError, match="DEPENDENCY_MISSING.*websocket-client"):
        probe_connection("websocket", read_connection=lambda: _FAKE_CONNECTION)
    with pytest.raises(PilotError, match="DEPENDENCY_MISSING.*websocket-client"):
        submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION)
    with closing(sqlite3.connect(state / "eventstream.sqlite3")) as database:
        assert database.execute("SELECT status FROM attempts").fetchall() == []


def test_alert_query_reads_only_the_sent_batch(tmp_path, capsys, monkeypatch):
    state = tmp_path / "de07"
    preview = submit_once(state, "preview", read_connection=lambda: _FAKE_CONNECTION,
                          prepare_sender=_sender(lambda _: None))
    batch = submit_once(state, "send", read_connection=lambda: _FAKE_CONNECTION,
                        prepare_sender=_sender(lambda _: None))
    capsys.readouterr()
    original_state = (state / "eventstream.sqlite3").read_bytes()
    monkeypatch.setattr("scripts.run_eventstream_pilot.submit_once", pytest.fail)

    assert main(["--state-dir", str(state), "alert-query"]) == 0

    query = capsys.readouterr().out
    assert f'where tostring(batch_id) == "{batch}"' in query
    assert "datetime(2026-01-03T10:12:00Z)" in query
    assert "and paid_cents >= paid_threshold_cents" in query
    assert "| where alert" not in query and "datatable(" not in query and preview not in query
    assert (state / "eventstream.sqlite3").read_bytes() == original_state
