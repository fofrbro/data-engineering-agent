"""Vérification des jetons Entra et attribution des espaces professionnels."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import Lock
from uuid import UUID

import jwt
from fastapi import HTTPException

from src.demo.workspace import Workspace
from src.workflow.workflow_service import WorkflowService

SCOPE = "DataEngineering.Access"
REQUIRED_CLAIMS = ("aud", "iss", "exp", "nbf", "iat", "sub", "tid", "oid", "ver", "azp")


@dataclass(frozen=True)
class ProfessionalIdentity:
    tenant_id: str
    object_id: UUID
    workspace: Workspace

    @property
    def reference(self) -> str:
        return f"entra:{self.tenant_id}:{self.object_id}"


class EntraAccess:
    def __init__(
        self, tenant_id: str, audience: str, allowed_users: list[str], workspace_root: Path,
        *, client_id: str, approver_users: tuple[str, ...] = (),
    ) -> None:
        self.tenant_id = str(UUID(tenant_id))
        self.audience = str(UUID(audience))
        self.client_id = str(UUID(client_id))
        self.allowed_users = frozenset(UUID(user) for user in allowed_users)
        if not self.allowed_users:
            raise ValueError("Au moins un utilisateur professionnel doit être déclaré.")
        self.approver_users = frozenset(UUID(user) for user in approver_users)
        if not self.approver_users <= self.allowed_users:
            raise ValueError("Les approbateurs doivent faire partie des utilisateurs professionnels autorisés.")
        tenant_url = f"https://login.microsoftonline.com/{self.tenant_id}"
        self.issuer = f"{tenant_url}/v2.0"
        self._jwks = jwt.PyJWKClient(f"{tenant_url}/discovery/v2.0/keys", timeout=5)
        self._workspace_root = workspace_root.resolve()
        self._workspaces: dict[UUID, Workspace] = {}
        self._lock = Lock()

    def workspace(self, authorization: str | None) -> Workspace:
        return self.identity(authorization).workspace

    def identity(
        self, authorization: str | None, *, on_verified: Callable[[UUID], None] | None = None,
    ) -> ProfessionalIdentity:
        scheme, _, token = (authorization or "").partition(" ")
        try:
            if scheme.casefold() != "bearer" or not token or len(token) > 16384:
                raise jwt.InvalidTokenError()
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
                raise jwt.InvalidTokenError()
            key = self._jwks.get_signing_key(kid)
            claims = jwt.decode(
                token, key.key, algorithms=["RS256"], issuer=self.issuer, audience=self.audience,
                options={"require": REQUIRED_CLAIMS, "strict_aud": True},
            )
            if claims["tid"] != self.tenant_id or claims["ver"] != "2.0" or not claims["sub"]:
                raise jwt.InvalidTokenError()
            user = UUID(claims["oid"])
        except jwt.PyJWKClientConnectionError:
            raise HTTPException(503, "Vérification de l’identité indisponible.") from None
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
            raise HTTPException(401, "Jeton Entra absent ou invalide.", headers={"WWW-Authenticate": "Bearer"}) from None

        scopes = claims.get("scp")
        if (
            not isinstance(scopes, str) or SCOPE not in scopes.split()
            or claims["azp"] != self.client_id or user not in self.allowed_users
        ):
            raise HTTPException(403, "Accès professionnel refusé.")

        if on_verified is not None:
            on_verified(user)
        with self._lock:
            if user not in self._workspaces:
                namespace = sha256(f"{self.tenant_id}/{user}".encode("ascii")).hexdigest()
                root = self._workspace_root / namespace
                root.mkdir(parents=True, mode=0o700, exist_ok=True)
                for folder in ("uploads", "archive", "contracts"):
                    (root / folder).mkdir(exist_ok=True)
                self._workspaces[user] = Workspace(
                    upload_dir=root / "uploads",
                    archive_dir=root / "archive",
                    service=WorkflowService(
                        contracts_dir=root / "contracts",
                        output_root=root / "lake",
                        audit_path=root / "audit" / "pipeline_runs.jsonl",
                        fabric_export_root=root / "fabric_export",
                        results_dir=root / "results",
                    ),
                    llm_client=None,
                )
            return ProfessionalIdentity(self.tenant_id, user, self._workspaces[user])
