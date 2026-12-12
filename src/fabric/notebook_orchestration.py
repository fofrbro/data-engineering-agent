"""Orchestration DE-04 sans relance automatique d’une soumission incertaine."""

import math
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from threading import Lock
from time import monotonic, sleep as wait, time
from typing import Literal, Protocol

from src.fabric.notebook_simulation import (
    NotebookJob,
    NotebookJobRunner,
    NotebookStatus,
    NotebookSubmissionUnknown,
    NotebookTarget,
    _STATUSES,
    _TERMINAL_STATUSES,
)
from src.fabric.retry import TransientReadError
from src.fabric.simulation import LocalRunLedger, RunEvent, _validate_poll_timestamp, _validate_segment


class NotebookProtocolError(ValueError):
    """Le résultat du runner ne correspond pas au job attendu."""


class NotebookBusyError(RuntimeError):
    """Le journal est déjà utilisé par une autre exécution."""


@dataclass(frozen=True)
class PollPolicy:
    max_observations: int = 5
    timeout_seconds: float = 30
    poll_interval_seconds: float = 1

    def __post_init__(self) -> None:
        if type(self.max_observations) is not int or self.max_observations < 1:
            raise ValueError("Le nombre maximal d’observations doit être un entier positif.")
        for seconds in (self.timeout_seconds, self.poll_interval_seconds):
            if not math.isfinite(seconds) or seconds <= 0:
                raise ValueError("Les délais de suivi doivent être finis et positifs.")


@dataclass(frozen=True)
class NotebookRunResult:
    status: NotebookStatus | Literal["SUBMISSION_UNKNOWN", "SUBMISSION_REJECTED"]
    job_id: str | None


class NotebookJournal(Protocol):
    def exclusive(self, target: NotebookTarget) -> AbstractContextManager[None]: ...

    def record(self, target: NotebookTarget, event: RunEvent) -> None: ...

    def history(self, target: NotebookTarget, run_id: str) -> tuple[RunEvent, ...]: ...


class LocalNotebookJournal:
    """Journal local lié à un notebook, avec une seule exécution à la fois."""

    def __init__(self, *, allowed_target: NotebookTarget) -> None:
        self._target = allowed_target
        self._ledger = LocalRunLedger(allowed_scope=allowed_target.scope)
        self._lock = Lock()

    def _authorize(self, target: NotebookTarget) -> None:
        if target != self._target:
            raise PermissionError("Opération hors du notebook ou du périmètre autorisé.")

    @contextmanager
    def exclusive(self, target: NotebookTarget) -> Iterator[None]:
        self._authorize(target)
        if not self._lock.acquire(blocking=False):
            raise NotebookBusyError("Une autre exécution détient le journal du notebook.")
        try:
            yield
        finally:
            self._lock.release()

    def record(self, target: NotebookTarget, event: RunEvent) -> None:
        self._authorize(target)
        self._ledger.record(target.scope, event)

    def history(self, target: NotebookTarget, run_id: str) -> tuple[RunEvent, ...]:
        self._authorize(target)
        return self._ledger.history(target.scope, run_id)


def _check_job(
    job: NotebookJob, target: NotebookTarget, run_id: str, *, job_id: str | None = None,
) -> None:
    if (
        not isinstance(job, NotebookJob)
        or job.target != target
        or job.run_id != run_id
        or (job_id is not None and job.job_id != job_id)
        or not isinstance(job.status, str)
        or job.status not in _STATUSES
    ):
        raise NotebookProtocolError("Le job retourné ne correspond pas au notebook, au run ou à son état.")
    try:
        _validate_segment(job.job_id)
    except (ValueError, TypeError):
        raise NotebookProtocolError("Identifiant de job invalide.") from None
    try:
        _validate_poll_timestamp(job.poll_not_before)
    except ValueError:
        raise NotebookProtocolError("Timestamp de suivi du job invalide.") from None


def _wall_time(wall_clock: Callable[[], float]) -> float:
    instant = wall_clock()
    _validate_poll_timestamp(instant)
    if instant is None:
        raise ValueError("L’horloge UTC doit retourner un timestamp valide.")
    return instant


def _find_exact(
    runner: NotebookJobRunner, target: NotebookTarget, run_id: str,
) -> NotebookJob | None:
    try:
        candidates = runner.find(target, run_id)
    except TransientReadError:
        return None
    if len(candidates) > 1:
        raise NotebookProtocolError("Plusieurs jobs correspondent au même run.")
    if not candidates:
        return None
    (job,) = candidates
    _check_job(job, target, run_id)
    return job


def _observe_until_terminal(
    runner: NotebookJobRunner,
    journal: NotebookJournal,
    target: NotebookTarget,
    run_id: str,
    job_id: str,
    policy: PollPolicy,
    deadline: float,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    wall_clock: Callable[[], float],
    poll_not_before: float | None,
) -> NotebookRunResult:
    for observation in range(policy.max_observations):
        if clock() >= deadline:
            break
        if poll_not_before is not None:
            remaining = poll_not_before - _wall_time(wall_clock)
            if remaining >= deadline - clock():
                break
            if remaining > 0:
                sleep(remaining)
                if clock() >= deadline or _wall_time(wall_clock) < poll_not_before:
                    break
        delay = policy.poll_interval_seconds
        try:
            job = runner.observe(target, job_id)
        except TransientReadError as error:
            delay = max(delay, error.retry_after_seconds or 0)
            retry_at = (
                _wall_time(wall_clock) + error.retry_after_seconds
                if error.retry_after_seconds is not None else None
            )
            if retry_at is not None:
                poll_not_before = max(poll_not_before or 0, retry_at)
            journal.record(target, RunEvent(run_id, "OBSERVATION_RETRY", job_id, retry_at))
        else:
            _check_job(job, target, run_id, job_id=job_id)
            timestamp = job.poll_not_before
            if timestamp is not None:
                poll_not_before = max(poll_not_before or 0, timestamp)
            if clock() >= deadline:
                if timestamp is not None:
                    journal.record(target, RunEvent(run_id, "OBSERVATION_RETRY", job_id, timestamp))
                break
            journal.record(target, RunEvent(run_id, job.status, job_id, timestamp))
            if job.status in _TERMINAL_STATUSES:
                return NotebookRunResult(job.status, job_id)
        if poll_not_before is not None:
            delay = max(delay, poll_not_before - _wall_time(wall_clock))
        if observation + 1 == policy.max_observations or delay >= deadline - clock():
            break
        sleep(delay)
    journal.record(target, RunEvent(run_id, "POLL_PAUSED", job_id))
    return NotebookRunResult("PENDING", job_id)


def run_notebook(
    runner: NotebookJobRunner,
    journal: NotebookJournal,
    target: NotebookTarget,
    run_id: str,
    *,
    approved: bool = False,
    follow: bool = True,
    policy: PollPolicy = PollPolicy(),
    clock: Callable[[], float] = monotonic,
    sleep: Callable[[float], None] = wait,
    wall_clock: Callable[[], float] = time,
) -> NotebookRunResult:
    """Soumet un run une fois, puis suit le même job tant que le journal est conservé."""
    if approved is not True:
        raise PermissionError("Le lancement du notebook doit être approuvé.")
    _validate_segment(run_id)

    with journal.exclusive(target):
        deadline = clock() + policy.timeout_seconds
        history = journal.history(target, run_id)
        if history and history[-1].stage in _TERMINAL_STATUSES | {"SUBMISSION_REJECTED"}:
            last = history[-1]
            return NotebookRunResult(last.stage, last.job_id)

        job_id = next((event.job_id for event in history if event.stage == "JOB_LINKED"), None)
        poll_not_before = max(
            (event.poll_not_before for event in history
             if event.job_id == job_id and event.poll_not_before is not None),
            default=None,
        )
        if job_id is None:
            job = None
            if not history:
                if clock() >= deadline:
                    return NotebookRunResult("PENDING", None)
                journal.record(target, RunEvent(run_id, "SUBMISSION_STARTED"))
                try:
                    job = runner.submit(target, run_id)
                except NotebookSubmissionUnknown:
                    pass
                except PermissionError:
                    journal.record(target, RunEvent(run_id, "SUBMISSION_REJECTED"))
                    raise
            if job is None:
                journal.record(target, RunEvent(run_id, "SUBMISSION_UNKNOWN"))
                if clock() < deadline:
                    job = _find_exact(runner, target, run_id)
                if job is None or clock() >= deadline:
                    return NotebookRunResult("SUBMISSION_UNKNOWN", None)
            _check_job(job, target, run_id)
            job_id = job.job_id
            poll_not_before = job.poll_not_before
            journal.record(target, RunEvent(run_id, "JOB_LINKED", job_id, poll_not_before))
            if clock() < deadline and job.status in _TERMINAL_STATUSES:
                journal.record(target, RunEvent(run_id, job.status, job_id))
                return NotebookRunResult(job.status, job_id)

        if not follow:
            return NotebookRunResult("PENDING", job_id)
        return _observe_until_terminal(
            runner, journal, target, run_id, job_id, policy, deadline, clock, sleep,
            wall_clock, poll_not_before,
        )
