"""The last step of a path that leads to a mapping's key, and not to its value.

A module of its own, that imports nothing, for `scenet.compose` and `scenet.frontends.positions`
both read it.
"""

__all__ = ["KEY", "at_the_key"]


class _AtTheKey(str):
    """The step to a mapping's key, told from a key an author wrote `[key]`.

    It is that text, equal to it and written as it, so a path reads the same in a message, in
    JSON and in a fingerprint; only :func:`at_the_key` tells the two apart.
    """

    __slots__ = ()


#: The last step of a path to a mapping's key rather than to its value, as pydantic writes
#: one: `("cast", "old man", "[key]")` is the key `old man`.
KEY: str = _AtTheKey("[key]")


def at_the_key(step: object) -> bool:
    """Whether a step of a path is :data:`KEY`, and not a key the document calls `[key]`.

    Example:
        >>> from scenet.steps import KEY, at_the_key
        >>> KEY == "[key]", at_the_key(KEY), at_the_key("[key]")
        (True, True, False)
    """
    return isinstance(step, _AtTheKey)
