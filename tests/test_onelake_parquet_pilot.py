import io
import json
import socket
import subprocess
from dataclasses import replace

import pyarrow.parquet as pq
import pytest

from scripts import run_onelake_parquet_pilot as pilot
from src.fabric.onelake_http import BlobResponse
from src.fabric.pilot_state import PilotStateError, open_pilot_state
from src.fabric.simulation import FabricScope, RunEvent


@pytest.fixture(autouse=True)
def forbid_external_io(monkeypatch):
    def unexpected_io(*args, **kwargs):
        pytest.fail("Aucun appel réel ni saisie interactive ne doit avoir lieu.")

    monkeypatch.setattr(socket.socket, "connect", unexpected_io)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_io)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_io)
    monkeypatch.setattr(subprocess, "Popen", unexpected_io)
    monkeypatch.setattr("builtins.input", unexpected_io)


@pytest.fixture
def scope():
    return FabricScope(
        "7d6a467c-72a1-4de6-b4fb-2b64aa937a3b",
        "12345678-1234-4234-8234-123456789abc",
        "87654321-4321-4321-8321-cba987654321",
        "de03-ventes",
    )


class FakeTransport:
    def __init__(self):
        self.calls = []
        self.objects = {}

    def request(self, method, url, *, headers, body, max_response_bytes, timeout_seconds):
        self.calls.append((method, url))
        if method == "GET":
            if url not in self.objects:
                return BlobResponse(404, {"x-ms-error-code": "BlobNotFound"}, b"")
            return BlobResponse(200, {}, self.objects[url])
        assert method == "PUT"
        assert {key.lower(): value for key, value in headers.items()}["if-none-match"] == "*"
        if url in self.objects:
            return BlobResponse(412, {"x-ms-error-code": "ConditionNotMet"}, b"")
        self.objects[url] = body
        return BlobResponse(201, {}, b"")


def cli_arguments(directory, scope):
    return [
        "--state-dir", str(directory),
        "--tenant-id", scope.tenant,
        "--workspace-id", scope.workspace,
        "--lakehouse-id", scope.lakehouse,
    ]


def prepare_directory(directory, scope):
    assert pilot.main(cli_arguments(directory, scope)) == 0


def test_prepare_creates_local_parquet_without_requesting_token(tmp_path, scope, monkeypatch):
    state_dir = tmp_path / "pilot"

    def unexpected(*args, **kwargs):
        pytest.fail("La préparation doit rester entièrement locale.")

    monkeypatch.setattr(pilot, "storage_token", unexpected)
    monkeypatch.setattr(pilot, "CurlBlobTransport", unexpected)
    prepare_directory(state_dir, scope)

    with open_pilot_state(state_dir, scope) as prepared:
        run_id = prepared.run_id
        content = prepared.content
        table = pq.read_table(io.BytesIO(content))
        assert table.num_rows == 3
    prepare_directory(state_dir, scope)
    with open_pilot_state(state_dir, scope) as reopened:
        assert reopened.run_id == run_id
        assert reopened.content == content


def test_run_pilot_reopens_and_reconciles_without_additional_writes(tmp_path, scope):
    state_dir = tmp_path / "pilot"
    prepare_directory(state_dir, scope)
    transport = FakeTransport()

    with open_pilot_state(state_dir, scope) as state:
        result = pilot.run_pilot(state, scope, transport)
        run_id = state.run_id
        assert result.status == "PUBLISHED"

    writes = [url for method, url in transport.calls if method == "PUT"]
    assert len(writes) == 2
    assert "/objects/" in writes[0]
    assert writes[1].endswith(f"/de03-ventes/{run_id}/manifest.json")
    manifest = json.loads(transport.objects[writes[1]])
    assert manifest["contract_version"] == "de03-pilote-v1"
    assert manifest["tables"][0]["table_name"] == "ventes"
    assert manifest["tables"][0]["rows"] == 3
    before = dict(transport.objects)
    transport.calls.clear()
    with open_pilot_state(state_dir, scope) as state:
        assert state.run_id == run_id
        replay = pilot.run_pilot(state, scope, transport)
        stages = [event.stage for event in state.history(scope, run_id)]

    assert replay.status == "RECONCILED"
    assert replay.manifest_path == result.manifest_path
    assert transport.objects == before
    assert [method for method, _ in transport.calls] == ["GET", "GET"]
    assert stages.count("PILOT_STARTED") == 2


def test_replay_does_not_recreate_missing_manifest(tmp_path, scope):
    state_dir = tmp_path / "pilot"
    prepare_directory(state_dir, scope)
    transport = FakeTransport()

    with open_pilot_state(state_dir, scope) as state:
        assert pilot.run_pilot(state, scope, transport).status == "PUBLISHED"

    (manifest_url,) = (url for url in transport.objects if url.endswith("/manifest.json"))
    transport.objects.pop(manifest_url)
    transport.calls.clear()
    before = dict(transport.objects)

    with open_pilot_state(state_dir, scope) as state:
        with pytest.raises(PermissionError):
            pilot.run_pilot(state, scope, transport)

    assert transport.calls[0] == ("GET", manifest_url)
    assert all(method == "GET" for method, _ in transport.calls)
    assert transport.objects == before


def test_execute_requires_existing_preparation_before_identity_check(tmp_path, scope, monkeypatch):
    state_dir = tmp_path / "pilot"

    def unexpected(*args, **kwargs):
        pytest.fail("Un pilote non préparé doit être refusé avant toute recherche d'identité.")

    monkeypatch.setattr(pilot, "storage_token", unexpected)
    monkeypatch.setattr(pilot, "CurlBlobTransport", unexpected)
    assert pilot.main([*cli_arguments(state_dir, scope), "--execute"]) != 0


def test_execute_cli_requests_token_for_expected_account_and_tenant(tmp_path, scope, monkeypatch, capsys):
    state_dir = tmp_path / "pilot"
    prepare_directory(state_dir, scope)
    transport = FakeTransport()
    token = "jeton.synthetique"
    calls = []

    def get_token(account, tenant, deadline):
        assert account == "writer@example.invalid"
        assert str(tenant) == scope.tenant
        calls.append("token")
        return token

    def make_transport(received):
        assert received == token
        calls.append("transport")
        return transport

    monkeypatch.setattr("builtins.input", lambda prompt: "writer@example.invalid")
    monkeypatch.setattr(pilot, "storage_token", get_token)
    monkeypatch.setattr(pilot, "CurlBlobTransport", make_transport)
    assert pilot.main([*cli_arguments(state_dir, scope), "--execute"]) == 0

    assert calls == ["token", "transport"]
    output = capsys.readouterr().out
    assert "PUBLISHED" in output
    assert token not in output


@pytest.mark.parametrize("stage", ["PILOT_STARTED", "UNVERIFIED_WRITE"])
def test_existing_uncertain_run_never_reaches_transport(tmp_path, scope, stage):
    state_dir = tmp_path / "pilot"
    prepare_directory(state_dir, scope)
    with open_pilot_state(state_dir, scope) as state:
        state.record(scope, RunEvent(state.run_id, stage))

    transport = FakeTransport()
    with open_pilot_state(state_dir, scope) as state:
        with pytest.raises(PilotStateError):
            pilot.run_pilot(state, scope, transport)

    assert transport.calls == []


def test_state_directory_cannot_be_reused_for_a_different_scope(tmp_path, scope):
    state_dir = tmp_path / "pilot"
    prepare_directory(state_dir, scope)
    different_scope = replace(scope, lakehouse="99999999-9999-4999-8999-999999999999")

    with pytest.raises(PermissionError):
        with open_pilot_state(state_dir, different_scope):
            pytest.fail("Un autre Lakehouse ne doit pas obtenir l'état préparé.")


def test_state_directory_has_one_active_writer(tmp_path, scope):
    state_dir = tmp_path / "pilot"
    prepare_directory(state_dir, scope)

    with open_pilot_state(state_dir, scope) as first:
        with pytest.raises(PilotStateError):
            with open_pilot_state(state_dir, scope):
                pytest.fail("Une seconde ouverture ne doit pas contourner le verrou.")

    with open_pilot_state(state_dir, scope) as reopened:
        assert reopened.run_id == first.run_id


def test_fixture_metadata_change_is_detected_before_storage(tmp_path, scope):
    state_dir = tmp_path / "pilot"
    table = pq.read_table(io.BytesIO(pilot.prepare_artifact()))
    output = io.BytesIO()
    pq.write_table(table.replace_schema_metadata({b"note": b"unexpected"}), output)
    transport = FakeTransport()

    with open_pilot_state(state_dir, scope, prepare_artifact=output.getvalue) as state:
        with pytest.raises(PilotStateError, match="fixture synthétique"):
            pilot.run_pilot(state, scope, transport)
        assert not state.history(scope, state.run_id)

    assert not transport.calls
