"""Prepare and run the restricted DE-03 synthetic Parquet pilot on Linux."""

import argparse
import sqlite3
from pathlib import Path
from time import monotonic
from typing import Protocol
from uuid import UUID

import pyarrow as pa
import pyarrow.parquet as pq

from scripts.check_onelake_conditional_create import ProbeError, storage_token
from src.fabric.onelake_http import BlobTransportError, CurlBlobTransport
from src.fabric.onelake_transfer import (
    BlobTransport,
    OneLakeProtocolError,
    OneLakeTransferStore,
    TransferBudget,
    TransferBudgetExceeded,
)
from src.fabric.pilot_state import PilotStateError, open_pilot_state
from src.fabric.retry import RetryPolicy, TransientReadError
from src.fabric.simulation import FabricScope, RunEvent, RunLedger
from src.fabric.transfer import TransferConflict, TransferResult, TransientWriteError, transfer_export
from src.fabric.transfer_manifest import ExportArtifact

DATASET = "de03-ventes"
CONTRACT_VERSION = "de03-pilote-v1"
MAX_PARQUET_BYTES = 64 * 1024
PILOT_BUDGET = TransferBudget(max_calls=10, max_total_bytes=512 * 1024)
PILOT_POLICY = RetryPolicy(max_attempts=1, timeout_seconds=PILOT_BUDGET.total_seconds)


class PilotRunState(RunLedger, Protocol):
    @property
    def run_id(self) -> str: ...

    @property
    def content(self) -> bytes: ...


def _reference_table() -> pa.Table:
    return pa.table({"id": [1, 2, 3], "montant": [10, 20, 30]})


def prepare_artifact() -> bytes:
    buffer = pa.BufferOutputStream()
    pq.write_table(_reference_table(), buffer)
    return buffer.getvalue().to_pybytes()


def _validate_artifact(content: bytes) -> None:
    if content != prepare_artifact():
        raise PilotStateError(
            "Les octets préparés diffèrent de la fixture synthétique. Vérifiez la version de PyArrow."
        )


def _check_history(state: PilotRunState, scope: FabricScope) -> bool:
    history = state.history(scope, state.run_id)
    if any(event.stage == "UNVERIFIED_WRITE" for event in history):
        raise PilotStateError("L’exclusivité d’une écriture précédente est à vérifier manuellement.")
    markers = [event.stage for event in history if event.stage in ("PILOT_STARTED", "PILOT_FINISHED")]
    if markers and markers[-1] == "PILOT_STARTED":
        raise PilotStateError("Un lancement précédent s’est interrompu. Inspecter le run avant de le reprendre.")
    return any(event.stage in ("PUBLISHED", "RECONCILED") for event in history)


def run_pilot(
    state: PilotRunState, scope: FabricScope, transport: BlobTransport,
) -> TransferResult:
    replay = _check_history(state, scope)
    _validate_artifact(state.content)
    store = OneLakeTransferStore(
        allowed_scope=scope,
        allowed_run_id=state.run_id,
        transport=transport,
        write_approved=not replay,
        budget=PILOT_BUDGET,
    )
    artifact = ExportArtifact("ventes", state.content, 3, {"montant": 60})
    state.record(scope, RunEvent(state.run_id, "PILOT_STARTED"))
    try:
        result = transfer_export(
            store, scope, state.run_id, CONTRACT_VERSION, (artifact,),
            approved=True, ledger=state, max_bytes=MAX_PARQUET_BYTES, policy=PILOT_POLICY,
        )
    except (OSError, ValueError, TransferBudgetExceeded):
        if store.usage.write_requests == 0:
            state.record(scope, RunEvent(state.run_id, "PILOT_FINISHED"))
        raise
    state.record(scope, RunEvent(state.run_id, "PILOT_FINISHED"))
    usage = store.usage
    print(
        f"Requêtes · {usage.requests} · écritures · {usage.write_requests} "
        f"· octets de corps imputés · {usage.charged_body_bytes}"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--tenant-id", required=True, type=UUID)
    parser.add_argument("--workspace-id", required=True, type=UUID)
    parser.add_argument("--lakehouse-id", required=True, type=UUID)
    parser.add_argument("--execute", action="store_true", help="Exécuter le transfert Parquet autorisé.")
    options = parser.parse_args(argv)
    scope = FabricScope(
        str(options.tenant_id), str(options.workspace_id), str(options.lakehouse_id), DATASET,
    )

    try:
        with open_pilot_state(
            options.state_dir, scope, prepare_artifact=None if options.execute else prepare_artifact,
        ) as state:
            print(f"Run · {state.run_id}", flush=True)
            print(f"Dossier OneLake · Files/de03-pilote/{DATASET}/{state.run_id}/objects", flush=True)
            if not options.execute:
                print("Préparation locale terminée · 3 lignes synthétiques · total 60")
                return 0
            _check_history(state, scope)
            account = input("Compte DE03Writer attendu (adresse de connexion) : ").strip()
            token = storage_token(account, options.tenant_id, monotonic() + 30)
            result = run_pilot(state, scope, CurlBlobTransport(token))
            print(f"Résultat · {result.status} · SHA-256 du manifeste · {result.manifest_sha256}")
    except (
        ProbeError, PilotStateError, BlobTransportError, OneLakeProtocolError, TransferConflict,
        TransientReadError, TransientWriteError, TransferBudgetExceeded, PermissionError, TimeoutError,
    ) as error:
        print(f"Pilote arrêté · {error}")
        return 1
    except (OSError, ValueError, sqlite3.Error, EOFError):
        print("Pilote arrêté · impossible de lire la configuration ou le journal local.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
