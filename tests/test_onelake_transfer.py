import io
import json
import socket
import subprocess
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.fabric.onelake_http import BlobResponse, BlobResponseTooLarge, BlobTransportError, CurlBlobTransport
from src.fabric.onelake_transfer import (
    OneLakeProtocolError,
    OneLakeTransferStore,
    TransferBudget,
    TransferBudgetExceeded,
)
from src.fabric.simulation import FabricScope, LocalRunLedger
from src.fabric.transfer import TransferConflict, TransientWriteError, UnverifiedWriteError, transfer_export
from src.fabric.transfer_manifest import ExportArtifact


LOGICAL_PREFIX = "Files/de03/ventes/run-1"
MANIFEST_PATH = f"{LOGICAL_PREFIX}/manifest.json"


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def unexpected_network(*args, **kwargs):
        pytest.fail("L'adaptateur doit utiliser le transport simulé.")

    monkeypatch.setattr(socket.socket, "connect", unexpected_network)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_network)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_network)


@pytest.fixture
def scope():
    return FabricScope(
        "7d6a467c-72a1-4de6-b4fb-2b64aa937a3b",
        "12345678-1234-4234-8234-123456789abc",
        "87654321-4321-4321-8321-cba987654321",
        "ventes",
    )


@pytest.fixture
def remote_prefix(scope):
    return (
        f"https://onelake.blob.fabric.microsoft.com/{scope.workspace}/{scope.lakehouse}"
        "/Files/de03-pilote/ventes/run-1"
    )


def make_artifact(amounts=(20, 30)):
    output = io.BytesIO()
    pq.write_table(pa.table({"montant": amounts}), output)
    return ExportArtifact("ventes", output.getvalue(), len(amounts), {"montant": sum(amounts)})


def response(status, error_code=None, body=b""):
    return BlobResponse(status, {"x-ms-error-code": error_code} if error_code else {}, body)


@dataclass(frozen=True)
class Call:
    method: str
    url: str
    headers: dict
    body: bytes | None
    max_response_bytes: int
    timeout_seconds: float


class FakeBlobTransport:
    def __init__(self):
        self.calls = []
        self.objects = {}
        self.hook = None

    def request(self, method, url, *, headers, body, max_response_bytes, timeout_seconds):
        call = Call(
            method, url, {name.lower(): value for name, value in headers.items()},
            body, max_response_bytes, timeout_seconds,
        )
        self.calls.append(call)
        if self.hook is not None:
            overridden = self.hook(call)
            if overridden is not None:
                return overridden
        if method == "GET":
            if url not in self.objects:
                return response(404, "BlobNotFound")
            return response(200, body=self.objects[url])
        assert method == "PUT"
        assert call.headers["if-none-match"] == "*"
        assert call.headers["x-ms-blob-type"] == "BlockBlob"
        if url in self.objects:
            return response(412, "ConditionNotMet")
        self.objects[url] = body
        return response(201)


def make_store(scope, transport, *, write_approved=True, **options):
    return OneLakeTransferStore(
        allowed_scope=scope, allowed_run_id="run-1", transport=transport,
        write_approved=write_approved, **options,
    )


def test_transfer_export_validates_remote_object_before_manifest(scope, remote_prefix):
    transport = FakeBlobTransport()
    store = make_store(scope, transport)
    artifact = make_artifact()
    object_url = f"{remote_prefix}/objects/{sha256(artifact.content).hexdigest()}"
    manifest_url = f"{remote_prefix}/manifest.json"

    result = transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True)
    replay = transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True)

    assert result.status == "PUBLISHED"
    assert replay.status == "RECONCILED"
    assert result.manifest_path == replay.manifest_path == MANIFEST_PATH
    operations = [(call.method, call.url) for call in transport.calls]
    writes = [index for index, (method, _) in enumerate(operations) if method == "PUT"]
    object_write, manifest_write = writes
    assert operations[object_write] == ("PUT", object_url)
    assert operations[manifest_write] == ("PUT", manifest_url)
    assert ("GET", object_url) in operations[object_write + 1:manifest_write]
    assert transport.objects[object_url] == artifact.content
    manifest = json.loads(transport.objects[manifest_url])
    assert manifest["tables"][0]["rows"] == 2
    assert manifest["tables"][0]["totals"] == {"montant": 50}


def test_lost_manifest_put_response_reconciles_without_second_put(scope, remote_prefix):
    transport = FakeBlobTransport()
    store = make_store(scope, transport)
    artifact = make_artifact()
    manifest_url = f"{remote_prefix}/manifest.json"

    def lose_response_after_write(call):
        if call.method == "PUT" and call.url == manifest_url:
            transport.objects[call.url] = call.body
            raise BlobTransportError("réponse perdue après la création")
        return None

    transport.hook = lose_response_after_write
    result = transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True)

    assert result.status == "RECONCILED"
    methods = [call.method for call in transport.calls if call.url == manifest_url]
    assert methods.count("PUT") == 1
    assert methods[-2:] == ["PUT", "GET"]


def test_resume_before_manifest_reuses_remote_artifact(scope, remote_prefix):
    transport = FakeBlobTransport()
    store = make_store(scope, transport)
    artifact = make_artifact()
    manifest_url = f"{remote_prefix}/manifest.json"

    def refuse_manifest(call):
        if call.method == "PUT" and call.url == manifest_url:
            return response(403, "AuthorizationPermissionMismatch")
        return None

    transport.hook = refuse_manifest
    with pytest.raises(PermissionError):
        transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True)

    assert len(transport.objects) == 1
    assert manifest_url not in transport.objects
    transport.hook = None
    result = transfer_export(store, scope, "run-1", "v1", (artifact,), approved=True)
    assert result.status == "PUBLISHED"
    assert len(transport.objects) == 2
    assert sum(call.method == "PUT" and "/objects/" in call.url for call in transport.calls) == 1


def test_manifest_conflict_does_not_change_remote_objects(scope):
    transport = FakeBlobTransport()
    store = make_store(scope, transport)
    transfer_export(store, scope, "run-1", "v1", (make_artifact(),), approved=True)
    before = dict(transport.objects)
    transport.calls.clear()

    with pytest.raises(TransferConflict):
        transfer_export(store, scope, "run-1", "v1", (make_artifact((50, 90)),), approved=True)

    assert transport.objects == before
    assert [call.method for call in transport.calls] == ["GET"]


@pytest.mark.parametrize("collision", [response(412, "ConditionNotMet"), response(409, "BlobAlreadyExists")])
def test_create_maps_only_explicit_conditional_collision_to_exists(scope, collision):
    transport = FakeBlobTransport()
    transport.hook = lambda call: collision
    store = make_store(scope, transport)

    with pytest.raises(FileExistsError):
        store.create(scope, MANIFEST_PATH, b"{}")

    assert [call.method for call in transport.calls] == ["PUT"]


@pytest.mark.parametrize(
    "unconfirmed",
    [
        response(409, "ConditionNotMet"),
        response(412, "BlobAlreadyExists"),
        response(400, "InvalidHeaderValue"),
        BlobResponse(201, {"x-ms-rejected-headers": "If-None-Match"}, b""),
        BlobResponse(412, {"x-ms-rejected-headers": "If-None-Match", "x-ms-error-code": "ConditionNotMet"}, b""),
        BlobResponse(307, {"location": "https://example.invalid"}, b""),
    ],
)
def test_create_stops_after_rejected_precondition_or_redirection(scope, unconfirmed):
    transport = FakeBlobTransport()
    transport.hook = lambda call: unconfirmed
    store = make_store(scope, transport)

    with pytest.raises(OneLakeProtocolError):
        store.create(scope, MANIFEST_PATH, b"{}")

    assert [call.method for call in transport.calls] == ["PUT"]


@pytest.mark.parametrize("error_code", ["PathNotFound", "FilesystemNotFound", None])
def test_read_does_not_confuse_wrong_resource_with_missing_blob(scope, error_code):
    transport = FakeBlobTransport()
    transport.hook = lambda call: response(404, error_code)
    store = make_store(scope, transport)

    with pytest.raises(OneLakeProtocolError):
        store.read(scope, MANIFEST_PATH, max_bytes=8)

    assert [call.method for call in transport.calls] == ["GET"]


def test_create_reports_missing_response_as_uncertain(scope):
    transport = FakeBlobTransport()

    def disconnect(call):
        raise BlobTransportError("connexion interrompue")

    transport.hook = disconnect
    store = make_store(scope, transport)

    with pytest.raises(TransientWriteError):
        store.create(scope, MANIFEST_PATH, b"{}")

    assert [call.method for call in transport.calls] == ["PUT"]


@pytest.mark.parametrize("operation", ["read", "create"])
def test_store_denies_wrong_scope_or_run_before_transport(scope, operation):
    transport = FakeBlobTransport()
    store = make_store(scope, transport)

    def invoke(requested_scope, name):
        if operation == "read":
            store.read(requested_scope, name, max_bytes=8)
        else:
            store.create(requested_scope, name, b"{}")

    with pytest.raises(PermissionError):
        invoke(replace(scope, dataset="achats"), MANIFEST_PATH)
    with pytest.raises(PermissionError):
        invoke(scope, "Files/de03/ventes/run-2/manifest.json")

    assert transport.calls == []


@pytest.mark.parametrize(
    "path",
    [f"{LOGICAL_PREFIX}/../manifest.json", f"{LOGICAL_PREFIX}/objects/not-a-digest", f"{LOGICAL_PREFIX}/manifest.json?x=1"],
)
def test_store_rejects_noncanonical_blob_path_without_transport(scope, path):
    transport = FakeBlobTransport()
    store = make_store(scope, transport)

    with pytest.raises((PermissionError, ValueError)):
        store.create(scope, path, b"{}")

    assert transport.calls == []


def test_store_disallows_default_write_without_transport_call(scope):
    transport = FakeBlobTransport()
    store = OneLakeTransferStore(allowed_scope=scope, allowed_run_id="run-1", transport=transport)

    with pytest.raises(PermissionError):
        store.create(scope, MANIFEST_PATH, b"{}")

    assert transport.calls == []


def test_store_read_rejects_oversized_blob_response(scope):
    transport = FakeBlobTransport()

    def oversized(call):
        raise BlobResponseTooLarge("taille maximale dépassée")

    transport.hook = oversized
    store = make_store(scope, transport)

    with pytest.raises(TransferConflict):
        store.read(scope, MANIFEST_PATH, max_bytes=4)

    assert len(transport.calls) == 1


def test_store_read_checks_body_size_even_if_transport_returns_success(scope):
    transport = FakeBlobTransport()
    transport.hook = lambda call: response(200, body=b"12345")
    store = make_store(scope, transport)

    with pytest.raises(TransferConflict):
        store.read(scope, MANIFEST_PATH, max_bytes=4)

    assert len(transport.calls) == 1


def test_store_call_budget_stops_additional_request(scope):
    transport = FakeBlobTransport()
    store = make_store(scope, transport, budget=TransferBudget(max_calls=1))
    with pytest.raises(FileNotFoundError):
        store.read(scope, MANIFEST_PATH, max_bytes=8)
    with pytest.raises(TransferBudgetExceeded):
        store.create(scope, MANIFEST_PATH, b"{}")

    assert [call.method for call in transport.calls] == ["GET"]


def test_store_byte_budget_caps_reads_and_blocks_oversized_write(scope, remote_prefix):
    transport = FakeBlobTransport()
    transport.objects[f"{remote_prefix}/manifest.json"] = b"abc"
    store = make_store(scope, transport, budget=TransferBudget(max_total_bytes=4))
    assert store.read(scope, MANIFEST_PATH, max_bytes=8) == b"abc"
    with pytest.raises(TransferBudgetExceeded):
        store.create(scope, MANIFEST_PATH, b"{}")

    assert [call.method for call in transport.calls] == ["GET"]
    assert transport.calls[0].max_response_bytes <= 4


def test_store_time_budget_clips_http_timeout_and_blocks_new_requests(scope):
    transport = FakeBlobTransport()
    now = 0.0
    store = make_store(
        scope, transport, budget=TransferBudget(max_request_seconds=5, total_seconds=3),
        clock=lambda: now,
    )
    now = 2.0
    with pytest.raises(FileNotFoundError):
        store.read(scope, MANIFEST_PATH, max_bytes=8)
    now = 3.0
    with pytest.raises(TransferBudgetExceeded):
        store.create(scope, MANIFEST_PATH, b"{}")

    (call,) = transport.calls
    assert call.timeout_seconds == 1.0


def test_rejected_precondition_after_manifest_create_never_validates_it(scope, remote_prefix):
    transport = FakeBlobTransport()
    store = make_store(scope, transport)
    ledger = LocalRunLedger(allowed_scope=scope)
    manifest_url = f"{remote_prefix}/manifest.json"
    artifacts = (make_artifact(),)

    def ignore_precondition(call):
        if call.method == "PUT" and call.url == manifest_url:
            transport.objects[call.url] = call.body
            return BlobResponse(201, {"x-ms-rejected-headers": "If-None-Match"}, b"")
        return None

    transport.hook = ignore_precondition
    with pytest.raises(OneLakeProtocolError):
        transfer_export(store, scope, "run-1", "v1", artifacts, approved=True, ledger=ledger)

    assert manifest_url in transport.objects
    assert ledger.history(scope, "run-1")[-1].stage == "UNVERIFIED_WRITE"
    assert [call.method for call in transport.calls if call.url == manifest_url] == ["GET", "GET", "PUT"]
    transport.calls.clear()
    with pytest.raises(UnverifiedWriteError):
        transfer_export(store, scope, "run-1", "v1", artifacts, approved=True)
    with pytest.raises(UnverifiedWriteError):
        fresh_store = make_store(scope, transport)
        transfer_export(fresh_store, scope, "run-1", "v1", artifacts, approved=True, ledger=ledger)
    assert not transport.calls


def test_curl_transport_keeps_parquet_binary_and_token_out_of_arguments(monkeypatch, remote_prefix):
    token = "token.synthetic"
    artifact = make_artifact()
    url = f"{remote_prefix}/objects/{sha256(artifact.content).hexdigest()}"
    calls = []

    def fake_curl(argv, **kwargs):
        if argv == ["curl", "--disable", "--version"]:
            return subprocess.CompletedProcess(argv, 0, stdout=b"curl 8.5.0")
        calls.append(argv)

        def argument(option):
            return argv[argv.index(option) + 1]

        assert argv[:2] == ["curl", "--disable"]
        assert argument("--url") == url
        assert argument("--proto") == "=https"
        assert argument("--retry") == "0"
        assert "--location" not in argv
        assert argument("--max-filesize") == "4096"
        assert kwargs["timeout"] == 2
        assert all(token not in item for item in argv)
        assert kwargs["input"] == b'header = "Authorization: Bearer token.synthetic"\n'
        request = Path(argument("--data-binary").removeprefix("@"))
        assert request.read_bytes() == artifact.content
        Path(argument("--dump-header")).write_text(
            "HTTP/1.1 100 Continue\n\nHTTP/1.1 412 Precondition Failed\n"
            "X-MS-Error-Code: ConditionNotMet\n",
        )
        return subprocess.CompletedProcess(argv, 0, stdout=b"412")

    monkeypatch.setattr(subprocess, "run", fake_curl)
    transport = CurlBlobTransport(token)
    conditional_headers = {"If-None-Match": "*", "x-ms-blob-type": "BlockBlob"}
    with pytest.raises(ValueError):
        transport.request(
            "PUT", url, headers={}, body=artifact.content,
            max_response_bytes=4096, timeout_seconds=2,
        )
    with pytest.raises(ValueError):
        transport.request(
            "PUT", url.replace("onelake.blob.fabric.microsoft.com", "example.test"),
            headers=conditional_headers, body=artifact.content,
            max_response_bytes=4096, timeout_seconds=2,
        )

    result = transport.request(
        "PUT", url, headers=conditional_headers, body=artifact.content,
        max_response_bytes=4096, timeout_seconds=2,
    )
    assert result.status == 412
    assert result.code == "ConditionNotMet"
    assert len(calls) == 1


def test_retry_after_is_kept_when_throttled_create_has_not_happened(scope, remote_prefix):
    transport = FakeBlobTransport()
    sleeps = []
    time = [0.0]
    manifest_url = f"{remote_prefix}/manifest.json"
    manifest_creates = []

    def sleep(seconds):
        sleeps.append(seconds)
        time[0] += seconds

    def throttle_once(call):
        if call.method == "PUT" and call.url == manifest_url:
            manifest_creates.append(call)
            if len(manifest_creates) == 1:
                return BlobResponse(429, {"retry-after": "4"}, b"")
        return None

    transport.hook = throttle_once
    store = make_store(scope, transport, clock=lambda: time[0])
    result = transfer_export(
        store, scope, "run-1", "v1", (make_artifact(),),
        approved=True, clock=lambda: time[0], sleep=sleep,
    )
    assert result.status == "PUBLISHED"
    assert sleeps == [4.0]
    assert [call.method for call in transport.calls if call.url == manifest_url] == [
        "GET", "GET", "PUT", "GET", "GET", "PUT", "GET",
    ]
