"""Prepare, submit once, and observe a single DE-04 Fabric notebook pilot."""

import argparse
import math
import sqlite3
from hashlib import sha256
from pathlib import Path
from time import monotonic, time
from uuid import UUID

from scripts.check_onelake_conditional_create import ProbeError, azure_token
from src.fabric.fabric_jobs_http import CurlFabricJobTransport, FabricResponse, FabricTransportError
from src.fabric.notebook_fabric import FabricJobBudgetExceeded, FabricJobProtocolError, FabricNotebookRunner
from src.fabric.notebook_journal import NotebookJournalError, open_notebook_journal
from src.fabric.notebook_orchestration import NotebookBusyError, PollPolicy, run_notebook
from src.fabric.notebook_simulation import NotebookTarget
from src.fabric.simulation import FabricScope

DATASET = RUN_ID = "de04-pilote"
PILOT_POLICY = PollPolicy(max_observations=3, timeout_seconds=30, poll_interval_seconds=5)


def fabric_token(expected_user: str, tenant: UUID, deadline: float) -> str:
    return azure_token(expected_user, tenant, deadline, resource="https://api.fabric.microsoft.com")


class _CountedTransport:
    def __init__(self, transport: CurlFabricJobTransport) -> None:
        self._transport = transport
        self.posts = 0
        self.gets = 0
        self.post_status: int | None = None

    def request(self, method: str, url: str, *, timeout_seconds: float) -> FabricResponse:
        if method == "POST":
            self.posts += 1
        else:
            self.gets += 1
        response = self._transport.request(method, url, timeout_seconds=timeout_seconds)
        if method == "POST":
            self.post_status = response.status
        return response

    def summary(self) -> None:
        print(f"Requêtes · POST {self.posts} · GET {self.gets}")
        if self.post_status is not None:
            print(f"Soumission HTTP · {self.post_status}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--tenant-id", required=True, type=UUID)
    parser.add_argument("--workspace-id", required=True, type=UUID)
    parser.add_argument("--lakehouse-id", required=True, type=UUID)
    parser.add_argument("--notebook-id", required=True, type=UUID)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--submit", action="store_true", help="Soumettre une fois le notebook autorisé.")
    modes.add_argument("--observe", action="store_true", help="Suivre en lecture le job journalisé.")
    args = parser.parse_args(argv)
    identifiers = (args.tenant_id, args.workspace_id, args.lakehouse_id, args.notebook_id)
    if len(set(identifiers)) != len(identifiers):
        print("Pilote arrêté · les identifiants Fabric doivent être distincts.")
        return 1
    tenant, workspace, lakehouse, notebook = map(str, identifiers)
    target = NotebookTarget(FabricScope(tenant, workspace, lakehouse, DATASET), notebook)
    preparing = not (args.submit or args.observe)
    transport = None

    try:
        with open_notebook_journal(args.state_dir, allowed_target=target, create=preparing) as journal:
            if preparing:
                print("Préparation locale terminée · journal du notebook disponible")
                return 0
            history = journal.history(target, RUN_ID)
            if args.submit and history:
                raise NotebookJournalError("Une tentative existe déjà. Utilisez le suivi si un job est lié.")
            if args.observe:
                links = [event.job_id for event in history if event.stage == "JOB_LINKED"]
                if not links:
                    if history:
                        rejected = any(event.stage == "SUBMISSION_REJECTED" for event in history)
                        status = "SUBMISSION_REJECTED" if rejected else "SUBMISSION_UNKNOWN"
                        print(f"État · {status} · aucune référence de job vérifiée")
                    raise NotebookJournalError("Le suivi exige le reçu d’un lancement dans ce journal.")
                if len(links) != 1 or links[0] is None or str(UUID(links[0])) != links[0]:
                    raise NotebookJournalError("Ce journal ne contient pas une référence de job unique et valide.")
            account = input("Compte Fabric de test attendu (adresse de connexion) : ").strip()
            token = fabric_token(account, args.tenant_id, monotonic() + 30)
            transport = _CountedTransport(CurlFabricJobTransport(token))
            runner = FabricNotebookRunner(
                allowed_target=target, allowed_run_id=RUN_ID, transport=transport,
                submit_approved=args.submit, max_requests=1 if args.submit else 3, total_seconds=30,
            )
            result = run_notebook(
                runner, journal, target, RUN_ID, approved=True, follow=args.observe, policy=PILOT_POLICY,
            )
            print(f"État · {result.status}")
            if result.job_id is not None:
                fingerprint = sha256(result.job_id.encode("ascii")).hexdigest()[:12]
                print(f"Empreinte du job · {fingerprint}")
            if result.status == "PENDING" and result.job_id is not None:
                earliest = max(
                    (event.poll_not_before for event in journal.history(target, RUN_ID)
                     if event.job_id == result.job_id and event.poll_not_before is not None),
                    default=0,
                )
                print(f"Délai avant suivi · {math.ceil(max(0, earliest - time()))} s")
            return 0 if result.status in ("PENDING", "SUCCEEDED") else 1
    except (
        ProbeError, NotebookJournalError, NotebookBusyError, FabricTransportError,
        FabricJobBudgetExceeded, FabricJobProtocolError, PermissionError,
    ) as error:
        print(f"Pilote arrêté · {error}")
        return 1
    except (OSError, sqlite3.Error, ValueError, EOFError):
        print("Pilote arrêté · vérifiez les identifiants et le journal local.")
        return 1
    finally:
        if transport is not None:
            transport.summary()


if __name__ == "__main__":
    raise SystemExit(main())
