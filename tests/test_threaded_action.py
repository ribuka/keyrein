"""ThreadedAction's thread contract (keyhac/core/action.py).

starting() and finished() must both land on the event-loop thread, with only
run() on the pool worker - so a subclass can touch main-thread-only APIs
(UI, window moves, AX writes) in either callback without hopping by hand.
The dispatcher stands in for whichever loop is running: PuiKit's backend with
the console up, the platform EventLoop under --no-ui.
"""

import threading
import time

import pytest

from keyhac.core.action import ThreadedAction


class RecordingAction(ThreadedAction):
    """Records the thread each callback ran on, and signals when done.

    With *hold*, an Event, run() does not return before it is set.
    """

    def __init__(self, hold=None):
        self.hold = hold
        self.threads = {}
        self.result = None
        self.calls = []         # finished()'s results, one per call
        self.done = threading.Event()

    def starting(self):
        self.threads["starting"] = threading.get_ident()

    def run(self):
        self.threads["run"] = threading.get_ident()
        if self.hold is not None:
            self.hold.wait(5.0)
        return "payload"

    def finished(self, result):
        self.threads["finished"] = threading.get_ident()
        self.result = result
        self.calls.append(result)
        self.done.set()


class QueueDispatcher:
    """A stand-in event loop: queues callbacks, runs them where drain() is
    called, exactly as a real loop runs them on its own thread."""

    def __init__(self):
        self.queue = []
        self.lock = threading.Lock()
        self.drained = threading.Event()    # set once a drain() has ended

    def __call__(self, callback):
        with self.lock:
            self.queue.append(callback)

    def drain(self):
        with self.lock:
            callbacks, self.queue = self.queue, []
        for callback in callbacks:
            callback()
        self.drained.set()
        return len(callbacks)


def _wait(action, timeout=5.0):
    assert action.done.wait(timeout), "finished() never ran"


class LeftoverAction(ThreadedAction):
    """Another test's action, whose run() ends only when it is released."""

    def __init__(self):
        self.release = threading.Event()

    def run(self):
        self.release.wait(5.0)


@pytest.fixture(params=["alone", "with a leftover queued"])
def dispatcher(request, engine):
    """The dispatcher wired to a new engine, with or without the finished() of
    an action an earlier test left running.

    That one lands here because _done_callback hands it to whichever engine is
    the newest when run() ends, not to the one the action started on.
    """
    leftover = None
    if request.param != "alone":
        engine(lambda keymap: None)
        leftover = LeftoverAction()
        leftover()

    e = engine(lambda keymap: None)
    dispatcher = QueueDispatcher()
    e.keymap._set_main_thread_dispatcher(dispatcher)

    if leftover is not None:
        leftover.release.set()
        deadline = time.monotonic() + 5.0
        while not dispatcher.queue:
            assert time.monotonic() < deadline, "the leftover never arrived"
            time.sleep(0.01)
    return dispatcher


class TestThreadDispatch:

    def test_finished_runs_on_the_dispatcher_not_the_pool_thread(self, dispatcher):
        action = RecordingAction()
        action()

        # Nothing may reach finished() until the loop gets its turn.
        deadline = threading.Event()
        deadline.wait(0.3)
        assert not action.done.is_set()
        assert "run" in action.threads

        dispatcher.drain()
        assert action.calls == ["payload"]
        assert action.threads["finished"] == threading.get_ident()
        assert action.threads["run"] != threading.get_ident()

    def test_starting_and_finished_share_a_thread(self, dispatcher):
        # Held so that a leftover is always drained before this finished()
        # arrives: one drain() that ran something is not enough to stop at.
        action = RecordingAction(hold=dispatcher.drained)
        action()
        deadline = time.monotonic() + 5.0
        while not action.done.is_set():
            assert time.monotonic() < deadline, "finished() never ran"
            dispatcher.drain()

        assert action.threads["starting"] == action.threads["finished"]
        assert action.threads["run"] != action.threads["starting"]

    def test_without_a_dispatcher_finished_still_runs(self, engine):
        # Keyhac as a library, or under test: no loop is wired, so the
        # callback runs inline on the pool thread as it always did.
        e = engine(lambda keymap: None)
        assert e.keymap._main_thread_dispatcher is None

        action = RecordingAction()
        action()
        _wait(action)
        assert action.result == "payload"
        assert action.threads["finished"] == action.threads["run"]

    def test_a_failing_run_is_logged_not_raised(self, engine):
        e = engine(lambda keymap: None)
        dispatcher = QueueDispatcher()
        e.keymap._set_main_thread_dispatcher(dispatcher)

        finished_called = []

        class Boom(ThreadedAction):
            def run(self):
                raise RuntimeError("action bug")

            def finished(self, result):
                finished_called.append(result)

        Boom()()
        deadline = threading.Event()
        deadline.wait(0.3)
        dispatcher.drain()  # the exception surfaces here, and is swallowed
        assert finished_called == []


class TestCallOnMainThread:

    def test_dispatcher_receives_the_callback(self, engine):
        e = engine(lambda keymap: None)
        dispatcher = QueueDispatcher()
        e.keymap._set_main_thread_dispatcher(dispatcher)

        ran = []
        e.keymap.call_on_main_thread(lambda: ran.append(1))
        assert ran == []        # queued, not run inline
        dispatcher.drain()
        assert ran == [1]

    def test_unwired_runs_inline(self, engine):
        e = engine(lambda keymap: None)
        ran = []
        e.keymap.call_on_main_thread(lambda: ran.append(1))
        assert ran == [1]
