"""Limites d’un processus du pilote professionnel."""

import asyncio
from collections import Counter
from dataclasses import dataclass, fields
from math import ceil
import os
from threading import Lock
from time import monotonic
from uuid import UUID

from fastapi import HTTPException
from starlette.responses import JSONResponse


@dataclass(frozen=True)
class ProfessionalLimits:
    body_bytes: int = 16 * 1024
    body_timeout_seconds: int = 10
    concurrent_requests: int = 8
    requests_per_minute: int = 60
    global_requests_per_minute: int = 240
    batches_per_account: int = 16
    plans_per_account: int = 32

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{field.name} doit être un entier positif.")

    @classmethod
    def from_env(cls):
        defaults = cls()
        return cls(**{
            field.name: int(os.getenv(f"PRO_LIMIT_{field.name.upper()}", str(getattr(defaults, field.name))))
            for field in fields(defaults)
        })


class ProfessionalRequestLimits:
    def __init__(self, app, *, limits: ProfessionalLimits):
        self.app = app
        self.limits = limits
        self.active = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if self.active >= self.limits.concurrent_requests:
            await JSONResponse({"detail": "Serveur professionnel occupé."}, status_code=429,
                               headers={"Retry-After": "1"})(scope, receive, send)
            return
        self.active += 1
        try:
            body = bytearray()
            try:
                async with asyncio.timeout(self.limits.body_timeout_seconds):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        chunk = message.get("body", b"")
                        oversized = len(body) + len(chunk) > self.limits.body_bytes
                        if oversized:
                            break
                        body.extend(chunk)
                        if not message.get("more_body", False):
                            break
            except TimeoutError:
                await JSONResponse(
                    {"detail": "Délai de réception du corps dépassé."}, status_code=408,
                )(scope, receive, send)
                return
            if oversized:
                await JSONResponse(
                    {"detail": "Corps de requête trop volumineux."}, status_code=413,
                )(scope, receive, send)
                return

            next_message = {"type": "http.request", "body": bytes(body), "more_body": False}
            del body, message, chunk

            async def replay():
                nonlocal next_message
                if next_message is None:
                    return await receive()
                message, next_message = next_message, None
                return message

            await self.app(scope, replay, send)
        finally:
            self.active -= 1


class ProfessionalRate:
    def __init__(self, limits: ProfessionalLimits, clock=monotonic):
        self._limits = limits
        self._clock = clock
        self._lock = Lock()
        self._ends_at = 0.0
        self._counts: Counter[UUID] = Counter()
        self._total = 0

    def consume(self, user: UUID) -> None:
        with self._lock:
            now = self._clock()
            if now >= self._ends_at:
                self._counts.clear()
                self._total = 0
                self._ends_at = now + 60
            if (
                self._counts[user] >= self._limits.requests_per_minute
                or self._total >= self._limits.global_requests_per_minute
            ):
                raise HTTPException(
                    429, "Quota de requêtes du pilote atteint.",
                    headers={"Retry-After": str(ceil(self._ends_at - now))},
                )
            self._counts[user] += 1
            self._total += 1
