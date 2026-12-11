import hashlib
import socket

import pytest

from src.fabric.retry import RetryPolicy, TransientReadError, retry_read
from src.fabric.simulation import (
    FabricScope,
    LocalArtifactStore,
    LocalJobRunner,
    LocalRunLedger,
    RunEvent,
    simulate_read,
)


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def unexpected_network(*args, **kwargs):
        pytest.fail("La simulation ne doit ouvrir aucune connexion réseau.")

    monkeypatch.setattr(socket.socket, "connect", unexpected_network)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_network)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_network)


@pytest.fixture
def scope():
    return FabricScope("tenant-test", "workspace-test", "lakehouse-test", "ventes")


def test_simulation_reads_and_attests_local_artifact(scope):
    payload = b"exemple synthetique"
    store = LocalArtifactStore({scope: {"ventes.parquet": payload}}, allowed_scope=scope)

    assert simulate_read(store, scope, "ventes.parquet") == payload
    (artifact,) = store.list(scope)
    assert artifact == store.stat(scope, "ventes.parquet")
    assert artifact.name == "ventes.parquet"
    assert artifact.size_bytes == len(payload)
    assert artifact.sha256 == hashlib.sha256(payload).hexdigest()


def test_simulation_denies_access_to_neighbor_dataset(scope, monkeypatch):
    neighbor = FabricScope("tenant-test", "workspace-test", "lakehouse-test", "achats")
    store = LocalArtifactStore(
        {scope: {"ventes.parquet": b"ventes"}, neighbor: {"achats.parquet": b"achats"}},
        allowed_scope=scope,
    )

    with pytest.raises(PermissionError):
        store.list(neighbor)

    def unexpected_access(*args, **kwargs):
        pytest.fail("L'autorisation doit être vérifiée avant tout accès à l'artefact.")

    monkeypatch.setattr(store, "stat", unexpected_access)
    monkeypatch.setattr(store, "read", unexpected_access)
    with pytest.raises(PermissionError):
        simulate_read(store, neighbor, "achats.parquet")


@pytest.mark.parametrize("name", ["../ventes.parquet", "/ventes.parquet", r"..\ventes.parquet"])
def test_simulation_rejects_artifact_path_outside_scope(scope, name):
    store = LocalArtifactStore({scope: {}}, allowed_scope=scope)

    with pytest.raises(ValueError):
        simulate_read(store, scope, name)


def test_simulation_reports_missing_artifact(scope):
    store = LocalArtifactStore({scope: {}}, allowed_scope=scope)

    with pytest.raises(FileNotFoundError):
        simulate_read(store, scope, "absent.parquet")


def test_simulation_rejects_modified_artifact_with_unchanged_size(scope, monkeypatch):
    store = LocalArtifactStore({scope: {"ventes.parquet": b"original"}}, allowed_scope=scope)
    monkeypatch.setattr(store, "read", lambda *args: b"modifie!")

    with pytest.raises(ValueError):
        simulate_read(store, scope, "ventes.parquet")


def test_simulation_refuses_oversized_artifact_before_reading(scope, monkeypatch):
    store = LocalArtifactStore({scope: {"ventes.parquet": b"1234"}}, allowed_scope=scope)

    def unexpected_read(*args, **kwargs):
        pytest.fail("L'artefact dépasse la limite de lecture.")

    monkeypatch.setattr(store, "read", unexpected_read)

    with pytest.raises(ValueError):
        simulate_read(store, scope, "ventes.parquet", max_bytes=3)


def test_simulated_jobs_and_ledger_keep_correlation_within_scope(scope):
    neighbor = FabricScope("tenant-test", "workspace-test", "lakehouse-test", "achats")
    runner = LocalJobRunner(allowed_scope=scope)
    ledger = LocalRunLedger(allowed_scope=scope)

    submitted = runner.submit(scope, "run-1")
    assert submitted.status == "SUBMITTED"
    assert runner.submit(scope, "run-1") == submitted
    assert runner.submit(scope, "run-2").job_id != submitted.job_id
    assert runner.observe(scope, submitted.job_id) == submitted

    event = RunEvent("run-1", submitted.status, submitted.job_id)
    ledger.record(scope, event)
    with pytest.raises(PermissionError):
        runner.cancel(neighbor, submitted.job_id)
    with pytest.raises(PermissionError):
        ledger.history(neighbor, "run-1")
    with pytest.raises(PermissionError):
        ledger.record(neighbor, event)

    cancelled = runner.cancel(scope, submitted.job_id)
    cancellation = RunEvent("run-1", cancelled.status, cancelled.job_id)
    ledger.record(scope, cancellation)
    assert cancelled.status == "CANCELLED"
    assert runner.observe(scope, submitted.job_id) == cancelled
    assert runner.submit(scope, "run-1") == cancelled
    assert ledger.history(scope, "run-1") == (event, cancellation)
    assert ledger.history(scope, "run-2") == ()


class FakeTime:
    def __init__(self):
        self.now = 0.0
        self.delays = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.delays.append(seconds)
        self.now += seconds


def test_simulation_respects_retry_after(scope, monkeypatch):
    time = FakeTime()
    attempts = []
    filename = "ventes.parquet"
    payload = b"export synthetique"
    store = LocalArtifactStore({scope: {filename: payload}}, allowed_scope=scope)
    read_artifact = store.read

    def read(*args):
        attempts.append(time.now)
        if len(attempts) == 1:
            raise TransientReadError(retry_after_seconds=3.0)
        return read_artifact(*args)

    monkeypatch.setattr(store, "read", read)
    result = simulate_read(store, scope, filename, clock=time.clock, sleep=time.sleep)

    assert result == payload
    assert attempts == [0.0, 3.0]
    assert time.delays == [3.0]


def test_permanent_read_denial_is_not_retried():
    time = FakeTime()
    attempts = []

    def read():
        attempts.append(time.now)
        raise PermissionError("Lecture refusée")

    with pytest.raises(PermissionError, match="Lecture refusée"):
        retry_read(read, policy=RetryPolicy(), clock=time.clock, sleep=time.sleep)

    assert attempts == [0.0]
    assert time.delays == []


def test_transient_read_stops_at_attempt_limit():
    time = FakeTime()
    attempts = []

    def read():
        attempts.append(time.now)
        raise TransientReadError()

    with pytest.raises(TransientReadError):
        retry_read(read, policy=RetryPolicy(), clock=time.clock, sleep=time.sleep)

    assert attempts == [0.0, 1.0, 3.0]
    assert time.delays == [1.0, 2.0]


def test_transient_read_stops_when_retry_after_reaches_deadline():
    time = FakeTime()
    attempts = []

    def read():
        attempts.append(time.now)
        raise TransientReadError(retry_after_seconds=3.0)

    policy = RetryPolicy(timeout_seconds=3.0)
    with pytest.raises(TransientReadError):
        retry_read(read, policy=policy, clock=time.clock, sleep=time.sleep)

    assert attempts == [0.0]
    assert time.delays == []


def test_success_returned_after_deadline_is_refused():
    time = FakeTime()

    def read():
        time.now = 4.0
        return b"lecture tardive"

    policy = RetryPolicy(timeout_seconds=3.0)
    with pytest.raises(TimeoutError):
        retry_read(read, policy=policy, clock=time.clock, sleep=time.sleep)

    assert time.delays == []
