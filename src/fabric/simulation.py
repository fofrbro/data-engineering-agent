"""Contrats et doubles locaux pour la lecture OneLake de DE-02."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import re
from sys import float_info
from threading import Lock
from time import monotonic, sleep as wait
from typing import Literal, Protocol
from uuid import uuid4

from src.fabric.retry import RetryPolicy, retry_read


_SEGMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
DEFAULT_MAX_READ_BYTES = 50 * 1024 * 1024


def _validate_segment(value: str) -> None:
    if not _SEGMENT.fullmatch(value):
        raise ValueError(f"Segment de périmètre ou de chemin invalide : {value!r}")


def _validate_name(name: str) -> None:
    for segment in name.split("/"):
        _validate_segment(segment)


@dataclass(frozen=True)
class FabricScope:
    tenant: str
    workspace: str
    lakehouse: str
    dataset: str

    def __post_init__(self) -> None:
        for value in (self.tenant, self.workspace, self.lakehouse, self.dataset):
            _validate_segment(value)


def _require_scope(allowed: FabricScope, requested: FabricScope) -> None:
    if requested != allowed:
        raise PermissionError("Opération hors du périmètre Fabric autorisé.")


@dataclass(frozen=True)
class ArtifactInfo:
    name: str
    size_bytes: int
    sha256: str


class ArtifactStore(Protocol):
    @property
    def allowed_scope(self) -> FabricScope: ...

    def list(self, scope: FabricScope) -> tuple[ArtifactInfo, ...]: ...

    def read(self, scope: FabricScope, name: str) -> bytes: ...

    def stat(self, scope: FabricScope, name: str) -> ArtifactInfo: ...


class LocalArtifactStore:
    """Instantané en mémoire de fichiers synthétiques, accessible en lecture."""

    def __init__(
        self,
        artifacts: Mapping[FabricScope, Mapping[str, bytes]],
        *,
        allowed_scope: FabricScope,
    ) -> None:
        self._scope = allowed_scope
        self._artifacts = {
            name: bytes(content)
            for name, content in artifacts.get(allowed_scope, {}).items()
        }
        for name in self._artifacts:
            _validate_name(name)

    @property
    def allowed_scope(self) -> FabricScope:
        return self._scope

    def list(self, scope: FabricScope) -> tuple[ArtifactInfo, ...]:
        _require_scope(self._scope, scope)
        return tuple(self.stat(scope, name) for name in sorted(self._artifacts))

    def read(self, scope: FabricScope, name: str) -> bytes:
        return self._get(scope, name)

    def stat(self, scope: FabricScope, name: str) -> ArtifactInfo:
        content = self._get(scope, name)
        return ArtifactInfo(name, len(content), sha256(content).hexdigest())

    def _get(self, scope: FabricScope, name: str) -> bytes:
        _require_scope(self._scope, scope)
        _validate_name(name)
        try:
            return self._artifacts[name]
        except KeyError:
            raise FileNotFoundError(name) from None


def simulate_read(
    store: ArtifactStore,
    scope: FabricScope,
    name: str,
    *,
    policy: RetryPolicy = RetryPolicy(),
    clock: Callable[[], float] = monotonic,
    sleep: Callable[[float], None] = wait,
    max_bytes: int = DEFAULT_MAX_READ_BYTES,
) -> bytes:
    """Lit un fichier borné et compare le résultat aux métadonnées annoncées."""

    if type(max_bytes) is not int or max_bytes < 0:
        raise ValueError("La limite de lecture doit être un entier positif ou nul.")
    _require_scope(store.allowed_scope, scope)
    _validate_name(name)

    def read_checked() -> bytes:
        metadata = store.stat(scope, name)
        if metadata.name != name:
            raise ValueError("Le nom annoncé diffère du fichier demandé.")
        if not 0 <= metadata.size_bytes <= max_bytes:
            raise ValueError("La taille annoncée dépasse les limites de lecture.")
        content = store.read(scope, name)
        if len(content) != metadata.size_bytes:
            raise ValueError("La taille du fichier diffère de la taille annoncée.")
        if sha256(content).hexdigest() != metadata.sha256:
            raise ValueError("L’empreinte du fichier diffère de l’empreinte annoncée.")
        return content

    return retry_read(read_checked, policy=policy, clock=clock, sleep=sleep)


@dataclass(frozen=True)
class JobInfo:
    job_id: str
    scope: FabricScope
    run_id: str
    status: Literal["SUBMITTED", "CANCELLED"]


class JobRunner(Protocol):
    def submit(self, scope: FabricScope, run_id: str) -> JobInfo: ...

    def observe(self, scope: FabricScope, job_id: str) -> JobInfo: ...

    def cancel(self, scope: FabricScope, job_id: str) -> JobInfo: ...


class LocalJobRunner:
    """Simule la corrélation et l’annulation sans exécuter de job."""

    def __init__(self, *, allowed_scope: FabricScope) -> None:
        self._scope = allowed_scope
        self._jobs: dict[str, JobInfo] = {}
        self._run_jobs: dict[str, str] = {}
        self._lock = Lock()

    def submit(self, scope: FabricScope, run_id: str) -> JobInfo:
        _require_scope(self._scope, scope)
        _validate_segment(run_id)
        with self._lock:
            job_id = self._run_jobs.get(run_id)
            if job_id is None:
                job_id = uuid4().hex
                self._jobs[job_id] = JobInfo(job_id, scope, run_id, "SUBMITTED")
                self._run_jobs[run_id] = job_id
            return self._jobs[job_id]

    def observe(self, scope: FabricScope, job_id: str) -> JobInfo:
        _require_scope(self._scope, scope)
        with self._lock:
            return self._jobs[job_id]

    def cancel(self, scope: FabricScope, job_id: str) -> JobInfo:
        _require_scope(self._scope, scope)
        with self._lock:
            cancelled = replace(self._jobs[job_id], status="CANCELLED")
            self._jobs[job_id] = cancelled
            return cancelled


def _validate_poll_timestamp(value: float | None) -> None:
    if value is not None and (
        type(value) not in (int, float) or not 0 <= value <= float_info.max
    ):
        raise ValueError("Le timestamp de suivi doit être fini et positif ou nul.")


@dataclass(frozen=True)
class RunEvent:
    run_id: str
    stage: str
    job_id: str | None = None
    poll_not_before: float | None = None

    def __post_init__(self) -> None:
        _validate_poll_timestamp(self.poll_not_before)


class RunLedger(Protocol):
    def record(self, scope: FabricScope, event: RunEvent) -> None: ...

    def history(self, scope: FabricScope, run_id: str) -> tuple[RunEvent, ...]: ...


class LocalRunLedger:
    """Journal en mémoire pour une session de simulation."""

    def __init__(self, *, allowed_scope: FabricScope) -> None:
        self._scope = allowed_scope
        self._events: dict[str, list[RunEvent]] = {}
        self._lock = Lock()

    def record(self, scope: FabricScope, event: RunEvent) -> None:
        _require_scope(self._scope, scope)
        _validate_segment(event.run_id)
        with self._lock:
            self._events.setdefault(event.run_id, []).append(event)

    def history(self, scope: FabricScope, run_id: str) -> tuple[RunEvent, ...]:
        _require_scope(self._scope, scope)
        _validate_segment(run_id)
        with self._lock:
            return tuple(self._events.get(run_id, ()))
