"""Simulate publication of a verified export to an immutable artifact store."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from hashlib import sha256
from threading import Lock
from time import monotonic, sleep as wait
from typing import Literal, Protocol, TypeVar

from src.fabric.retry import RetryPolicy, TransientReadError, retry_read
from src.fabric.simulation import FabricScope, RunEvent, RunLedger, _require_scope, _validate_segment
from src.fabric.transfer_manifest import ExportArtifact, prepare_export


DEFAULT_TRANSFER_POLICY = RetryPolicy(timeout_seconds=120)
MAX_MANIFEST_BYTES = 64 * 1024
T = TypeVar("T")


class TransferConflict(ValueError):
    """The stored content differs from the verified export."""


class TransientWriteError(OSError):
    """The result of a conditional create is unknown and must be reconciled."""

    def __init__(
        self, message: str = "Conditional create not confirmed", *, retry_after_seconds: float | None = None
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class UnverifiedWriteError(OSError):
    """A create could have happened without the required guarantee. Stop this run."""


def _transfer_path_parts(scope: FabricScope, name: str) -> list[str]:
    parts = name.split("/")
    if parts[:3] != ["Files", "de03", scope.dataset] or len(parts) < 5:
        raise PermissionError("Chemin hors du préfixe de transfert.")
    _validate_segment(parts[3])
    if parts[4:] == ["manifest.json"]:
        return parts
    if (
        len(parts) != 6
        or parts[4] != "objects"
        or len(parts[5]) != 64
        or any(character not in "0123456789abcdef" for character in parts[5])
    ):
        raise ValueError("Chemin d’objet de transfert invalide.")
    return parts


class TransferStore(Protocol):
    @property
    def allowed_scope(self) -> FabricScope: ...

    def read(self, scope: FabricScope, name: str, *, max_bytes: int) -> bytes: ...

    def create(self, scope: FabricScope, name: str, content: bytes) -> None:
        """Create atomically, raising FileExistsError or TransientWriteError as needed."""
        ...


class LocalTransferStore:
    """An in-memory store with atomic conditional creation for one dataset."""

    def __init__(self, *, allowed_scope: FabricScope) -> None:
        self._scope = allowed_scope
        self._objects: dict[str, bytes] = {}
        self._lock = Lock()

    @property
    def allowed_scope(self) -> FabricScope:
        return self._scope

    def _authorize(self, scope: FabricScope, name: str) -> None:
        _require_scope(self._scope, scope)
        _transfer_path_parts(scope, name)

    def read(self, scope: FabricScope, name: str, *, max_bytes: int) -> bytes:
        self._authorize(scope, name)
        with self._lock:
            try:
                content = self._objects[name]
            except KeyError:
                raise FileNotFoundError(name) from None
        if len(content) > max_bytes:
            raise TransferConflict("Le contenu stocké dépasse la taille maximale attendue.")
        return content

    def create(self, scope: FabricScope, name: str, content: bytes) -> None:
        self._authorize(scope, name)
        with self._lock:
            if name in self._objects:
                raise FileExistsError(name)
            self._objects[name] = bytes(content)


@dataclass(frozen=True)
class TransferResult:
    status: Literal["PUBLISHED", "RECONCILED"]
    manifest_path: str
    manifest_sha256: str
    payload_bytes: int


class _Transfer:
    def __init__(
        self,
        store: TransferStore,
        scope: FabricScope,
        policy: RetryPolicy,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
    ) -> None:
        self.store = store
        self.scope = scope
        self.policy = policy
        self.clock = clock
        self.sleep = sleep
        self.deadline = clock() + policy.timeout_seconds
        self.unconfirmed_create: str | None = None

    def remaining(self) -> float:
        seconds = self.deadline - self.clock()
        if seconds <= 0:
            raise TimeoutError("Échéance globale du transfert dépassée.")
        return seconds

    def _retry(self, operation: Callable[[], T]) -> T:
        def bounded_sleep(seconds: float) -> None:
            if seconds >= self.remaining():
                raise TimeoutError("Attente incompatible avec l’échéance du transfert.")
            self.sleep(seconds)

        return retry_read(
            operation,
            policy=replace(self.policy, timeout_seconds=self.remaining()),
            clock=self.clock,
            sleep=bounded_sleep,
        )

    def _read(self, name: str, max_bytes: int) -> bytes | None:
        self.remaining()
        try:
            content = self.store.read(self.scope, name, max_bytes=max_bytes)
        except FileNotFoundError:
            content = None
        self.remaining()
        if content is not None and len(content) > max_bytes:
            raise TransferConflict("Le contenu relu dépasse la taille autorisée.")
        return content

    def read(self, name: str, max_bytes: int) -> bytes | None:
        return self._retry(lambda: self._read(name, max_bytes))

    @staticmethod
    def verify(actual: bytes | None, expected: bytes) -> None:
        if actual != expected:
            raise TransferConflict("Le contenu stocké diffère du contenu vérifié.")

    def ensure(self, name: str, expected: bytes, max_bytes: int) -> bool:
        """Return whether this call created the object and verified its content."""
        def attempt() -> bool:
            existing = self._read(name, max_bytes)
            self.unconfirmed_create = None
            if existing is not None:
                self.verify(existing, expected)
                return False

            self.remaining()
            try:
                self.store.create(self.scope, name, expected)
            except FileExistsError:
                self.verify(self._read(name, max_bytes), expected)
                return False
            except TransientWriteError as error:
                self.unconfirmed_create = name
                reconciled = self._read(name, max_bytes)
                self.unconfirmed_create = None
                if reconciled is None:
                    raise TransientReadError(
                        "Création non confirmée après relecture.",
                        retry_after_seconds=error.retry_after_seconds,
                    ) from error
                self.verify(reconciled, expected)
                return False

            self.unconfirmed_create = name
            actual = self._read(name, max_bytes)
            self.unconfirmed_create = None
            self.verify(actual, expected)
            return True

        return self._retry(attempt)


def transfer_export(
    store: TransferStore,
    scope: FabricScope,
    run_id: str,
    contract_version: str,
    artifacts: tuple[ExportArtifact, ...],
    *,
    approved: bool = False,
    ledger: RunLedger | None = None,
    max_bytes: int = 1024 * 1024,
    max_files: int = 1,
    policy: RetryPolicy = DEFAULT_TRANSFER_POLICY,
    clock: Callable[[], float] = monotonic,
    sleep: Callable[[float], None] = wait,
) -> TransferResult:
    """Publish a synthetic export after verification, with manifest last."""
    if approved is not True:
        raise PermissionError("Le transfert simulé doit être approuvé.")
    _require_scope(store.allowed_scope, scope)
    if ledger is not None and any(
        event.stage == "UNVERIFIED_WRITE" for event in ledger.history(scope, run_id)
    ):
        raise UnverifiedWriteError("Ce run requiert une inspection avant toute autre intervention.")
    transfer = _Transfer(store, scope, policy, clock, sleep)
    prepared = prepare_export(
        scope, run_id, contract_version, artifacts, max_bytes=max_bytes, max_files=max_files,
    )
    if len(prepared.manifest) > MAX_MANIFEST_BYTES:
        raise ValueError("Le manifeste dépasse sa limite de taille.")

    def record(stage: str) -> None:
        if ledger is not None:
            ledger.record(scope, RunEvent(run_id, stage))

    prefix = f"Files/de03/{scope.dataset}/{run_id}"
    manifest_path = f"{prefix}/manifest.json"
    payload_bytes = sum(len(content) for content in prepared.objects.values())
    record("PREPARED")
    try:
        existing = transfer.read(manifest_path, MAX_MANIFEST_BYTES)
        if existing is not None:
            transfer.verify(existing, prepared.manifest)
            for name, content in prepared.objects.items():
                transfer.verify(transfer.read(f"{prefix}/{name}", len(content)), content)
            published = False
        else:
            record("UPLOADING")
            for name, content in prepared.objects.items():
                transfer.ensure(f"{prefix}/{name}", content, len(content))
            record("VERIFIED")
            published = transfer.ensure(manifest_path, prepared.manifest, MAX_MANIFEST_BYTES)
    except UnverifiedWriteError:
        record("UNVERIFIED_WRITE")
        raise
    except Exception:
        record("PUBLICATION_UNCERTAIN" if transfer.unconfirmed_create == manifest_path else "FAILED")
        raise

    status = "PUBLISHED" if published else "RECONCILED"
    record(status)
    return TransferResult(status, manifest_path, sha256(prepared.manifest).hexdigest(), payload_bytes)
