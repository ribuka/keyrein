"""Running a callback again and again on a window's timer, without animating.

PuiKit's animation ticks can do the same, but on Windows its backend repaints
the whole window 60 times a second for as long as one is registered.
"""

from collections.abc import Callable

from puikit.backend import Backend

from keyhac.core import log

logger = log.getLogger("Repeat")


def repeat(backend: Backend, interval: float, callback: Callable[[], object]) -> None:
    """Call back for as long as the backend's event loop runs.

    A callback that raises is called again all the same. Only the first of
    several failures in a row is logged, so that they do not fill the console.

    Parameters
    ----------
    backend : Backend
        An open backend; the callback runs on its main thread.
    interval : float
        Seconds before the first call, and from the end of a call to the next.
    callback : Callable[[], object]
        What to call. Its result is ignored.
    """
    failing = False

    def run() -> None:
        nonlocal failing
        try:
            callback()
            failing = False
        except Exception:
            if not failing:
                logger.exception("Periodic work failed; it will be tried again.")
            failing = True
        backend.call_later(interval, run)

    backend.call_later(interval, run)
