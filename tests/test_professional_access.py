from contextlib import closing
import json
from pathlib import Path
import socket
import sqlite3
from time import time
from types import SimpleNamespace
from uuid import UUID
from zipfile import ZipFile

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api import SAMPLES_BY_KEY, create_professional_app
from scripts.check_professional_entra import (
    PilotError, check_accounts, check_approval, check_execution, check_limits, check_server,
)
from src.demo.samples import Sample
from src.fabric import private_sqlite
from src.professional_access import EntraAccess
from src.professional_limits import ProfessionalLimits
from src import professional_reviews


TENANT = "7d6a467c-72a1-4de6-b4fb-2b64aa937a3b"
AUDIENCE = "12345678-1234-4234-8234-123456789abc"
CLIENT_ID = "e5400e94-07d2-485c-a220-965ebeadf1a2"
ALPHA = "87654321-4321-4321-8321-cba987654321"
BETA = "5e8ce349-bc89-4512-9aa4-c340b883129c"
NOT_ALLOWED = "fa26cc11-ade9-4444-8111-c23142dda7bd"
ISSUER = f"https://login.microsoftonline.com/{TENANT}/v2.0"
KEY_ID = "fixture-rsa"


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def unexpected_network(*args, **kwargs):
        pytest.fail("Ces tests doivent utiliser uniquement les clés synthétiques locales.")

    monkeypatch.setattr(socket.socket, "connect", unexpected_network)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_network)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_network)


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def access(tmp_path, monkeypatch, signing_key):
    provider = EntraAccess(
        tenant_id=TENANT,
        audience=AUDIENCE,
        client_id=CLIENT_ID,
        allowed_users=[ALPHA, BETA],
        approver_users=(BETA,),
        workspace_root=tmp_path / "workspaces",
    )

    def find_key(kid):
        assert kid == KEY_ID
        return SimpleNamespace(key=signing_key.public_key())

    monkeypatch.setattr(provider._jwks, "get_signing_key", find_key)
    return provider


def bearer(key, *, removed_claim=None, **claims):
    now = int(time())
    payload = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "azp": CLIENT_ID,
        "tid": TENANT,
        "oid": ALPHA,
        "sub": "synthetic-subject",
        "ver": "2.0",
        "iat": now,
        "nbf": now - 60,
        "exp": now + 600,
        "scp": "DataEngineering.Access",
        **claims,
    }
    if removed_claim is not None:
        del payload[removed_claim]
    return "Bearer " + jwt.encode(payload, key, algorithm="RS256", headers={"kid": KEY_ID})


@pytest.mark.parametrize("authorization", [None, "", "Basic c3ludGhldGlj", "Bearer", "Bearer invalid"])
def test_professional_access_requires_a_valid_bearer_token(access, authorization):
    with pytest.raises(HTTPException) as error:
        access.workspace(authorization)

    assert error.value.status_code == 401
    assert error.value.headers == {"WWW-Authenticate": "Bearer"}


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://issuer.example.invalid/v2.0"},
        {"aud": NOT_ALLOWED},
        {"tid": NOT_ALLOWED},
        {"oid": "not-a-uuid"},
        {"ver": "1.0"},
        {"exp": 1},
        {"nbf": 4_102_444_800},
    ],
)
def test_professional_access_rejects_wrong_identity_context_or_validity(access, signing_key, claims):
    with pytest.raises(HTTPException) as error:
        access.workspace(bearer(signing_key, **claims))

    assert error.value.status_code == 401


@pytest.mark.parametrize("missing", ["oid", "sub", "exp"])
def test_professional_access_rejects_incomplete_identity(access, signing_key, missing):
    with pytest.raises(HTTPException) as error:
        access.workspace(bearer(signing_key, removed_claim=missing))

    assert error.value.status_code == 401


def test_professional_access_rejects_signature_from_another_key(access):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    with pytest.raises(HTTPException) as error:
        access.workspace(bearer(other_key))

    assert error.value.status_code == 401


@pytest.mark.parametrize(
    "claims", [{"oid": NOT_ALLOWED}, {"scp": "DataEngineering.Read"}, {"azp": NOT_ALLOWED}],
)
def test_professional_access_denies_an_unassigned_user_scope_or_client(access, signing_key, claims):
    with pytest.raises(HTTPException) as error:
        access.workspace(bearer(signing_key, **claims))

    assert error.value.status_code == 403


@pytest.mark.parametrize(
    ("failure", "status"),
    [(jwt.PyJWKClientError, 401), (jwt.PyJWKClientConnectionError, 503)],
)
def test_professional_access_fails_closed_when_signing_key_cannot_be_resolved(
    access, signing_key, monkeypatch, failure, status,
):
    def unresolved(kid):
        raise failure("détail synthétique du fournisseur de clés")

    monkeypatch.setattr(access._jwks, "get_signing_key", unresolved)
    with pytest.raises(HTTPException) as error:
        access.workspace(bearer(signing_key))

    assert error.value.status_code == status
    assert "détail synthétique" not in error.value.detail


def test_professional_access_provides_distinct_stable_workspaces(access, signing_key):
    alpha = access.workspace(bearer(signing_key, oid=ALPHA, sub="synthetic-alpha"))
    beta = access.workspace(bearer(signing_key, oid=BETA, sub="synthetic-beta"))
    alpha_again = access.workspace(bearer(signing_key, oid=ALPHA, sub="synthetic-alpha"))

    assert alpha_again is alpha
    assert alpha is not beta
    assert alpha.upload_dir != beta.upload_dir
    assert alpha.archive_dir != beta.archive_dir
    assert alpha.service is not beta.service
    assert alpha.sessions is not beta.sessions
    assert alpha.llm_client is beta.llm_client is None


def test_professional_routes_select_plans_using_the_verified_identity(access, signing_key):
    with TestClient(create_professional_app(access)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/files").status_code == 401
        created = []
        for user, sample in ((ALPHA, "ventes"), (BETA, "rejet")):
            authenticate = {"Authorization": bearer(signing_key, oid=user)}
            batch = client.post(f"/api/samples/{sample}", headers=authenticate)
            assert batch.status_code == 200
            file_id = batch.json()["file_id"]
            plan = client.post("/api/workflow/plan", json={"file_id": file_id}, headers=authenticate)
            assert plan.status_code == 200
            created.append((authenticate, file_id, plan.json()["plans"][0]))

        for own, other in (created, created[::-1]):
            authenticate, file_id, plan = own
            other_plan = other[2]
            own_response = client.get(f"/api/workflow/{plan['plan_id']}", headers=authenticate)
            assert own_response.status_code == 200
            assert own_response.json() == plan
            files = client.get("/api/files", headers=authenticate).json()["files"]
            assert [item["file_id"] for item in files] == [file_id]
            inaccessible = client.get(f"/api/workflow/{other_plan['plan_id']}", headers=authenticate)
            absent = client.get("/api/workflow/nonexistent", headers=authenticate)
            assert inaccessible.status_code == absent.status_code == 404
            assert inaccessible.json() == absent.json()
            foreign_batch = client.post("/api/workflow/plan", json={"file_id": other[1]}, headers=authenticate)
            assert foreign_batch.status_code == 404
            assert client.post(f"/api/workflow/{plan['plan_id']}/execute", headers=authenticate).status_code == 409
            assert client.post("/api/contracts/approve", headers=authenticate).status_code == 404


def test_local_pilot_checks_two_accounts_without_reporting_identifiers(access, signing_key, capsys):
    with TestClient(create_professional_app(access)) as client:
        check_server(client)
        first = bearer(signing_key, oid=ALPHA).removeprefix("Bearer ")
        second = bearer(signing_key, oid=BETA).removeprefix("Bearer ")
        check_accounts(client, first, second)

    output = capsys.readouterr().out
    assert "Sans jeton · HTTP 401" in output
    assert output.count("plan propre HTTP 200 · plan de l’autre compte HTTP 404") == 2
    assert all(value not in output for value in (first, second, ALPHA, BETA))


def test_local_pilot_distinguishes_capacity_and_rate_rejections(access, signing_key, capsys):
    limits = ProfessionalLimits(
        body_bytes=1024, requests_per_minute=6, global_requests_per_minute=8,
        batches_per_account=1, plans_per_account=1,
    )
    with TestClient(create_professional_app(access, limits=limits)) as client:
        first = bearer(signing_key, oid=ALPHA).removeprefix("Bearer ")
        second = bearer(signing_key, oid=BETA).removeprefix("Bearer ")
        check_server(client)
        check_limits(client, first, second)

    output = capsys.readouterr().out
    assert "1 025 octets HTTP 413" in output
    assert "suivants HTTP 429" in output
    assert "compte B encore admis · quota global HTTP 429" in output
    assert all(value not in output for value in (first, second, ALPHA, BETA))


def test_professional_rate_is_consumed_by_the_verified_account(access, signing_key):
    limits = ProfessionalLimits(requests_per_minute=2, global_requests_per_minute=3)
    alpha = {"Authorization": bearer(signing_key, oid=ALPHA)}
    beta = {"Authorization": bearer(signing_key, oid=BETA)}
    with TestClient(create_professional_app(access, limits=limits)) as client:
        assert client.get("/api/files").status_code == 401
        assert client.get("/api/files", headers=alpha).status_code == 200
        assert client.get("/api/files", headers=alpha).status_code == 200
        limited = client.post("/api/samples/ventes", headers=alpha)
        assert limited.status_code == 429
        assert 1 <= int(limited.headers["Retry-After"]) <= 60
        assert client.get("/api/files", headers=beta).status_code == 200
        assert client.post("/api/samples/ventes", headers=beta).status_code == 429
    for headers in (alpha, beta):
        assert not access.workspace(headers["Authorization"]).sessions


def test_professional_capacity_checks_grouped_plans_before_publishing(access, signing_key, monkeypatch, tmp_path):
    mixed = tmp_path / "mixed.zip"
    with ZipFile("data/samples/orders.zip") as original, ZipFile(mixed, "w") as archive:
        archive.writestr("commandes.csv", original.read("2019.csv"))
        archive.writestr("stock.csv", "article,quantite\nA,2\nB,3\n")
    monkeypatch.setitem(SAMPLES_BY_KEY, "mixed", Sample("mixed", str(mixed), "Mixte", "Exemple synthétique"))
    limits = ProfessionalLimits(batches_per_account=1, plans_per_account=1)
    alpha = {"Authorization": bearer(signing_key, oid=ALPHA)}
    beta = {"Authorization": bearer(signing_key, oid=BETA)}
    with TestClient(create_professional_app(access, limits=limits)) as client:
        homogeneous = client.post("/api/samples/orders_zip", headers=alpha).json()
        plan = {"file_id": homogeneous["file_id"]}
        accepted = client.post("/api/workflow/plan", headers=alpha, json=plan)
        assert accepted.status_code == 200
        assert len(accepted.json()["plans"]) == 1
        assert client.post("/api/workflow/plan", headers=alpha, json=plan).status_code == 429
        assert client.post("/api/samples/ventes", headers=alpha).status_code == 429

        mixed_batch = client.post("/api/samples/mixed", headers=beta).json()
        beta_workspace = access.workspace(beta["Authorization"])
        original_artifacts = set(beta_workspace.upload_dir.iterdir())
        assert client.post(
            "/api/workflow/plan", headers=beta, json={"file_id": mixed_batch["file_id"]},
        ).status_code == 429
        assert beta_workspace.service.plan_count == 0
        assert set(beta_workspace.upload_dir.iterdir()) == original_artifacts
        assert not list(Path(beta_workspace.service.contracts_dir).iterdir())


@pytest.mark.parametrize("confirmation", ["APPROUVER", ""])
def test_local_pilot_waits_for_confirmation_before_approval(access, signing_key, capsys, monkeypatch, confirmation):
    author, reviewer = (bearer(signing_key, oid=user).removeprefix("Bearer ") for user in (ALPHA, BETA))
    with TestClient(create_professional_app(access)) as client:
        plan_id, _ = check_accounts(client, author, reviewer)
        monkeypatch.setattr("builtins.input", lambda prompt: confirmation)
        arguments = {
            "tenant": UUID(TENANT), "approver": UUID(BETA), "plan_id": plan_id,
            "author_token": author, "approver_token": reviewer,
        }
        if confirmation:
            check_approval(client, **arguments)
        else:
            with pytest.raises(PilotError, match="Approbation interrompue"):
                check_approval(client, **arguments)
        plan = client.get(
            f"/api/workflow/{plan_id}", headers={"Authorization": f"Bearer {author}"},
        ).json()
        assert ("contract_approval" in plan) == bool(confirmation)

    output = capsys.readouterr().out
    assert "Contrat synthétique présenté au compte B." in output
    assert ("compte B confirmé" in output) == bool(confirmation)
    assert all(value not in output for value in (author, reviewer, TENANT, ALPHA, BETA, plan_id))


@pytest.mark.parametrize("confirmation", ["APPROUVER", ""])
def test_local_pilot_executes_only_after_confirmation(access, signing_key, capsys, monkeypatch, confirmation):
    author, reviewer = (bearer(signing_key, oid=user).removeprefix("Bearer ") for user in (ALPHA, BETA))
    with TestClient(create_professional_app(access)) as client:
        plan_id, _ = check_accounts(client, author, reviewer)
        monkeypatch.setattr("builtins.input", lambda prompt: confirmation)
        arguments = {
            "tenant": UUID(TENANT), "approver": UUID(BETA), "plan_id": plan_id,
            "author_token": author, "approver_token": reviewer,
        }
        if confirmation:
            check_execution(client, **arguments)
        else:
            with pytest.raises(PilotError, match="Approbation interrompue"):
                check_execution(client, **arguments)
    workspace = access.workspace(f"Bearer {author}")
    execution_directory = workspace.upload_dir.parent / "executions" / plan_id
    assert execution_directory.is_dir() == bool(confirmation)
    if confirmation:
        assert len((execution_directory / "audit.jsonl").read_text().splitlines()) == 1

    output = capsys.readouterr().out
    assert "Avant approbation · compte A HTTP 409" in output
    assert ("compte A HTTP 200 · SUCCESS · INGEST" in output) == bool(confirmation)
    assert ("même identifiant d’exécution" in output) == bool(confirmation)
    assert all(value not in output for value in (author, reviewer, TENANT, ALPHA, BETA, plan_id))


def test_contract_approval_records_only_the_assigned_reviewer_and_revision(access, signing_key, monkeypatch):
    author = {"Authorization": bearer(signing_key, oid=ALPHA)}
    reviewer = {"Authorization": bearer(signing_key, oid=BETA)}
    with TestClient(create_professional_app(access)) as client:
        batch = client.post("/api/samples/ventes", headers=author).json()
        plan = client.post("/api/workflow/plan", headers=author, json=batch).json()["plans"][0]
        unrelated = client.post("/api/workflow/plan", headers=author, json=batch).json()["plans"][0]
        path = f"/api/workflow/{plan['plan_id']}"
        assign = f"{path}/assign-approver"
        approve = f"{path}/approve-contract"
        view = f"{path}/contract-review"

        assert client.get(view, headers=reviewer).status_code == 404
        assert client.post(assign, headers=author, json={"approver_id": ALPHA}).status_code == 403
        assignment = client.post(assign, headers=author, json={"approver_id": BETA})
        assert assignment.status_code == 200
        proposal = client.get(view, headers=reviewer).json()
        assert proposal == assignment.json()
        assert proposal["contract"]["dataset"] == plan["dataset"]
        assert "source_file" not in proposal["contract"]
        assert client.get(path, headers=reviewer).status_code == 404
        assert client.get(
            f"/api/workflow/{unrelated['plan_id']}/contract-review", headers=reviewer,
        ).status_code == 404

        body = {"contract_revision": proposal["contract_revision"]}
        assert client.post(approve, json=body).status_code == 401
        assert client.post(approve, headers=author, json=body).status_code == 404
        assert client.post(approve, headers=reviewer, json={**body, "reviewer": ALPHA}).status_code == 422
        assert client.post(
            approve, headers=reviewer, json={"contract_revision": "0" * 64},
        ).status_code == 409
        current = access.workspace(author["Authorization"]).service.get(plan["plan_id"])
        with monkeypatch.context() as change:
            change.setitem(current.contract, "description", "Nouvelle description synthétique")
            assert client.post(approve, headers=reviewer, json=body).status_code == 409

        def unavailable_journal(*args, **kwargs):
            raise private_sqlite.PrivateSqliteError("Journal synthétique indisponible.")

        with monkeypatch.context() as failure:
            failure.setattr(private_sqlite, "open_private_sqlite", unavailable_journal)
            assert client.post(approve, headers=reviewer, json=body).status_code == 503
        assert client.get(path, headers=author).json() == plan

        response = client.post(approve, headers=reviewer, json=body)
        assert response.status_code == 200
        decision = response.json()
        assert decision["reviewed_by"] == f"entra:{TENANT}:{BETA}"
        assert decision["contract_revision"] == body["contract_revision"]
        assert decision["status"] == "VALIDATED"
        assert client.post(approve, headers=reviewer, json=body).json() == decision
        assert client.get(path, headers=author).json()["contract_approval"] == decision
        assert client.post(f"{path}/execute", headers=reviewer).status_code == 404
        with monkeypatch.context() as change:
            change.setitem(current.contract, "description", "Autre révision synthétique")
            assert client.post(f"{path}/execute", headers=author).status_code == 409

        # Le moteur doit lire le contrat du reçu, même si la proposition par dataset a changé.
        Path(current.contract_path).write_text("{}", encoding="utf-8")
        execution = client.post(f"{path}/execute", headers=author)
        assert execution.status_code == 200
        result = execution.json()
        assert result["final_status"] == "SUCCESS"
        assert result["decision"] == "INGEST"
        assert result["contract_revision"] == decision["contract_revision"]
        assert client.post(f"{path}/execute", headers=author).json() == result

    root = access.workspace(author["Authorization"]).upload_dir.parent
    with closing(sqlite3.connect(root / "contract_reviews" / "approvals.sqlite3")) as connection:
        [(saved_decision, saved_contract)] = connection.execute("SELECT decision, contract FROM approvals").fetchall()
        [(saved_execution,)] = connection.execute("SELECT result FROM executions").fetchall()
    assert json.loads(saved_decision) == decision
    assert json.loads(saved_contract)["review"]["reviewed_by"] == decision["reviewed_by"]
    assert json.loads(saved_execution) == result
    run_root = root / "executions" / plan["plan_id"]
    assert (run_root / "contract.json").is_file()
    [line] = (run_root / "audit.jsonl").read_text().splitlines()
    audit = json.loads(line)
    assert audit["run_id"] == result["run_id"]
    assert audit["professional_execution"] == {
        "executed_by": f"entra:{TENANT}:{ALPHA}",
        "reviewed_by": decision["reviewed_by"],
        "contract_revision": decision["contract_revision"],
    }


def test_professional_execution_does_not_repeat_a_partial_attempt(access, signing_key, monkeypatch):
    author = {"Authorization": bearer(signing_key, oid=ALPHA)}
    reviewer = {"Authorization": bearer(signing_key, oid=BETA)}
    engine_calls = []

    def interrupted(plan, *, output_root, audit_path, professional_context):
        engine_calls.append(plan.plan_id)
        output_root.mkdir()
        (output_root / "partial.txt").write_text("sortie synthétique", encoding="utf-8")
        raise OSError("Interruption synthétique.")

    monkeypatch.setattr(professional_reviews, "execute_plan", interrupted)
    with TestClient(create_professional_app(access)) as client:
        batch = client.post("/api/samples/ventes", headers=author).json()
        plan = client.post("/api/workflow/plan", headers=author, json=batch).json()["plans"][0]
        path = f"/api/workflow/{plan['plan_id']}"
        assignment = client.post(f"{path}/assign-approver", headers=author, json={"approver_id": BETA})
        approved = client.post(
            f"{path}/approve-contract", headers=reviewer,
            json={"contract_revision": assignment.json()["contract_revision"]},
        )
        assert approved.status_code == 200
        assert client.post(f"{path}/execute", headers=author).status_code == 503
        assert client.post(f"{path}/execute", headers=author).status_code == 409
        assert engine_calls == [plan["plan_id"]]

    root = access.workspace(author["Authorization"]).upload_dir.parent
    with closing(sqlite3.connect(root / "contract_reviews" / "approvals.sqlite3")) as connection:
        assert connection.execute("SELECT plan_id, result FROM executions").fetchall() == [(plan["plan_id"], None)]
    assert (root / "executions" / plan["plan_id"] / "lake" / "partial.txt").is_file()
