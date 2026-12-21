import asyncio
import secrets
import time
from collections import deque
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from mcp_host.shared.errors import Failure
from mcp_host.shared.identity import Identity

if TYPE_CHECKING:
    from mcp_host.features.duplicate_charge.handler import CaseBook
    from mcp_host.shared.security.cas import CAS

RETRY_DELAYS = (0, 0.05, 0.25)
RECHECK_SECONDS = 5


@dataclass(frozen=True, repr=False)
class Session:
    identity: Identity
    book: "CaseBook"
    expires_at: float
    key: str = field(default_factory=secrets.token_urlsafe)
    csrf: str = field(default_factory=secrets.token_urlsafe)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def require_csrf(self, token: str) -> None:
        if not token.isascii() or not secrets.compare_digest(self.csrf, token):
            raise Failure("csrf_failed")


class Sessions:
    def __init__(self, cas: "CAS", make_book: Callable[[Identity], "CaseBook"]):
        self.cas = cas
        self.make_book = make_book
        self._active: dict[str, Session] = {}
        self._pending: deque[Identity] = deque()
        self._worker: asyncio.Task | None = None

    async def login(self, username: str, password: str) -> Session:
        identity = await self.cas.login(username, password)
        now = time.monotonic()
        expiry = min(now + 900, identity.expires_at)
        if expiry <= now:
            raise Failure("invalid_credentials")
        session = Session(identity, self.make_book(identity), expiry)
        self._active[session.key] = session
        asyncio.get_running_loop().call_later(expiry - now, self._active.pop, session.key, None)
        return session

    def get(self, key: str) -> Session:
        session = self._active.get(key)
        if session is None or time.monotonic() >= session.expires_at:
            self._active.pop(key, None)
            raise Failure("invalid_credentials")
        return session

    @asynccontextmanager
    async def authorized(self, session: Session):
        async with session.lock:
            self.get(session.key)
            try:
                await self.cas.check(session.identity)
            except Failure as error:
                if error.status in (401, 403):
                    self._active.pop(session.key, None)
                    raise Failure("invalid_credentials") from None
                raise
            self.get(session.key)
            yield session.book
            self.get(session.key)

    async def logout(self, session: Session) -> None:
        self.get(session.key)
        del self._active[session.key]
        try:
            for delay in RETRY_DELAYS:
                if delay:
                    await asyncio.sleep(delay)
                if await self._revoke(session.identity):
                    return
        except asyncio.CancelledError:
            self._schedule_revocation(session.identity)
            raise
        self._schedule_revocation(session.identity)
        raise Failure("dependency_unavailable")

    def _schedule_revocation(self, identity: Identity) -> None:
        self._pending.append(identity)
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._retry_pending())

    async def _revoke(self, identity: Identity) -> bool:
        if time.monotonic() >= identity.expires_at:
            return True
        try:
            async with asyncio.timeout(2):
                await self.cas.logout(identity)
            return True
        except Failure as error:
            # CAS can reject the bearer after the first logout response was lost.
            return error.status == 401
        except TimeoutError:
            return False

    async def _retry_pending(self) -> None:
        while self._pending:
            await asyncio.sleep(RECHECK_SECONDS)
            for _ in range(len(self._pending)):
                identity = self._pending.popleft()
                if not await self._revoke(identity):
                    self._pending.append(identity)

    async def close(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)
        self._pending.clear()
        self._active.clear()
