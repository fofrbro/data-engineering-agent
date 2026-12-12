import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

import pytest
from fastapi import HTTPException

from src.professional_limits import ProfessionalLimits, ProfessionalRate, ProfessionalRequestLimits


HTTP_SCOPE = {"type": "http", "method": "POST", "path": "/api/workflow/plan"}
ALPHA = UUID("87654321-4321-4321-8321-cba987654321")
BETA = UUID("5e8ce349-bc89-4512-9aa4-c340b883129c")


def request(body=b"", *, more_body=False):
    return {"type": "http.request", "body": body, "more_body": more_body}


async def start_response(send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b""})


async def exchange(middleware, *incoming):
    messages = iter(incoming)
    outgoing = []

    async def receive():
        return next(messages)

    async def send(message):
        outgoing.append(message)

    await middleware(HTTP_SCOPE, receive, send)
    return outgoing


def status(outgoing):
    return [message["status"] for message in outgoing if message["type"] == "http.response.start"]


def test_body_limit_accepts_exact_size_and_replays_assembled_body():
    observed = []

    async def app(scope, receive, send):
        observed.append(await receive())
        await start_response(send)

    middleware = ProfessionalRequestLimits(app, limits=ProfessionalLimits(body_bytes=4))
    outgoing = asyncio.run(exchange(middleware, request(b"a", more_body=True), request(b"bcd")))

    assert status(outgoing) == [200]
    assert observed == [request(b"abcd")]


def test_body_limit_rejects_oversized_fragment_without_calling_app():
    async def app(scope, receive, send):
        pytest.fail("L’application ne doit pas recevoir un corps trop volumineux.")

    middleware = ProfessionalRequestLimits(app, limits=ProfessionalLimits(body_bytes=4))
    outgoing = asyncio.run(exchange(middleware, request(b"abc", more_body=True), request(b"de")))

    assert status(outgoing) == [413]


def test_body_deadline_refuses_incomplete_request_and_releases_capacity(monkeypatch):
    timeout = asyncio.timeout
    observed = []

    async def app(scope, receive, send):
        observed.append(await receive())
        await start_response(send)

    def immediate_deadline(configured_seconds):
        assert configured_seconds == 1
        return timeout(0)

    middleware = ProfessionalRequestLimits(
        app, limits=ProfessionalLimits(concurrent_requests=1, body_timeout_seconds=1),
    )

    async def exercise():
        outgoing = []
        pending = asyncio.Event()
        messages = iter([request(b"a", more_body=True)])

        async def receive():
            first = next(messages, None)
            if first is not None:
                return first
            await pending.wait()

        async def send(message):
            outgoing.append(message)

        with monkeypatch.context() as patch:
            patch.setattr(asyncio, "timeout", immediate_deadline)
            await middleware(HTTP_SCOPE, receive, send)

        assert status(outgoing) == [408]
        assert observed == []
        assert status(await exchange(middleware, request(b"fresh"))) == [200]
        assert observed == [request(b"fresh")]

    asyncio.run(exercise())


def test_disconnect_releases_capacity_after_concurrent_request_was_refused():
    observed = []

    async def app(scope, receive, send):
        observed.append(await receive())
        await start_response(send)

    middleware = ProfessionalRequestLimits(app, limits=ProfessionalLimits(concurrent_requests=1))

    async def exercise():
        reading_body = asyncio.Event()
        disconnect = asyncio.Event()
        first_response = []

        async def blocked_receive():
            reading_body.set()
            await disconnect.wait()
            return {"type": "http.disconnect"}

        async def collect_first(message):
            first_response.append(message)

        first = asyncio.create_task(middleware(HTTP_SCOPE, blocked_receive, collect_first))
        try:
            await asyncio.wait_for(reading_body.wait(), timeout=2)
            busy = await exchange(middleware)
            assert status(busy) == [429]
            assert dict(busy[0]["headers"])[b"retry-after"] == b"1"
            assert observed == []
        finally:
            disconnect.set()
            await first

        assert first_response == []
        assert status(await exchange(middleware, request(b"fresh"))) == [200]
        assert observed == [request(b"fresh")]

    asyncio.run(exercise())


def test_rate_applies_account_and_global_limits_and_resets_at_window_end():
    now = 10.0
    limits = ProfessionalLimits(requests_per_minute=1, global_requests_per_minute=2)
    rate = ProfessionalRate(limits, clock=lambda: now)

    rate.consume(ALPHA)
    now = 69.25
    with pytest.raises(HTTPException) as account_error:
        rate.consume(ALPHA)
    assert account_error.value.status_code == 429
    assert account_error.value.headers == {"Retry-After": "1"}

    rate.consume(BETA)
    with pytest.raises(HTTPException) as global_error:
        rate.consume(UUID(int=3))
    assert global_error.value.status_code == 429
    assert global_error.value.headers == {"Retry-After": "1"}

    now = 70.0
    rate.consume(ALPHA)
    rate.consume(BETA)


def test_rate_concurrent_checks_and_updates_are_atomic():
    limits = ProfessionalLimits(requests_per_minute=2, global_requests_per_minute=3)
    rate = ProfessionalRate(limits, clock=lambda: 10.0)
    users = [ALPHA] * 6 + [BETA] * 6
    ready = Barrier(len(users), timeout=5)

    def attempt(user):
        ready.wait()
        try:
            rate.consume(user)
        except HTTPException as error:
            assert error.status_code == 429
            assert error.headers == {"Retry-After": "60"}
            return None
        return user

    with ThreadPoolExecutor(max_workers=len(users)) as pool:
        results = list(pool.map(attempt, users))

    assert results.count(None) == len(users) - 3
    assert results.count(ALPHA) <= 2
    assert results.count(BETA) <= 2
