r"""Test ids that pytest has nothing to escape, so they are the same in every session.

pytest escapes an id that is not printable ASCII, and keeps the ids a `parametrize` with
`ids=` resolved on its mark. A second session in the same process -- mutmut runs several --
escapes those kept ids again, so `'2.0\\n'` becomes `'2.0\\\\n'` and no longer names a test
(#535). `tests/test_mutation_legs.py` holds every id of the suite to that.
"""


def plain(value: object) -> str:
    """`value` as `repr` writes it, but a string's characters that pytest would escape -- and
    the backslash -- each written `U+XXXX` instead: `'2.0U+000A'` for `"2.0\\n"`."""
    text = f"'{value}'" if isinstance(value, str) else repr(value)
    return "".join(
        character if " " <= character <= "~" and character != "\\" else f"U+{ord(character):04X}"
        for character in text
    )
