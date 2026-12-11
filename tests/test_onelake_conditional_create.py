import socket
import subprocess
from pathlib import Path
from threading import Barrier, Lock
from time import monotonic

import pytest

from scripts.check_onelake_conditional_create import (
    CANDIDATES,
    HttpResponse,
    ProbeError,
    main,
    request_one_file,
    run_probe,
)


@pytest.fixture(autouse=True)
def forbid_external_io(monkeypatch):
    def unexpected_io(*args, **kwargs):
        pytest.fail("La sonde de test ne doit appeler aucun processus externe ni le réseau.")

    monkeypatch.setattr(socket.socket, "connect", unexpected_io)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_io)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_io)
    monkeypatch.setattr(subprocess, "Popen", unexpected_io)


def response(status, error_code=None, body=b""):
    headers = {"x-ms-error-code": error_code} if error_code else {}
    return HttpResponse(status=status, headers=headers, body=body)


class ConcurrentProbe:
    def __init__(self, *, winner="A", rejected=None, readback=None, accepted=None):
        self.winner = winner
        self.rejected = rejected if rejected is not None else response(412, "ConditionNotMet")
        self.readback = readback if readback is not None else response(200, body=CANDIDATES[winner])
        self.accepted = accepted if accepted is not None else response(201)
        self.calls = []
        self.lock = Lock()
        self.concurrent = Barrier(2, timeout=5)

    def __call__(self, method, body):
        with self.lock:
            self.calls.append((method, body))
            count = len(self.calls)
        if method == "PUT":
            self.concurrent.wait()
            result = self.accepted if body == CANDIDATES[self.winner] else self.rejected
            if isinstance(result, ProbeError):
                raise result
            return result
        if method == "GET" and body is None:
            return response(404, "BlobNotFound") if count == 1 else self.readback
        pytest.fail(f"Opération inattendue : {method}.")

    def assert_only_race(self):
        assert self.calls[0] == ("GET", None)
        assert len(self.calls) == 4
        assert {body for method, body in self.calls[1:3] if method == "PUT"} == set(CANDIDATES.values())
        assert self.calls[3] == ("GET", None)


@pytest.mark.parametrize(
    ("winner", "conflict"),
    [
        ("A", response(412, "ConditionNotMet")),
        ("B", response(409, "BlobAlreadyExists")),
    ],
)
def test_probe_accepts_a_single_conditional_create_and_verified_readback(winner, conflict):
    transport = ConcurrentProbe(winner=winner, rejected=conflict)

    assert run_probe(transport) == winner

    transport.assert_only_race()


@pytest.mark.parametrize(
    "preflight",
    [response(200), response(403, "AuthorizationPermissionMismatch"), response(404, "PathNotFound"), response(404)],
)
def test_probe_requires_proof_target_is_absent_before_writing(preflight):
    calls = []

    def request(method, body):
        calls.append((method, body))
        return preflight

    with pytest.raises(ProbeError):
        run_probe(request)

    assert calls == [("GET", None)]


@pytest.mark.parametrize(
    "rejected",
    [
        response(201),
        response(409, "ConditionNotMet"),
        response(412, "BlobAlreadyExists"),
        response(400, "InvalidHeaderValue"),
        response(500, "InternalError"),
        HttpResponse(412, {"x-ms-error-code": "ConditionNotMet", "x-ms-rejected-headers": "If-None-Match"}, b""),
        ProbeError("création interrompue"),
    ],
)
def test_probe_rejects_an_ambiguous_or_unconditional_write(rejected):
    transport = ConcurrentProbe(rejected=rejected)

    with pytest.raises(ProbeError):
        run_probe(transport)

    transport.assert_only_race()


def test_probe_rejects_two_conflicts_without_trying_to_create_again():
    transport = ConcurrentProbe(accepted=response(412, "ConditionNotMet"))

    with pytest.raises(ProbeError):
        run_probe(transport)

    transport.assert_only_race()


@pytest.mark.parametrize(
    "readback",
    [response(200, body=CANDIDATES["B"]), response(200, body=b""), response(404, "BlobNotFound")],
)
def test_probe_rejects_unverified_readback_without_repeating_the_writes(readback):
    transport = ConcurrentProbe(winner="A", readback=readback)

    with pytest.raises(ProbeError):
        run_probe(transport)

    transport.assert_only_race()


@pytest.mark.parametrize("method", ["GET", "PUT"])
def test_http_transport_bounds_requests_and_passes_token_only_via_stdin(monkeypatch, method):
    url = "https://onelake.blob.fabric.microsoft.com/workspace/lakehouse/Files/de03-pilote/preuve.json"
    token = "jeton.synthetique"
    payload = CANDIDATES["A"] if method == "PUT" else None
    status = 201 if method == "PUT" else 200
    returned_body = b"" if method == "PUT" else CANDIDATES["A"]
    calls = []

    def fake_curl(argv, **kwargs):
        calls.append(argv)

        def argument(option):
            return argv[argv.index(option) + 1]

        assert argv[:2] == ["curl", "--disable"]
        assert argument("--url") == url
        assert argument("--request") == method
        assert argument("--config") == "-"
        assert argument("--proto") == "=https"
        assert argument("--retry") == "0"
        assert argument("--max-redirs") == "0"
        assert "--location" not in argv
        assert 0 < float(argument("--max-time")) <= 10
        assert argument("--max-filesize") == "4096"
        assert kwargs["timeout"] == float(argument("--max-time"))
        assert all(token not in item for item in argv)
        assert kwargs["input"] == f'header = "Authorization: Bearer {token}"\n'
        if method == "PUT":
            assert "If-None-Match: *" in argv
            assert "x-ms-blob-type: BlockBlob" in argv
            assert argument("--data-binary").encode("ascii") == payload
        else:
            assert "If-None-Match: *" not in argv
            assert "--data-binary" not in argv

        Path(argument("--dump-header")).write_text(f"HTTP/1.1 {status}\nX-MS-Request-ID: synthese\n")
        Path(argument("--output")).write_bytes(returned_body)
        return subprocess.CompletedProcess(argv, 0, stdout=str(status), stderr="")

    monkeypatch.setattr(subprocess, "run", fake_curl)
    result = request_one_file(url, token, method, payload, monotonic() + 30)

    assert len(calls) == 1
    assert result == HttpResponse(status=status, headers={"x-ms-request-id": "synthese"}, body=returned_body)


def test_main_without_execute_runs_without_external_io():
    assert main([
        "--workspace-id", "12345678-1234-4234-8234-123456789abc",
        "--lakehouse-id", "87654321-4321-4321-8321-cba987654321",
    ]) == 0


def execute_pilot():
    return main([
        "--tenant-id", "12345678-1234-4234-8234-123456789aaa",
        "--workspace-id", "12345678-1234-4234-8234-123456789abc",
        "--lakehouse-id", "87654321-4321-4321-8321-cba987654321",
        "--execute",
    ])


@pytest.mark.parametrize(
    ("curl_version", "session_tenant", "session_user", "expected_calls"),
    [
        ("8.3.0", "12345678-1234-4234-8234-123456789aaa", "writer@example.test", 1),
        ("8.5.0", "12345678-1234-4234-8234-123456789bbb", "writer@example.test", 2),
        ("8.5.0", "12345678-1234-4234-8234-123456789aaa", "other@example.test", 2),
    ],
)
def test_execute_stops_before_requesting_token_if_version_or_identity_mismatches(
    monkeypatch, curl_version, session_tenant, session_user, expected_calls,
):
    calls = []

    def local_process(argv, **kwargs):
        calls.append(argv)
        if argv == ["curl", "--disable", "--version"]:
            return subprocess.CompletedProcess(argv, 0, stdout=f"curl {curl_version}")
        if argv[:3] == ["az", "account", "show"]:
            return subprocess.CompletedProcess(
                argv, 0, stdout=f'{{"user":"{session_user}","tenant":"{session_tenant}"}}',
            )
        pytest.fail("Aucun jeton ni appel OneLake ne devrait être demandé.")

    monkeypatch.setattr("builtins.input", lambda prompt: "writer@example.test")
    monkeypatch.setattr(subprocess, "run", local_process)

    assert execute_pilot() == 1
    assert len(calls) == expected_calls
