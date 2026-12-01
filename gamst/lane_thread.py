"""A lane that runs on an event loop of its own, in its own thread.

Every Pipeline lane is a task of the host's one event loop. A lane that must keep up with its input whatever the others
do (the upstream person-track lane: every pose lane waits for its boxes) then waits behind the work of every other lane
for each step it awaits: measured on 관제탑, the upstream lane's own work was 7-18 ms per frame and it still ran p50
0.7-1.0 s behind (docs/measurements/upstream-identity-2026-11-30.md). :class:`LaneThread` gives such a module a loop of
its own: its coroutines, and the model workers it talks to (opened on that loop: a worker's pipes belong to the loop
that opened it), run there; the Pipeline awaits the result from its own loop.
"""
from __future__ import annotations

import asyncio
import threading


class LaneThread:
    """An event loop in a daemon thread. :meth:`run` awaits a coroutine on it from another loop."""

    def __init__(self, name='gamst-lane'):
        self.loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self.thread = threading.Thread(target=self._serve, name=name, daemon=True)
        self.thread.start()
        self._ready.wait(5)
        self.closed = False

    def _serve(self):
        asyncio.set_event_loop(self.loop)
        self.loop.call_soon(self._ready.set)
        self.loop.run_forever()

    def here(self):
        """Whether the caller runs on this lane's thread."""
        return threading.current_thread() is self.thread

    async def run(self, coroutine):
        """The coroutine's result, run on this lane's loop (at once when called from it)."""
        if self.here():
            return await coroutine
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coroutine, self.loop))

    def call(self, function, *args):
        """Call a plain function on this lane's loop (thread-safe), without waiting."""
        self.loop.call_soon_threadsafe(function, *args)

    def stop(self):
        if self.closed:
            return
        self.closed = True
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)


def settle(future, value):
    """Set an asyncio future's result from any thread (on its own loop's thread)."""
    loop = future.get_loop()

    def done():
        if not future.done():
            future.set_result(value)
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        done()
    else:
        loop.call_soon_threadsafe(done)
