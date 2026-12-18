"""The nearest word to a misspelt one, so a message can say what to write instead.

Dependency-free, and deterministic: the answer depends on the words, never on the order
they are offered in.
"""

from collections.abc import Sequence

__all__ = ["nearest"]


def _budget(length: int) -> int:
    """How many edits away a word may be, by the length of the word written."""
    if length <= 2:
        return 0  # one or two letters: only a difference of case
    if length <= 4:
        return 1
    return 2


def _distance(left: str, right: str, limit: int) -> int | None:
    """Optimal-string-alignment distance between two words, `None` if past `limit`.

    A swap of two neighbouring letters is one edit, as a typist makes it.
    """
    before: list[int] = []
    last = list(range(len(right) + 1))
    for row, a in enumerate(left, start=1):
        current = [row]
        for column, b in enumerate(right, start=1):
            cost = 0 if a == b else 1
            best = min(last[column] + 1, current[column - 1] + 1, last[column - 1] + cost)
            if row > 1 and column > 1 and a == right[column - 2] and left[row - 2] == b:
                best = min(best, before[column - 2] + 1)
            current.append(best)
        if min(current) > limit:
            return None
        before, last = last, current
    return last[-1] if last[-1] <= limit else None


def nearest(wanted: str, offered: Sequence[str]) -> str | None:
    """The offered word nearest to `wanted`, or `None` if none is near.

    Words are compared without regard to case. How near is near depends on the length of
    `wanted`: one or two letters suggest only a word that differs by case, three or four
    allow one edit, five or more two. A swap of two neighbouring letters is one edit.
    Of equal candidates the nearer wins, then the first in alphabetical order, whatever
    order they were offered in. `wanted` itself is never returned.

    Example:
        >>> from scenet.nearest import nearest
        >>> nearest("cmaera", ["cast", "camera"])
        'camera'
        >>> nearest("x", ["y"]) is None
        True
    """
    folded = wanted.casefold()
    limit = _budget(len(folded))
    best: tuple[int, str, str] | None = None
    for candidate in offered:
        if candidate == wanted:
            continue
        other = candidate.casefold()
        if abs(len(other) - len(folded)) > limit:
            continue
        distance = _distance(folded, other, limit)
        if distance is None:
            continue
        rank = (distance, other, candidate)
        if best is None or rank < best:
            best = rank
    return best[2] if best else None
