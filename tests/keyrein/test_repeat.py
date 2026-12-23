"""The timer behind the console's periodic work, and that an idle console draws nothing."""

import logging

import pytest
from puikit.backends.memory_backend import MemoryBackend

from keyhac.core import log
from keyhac.ui import console as console_module
from keyhac.ui.console import ConsoleWindow
from keyrein.repeat import repeat


class _Failing:
    """A callback that raises on the calls it is told to, counting them all."""

    def __init__(self, *failing_calls: int) -> None:
        """Start with no calls counted.

        Args:
            *failing_calls: Which calls raise, counted from 1.
        """
        self.calls = 0
        self._failing_calls = failing_calls

    def __call__(self) -> None:
        """Count the call, and raise if it is one of those told to."""
        self.calls += 1
        if self.calls in self._failing_calls:
            raise ValueError(f"call {self.calls}")


@pytest.fixture
def backend() -> MemoryBackend:
    """Give a backend whose timers fire only when the test says so."""
    return MemoryBackend(width=100, height=30)


def _fire(backend: MemoryBackend, times: int) -> None:
    """Let the interval pass again and again.

    Args:
        backend: The backend that holds the timers.
        times: How many intervals pass.
    """
    for _ in range(times):
        backend.fire_timers()


def _errors(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    """Pick out what was logged as an error.

    Args:
        caplog: The log of the test.

    Returns:
        The records, oldest first.
    """
    return [record for record in caplog.records if record.levelno >= logging.ERROR]


def test_the_callback_waits_for_the_first_interval(backend: MemoryBackend) -> None:
    """Starting a repeat runs nothing by itself."""
    callback = _Failing()
    repeat(backend, 0.1, callback)
    assert callback.calls == 0
    assert [delay for delay, _callback, _state in backend.later_timers] == [0.1]


def test_the_callback_runs_again_after_every_interval(backend: MemoryBackend) -> None:
    """Each run sets exactly one timer for the next."""
    callback = _Failing()
    repeat(backend, 0.1, callback)
    _fire(backend, 3)
    assert callback.calls == 3
    assert [delay for delay, _callback, _state in backend.later_timers] == [0.1]


def test_a_failing_callback_keeps_running(backend: MemoryBackend) -> None:
    """The hook's health check must not end with one bad run."""
    callback = _Failing(1, 2)
    repeat(backend, 0.1, callback)
    _fire(backend, 4)
    assert callback.calls == 4


def test_failures_in_a_row_are_logged_once(backend: MemoryBackend, caplog: pytest.LogCaptureFixture) -> None:
    """Ten tracebacks a second would push everything else out of the console."""
    repeat(backend, 0.1, _Failing(1, 2, 3))
    _fire(backend, 3)
    (error,) = _errors(caplog)
    assert error.exc_info is not None
    assert str(error.exc_info[1]) == "call 1"


def test_a_failure_after_a_success_is_logged_again(backend: MemoryBackend, caplog: pytest.LogCaptureFixture) -> None:
    """It may be another problem, so it is not hidden by the first."""
    repeat(backend, 0.1, _Failing(1, 2, 3, 5))
    _fire(backend, 5)
    assert len(_errors(caplog)) == 2


class _Hook:
    """A healthy keyboard hook that catches no keys."""

    installed = True

    def check_health(self) -> None:
        """Find nothing wrong."""


class _Keymap:
    """The one thing the console's periodic work asks of the engine."""

    _mcp_server_running = False


@pytest.fixture
def console(backend: MemoryBackend, monkeypatch: pytest.MonkeyPatch) -> ConsoleWindow:
    """Give an open console window drawn on the test's backend."""
    monkeypatch.setattr(log.Console, "_instance", None)
    monkeypatch.setattr(console_module, "create_backend", lambda _kind, **_options: backend)
    window = ConsoleWindow(_Keymap(), _Hook())
    window.open()
    return window


def _screen(backend: MemoryBackend) -> str:
    """Read what is drawn now.

    Args:
        backend: The backend that was drawn on.

    Returns:
        The lines of the screen.
    """
    return "\n".join(backend.snapshot())


def test_an_idle_console_asks_for_no_animation(console: ConsoleWindow, backend: MemoryBackend) -> None:
    """PuiKit repaints the whole window 60 times a second while any tick is registered."""
    _fire(backend, 3)
    assert backend.tick_callbacks == []


def test_an_idle_console_still_shows_new_log_lines(console: ConsoleWindow, backend: MemoryBackend) -> None:
    """The timer does the work the animation tick used to do."""
    log.Console.get_instance().write("written after opening\n")
    assert "written after opening" not in _screen(backend)
    _fire(backend, 1)
    assert "written after opening" in _screen(backend)
