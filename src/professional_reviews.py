"""Revue d’une proposition de contrat par un autre utilisateur Entra."""

import json
import sqlite3
from dataclasses import dataclass
from hashlib import sha256
from threading import Lock
from uuid import UUID

from fastapi import HTTPException

from src.contract.contract_lifecycle import PROPOSED, approve_contract
from src.professional_access import ProfessionalIdentity
from src.workflow.agent_workflow import AgentPlan, validation_status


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
            decision = {
                "action": "APPROVE_CONTRACT",
                "plan_id": plan_id,
                "contract_revision": revision,
                **approved["review"],
            }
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
        from src.fabric.private_sqlite import PrivateSqliteError, open_private_sqlite

        directory = review.owner.workspace.upload_dir.parent / "contract_reviews"
        try:
            with open_private_sqlite(
                directory, database_name="approvals.sqlite3", lock_name="approvals.lock", create=True,
            ) as connection, connection:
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
        except (OSError, sqlite3.Error, PrivateSqliteError):
            raise HTTPException(503, "Journal d’approbation indisponible.") from None
