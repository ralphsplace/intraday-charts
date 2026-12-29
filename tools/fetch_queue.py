"""The collector's queue of fetches, and the pace they go out at.

One job: which fetch is next, and when. A task is (kind, symbol, day). Each is queued once; asking again with
front=True moves it up, so a chart being looked at never waits behind a long backfill. A fetch that came back empty
without a reason is tried again later (RETRY_SECONDS), then given up.
"""
from __future__ import annotations

import time
from collections import deque


class Pacer:
    """Keeps historical requests under IBKR's limit (60 per 10 minutes) with a small gap between them."""
    LIMIT, WINDOW, MIN_GAP = 50, 600.0, 2.0

    def __init__(self, clock=time.monotonic):
        self.clock, self.times = clock, deque()

    def ready(self) -> bool:
        now = self.clock()
        while self.times and now - self.times[0] > self.WINDOW:
            self.times.popleft()
        if self.times and now - self.times[-1] < self.MIN_GAP:
            return False
        return len(self.times) < self.LIMIT

    def note(self) -> None:
        self.times.append(self.clock())


class FetchQueue:
    RETRY_SECONDS = (60, 300, 900)

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.waiting: deque = deque()
        self.later: dict = {}               # task -> when to try it again
        self.tries: dict = {}               # task -> failed tries so far

    def __len__(self) -> int:
        return len(self.waiting)

    def __iter__(self):
        return iter(self.waiting)

    def add(self, tasks, front: bool = False) -> None:
        """Queue tasks in the order given: at the end (ones already queued keep their place), or all at the front."""
        tasks = list(dict.fromkeys(tasks))
        for t in tasks:                                     # asked for again: don't wait for the retry
            if self.later.pop(t, None) is not None:
                self.tries.pop(t, None)
        if front:
            moved = set(tasks)
            self.waiting = deque([*tasks, *(t for t in self.waiting if t not in moved)])
        else:
            have = set(self.waiting)
            self.waiting.extend(t for t in tasks if t not in have)

    def next(self):
        return self.waiting.popleft()

    def wake(self) -> None:
        """Put retries whose time has come back in the queue."""
        now = self.clock()
        for t in [t for t, at in self.later.items() if at <= now]:
            del self.later[t]
            if t not in self.waiting:
                self.waiting.append(t)

    def done(self, task) -> None:
        self.tries.pop(task, None)

    def failed(self, task) -> float | None:
        """Try the task again later. Returns the seconds until then, or None when it has had all its tries."""
        n = self.tries.get(task, 0)
        if n >= len(self.RETRY_SECONDS):
            self.tries.pop(task, None)
            return None
        self.tries[task] = n + 1
        self.later[task] = self.clock() + self.RETRY_SECONDS[n]
        return self.RETRY_SECONDS[n]

    def retries(self) -> list[dict]:
        """For the status: what will be tried again, and in how many seconds."""
        now = self.clock()
        return [{"kind": k, "symbol": s, "day": d, "seconds": max(0, round(at - now))} for (k, s, d), at in self.later.items()]
