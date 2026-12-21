import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from mcp_host.shared.errors import Failure
from mcp_host.shared.identity import Identity
from mcp_host.shared.security import sessions
from mcp_host.shared.security.sessions import Sessions

pytestmark = pytest.mark.asyncio


@pytest.fixture
def store():
    cas = AsyncMock()
    cas.login.return_value = Identity("CUS-0001", "ATT-01", "secret", time.monotonic() + 900, "sid")
    return Sessions(cas, lambda identity: object())


async def test_expiration_is_enforced_even_during_introspection(store, monkeypatch):
    session = await store.login("user", "password")
    clock = SimpleNamespace(monotonic=lambda: session.expires_at)
    store.cas.check.side_effect = lambda identity: monkeypatch.setattr(sessions, "time", clock)
    with pytest.raises(Failure, match="invalid_credentials"):
        async with store.authorized(session):
            pytest.fail("expired session")
    with pytest.raises(Failure, match="invalid_credentials"):
        store.get(session.key)


async def test_same_session_waits_before_check_other_session_can_proceed(store):
    first = await store.login("user", "password")
    second = await store.login("user", "password")
    assert first.key != second.key and first.csrf != second.csrf
    assert first.book is not second.book
    assert "secret" not in repr(first) and first.key not in repr(first)

    async def action(session):
        async with store.authorized(session) as book:
            return book

    async with store.authorized(first):
        waiting = asyncio.create_task(action(first))
        await asyncio.sleep(0)
        assert not waiting.done() and store.cas.check.await_count == 1
        assert await asyncio.wait_for(action(second), 1) is second.book
    assert await waiting is first.book
    assert store.cas.check.await_count == 3


async def test_waiting_action_is_blocked_after_logout(store):
    session = await store.login("user", "password")

    async def action():
        async with store.authorized(session):
            pytest.fail("logged out while waiting")

    async with session.lock:
        logout = asyncio.create_task(store.logout(session))
        waiting = asyncio.create_task(action())
        await asyncio.sleep(0)
    await logout
    with pytest.raises(Failure, match="invalid_credentials"):
        await waiting
    store.cas.check.assert_not_awaited()


async def test_logout_retries_transient_failure_after_removing_local_access(store, monkeypatch):
    monkeypatch.setattr(sessions, "RETRY_DELAYS", (0, 0))
    session = await store.login("user", "password")

    async def revoke(identity):
        with pytest.raises(Failure, match="invalid_credentials"):
            store.get(session.key)
        if store.cas.logout.await_count == 1:
            raise Failure("dependency_unavailable")

    store.cas.logout.side_effect = revoke
    await store.logout(session)
    assert store.cas.logout.await_count == 2


@pytest.mark.parametrize("recovered", [None, Failure("invalid_credentials")])
async def test_pending_revocation_retried_until_recovery(store, monkeypatch, recovered):
    monkeypatch.setattr(sessions, "RETRY_DELAYS", (0,))
    monkeypatch.setattr(sessions, "RECHECK_SECONDS", 0)
    session = await store.login("user", "password")
    store.cas.logout.side_effect = [
        Failure("dependency_unavailable"), Failure("dependency_unavailable"), recovered,
    ]
    with pytest.raises(Failure, match="dependency_unavailable"):
        await store.logout(session)
    with pytest.raises(Failure, match="invalid_credentials"):
        store.get(session.key)
    await asyncio.wait_for(store._worker, 1)
    assert store.cas.logout.await_count == 3
    await store.close()


async def test_stop_pending_revocations_on_shutdown(store, monkeypatch):
    monkeypatch.setattr(sessions, "RETRY_DELAYS", (0,))
    session = await store.login("user", "password")
    store.cas.logout.side_effect = Failure("dependency_unavailable")
    with pytest.raises(Failure, match="dependency_unavailable"):
        await store.logout(session)
    await store.close()
    assert store._worker.cancelled()


async def test_pending_revocation_stops_at_expiry(store, monkeypatch):
    monkeypatch.setattr(sessions, "RETRY_DELAYS", (0,))
    monkeypatch.setattr(sessions, "RECHECK_SECONDS", 0)
    session = await store.login("user", "password")
    store.cas.logout.side_effect = Failure("dependency_unavailable")
    with pytest.raises(Failure, match="dependency_unavailable"):
        await store.logout(session)
    clock = SimpleNamespace(monotonic=lambda: session.identity.expires_at)
    monkeypatch.setattr(sessions, "time", clock)
    await asyncio.wait_for(store._worker, 1)
    store.cas.logout.assert_awaited_once()
    await store.close()


async def test_interrupted_logout_still_revokes_at_cas(store, monkeypatch):
    monkeypatch.setattr(sessions, "RECHECK_SECONDS", 0)
    session = await store.login("user", "password")
    entered = asyncio.Event()

    async def interrupted(identity):
        if store.cas.logout.await_count == 1:
            entered.set()
            await asyncio.Event().wait()

    store.cas.logout.side_effect = interrupted
    task = asyncio.create_task(store.logout(session))
    await asyncio.wait_for(entered.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with pytest.raises(Failure, match="invalid_credentials"):
        store.get(session.key)
    await asyncio.wait_for(store._worker, 1)
    assert store.cas.logout.await_count == 2
    assert not store._pending
    await store.close()


async def test_logout_invalidates_even_with_an_active_request(store):
    session = await store.login("user", "password")
    with pytest.raises(Failure, match="invalid_credentials"):
        async with store.authorized(session):
            await asyncio.wait_for(store.logout(session), 1)
            with pytest.raises(Failure, match="invalid_credentials"):
                store.get(session.key)
            store.cas.logout.assert_awaited_once_with(session.identity)
