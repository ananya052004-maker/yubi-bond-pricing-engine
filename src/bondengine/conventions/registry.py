"""Generic name -> implementation registry for pluggable conventions."""

from __future__ import annotations


class Registry[T]:
    """Case-insensitive name -> implementation lookup for one kind of convention.

    Adding a new convention anywhere in the engine is just one `.register()`
    call; nothing that consumes the registry needs to change.
    """

    def __init__(self, kind: str) -> None:
        self._kind = kind
        self._entries: dict[str, T] = {}

    def register(self, name: str, implementation: T) -> None:
        key = name.upper()
        if key in self._entries:
            raise ValueError(f"{self._kind} '{name}' is already registered")
        self._entries[key] = implementation

    def get(self, name: str) -> T:
        key = name.upper()
        try:
            return self._entries[key]
        except KeyError:
            available = ", ".join(sorted(self._entries)) or "(none registered)"
            raise KeyError(f"unknown {self._kind} '{name}'; available: {available}") from None

    def names(self) -> list[str]:
        return sorted(self._entries)
