"""Which keys are held down, so that the release of one goes where its press went."""


class HeldKeys:
    """The keys held down, by whether the application saw the press.

    The engine keeps it, not the configuration: a key can be held while the
    configuration is loaded again.
    """

    def __init__(self) -> None:
        """Start with no key held."""
        self._passed: set[int] = set()
        self._blocked: set[int] = set()

    def pass_press(self, code: int) -> None:
        """Note a press that the application sees.

        Args:
            code: The virtual key code.
        """
        self._passed.add(code)
        self._blocked.discard(code)

    def block_press(self, code: int) -> None:
        """Note a press that is kept from the application.

        It can be a repeat of one the application saw. The release is for the
        application then, which would take the key for held otherwise.

        Args:
            code: The virtual key code.
        """
        if code not in self._passed:
            self._blocked.add(code)

    def release(self, code: int) -> bool:
        """Note a release.

        Args:
            code: The virtual key code.

        Returns:
            Whether to keep it from the application too.
        """
        self._passed.discard(code)
        blocked = code in self._blocked
        self._blocked.discard(code)
        return blocked
