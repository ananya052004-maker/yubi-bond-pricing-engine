import pytest

from bondengine.conventions.registry import Registry


def test_register_and_get_is_case_insensitive() -> None:
    registry: Registry[str] = Registry("widget")
    registry.register("Foo", "implementation")
    assert registry.get("foo") == "implementation"
    assert registry.get("FOO") == "implementation"


def test_register_duplicate_raises() -> None:
    registry: Registry[str] = Registry("widget")
    registry.register("Foo", "a")
    with pytest.raises(ValueError, match="already registered"):
        registry.register("foo", "b")


def test_get_unknown_lists_available() -> None:
    registry: Registry[str] = Registry("widget")
    registry.register("Foo", "a")
    registry.register("Bar", "b")
    with pytest.raises(KeyError, match="BAR, FOO"):
        registry.get("baz")


def test_names_sorted() -> None:
    registry: Registry[str] = Registry("widget")
    registry.register("Zeta", "z")
    registry.register("Alpha", "a")
    assert registry.names() == ["ALPHA", "ZETA"]
