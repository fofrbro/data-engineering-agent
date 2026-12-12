"""Simulation locale de soumission et de suivi des notebooks du lot DE-04."""

from dataclasses import dataclass, replace
from threading import Lock
from typing import Literal, Protocol
from uuid import uuid4

from src.fabric.simulation import FabricScope, _validate_segment


NotebookStatus = Literal["PENDING", "RUNNING", "SUCCEEDED", "FAILED", "CANCELLED", "DEDUPED"]
_TERMINAL_STATUSES = {"SUCCEEDED", "FAILED", "CANCELLED", "DEDUPED"}
_STATUSES = {"PENDING", "RUNNING"} | _TERMINAL_STATUSES


@dataclass(frozen=True)
class NotebookTarget:
    scope: FabricScope
    notebook_id: str

    def __post_init__(self) -> None:
        _validate_segment(self.notebook_id)


@dataclass(frozen=True)
class NotebookJob:
    target: NotebookTarget
    run_id: str
    job_id: str
    status: NotebookStatus
    poll_not_before: float | None = None


class NotebookSubmissionUnknown(OSError):
    """Le job a pu être créé sans retour exploitable de la soumission."""


class NotebookJobRunner(Protocol):
    def submit(self, target: NotebookTarget, run_id: str) -> NotebookJob: ...

    def find(self, target: NotebookTarget, run_id: str) -> tuple[NotebookJob, ...]: ...

    def observe(self, target: NotebookTarget, job_id: str) -> NotebookJob: ...


class LocalNotebookRunner:
    """Double en mémoire avec progression et perte de réponse injectables."""

    def __init__(
        self,
        *,
        allowed_target: NotebookTarget,
        statuses: tuple[NotebookStatus, ...] = ("PENDING", "RUNNING", "SUCCEEDED"),
        lose_submit_response: bool = False,
    ) -> None:
        statuses = tuple(statuses)
        if not statuses or any(status not in _STATUSES for status in statuses):
            raise ValueError("La simulation requiert au moins un statut de job valide.")
        if any(status in _TERMINAL_STATUSES for status in statuses[:-1]):
            raise ValueError("Un statut terminal doit clore la séquence de simulation.")
        self._target = allowed_target
        self._statuses = statuses
        self._lose_submit_response = lose_submit_response
        self._jobs: dict[str, NotebookJob] = {}
        self._job_by_run: dict[str, str] = {}
        self._positions: dict[str, int] = {}
        self._lock = Lock()

    def _authorize(self, target: NotebookTarget) -> None:
        if target != self._target:
            raise PermissionError("Opération hors du périmètre du notebook simulé.")

    def submit(self, target: NotebookTarget, run_id: str) -> NotebookJob:
        self._authorize(target)
        _validate_segment(run_id)
        with self._lock:
            if run_id in self._job_by_run:
                raise ValueError("Le run a déjà un job dans ce notebook.")
            job_id = f"job-{uuid4().hex}"
            job = NotebookJob(target, run_id, job_id, self._statuses[0])
            self._jobs[job_id] = job
            self._job_by_run[run_id] = job_id
            self._positions[job_id] = 0
            if self._lose_submit_response:
                raise NotebookSubmissionUnknown("La réponse de soumission a été perdue.")
            return job

    def find(self, target: NotebookTarget, run_id: str) -> tuple[NotebookJob, ...]:
        self._authorize(target)
        _validate_segment(run_id)
        with self._lock:
            job_id = self._job_by_run.get(run_id)
            return (self._jobs[job_id],) if job_id is not None else ()

    def observe(self, target: NotebookTarget, job_id: str) -> NotebookJob:
        self._authorize(target)
        _validate_segment(job_id)
        with self._lock:
            job = self._jobs[job_id]
            position = min(self._positions[job_id] + 1, len(self._statuses) - 1)
            job = replace(job, status=self._statuses[position])
            self._jobs[job_id] = job
            self._positions[job_id] = position
            return job
