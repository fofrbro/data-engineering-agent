"""OneLake implementation of the bounded, single-run DE-03 transfer store."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Protocol
from uuid import UUID

from src.fabric.onelake_http import BlobResponse, BlobResponseTooLarge, BlobTransportError
from src.fabric.retry import TransientReadError
from src.fabric.simulation import FabricScope, _require_scope, _validate_segment
from src.fabric.transfer import (
    MAX_MANIFEST_BYTES,
    TransferConflict,
    TransientWriteError,
    UnverifiedWriteError,
    _transfer_path_parts,
)

MAX_ARTIFACT_BYTES = 1024 * 1024
ERROR_RESPONSE_BYTES = 4096
CONFLICT_CODES = {(409, "BlobAlreadyExists"), (412, "ConditionNotMet")}


class TransferBudgetExceeded(RuntimeError):
    """The allowed time, requests or bytes for this transfer are exhausted."""


class OneLakeProtocolError(OSError):
    """The response does not establish the required OneLake behavior."""


class OneLakeWriteProtocolError(OneLakeProtocolError, UnverifiedWriteError):
    """The service may have applied the write without preserving exclusivity."""


class BlobTransport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        body: bytes | None,
        max_response_bytes: int,
        timeout_seconds: float,
    ) -> BlobResponse: ...


@dataclass(frozen=True)
class TransferBudget:
    max_calls: int = 32
    max_total_bytes: int = 8 * 1024 * 1024
    max_request_seconds: float = 10
    total_seconds: float = 120

    def __post_init__(self) -> None:
        for value in (self.max_calls, self.max_total_bytes):
            if type(value) is not int or value < 1:
                raise ValueError("Les limites de requêtes et d’octets doivent être des entiers positifs.")
        for seconds in (self.max_request_seconds, self.total_seconds):
            if not math.isfinite(seconds) or seconds <= 0:
                raise ValueError("Les délais du transfert doivent être finis et positifs.")


@dataclass(frozen=True)
class TransferUsage:
    requests: int
    charged_body_bytes: int
    write_requests: int = 0


def _retry_after_seconds(headers: dict[str, str]) -> float | None:
    delays = []
    for name, scale in (("retry-after", 1), ("x-ms-retry-after-ms", 1000)):
        try:
            value = float(headers.get(name, "")) / scale
        except ValueError:
            continue
        if math.isfinite(value) and value >= 0:
            delays.append(value)
    return max(delays, default=None)


def _transient(status: int) -> bool:
    return status in (408, 429) or 500 <= status < 600


class OneLakeTransferStore:
    """Map a single logical DE-03 run to its dedicated OneLake pilot folder.

    Parent directories must exist. After a deadline or transport error, the
    caller can start a new budget to reconcile the same run and export.
    """

    def __init__(
        self,
        *,
        allowed_scope: FabricScope,
        allowed_run_id: str,
        transport: BlobTransport,
        write_approved: bool = False,
        budget: TransferBudget = TransferBudget(),
        clock: Callable[[], float] = monotonic,
    ) -> None:
        UUID(allowed_scope.tenant)
        workspace = UUID(allowed_scope.workspace)
        lakehouse = UUID(allowed_scope.lakehouse)
        _validate_segment(allowed_run_id)
        if allowed_scope.dataset.endswith(".") or allowed_run_id.endswith("."):
            raise ValueError("Les segments OneLake ne peuvent pas se terminer par un point.")
        self._scope = allowed_scope
        self._run_id = allowed_run_id
        self._root = f"https://onelake.blob.fabric.microsoft.com/{workspace}/{lakehouse}/Files/de03-pilote"
        self._transport = transport
        self._write_approved = write_approved is True
        self._budget = budget
        self._clock = clock
        self._deadline = clock() + budget.total_seconds
        self._requests = 0
        self._write_requests = 0
        self._charged_bytes = 0
        self._write_integrity_lost = False
        self._lock = Lock()

    @property
    def allowed_scope(self) -> FabricScope:
        return self._scope

    @property
    def usage(self) -> TransferUsage:
        with self._lock:
            return TransferUsage(self._requests, self._charged_bytes, self._write_requests)

    def _url(self, scope: FabricScope, name: str) -> str:
        _require_scope(self._scope, scope)
        parts = _transfer_path_parts(scope, name)
        if parts[3] != self._run_id:
            raise PermissionError("Opération hors du run OneLake autorisé.")
        return f"{self._root}/" + "/".join(parts[2:])

    def _request(
        self, method: str, url: str, *, response_bytes: int, body: bytes | None = None,
    ) -> BlobResponse:
        headers = {"x-ms-version": "2021-12-02"}
        if body is not None:
            headers.update({
                "If-None-Match": "*",
                "x-ms-blob-type": "BlockBlob",
                "Content-Type": "application/json" if url.endswith("/manifest.json") else "application/octet-stream",
            })
        upload_bytes = len(body) if body is not None else 0
        with self._lock:
            if self._write_integrity_lost:
                raise OneLakeWriteProtocolError("Ce run requiert une inspection manuelle.")
            started = self._clock()
            timeout = min(self._deadline - started, self._budget.max_request_seconds)
            remaining_bytes = self._budget.max_total_bytes - self._charged_bytes - upload_bytes
            receive_limit = min(response_bytes, remaining_bytes)
            if timeout <= 0 or self._requests >= self._budget.max_calls or receive_limit <= 0:
                raise TransferBudgetExceeded("Budget du transfert OneLake épuisé.")

            self._requests += 1
            if method == "PUT":
                self._write_requests += 1
            self._charged_bytes += upload_bytes
            try:
                response = self._transport.request(
                    method, url, headers=headers, body=body,
                    max_response_bytes=receive_limit, timeout_seconds=timeout,
                )
            except BlobTransportError:
                # The actual count might be unknown after an interrupted request.
                self._charged_bytes += receive_limit
                raise
            self._charged_bytes += len(response.body)
            if len(response.body) > receive_limit:
                raise BlobResponseTooLarge("Le transport a dépassé la limite de réception.")
            rejected_headers = response.headers.get("x-ms-rejected-headers")
            unexpected_success = 200 <= response.status < 300 and response.status != 201
            if method == "PUT" and (rejected_headers or unexpected_success):
                self._write_integrity_lost = True
                raise OneLakeWriteProtocolError(
                    f"Création OneLake sans preuve de la précondition (HTTP {response.status})."
                )
            if rejected_headers:
                raise OneLakeProtocolError("OneLake a rejeté un en-tête de lecture.")
            if 300 <= response.status < 400:
                raise OneLakeProtocolError("Redirection OneLake refusée.")
            if self._clock() >= started + timeout:
                raise BlobTransportError("Réponse OneLake reçue après l’échéance.")
            return response

    def read(self, scope: FabricScope, name: str, *, max_bytes: int) -> bytes:
        url = self._url(scope, name)
        if type(max_bytes) is not int or not 0 <= max_bytes <= MAX_ARTIFACT_BYTES:
            raise ValueError("Limite de lecture OneLake invalide.")
        try:
            response = self._request("GET", url, response_bytes=max(ERROR_RESPONSE_BYTES, max_bytes))
        except BlobResponseTooLarge:
            raise TransferConflict("La réponse OneLake dépasse la limite de lecture.") from None
        except BlobTransportError:
            raise TransientReadError("Lecture OneLake interrompue.") from None
        if response.status == 200:
            if len(response.body) > max_bytes:
                raise TransferConflict("Le contenu OneLake relu dépasse la limite attendue.")
            return response.body
        if (response.status, response.code) == (404, "BlobNotFound"):
            raise FileNotFoundError(name)
        if response.status in (401, 403):
            raise PermissionError(f"Lecture OneLake refusée (HTTP {response.status}).")
        if _transient(response.status):
            raise TransientReadError(
                f"Lecture OneLake temporairement indisponible (HTTP {response.status}).",
                retry_after_seconds=_retry_after_seconds(response.headers),
            )
        raise OneLakeProtocolError(f"Réponse de lecture OneLake inattendue (HTTP {response.status}).")

    def create(self, scope: FabricScope, name: str, content: bytes) -> None:
        if not self._write_approved:
            raise PermissionError("Écriture OneLake hors du périmètre approuvé.")
        url = self._url(scope, name)
        limit = MAX_MANIFEST_BYTES if name.endswith("/manifest.json") else MAX_ARTIFACT_BYTES
        if type(content) is not bytes or len(content) > limit:
            raise ValueError("Taille ou type de contenu OneLake invalide.")
        try:
            response = self._request("PUT", url, response_bytes=ERROR_RESPONSE_BYTES, body=content)
        except BlobTransportError:
            raise TransientWriteError("Résultat de création OneLake à réconcilier.") from None
        if response.status == 201:
            return
        if (response.status, response.code) in CONFLICT_CODES:
            raise FileExistsError(name)
        if response.status in (401, 403):
            raise PermissionError(f"Écriture OneLake refusée (HTTP {response.status}).")
        if _transient(response.status):
            raise TransientWriteError(
                f"Résultat de création OneLake à réconcilier (HTTP {response.status}).",
                retry_after_seconds=_retry_after_seconds(response.headers),
            )
        raise OneLakeProtocolError(f"Réponse de création OneLake inattendue (HTTP {response.status}).")
