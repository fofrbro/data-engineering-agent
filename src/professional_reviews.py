"""Revue d’une proposition de contrat par un autre utilisateur Entra."""

from contextlib import contextmanager
import json
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
from threading import Lock
from uuid import UUID

from fastapi import HTTPException

from src.contract.contract_lifecycle import PROPOSED, VALIDATED, approve_contract, save_contract
from src.professional_access import ProfessionalIdentity
from src.workflow.agent_workflow import AgentPlan, validation_status
from src.workflow.plan_executor import execute_plan


def _revision(plan: AgentPlan) -> str:
    payload = json.dumps(
        {"plan_id": plan.plan_id, "contract": plan.contract},
        sort_keys=True, ensure_ascii=False, separators=(",", ":"),
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def _plan(identity: ProfessionalIdentity, plan_id: str) -> AgentPlan:
    try:
        return identity.workspace.service.get(plan_id)
    except KeyError:
        raise HTTPException(404, "Plan introuvable.") from None


@dataclass(frozen=True)
class ContractReview:
    owner: ProfessionalIdentity
    approver: UUID
    revision: str


@contextmanager
def _journal(owner: ProfessionalIdentity, *, create: bool = False):
    from src.fabric.private_sqlite import PrivateSqliteError, open_private_sqlite

    directory = owner.workspace.upload_dir.parent / "contract_reviews"
    if not create and not (directory / "approvals.sqlite3").is_file():
        raise HTTPException(409, "Une approbation de la révision courante est requise.")
    try:
        with open_private_sqlite(
            directory, database_name="approvals.sqlite3", lock_name="approvals.lock", create=create,
        ) as connection, connection:
            yield connection
    except (OSError, sqlite3.Error, PrivateSqliteError, ValueError):
        raise HTTPException(503, "Journal d’approbation indisponible.") from None


def _decision(plan_id: str, revision: str, approved: dict) -> dict:
    return {
        "action": "APPROVE_CONTRACT",
        "plan_id": plan_id,
        "contract_revision": revision,
        **approved["review"],
    }


class ProfessionalReviews:
    def __init__(self, approvers: frozenset[UUID]) -> None:
        self._approvers = approvers
        self._reviews: dict[str, ContractReview] = {}
        self._decisions: dict[str, dict] = {}
        self._lock = Lock()

    def assign(self, owner: ProfessionalIdentity, plan_id: str, approver: UUID) -> dict:
        with self._lock:
            plan = _plan(owner, plan_id)
            if owner.object_id == approver or approver not in self._approvers:
                raise HTTPException(403, "Approbateur non habilité pour ce plan.")
            if plan.contract_status != PROPOSED or not validation_status(plan)["column_names_validated"]:
                raise HTTPException(409, "La proposition de contrat n’est pas prête pour la revue.")
            review = ContractReview(owner, approver, _revision(plan))
            previous = self._reviews.get(plan_id)
            if previous is not None and previous != review:
                raise HTTPException(409, "Ce plan a déjà été confié à un approbateur.")
            self._reviews[plan_id] = review
            return self._proposal(plan, review)

    def _assigned(self, actor: ProfessionalIdentity, plan_id: str) -> tuple[ContractReview, AgentPlan]:
        review = self._reviews.get(plan_id)
        if review is None or actor.object_id != review.approver:
            raise HTTPException(404, "Plan introuvable.")
        plan = _plan(review.owner, plan_id)
        if _revision(plan) != review.revision or plan.contract_status != PROPOSED:
            raise HTTPException(409, "La proposition de contrat a changé.")
        return review, plan

    @staticmethod
    def _proposal(plan: AgentPlan, review: ContractReview) -> dict:
        contract = {name: value for name, value in plan.contract.items() if name != "source_file"}
        return {"plan_id": plan.plan_id, "contract_revision": review.revision, "contract": contract}

    def proposal(self, actor: ProfessionalIdentity, plan_id: str) -> dict:
        with self._lock:
            review, plan = self._assigned(actor, plan_id)
            return self._proposal(plan, review)

    def approve(self, actor: ProfessionalIdentity, plan_id: str, revision: str) -> dict:
        with self._lock:
            review, plan = self._assigned(actor, plan_id)
            if revision != review.revision or not validation_status(plan)["column_names_validated"]:
                raise HTTPException(409, "La révision du contrat ne peut pas être approuvée.")
            approved = approve_contract(plan.contract, actor.reference)
            decision = _decision(plan_id, revision, approved)
            recorded = self._record(review, decision, approved)
            self._decisions[plan_id] = recorded
            return recorded

    def owner_decision(self, owner: ProfessionalIdentity, plan_id: str) -> dict | None:
        with self._lock:
            plan = _plan(owner, plan_id)
            decision = self._decisions.get(plan_id)
            if decision is not None and decision["contract_revision"] == _revision(plan):
                return decision
            return None

    @staticmethod
    def _record(review: ContractReview, decision: dict, approved: dict) -> dict:
        with _journal(review.owner, create=True) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS approvals ("
                "plan_id TEXT PRIMARY KEY NOT NULL, decision TEXT NOT NULL, contract TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO approvals VALUES (?, ?, ?) ON CONFLICT(plan_id) DO NOTHING",
                (decision["plan_id"], json.dumps(decision), json.dumps(approved)),
            )
            row = connection.execute(
                "SELECT decision FROM approvals WHERE plan_id = ?", (decision["plan_id"],),
            ).fetchone()
            recorded = json.loads(row[0])
            fields = ("reviewed_by", "contract_revision")
            if any(recorded[field] != decision[field] for field in fields):
                raise HTTPException(409, "Une autre décision est déjà enregistrée.")
            return recorded

    def execute(self, owner: ProfessionalIdentity, plan_id: str) -> dict:
        with self._lock:
            plan = _plan(owner, plan_id)
            review = self._reviews.get(plan_id)
            revision = _revision(plan)
            if (
                review is None or revision != review.revision or plan.contract_status != PROPOSED
                or not validation_status(plan)["column_names_validated"]
            ):
                raise HTTPException(409, "Une approbation de la révision courante est requise.")
            with _journal(owner) as connection:
                approval, contract = self._approved_snapshot(connection, owner, review, plan, revision)
                previous = self._reserve_execution(connection, owner, plan_id, revision)
                if previous is not None:
                    return previous

        context = {
            "executed_by": owner.reference,
            "reviewed_by": approval["reviewed_by"],
            "contract_revision": revision,
        }
        workspace_root = owner.workspace.upload_dir.parent
        run_root = workspace_root / "executions" / plan_id
        try:
            run_root.mkdir(parents=True, mode=0o700, exist_ok=False)
            snapshot = save_contract(contract, run_root / "contract.json")
            executable = replace(plan, contract=contract, contract_path=snapshot.as_posix(), destructive_approval=None)
            result = execute_plan(
                executable, output_root=run_root / "lake", audit_path=run_root / "audit.jsonl",
                professional_context=context,
            )
        except Exception:
            raise HTTPException(503, "Issue de l’exécution à vérifier dans le journal local.") from None

        summary = {
            "plan_id": plan_id, "run_id": result.run_id, "final_status": result.final_status,
            "decision": result.decision, "contract_revision": revision,
        }
        with _journal(owner) as connection:
            connection.execute("UPDATE executions SET result = ? WHERE plan_id = ?", (json.dumps(summary), plan_id))
        plan.status = executable.status
        return summary

    @staticmethod
    def _approved_snapshot(connection, owner, review, plan, revision) -> tuple[dict, dict]:
        row = connection.execute(
            "SELECT decision, contract FROM approvals WHERE plan_id = ?", (plan.plan_id,),
        ).fetchone()
        if row is not None:
            approval, contract = map(json.loads, row)
            approver = f"entra:{owner.tenant_id}:{review.approver}"
            if (
                isinstance(approval, dict) and approval.get("status") == VALIDATED
                and approval.get("reviewed_by") == approver and isinstance(approval.get("reviewed_at"), str)
            ):
                reviewed_at = datetime.fromisoformat(approval["reviewed_at"])
                expected = approve_contract(plan.contract, approver, reviewed_at=reviewed_at)
                if contract == expected and approval == _decision(plan.plan_id, revision, expected):
                    return approval, contract
        raise HTTPException(409, "Une approbation de la révision courante est requise.")

    @staticmethod
    def _reserve_execution(connection, owner, plan_id, revision) -> dict | None:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS executions ("
            "plan_id TEXT PRIMARY KEY NOT NULL, revision TEXT NOT NULL, actor TEXT NOT NULL, "
            "started_at TEXT NOT NULL, result TEXT)"
        )
        row = connection.execute(
            "SELECT revision, actor, result FROM executions WHERE plan_id = ?", (plan_id,),
        ).fetchone()
        if row is not None:
            if row[:2] == (revision, owner.reference) and row[2] is not None:
                return json.loads(row[2])
            raise HTTPException(409, "Une exécution de ce plan est déjà enregistrée.")
        connection.execute(
            "INSERT INTO executions (plan_id, revision, actor, started_at) VALUES (?, ?, ?, ?)",
            (plan_id, revision, owner.reference, datetime.now(timezone.utc).isoformat()),
        )
        return None
