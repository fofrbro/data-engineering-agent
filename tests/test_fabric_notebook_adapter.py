import json
import socket
import sqlite3
import subprocess
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from src.fabric.fabric_jobs_http import CurlFabricJobTransport, FabricResponse, FabricTransportError
from src.fabric.notebook_fabric import FabricNotebookRunner
from src.fabric.notebook_journal import open_notebook_journal
from src.fabric.notebook_orchestration import NotebookProtocolError, PollPolicy, run_notebook
from src.fabric.notebook_simulation import NotebookSubmissionUnknown, NotebookTarget
from src.fabric.retry import TransientReadError
from src.fabric.simulation import FabricScope, RunEvent


ORIGIN = "https://api.fabric.microsoft.com"
RUN_ID = "run-1"
JOB_ID = "fa26cc11-ade9-4444-8111-c23142dda7bd"


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def unexpected_network(*args, **kwargs):
        pytest.fail("L'adaptateur doit utiliser le transport simulé.")

    monkeypatch.setattr(socket.socket, "connect", unexpected_network)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_network)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_network)


@pytest.fixture
def target():
    scope = FabricScope(
        "7d6a467c-72a1-4de6-b4fb-2b64aa937a3b",
        "12345678-1234-4234-8234-123456789abc",
        "87654321-4321-4321-8321-cba987654321",
        "ventes",
    )
    return NotebookTarget(scope, "5e8ce349-bc89-4512-9aa4-c340b883129c")


def job_prefix(target):
    return f"{ORIGIN}/v1/workspaces/{target.scope.workspace}/items/{target.notebook_id}/jobs"


def submit_url(target):
    return f"{job_prefix(target)}/RunNotebook/instances"


def observe_url(target):
    return f"{job_prefix(target)}/instances/{JOB_ID}"


def response(status, headers=None, document=None):
    return FabricResponse(status, headers or {}, b"" if document is None else json.dumps(document).encode())


def job_document(target, **changes):
    return {
        "id": JOB_ID,
        "itemId": target.notebook_id,
        "jobType": "RunNotebook",
        "status": "Completed",
        **changes,
    }


class FakeTransport:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        value = next(self.responses)
        if isinstance(value, Exception):
            raise value
        return value

    def operations(self):
        return [(method, url) for method, url, _ in self.calls]


def make_runner(target, transport, **kwargs):
    return FabricNotebookRunner(
        allowed_target=target, allowed_run_id=RUN_ID, transport=transport, **kwargs,
    )


@pytest.mark.parametrize("operation", ["submit", "find", "observe"])
def test_adapter_rejects_wrong_target_before_transport(target, operation):
    transport = FakeTransport()
    runner = make_runner(target, transport, submit_approved=True)
    neighbor = replace(target, notebook_id="5e8ce349-bc89-4512-9aa4-c340b883129d")
    key = JOB_ID if operation == "observe" else RUN_ID

    with pytest.raises(PermissionError):
        getattr(runner, operation)(neighbor, key)

    assert transport.calls == []


def test_adapter_rejects_missing_approval_and_wrong_run_before_transport(target):
    transport = FakeTransport()
    default_runner = make_runner(target, transport)
    approved_runner = make_runner(target, transport, submit_approved=True)

    with pytest.raises(PermissionError):
        default_runner.submit(target, RUN_ID)
    with pytest.raises(PermissionError):
        approved_runner.submit(target, "different-run")
    with pytest.raises(PermissionError):
        approved_runner.find(target, "different-run")

    assert transport.calls == []


@pytest.mark.parametrize(
    "alter_location",
    [
        lambda url, target: url.replace(ORIGIN, "https://other.invalid"),
        lambda url, target: url.replace(target.notebook_id, target.scope.lakehouse),
        lambda url, target: url.replace(target.scope.workspace, target.scope.lakehouse),
        lambda url, target: url + "?extra=1",
        lambda url, target: url.replace("https://", "http://"),
        lambda url, target: url.replace("https://", "https://someone@"),
    ],
)
def test_adapter_rejects_unexpected_location_without_following_it(target, alter_location):
    untrusted = alter_location(observe_url(target), target)
    transport = FakeTransport(response(202, {"location": untrusted, "retry-after": "5"}))
    runner = make_runner(target, transport, submit_approved=True)

    with pytest.raises(NotebookSubmissionUnknown):
        runner.submit(target, RUN_ID)

    assert transport.operations() == [("POST", submit_url(target))]


@pytest.mark.parametrize("headers", [{}, {"retry-after": "not-seconds"}, {"retry-after": "-1"}])
def test_submission_with_invalid_or_absent_retry_after_is_uncertain(target, headers):
    transport = FakeTransport(response(202, {"location": observe_url(target), **headers}))
    runner = make_runner(target, transport, submit_approved=True)

    with pytest.raises(NotebookSubmissionUnknown):
        runner.submit(target, RUN_ID)

    assert transport.operations() == [("POST", submit_url(target))]


@pytest.mark.parametrize("status", [401, 403])
def test_explicit_submit_refusal_is_permanent(target, status):
    transport = FakeTransport(response(status))
    runner = make_runner(target, transport, submit_approved=True)

    with pytest.raises(PermissionError):
        runner.submit(target, RUN_ID)

    assert transport.operations() == [("POST", submit_url(target))]


def test_post_throttle_is_never_retried_by_adapter(target):
    transport = FakeTransport(response(429, {"retry-after": "15"}))
    runner = make_runner(target, transport, submit_approved=True)

    with pytest.raises(NotebookSubmissionUnknown):
        runner.submit(target, RUN_ID)

    assert transport.operations() == [("POST", submit_url(target))]


def test_observation_throttle_preserves_retry_after(target):
    transport = FakeTransport(response(429, {"retry-after": "15"}))
    runner = make_runner(target, transport)

    with pytest.raises(TransientReadError) as error:
        runner.observe(target, JOB_ID)

    assert error.value.retry_after_seconds == 15
    assert transport.operations() == [("GET", observe_url(target))]


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "fa26cc11-ade9-4444-8111-c23142dda7be"},
        {"itemId": "5e8ce349-bc89-4512-9aa4-c340b883129d"},
        {"jobType": "Refresh"},
        {"status": "UnknownStatus"},
        {"status": None},
    ],
)
def test_observation_rejects_mismatched_correlation_or_invalid_status(target, changes):
    transport = FakeTransport(response(200, document=job_document(target, **changes)))
    runner = make_runner(target, transport)

    with pytest.raises(NotebookProtocolError):
        runner.observe(target, JOB_ID)

    assert transport.operations() == [("GET", observe_url(target))]


def test_observation_distinguishes_deduplication_from_success(target):
    transport = FakeTransport(response(200, document=job_document(target, status="Deduped")))
    runner = make_runner(target, transport)

    job = runner.observe(target, JOB_ID)

    assert job.target == target
    assert job.run_id == RUN_ID
    assert job.job_id == JOB_ID
    assert job.status == "DEDUPED"


def test_unconfirmed_submission_survives_reopen_without_second_post(tmp_path, target):
    directory = tmp_path / "journal"
    first_transport = FakeTransport(FabricTransportError("réponse perdue"))
    first_runner = make_runner(target, first_transport, submit_approved=True)
    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        first = run_notebook(first_runner, journal, target, RUN_ID, approved=True)
        assert first.status == "SUBMISSION_UNKNOWN"
        assert first.job_id is None

    reopened_transport = FakeTransport()
    reopened_runner = make_runner(target, reopened_transport, submit_approved=True)
    with open_notebook_journal(directory, allowed_target=target) as journal:
        later = run_notebook(reopened_runner, journal, target, RUN_ID, approved=True)

    assert later.status == "SUBMISSION_UNKNOWN"
    assert later.job_id is None
    assert first_transport.operations() == [("POST", submit_url(target))]
    assert reopened_transport.calls == []


def test_retry_after_survives_reopen_and_blocks_early_observation(tmp_path, target):
    directory = tmp_path / "journal"
    epoch = 1_800_000_000.0
    policy = PollPolicy(max_observations=1, timeout_seconds=30)
    def unexpected_sleep(seconds):
        pytest.fail("Le délai restant dépasse la fenêtre de suivi.")

    window = {"clock": lambda: 0.0, "wall_clock": lambda: epoch, "policy": policy, "sleep": unexpected_sleep}
    initial_transport = FakeTransport(response(202, {"location": observe_url(target), "retry-after": "60"}))
    initial_runner = make_runner(target, initial_transport, submit_approved=True, wall_clock=lambda: epoch)

    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        first = run_notebook(initial_runner, journal, target, RUN_ID, approved=True, **window)

    assert first.status == "PENDING"
    assert first.job_id == JOB_ID
    assert initial_transport.operations() == [("POST", submit_url(target))]

    epoch += 10
    early_transport = FakeTransport()
    early_runner = make_runner(target, early_transport, wall_clock=lambda: epoch)
    with open_notebook_journal(directory, allowed_target=target) as journal:
        early = run_notebook(early_runner, journal, target, RUN_ID, approved=True, **window)
    assert early.status == "PENDING"
    assert early.job_id == JOB_ID
    assert early_transport.calls == []

    epoch += 50
    final_transport = FakeTransport(response(200, document=job_document(target)))
    final_runner = make_runner(target, final_transport, wall_clock=lambda: epoch)
    with open_notebook_journal(directory, allowed_target=target) as journal:
        final = run_notebook(final_runner, journal, target, RUN_ID, approved=True, **window)

    assert final.status == "SUCCEEDED"
    assert final.job_id == JOB_ID
    assert final_transport.operations() == [("GET", observe_url(target))]


def test_v1_journal_migration_preserves_notebook_job(tmp_path, target):
    directory = tmp_path / "journal"
    original_events = (RunEvent(RUN_ID, "SUBMISSION_STARTED"), RunEvent(RUN_ID, "JOB_LINKED", JOB_ID))
    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        for event in original_events:
            journal.record(target, event)
    with closing(sqlite3.connect(directory / "notebook.sqlite3")) as connection, connection:
        connection.execute("ALTER TABLE events DROP COLUMN poll_not_before")
        connection.execute("PRAGMA user_version = 1")

    transport = FakeTransport(response(200, document=job_document(target)))
    runner = make_runner(target, transport, submit_approved=True)
    with open_notebook_journal(directory, allowed_target=target) as journal:
        assert journal.history(target, RUN_ID) == original_events
        outcome = run_notebook(runner, journal, target, RUN_ID, approved=True)
        assert journal.history(target, RUN_ID)[-1] == RunEvent(RUN_ID, "SUCCEEDED", JOB_ID)

    assert outcome.status == "SUCCEEDED"
    assert outcome.job_id == JOB_ID
    assert transport.operations() == [("GET", observe_url(target))]
    with closing(sqlite3.connect(directory / "notebook.sqlite3")) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (2,)


@pytest.mark.parametrize("method", ["POST", "GET"])
def test_http_transport_sends_empty_requests_with_bounded_io_and_stdin_token(target, monkeypatch, method):
    token = "jeton.fabric.synthetique"
    commands = []
    url = submit_url(target) if method == "POST" else observe_url(target)

    def fake_curl(argv, **kwargs):
        commands.append(argv)
        if argv == ["curl", "--disable", "--version"]:
            return subprocess.CompletedProcess(argv, 0, stdout=b"curl 8.4.0")

        def argument(option):
            return argv[argv.index(option) + 1]

        assert argument("--url") == url
        assert argument("--request") == method
        assert argument("--proto") == "=https"
        assert argument("--retry") == "0"
        assert argument("--max-redirs") == "0"
        assert float(argument("--max-time")) == kwargs["timeout"] == 2.0
        assert int(argument("--max-filesize")) == 64 * 1024
        if method == "POST":
            assert argument("--header") == "Content-Length: 0"
            assert argv.count("--header") == 1
        else:
            assert "--header" not in argv
        assert "--data-binary" not in argv
        assert "--location" not in argv
        assert all(token not in item for item in argv)
        assert kwargs["input"] == f'header = "Authorization: Bearer {token}"\n'.encode()
        response_headers = Path(argument("--dump-header"))
        if method == "POST":
            response_headers.write_text(f"HTTP/1.1 202 Accepted\nLocation: {observe_url(target)}\nRetry-After: 60\n")
            return subprocess.CompletedProcess(argv, 0, stdout=b"202")
        response_headers.write_text("HTTP/1.1 200 OK\n")
        return subprocess.CompletedProcess(argv, 0, stdout=b"200")

    monkeypatch.setattr(subprocess, "run", fake_curl)
    transport = CurlFabricJobTransport(token)
    with pytest.raises(ValueError):
        transport.request("GET", observe_url(target).replace(ORIGIN, "https://other.invalid"), timeout_seconds=2)
    result = transport.request(method, url, timeout_seconds=2)

    assert len(commands) == 2
    if method == "POST":
        assert result == FabricResponse(202, {"location": observe_url(target), "retry-after": "60"}, b"")
    else:
        assert result == FabricResponse(200, {}, b"")
