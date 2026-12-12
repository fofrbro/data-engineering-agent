import json
import socket
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from uuid import UUID

import pytest

from scripts import run_fabric_notebook_pilot as pilot
from scripts.run_fabric_notebook_pilot import fabric_token
from src.fabric.fabric_jobs_http import FabricResponse, FabricTransportError
from src.fabric.notebook_journal import open_notebook_journal
from src.fabric.notebook_simulation import NotebookTarget
from src.fabric.simulation import FabricScope


JOB_ID = "fa26cc11-ade9-4444-8111-c23142dda7bd"
RUN_ID = "de04-pilote"
TEST_ACCOUNT = "fabric-operator@example.invalid"
TEST_TOKEN = "jeton.fabric.synthetique"


@pytest.fixture(autouse=True)
def forbid_external_io(monkeypatch):
    def unexpected_io(*args, **kwargs):
        pytest.fail("Aucun appel réseau, processus externe ni saisie réelle n'est autorisé.")

    monkeypatch.setattr(socket.socket, "connect", unexpected_io)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_io)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_io)
    monkeypatch.setattr(subprocess, "Popen", unexpected_io)
    monkeypatch.setattr("builtins.input", unexpected_io)
    monkeypatch.setattr(pilot, "fabric_token", unexpected_io)
    monkeypatch.setattr(pilot, "CurlFabricJobTransport", unexpected_io)


@pytest.fixture
def options(tmp_path):
    return [
        "--state-dir", str(tmp_path / "pilot"),
        "--tenant-id", "7d6a467c-72a1-4de6-b4fb-2b64aa937a3b",
        "--workspace-id", "12345678-1234-4234-8234-123456789abc",
        "--lakehouse-id", "87654321-4321-4321-8321-cba987654321",
        "--notebook-id", "5e8ce349-bc89-4512-9aa4-c340b883129c",
    ]


def job_root(options):
    workspace_id = options[options.index("--workspace-id") + 1]
    notebook_id = options[options.index("--notebook-id") + 1]
    return f"https://api.fabric.microsoft.com/v1/workspaces/{workspace_id}/items/{notebook_id}/jobs"


def journal_history(options):
    def value(flag):
        return options[options.index(flag) + 1]

    scope = FabricScope(value("--tenant-id"), value("--workspace-id"), value("--lakehouse-id"), "de04-pilote")
    target = NotebookTarget(scope, value("--notebook-id"))
    with open_notebook_journal(Path(value("--state-dir")), allowed_target=target) as journal:
        return journal.history(target, RUN_ID)


class FakeTransport:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.operations = []

    def request(self, method, url, *, timeout_seconds):
        self.operations.append((method, url))
        value = next(self.responses)
        if isinstance(value, Exception):
            raise value
        return value


def mock_identity(monkeypatch, options, *transports):
    remaining = iter(transports)
    credentials = []

    def get_token(account, tenant, deadline):
        assert account == TEST_ACCOUNT
        assert str(tenant) == options[options.index("--tenant-id") + 1]
        credentials.append((account, str(tenant)))
        return TEST_TOKEN

    def make_transport(token):
        assert token == TEST_TOKEN
        return next(remaining)

    monkeypatch.setattr("builtins.input", lambda prompt: TEST_ACCOUNT)
    monkeypatch.setattr(pilot, "fabric_token", get_token)
    monkeypatch.setattr(pilot, "CurlFabricJobTransport", make_transport)
    return credentials


def test_pilot_prepares_local_state_without_accessing_credentials(options, capsys):
    assert pilot.main(options) == 0
    assert journal_history(options) == ()
    assert pilot.main(options) == 0
    assert TEST_TOKEN not in capsys.readouterr().out


@pytest.mark.parametrize("mode", ["--submit", "--observe"])
def test_pilot_requires_prepared_state_before_authentication(options, mode):
    assert pilot.main([*options, mode]) != 0


def test_pilot_rejects_multiple_requested_modes(options):
    with pytest.raises(SystemExit) as exc:
        pilot.main([*options, "--submit", "--observe"])

    assert exc.value.code == 2


def test_pilot_requests_a_token_for_fabric(monkeypatch):
    tenant = UUID("7d6a467c-72a1-4de6-b4fb-2b64aa937a3b")

    def get_token(account, tenant_id, deadline, *, resource):
        assert (account, tenant_id, deadline) == (TEST_ACCOUNT, tenant, 123)
        assert resource == "https://api.fabric.microsoft.com"
        return TEST_TOKEN

    monkeypatch.setattr(pilot, "azure_token", get_token)
    assert fabric_token(TEST_ACCOUNT, tenant, 123) == TEST_TOKEN


@pytest.mark.parametrize("job_ids", [(None,), ("incorrect",), (JOB_ID, JOB_ID)])
def test_pilot_refuses_invalid_job_links_before_authentication(options, job_ids):
    assert pilot.main(options) == 0
    database = Path(options[options.index("--state-dir") + 1]) / "notebook.sqlite3"
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.executemany(
            "INSERT INTO events (run_id, stage, job_id) VALUES (?, 'JOB_LINKED', ?)",
            [(RUN_ID, job_id) for job_id in job_ids],
        )

    assert pilot.main([*options, "--observe"]) == 1


def test_pilot_cannot_use_prepared_state_with_a_different_notebook(options):
    assert pilot.main(options) == 0
    modified = options.copy()
    modified[modified.index("--notebook-id") + 1] = "5e8ce349-bc89-4512-9aa4-c340b883129d"

    assert pilot.main([*modified, "--submit"]) != 0
    assert journal_history(options) == ()


def test_pilot_submits_once_and_observes_using_the_reopened_journal(options, monkeypatch, capsys):
    assert pilot.main(options) == 0
    root = job_root(options)
    observe_url = f"{root}/instances/{JOB_ID}"
    notebook_id = options[options.index("--notebook-id") + 1]
    submit_transport = FakeTransport(FabricResponse(202, {"location": observe_url, "retry-after": "0"}, b""))
    completed = {"id": JOB_ID, "itemId": notebook_id, "jobType": "RunNotebook", "status": "Completed"}
    observe_transport = FakeTransport(FabricResponse(200, {}, json.dumps(completed).encode()))
    credentials = mock_identity(monkeypatch, options, submit_transport, observe_transport)

    assert pilot.main([*options, "--submit"]) == 0
    assert submit_transport.operations == [("POST", f"{root}/RunNotebook/instances")]
    assert any(event.stage == "JOB_LINKED" and event.job_id == JOB_ID for event in journal_history(options))
    assert len(credentials) == 1
    assert pilot.main([*options, "--submit"]) != 0
    assert len(credentials) == 1
    assert pilot.main([*options, "--observe"]) == 0
    assert observe_transport.operations == [("GET", observe_url)]
    assert len(credentials) == 2
    assert journal_history(options)[-1].stage == "SUCCEEDED"
    assert pilot.main([*options, "--submit"]) != 0
    assert len(credentials) == 2

    captured = capsys.readouterr()
    assert "SUCCEEDED" in captured.out
    assert "POST 1 · GET 0" in captured.out
    assert "POST 0 · GET 1" in captured.out
    assert TEST_TOKEN not in captured.out + captured.err
    assert JOB_ID not in captured.out + captured.err
    assert TEST_ACCOUNT not in captured.out + captured.err


@pytest.mark.parametrize("outcome", [FabricTransportError("réponse perdue"), FabricResponse(411, {}, b"")])
def test_pilot_refuses_additional_requests_after_unconfirmed_submission(options, monkeypatch, capsys, outcome):
    assert pilot.main(options) == 0
    transport = FakeTransport(outcome)
    credentials = mock_identity(monkeypatch, options, transport)

    assert pilot.main([*options, "--submit"]) == 1
    assert transport.operations == [("POST", f"{job_root(options)}/RunNotebook/instances")]
    assert len(credentials) == 1
    assert pilot.main([*options, "--submit"]) != 0
    assert pilot.main([*options, "--observe"]) == 1

    assert len(credentials) == 1
    assert transport.operations == [("POST", f"{job_root(options)}/RunNotebook/instances")]
    captured = capsys.readouterr()
    if isinstance(outcome, FabricResponse):
        assert "Soumission HTTP · 411" in captured.out
    assert TEST_TOKEN not in captured.out + captured.err
    assert any(event.stage == "SUBMISSION_UNKNOWN" for event in journal_history(options))
