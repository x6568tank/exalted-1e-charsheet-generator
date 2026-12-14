"""
server/session.py — one application context for each browser session.

A registry holds the live context of each session, keyed by the session. The
design is `docs/plans/hosting-state-model.md` section 3.4.

⚠ Never share one context between sessions. `ui/builder.py:register_pages`
builds one `ctx` in `main()` and its routes close over it, thus each browser
edits one `Character` (section 3.1). The hosted server must not do this.

The contract:

  * `ctx_for(key)` returns the same context for the same key. The GM handoff repoints
    `ctx.character` by reference and then loads a new page. A copy breaks it, and no
    test outside this file fails.
  * Two keys get two contexts. The factory makes each one.
  * Idle and capacity eviction skip pinned contexts. The count limit is soft
    while more editors are open than the cache can hold.
  * An evicted session rebuilds from the factory on its next request.

⚠ This module imports no web toolkit and no database. The caller supplies the key
and the factory. Auth maps a cookie to a user; this module does not.

⚠ The registry holds live `Character` objects. Thus it can never be JSON, thus it
can never move between processes. Run one worker. Section 3.4 gives the evidence:
Redis makes every NiceGUI store serialized, so it is not an alternative.

⚠ This class is not thread-safe. It is safe under one asyncio event loop, because
no method of it awaits. Do not add an `await` to a mutating method.

⚠ Eviction discards work that is not saved. `on_evict` is the seam for the
debounced auto-save of section 3.7. A deployment that supplies no hook loses the
edits of an idle session.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
import time
from typing import Generic, TypeVar

T = TypeVar("T")

# One hour idle, and 200 live sessions. Both are memory settings, not rules.
# A context holds one Character and one Party, thus the cost of a session is small
# but not zero.
_DEFAULT_MAX_IDLE_SECONDS = 3600.0
_DEFAULT_MAX_SESSIONS = 200


@dataclass
class _Entry(Generic[T]):
    """One live context and the time of its last use."""

    ctx: T
    last_used: float
    viewers: int = 0


@dataclass
class SessionRegistry(Generic[T]):
    """The live contexts of all browser sessions.

    `factory` takes a session key and returns a new context. The registry
    calls it on the first request of a session, and again after an eviction.

    `max_idle_seconds` and `max_sessions` bound the registry. `sweep` applies the
    first; a new session applies the second.

    `on_evict` takes the key and the context of a session that leaves the
    registry. Supply the auto-save here.

    `clock` returns seconds. It defaults to `time.monotonic`. A test supplies its
    own.

    ⚠ Instantiate this once for each process, in the wiring layer. A module-level
    instance shares state between tests.
    """

    factory: Callable[[str], T]
    max_idle_seconds: float = _DEFAULT_MAX_IDLE_SECONDS
    max_sessions: int = _DEFAULT_MAX_SESSIONS
    on_evict: Callable[[str, T], None] | None = None
    clock: Callable[[], float] = time.monotonic
    _entries: dict[str, _Entry[T]] = field(default_factory=dict, init=False, repr=False)

    # ----------------------------------------------------------------- #
    # Read
    # ----------------------------------------------------------------- #

    def ctx_for(self, key: str) -> T:
        """Return the context of session `key`, and record the use.

        Build the context from the factory if the session has none. Apply the
        count bound after the insert, and never to the new session.
        """
        entry = self._entries.get(key)
        if entry is None:
            entry = _Entry(ctx=self.factory(key), last_used=self.clock())
            self._entries[key] = entry
            self._apply_cap(protect=key)
        else:
            entry.last_used = self.clock()
        return entry.ctx

    def pin(self, key: str) -> Callable[[], None]:
        """Keep an open editor's object live until its client is deleted.

        Each tab gets its own release callback. Explicit deletion can still
        discard a context, so a late release must never unpin its replacement.
        """
        entry = self._entries[key]
        entry.viewers += 1
        released = False

        def release() -> None:
            nonlocal released
            if released or self._entries.get(key) is not entry:
                return
            released = True
            entry.viewers -= 1
            entry.last_used = self.clock()
            self._apply_cap(protect=None)

        return release

    def peek(self, key: str) -> T | None:
        """Return the context of session `key`, or None. Do not build one, and do
        not record a use.

        ⚠ A read of the context of another account uses this. A page that polls
        with `ctx_for` keeps that context alive, and builds one if it is absent.
        """
        entry = self._entries.get(key)
        return None if entry is None else entry.ctx

    def keys(self) -> list[str]:
        """The keys of the live sessions, in insertion order."""
        return list(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, key: object) -> bool:
        return key in self._entries

    def __iter__(self) -> Iterator[str]:
        return iter(self._entries)

    # ----------------------------------------------------------------- #
    # Eviction
    # ----------------------------------------------------------------- #

    def sweep(self) -> int:
        """Evict each session that is idle for more than `max_idle_seconds`.

        Return the number of evicted sessions. ⚠ Stop and re-raise if `on_evict`
        fails, and keep that session. See `_evict`.
        """
        cutoff = self.clock() - self.max_idle_seconds
        stale = [key for key, entry in self._entries.items()
                 if not entry.viewers and entry.last_used < cutoff]
        for key in stale:
            self._evict(key)
        return len(stale)

    def discard(self, key: str) -> None:
        """Evict session `key`. Do nothing if the session is not in the registry.

        A logout calls this.
        """
        if key in self._entries:
            self._evict(key)

    def clear(self) -> None:
        """Evict all sessions. A shutdown calls this, to run the hook on each."""
        for key in self.keys():
            self._evict(key)

    # ----------------------------------------------------------------- #
    # Internals
    # ----------------------------------------------------------------- #

    def _evict(self, key: str) -> None:
        """Remove session `key` and run `on_evict`.

        ⚠ Put the session back and re-raise if the hook fails. An eviction
        discards work that is not saved, thus a failed save must not also lose the
        context. Memory is the cheaper loss.
        """
        entry = self._entries.pop(key)
        if self.on_evict is None:
            return
        try:
            self.on_evict(key, entry.ctx)
        except BaseException:
            self._entries[key] = entry
            raise

    def _apply_cap(self, *, protect: str | None) -> None:
        """Evict the least recently used sessions until the count is in bounds.

        Open editors may exceed the cap until a client releases its context.
        """
        while len(self._entries) > self.max_sessions:
            candidates = [key for key, entry in self._entries.items()
                          if key != protect and not entry.viewers]
            if not candidates:
                return
            oldest = min(candidates, key=lambda key: self._entries[key].last_used)
            self._evict(oldest)
