import io
import json
import socket
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from threading import Barrier, Lock

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.fabric.retry import RetryPolicy
from src.fabric.simulation import FabricScope, LocalRunLedger
from src.fabric.transfer import (
    LocalTransferStore,
    TransferConflict,
    TransientWriteError,
    transfer_export,
)
from src.fabric.transfer_manifest import ExportArtifact


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def unexpected_network(*args, **kwargs):
        pytest.fail("Le transfert simulé doit fonctionner hors réseau.")

    monkeypatch.setattr(socket.socket, "connect", unexpected_network)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_network)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_network)


@pytest.fixture
def scope():
    return FabricScope("tenant-test", "workspace-test", "lakehouse-test", "ventes")


def make_artifact(amounts=(20, 30), table_name="ventes"):
    output = io.BytesIO()
    pq.write_table(pa.table({"montant": amounts}), output)
    return ExportArtifact(table_name, output.getvalue(), len(amounts), {"montant": sum(amounts)})


@pytest.fixture
def artifact():
    return make_artifact()


def is_manifest(name):
    return name.endswith("/manifest.json")


def test_published_manifest_describes_validated_objects(scope, artifact):
    store = LocalTransferStore(allowed_scope=scope)
    second = make_artifact((12, 14), table_name="commandes")
    first = transfer_export(store, scope, "run-1", "v1", (artifact, second), approved=True, max_files=2)
    replay = transfer_export(store, scope, "run-1", "v1", (second, artifact), approved=True, max_files=2)

    assert first.manifest_path == replay.manifest_path == "Files/de03/ventes/run-1/manifest.json"
    assert first.status == "PUBLISHED"
    assert replay.status == "RECONCILED"
    manifest = json.loads(store.read(scope, first.manifest_path, max_bytes=1024**2))
    assert manifest["version"] == 1
    assert manifest["scope"] == {
        "tenant": "tenant-test",
        "workspace": "workspace-test",
        "lakehouse": "lakehouse-test",
        "dataset": "ventes",
    }
    assert manifest["run_id"] == "run-1"
    assert manifest["contract_version"] == "v1"
    assert [entry["table_name"] for entry in manifest["tables"]] == ["commandes", "ventes"]
    prefix = first.manifest_path.rsplit("/", 1)[0]
    for entry, declaration in zip(manifest["tables"], (second, artifact), strict=True):
        digest = sha256(declaration.content).hexdigest()
        assert entry["file"] == f"objects/{digest}"
        assert entry["size_bytes"] == len(declaration.content)
        assert entry["sha256"] == digest
        assert entry["schema"] == [{"name": "montant", "type": "int64", "nullable": True}]
        assert entry["rows"] == declaration.expected_rows
        assert entry["totals"] == declaration.expected_totals
        assert store.read(scope, f"{prefix}/{entry['file']}", max_bytes=1024**2) == declaration.content


def test_resume_before_manifest_reuses_staged_artifact(scope, artifact, monkeypatch):
    store = LocalTransferStore(allowed_scope=scope)
    original_create = store.create
    object_paths = []
    manifest_paths = []

    def create(write_scope, name, content):
        if is_manifest(name):
            manifest_paths.append(name)
            if len(manifest_paths) == 1:
                raise OSError("interruption avant publication")
        else:
            object_paths.append(name)
        original_create(write_scope, name, content)

    monkeypatch.setattr(store, "create", create)
    with pytest.raises(OSError, match="interruption avant publication"):
        transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True)

    assert len(object_paths) == 1
    assert len(manifest_paths) == 1
    assert store.read(scope, object_paths[0], max_bytes=1024**2) == artifact.content
    with pytest.raises(FileNotFoundError):
        store.read(scope, manifest_paths[0], max_bytes=1024**2)

    resumed = transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True)
    assert resumed.status == "PUBLISHED"
    assert manifest_paths == [resumed.manifest_path] * 2
    assert len(object_paths) == 1
    assert store.read(scope, resumed.manifest_path, max_bytes=1024**2)


def test_lost_commit_response_is_reconciled_without_another_create(scope, artifact, monkeypatch):
    store = LocalTransferStore(allowed_scope=scope)
    ledger = LocalRunLedger(allowed_scope=scope)
    original_create = store.create
    manifest_paths = []

    def create(write_scope, name, content):
        original_create(write_scope, name, content)
        if is_manifest(name):
            manifest_paths.append(name)
            raise TransientWriteError("réponse perdue après publication")

    monkeypatch.setattr(store, "create", create)
    reconciled = transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True, ledger=ledger)
    replay = transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True)

    assert reconciled.status == replay.status == "RECONCILED"
    assert manifest_paths == [reconciled.manifest_path]
    assert replay.manifest_path == reconciled.manifest_path
    assert store.read(scope, reconciled.manifest_path, max_bytes=1024**2)
    assert ledger.history(scope, "run-1")[-1].stage == "RECONCILED"


def test_unconfirmed_writes_stop_at_attempt_limit(scope, artifact, monkeypatch):
    store = LocalTransferStore(allowed_scope=scope)
    original_read = store.read
    events = []
    now = 0.0
    delays = []

    def create(write_scope, name, content):
        events.append(("create", name))
        raise TransientWriteError("écriture interrompue")

    def read(read_scope, name, *, max_bytes):
        events.append(("read", name))
        return original_read(read_scope, name, max_bytes=max_bytes)

    def sleep(seconds):
        nonlocal now
        delays.append(seconds)
        now += seconds

    monkeypatch.setattr(store, "create", create)
    monkeypatch.setattr(store, "read", read)
    with pytest.raises(OSError):
        transfer_export(
            store, scope, "run-1", "v1", (artifact,), approved=True,
            policy=RetryPolicy(max_attempts=3), clock=lambda: now, sleep=sleep,
        )

    create_indices = [index for index, event in enumerate(events) if event[0] == "create"]
    assert len(create_indices) == 3
    assert delays == [1.0, 2.0]
    for index in create_indices:
        path = events[index][1]
        assert not is_manifest(path)
        assert events[index + 1] == ("read", path)


@pytest.mark.parametrize("divergent", [False, True])
def test_concurrent_publication_keeps_one_manifest(scope, artifact, divergent, monkeypatch):
    store = LocalTransferStore(allowed_scope=scope)
    original_create = store.create
    at_publication = Barrier(2, timeout=5)
    published = []
    published_lock = Lock()

    def create(write_scope, name, content):
        if is_manifest(name):
            at_publication.wait()
            original_create(write_scope, name, content)
            with published_lock:
                published.append((name, content))
        else:
            original_create(write_scope, name, content)

    def publish(candidate):
        try:
            return transfer_export(store, scope, "run-1", "v1", (candidate,), approved=True).status
        except TransferConflict:
            return "CONFLICT"

    monkeypatch.setattr(store, "create", create)
    second = make_artifact((50, 80)) if divergent else artifact
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(publish, (artifact, second)))

    assert sorted(results) == (["CONFLICT", "PUBLISHED"] if divergent else ["PUBLISHED", "RECONCILED"])
    ((path, expected_content),) = published
    assert store.read(scope, path, max_bytes=1024**2) == expected_content


def test_transfer_rejects_corrupted_staged_artifact(scope, artifact, monkeypatch):
    store = LocalTransferStore(allowed_scope=scope)
    original_read = store.read
    original_create = store.create
    writes = []

    def create(write_scope, name, content):
        writes.append(name)
        original_create(write_scope, name, content)

    def read(read_scope, name, *, max_bytes):
        content = original_read(read_scope, name, max_bytes=max_bytes)
        if not is_manifest(name):
            return bytes([content[0] ^ 1]) + content[1:]
        return content

    monkeypatch.setattr(store, "create", create)
    monkeypatch.setattr(store, "read", read)
    with pytest.raises(TransferConflict):
        transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True)

    assert len(writes) == 1
    assert not is_manifest(writes[0])


def test_transfer_deadline_prevents_publication_after_slow_object_read(scope, artifact, monkeypatch):
    store = LocalTransferStore(allowed_scope=scope)
    ledger = LocalRunLedger(allowed_scope=scope)
    original_read = store.read
    original_create = store.create
    now = 0.0
    writes = []

    def create(write_scope, name, content):
        writes.append(name)
        original_create(write_scope, name, content)

    def read(read_scope, name, *, max_bytes):
        nonlocal now
        content = original_read(read_scope, name, max_bytes=max_bytes)
        if not is_manifest(name):
            now = 2.0
        return content

    def unexpected_sleep(seconds):
        pytest.fail("L'échéance globale est déjà dépassée.")

    monkeypatch.setattr(store, "create", create)
    monkeypatch.setattr(store, "read", read)
    with pytest.raises(TimeoutError):
        transfer_export(
            store, scope, "run-1", "v1", (artifact,), approved=True, ledger=ledger,
            policy=RetryPolicy(timeout_seconds=1.0), clock=lambda: now, sleep=unexpected_sleep,
        )

    assert len(writes) == 1
    assert not is_manifest(writes[0])
    assert ledger.history(scope, "run-1")[-1].stage == "FAILED"


def test_transfer_reconciles_manifest_published_at_deadline(scope, artifact, monkeypatch):
    store = LocalTransferStore(allowed_scope=scope)
    ledger = LocalRunLedger(allowed_scope=scope)
    original_create = store.create
    manifest_paths = []
    now = 0.0

    def create(write_scope, name, content):
        nonlocal now
        original_create(write_scope, name, content)
        if is_manifest(name):
            manifest_paths.append(name)
            now = 2.0

    monkeypatch.setattr(store, "create", create)
    with pytest.raises(TimeoutError):
        transfer_export(
            store, scope, "run-1", "v1", (artifact,), approved=True, ledger=ledger,
            policy=RetryPolicy(timeout_seconds=1.0), clock=lambda: now,
        )

    assert ledger.history(scope, "run-1")[-1].stage == "PUBLICATION_UNCERTAIN"
    resumed = transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True, ledger=ledger)
    assert resumed.status == "RECONCILED"
    assert manifest_paths == [resumed.manifest_path]
    assert ledger.history(scope, "run-1")[-1].stage == "RECONCILED"


@pytest.fixture
def untouched_store(scope, monkeypatch):
    store = LocalTransferStore(allowed_scope=scope)

    def unexpected_access(*args, **kwargs):
        pytest.fail("La validation doit s'effectuer avant tout accès au stockage.")

    monkeypatch.setattr(store, "read", unexpected_access)
    monkeypatch.setattr(store, "create", unexpected_access)
    return store


def test_transfer_requires_approval_before_storage(untouched_store, scope, artifact):
    with pytest.raises(PermissionError):
        transfer_export(untouched_store, scope, "run-1", "v1", (artifact,))


def test_transfer_denies_neighbor_scope_before_storage(untouched_store, artifact):
    neighbor = FabricScope("tenant-test", "workspace-test", "lakehouse-test", "achats")
    with pytest.raises(PermissionError):
        transfer_export(untouched_store, neighbor, "run-1", "v1", (artifact,), approved=True)


def test_transfer_checks_total_byte_budget_before_storage(untouched_store, scope, artifact):
    second = replace(artifact, table_name="commandes")
    with pytest.raises(ValueError):
        transfer_export(
            untouched_store, scope, "run-1", "v1", (artifact, second),
            approved=True, max_files=2, max_bytes=2 * len(artifact.content) - 1,
        )


def test_transfer_checks_file_budget_before_storage(untouched_store, scope, artifact):
    second = replace(artifact, table_name="commandes")
    with pytest.raises(ValueError):
        transfer_export(
            untouched_store, scope, "run-1", "v1", (artifact, second),
            approved=True, max_files=1,
        )


@pytest.mark.parametrize("bad_run", ["../run-1", "run-1/../run-2", r"run-1\run-2"])
def test_transfer_refuses_invalid_run_path_before_storage(untouched_store, scope, artifact, bad_run):
    with pytest.raises(ValueError):
        transfer_export(untouched_store, scope, bad_run, "v1", (artifact,), approved=True)


@pytest.mark.parametrize("change", [{"expected_rows": 1}, {"expected_totals": {"montant": 51}}])
def test_transfer_verifies_parquet_data_before_storage(untouched_store, scope, artifact, change):
    invalid = replace(artifact, **change)
    with pytest.raises(ValueError):
        transfer_export(untouched_store, scope, "run-1", "v1", (invalid,), approved=True)
