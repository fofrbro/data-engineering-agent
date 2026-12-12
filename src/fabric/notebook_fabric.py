"""Adapter for the Fabric job scheduler with explicit notebook scope."""

import json
import math
import re
from collections.abc import Callable
from threading import Lock
from time import monotonic, time
from typing import Protocol
from uuid import UUID

from src.fabric.fabric_jobs_http import FabricResponse, FabricTransportError
from src.fabric.notebook_orchestration import NotebookProtocolError
from src.fabric.notebook_simulation import (
    NotebookJob,
    NotebookStatus,
    NotebookSubmissionUnknown,
    NotebookTarget,
)
from src.fabric.retry import TransientReadError
from src.fabric.simulation import _validate_segment

_JOB_TYPE = "RunNotebook"
_ORIGIN = "https://api.fabric.microsoft.com"
_STATUSES: dict[str, NotebookStatus] = {
    "NotStarted": "PENDING",
    "InProgress": "RUNNING",
    "Completed": "SUCCEEDED",
    "Failed": "FAILED",
    "Cancelled": "CANCELLED",
    "Deduped": "DEDUPED",
}


class FabricJobProtocolError(NotebookProtocolError):
    """Fabric returned an invalid status or inconsistent job reference."""


class FabricJobBudgetExceeded(RuntimeError):
    """This adapter has exhausted its time or request budget."""


class FabricJobTransport(Protocol):
    def request(self, method: str, url: str, *, timeout_seconds: float) -> FabricResponse: ...


def _guid(value: str) -> str:
    try:
        normalized = str(UUID(value))
        if value.lower() == normalized:
            return normalized
    except (ValueError, TypeError, AttributeError):
        pass
    raise FabricJobProtocolError("L’identifiant Fabric doit être un GUID canonique.")


def _retry_after(response: FabricResponse) -> int | None:
    value = response.headers.get("retry-after", "")
    if re.fullmatch(r"[0-9]{1,10}", value):
        return int(value)
    return None


class FabricNotebookRunner:
    """One explicit notebook and run. The caller supplies the approved identity."""

    def __init__(
        self,
        *,
        allowed_target: NotebookTarget,
        allowed_run_id: str,
        transport: FabricJobTransport,
        submit_approved: bool = False,
        wall_clock: Callable[[], float] = time,
        request_timeout_seconds: float = 10,
        total_seconds: float = 120,
        max_requests: int = 20,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        _guid(allowed_target.scope.tenant)
        workspace = _guid(allowed_target.scope.workspace)
        _guid(allowed_target.scope.lakehouse)
        self._item_id = _guid(allowed_target.notebook_id)
        _validate_segment(allowed_run_id)
        if type(max_requests) is not int or max_requests < 1:
            raise ValueError("Le nombre maximal de requêtes doit être un entier positif.")
        if not all(math.isfinite(seconds) and seconds > 0 for seconds in (request_timeout_seconds, total_seconds)):
            raise ValueError("Les délais des requêtes Fabric doivent être finis et positifs.")
        self._target = allowed_target
        self._run_id = allowed_run_id
        self._transport = transport
        self._root = f"{_ORIGIN}/v1/workspaces/{workspace}/items/{self._item_id}/jobs"
        self._submit_approved = submit_approved is True
        self._submission_started = False
        self._request_timeout = request_timeout_seconds
        self._max_requests = max_requests
        self._requests = 0
        self._wall_clock = wall_clock
        self._clock = clock
        self._deadline = clock() + total_seconds
        self._lock = Lock()

    def _authorize(self, target: NotebookTarget, run_id: str) -> None:
        if target != self._target or run_id != self._run_id:
            raise PermissionError("Opération hors du notebook ou du run Fabric autorisé.")

    def _request(self, method: str, url: str) -> FabricResponse:
        with self._lock:
            start = self._clock()
            timeout = min(self._request_timeout, self._deadline - start)
            if timeout <= 0 or self._requests >= self._max_requests:
                raise FabricJobBudgetExceeded("Le budget de requêtes Fabric est épuisé.")
            self._requests += 1
        response = self._transport.request(method, url, timeout_seconds=timeout)
        # A late submission receipt still identifies the job. A late observation
        # can wait for another read of the same job.
        if method == "GET" and self._clock() >= start + timeout:
            raise TransientReadError(
                "Observation Fabric reçue après son échéance.",
                retry_after_seconds=_retry_after(response),
            )
        return response

    def _receipt(self, response: FabricResponse) -> NotebookJob:
        location = response.headers.get("location", "")
        prefix = f"{self._root}/instances/"
        try:
            if not location.startswith(prefix):
                raise FabricJobProtocolError("Référence de job Fabric hors du périmètre.")
            job_id = _guid(location.removeprefix(prefix))
            delay = _retry_after(response)
            received_at = self._wall_clock()
            if delay is None or not math.isfinite(received_at) or received_at < 0:
                raise FabricJobProtocolError("Délai initial de suivi Fabric invalide.")
        except FabricJobProtocolError:
            raise NotebookSubmissionUnknown("La référence ou le délai du job Fabric n’est pas exploitable.") from None
        return NotebookJob(self._target, self._run_id, job_id, "PENDING", received_at + delay)

    def submit(self, target: NotebookTarget, run_id: str) -> NotebookJob:
        self._authorize(target, run_id)
        if not self._submit_approved:
            raise PermissionError("Le lancement Fabric doit être explicitement autorisé.")
        with self._lock:
            if self._submission_started:
                raise NotebookSubmissionUnknown("Une tentative de lancement a déjà utilisé cet adaptateur.")
            self._submission_started = True
        try:
            response = self._request("POST", f"{self._root}/{_JOB_TYPE}/instances")
        except FabricTransportError:
            raise NotebookSubmissionUnknown("La réponse au lancement Fabric a été perdue.") from None
        if response.status in (401, 403):
            raise PermissionError(f"Lancement Fabric refusé (HTTP {response.status}).")
        if response.status != 202:
            raise NotebookSubmissionUnknown(f"Lancement Fabric non confirmé (HTTP {response.status}).")
        return self._receipt(response)

    def find(self, target: NotebookTarget, run_id: str) -> tuple[NotebookJob, ...]:
        """The public list contract cannot prove a client run association."""
        self._authorize(target, run_id)
        return ()

    def observe(self, target: NotebookTarget, job_id: str) -> NotebookJob:
        self._authorize(target, self._run_id)
        job_id = _guid(job_id)
        try:
            response = self._request("GET", f"{self._root}/instances/{job_id}")
        except FabricTransportError:
            raise TransientReadError("Lecture du job Fabric interrompue.") from None
        if response.status in (401, 403):
            raise PermissionError(f"Lecture du job Fabric refusée (HTTP {response.status}).")
        if response.status == 429 or response.status == 408 or 500 <= response.status < 600:
            delay = _retry_after(response)
            if response.status == 429 and delay is None:
                raise FabricJobProtocolError("Fabric a limité le suivi sans délai exploitable.")
            raise TransientReadError(
                f"Suivi Fabric temporairement indisponible (HTTP {response.status}).",
                retry_after_seconds=delay,
            )
        if response.status != 200:
            raise FabricJobProtocolError(f"Réponse de suivi Fabric inattendue (HTTP {response.status}).")
        try:
            result = json.loads(response.body)
            if (
                _guid(result["id"]) != job_id
                or _guid(result["itemId"]) != self._item_id
                or result["jobType"] != _JOB_TYPE
            ):
                raise ValueError
            status = _STATUSES[result["status"]]
        except (ValueError, KeyError, TypeError, RecursionError):
            raise FabricJobProtocolError("L’état reçu ne correspond pas au job Fabric attendu.") from None
        return NotebookJob(target, self._run_id, job_id, status)
