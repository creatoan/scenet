"""What a document says of itself: its language, its schema, its kind, and what a tool keeps.

The top of a scene used to be all defaults: every key beside `panels:` was one each panel
inherits, so no key could say anything of the document itself, and nothing told a document
of this language from one of the next. Now some keys are the document's own, and nobody's
default:

- `scenet: 1`, the **language** it is written in: the language's major version, an integer,
  separate from the version of the package. Left out, it is 1. A later one is refused with
  nothing else said, since a document of a later language is not one of this language with
  mistakes in it.
- `$schema`, the JSON Schema an editor validates the document with.
- `meta`, what the document says of itself to whoever files it: its `title`, `rights`,
  `identifier`, `creators` and `date`, and no other key. The pages' SVG and the PDF hold it.
- `language`, in a panel, a scene or a comic script's front matter: the language its words
  are written in, `fr`, which a screen reader pronounces them in. Not to be read as
  `scenet`, the version of the language of the document itself.
- `kind`, in a panel, a scene or a comic script's front matter: `panel`, `scene` or `book`.
  A document is still read by its shape -- one with `panels:` is a scene -- and `kind` only
  says so, so a document that says one thing and is another is refused. Books are not yet.
- `include` and `defaults`, kept for a later version of the language, and refused today.

And any key that starts with `x-` is an **extension**: accepted and ignored in every mapping
of every document, so a tool can annotate one. No actor id or panel name starts with `x-`
(:mod:`scenet.identifiers`), so a key under `cast:` or `panels:` is never both.

`direction`, `page`, `pages` and `panels` are the document's too, and were already.

Example:
    >>> from scenet.namespace import LANGUAGE, split_head, stripped
    >>> document = stripped({"scenet": 1, "x-tool": "draft", "cast": {}})
    >>> split_head(document, ("scenet",)), LANGUAGE
    (({'scenet': 1}, {'cast': {}}), 1)
"""

import re
from collections.abc import Collection
from enum import StrEnum
from typing import Annotated, Any

from pydantic import AfterValidator, BeforeValidator, Field, StrictInt, WithJsonSchema
from pydantic_core import PydanticCustomError

from scenet.errors import RuleViolationError
from scenet.identifiers import EXTENSION_PREFIX
from scenet.ir import LETTERED_PATTERN, Pattern, Strict, SvgText, Text
from scenet.limits import LIMIT_RULE, LIMITS
from scenet.safe_yaml import as_written, echo

__all__ = [
    "ASSET_KEYS",
    "DOCUMENT_KEYS",
    "EXTENSION_PREFIX",
    "KIND_KEY",
    "LANGUAGE",
    "LANGUAGE_CHARACTERS",
    "LANGUAGE_KEY",
    "LANGUAGE_PATTERN",
    "META_KEY",
    "NOT_YET_KEYS",
    "SCHEMA_KEY",
    "VERSION_KEY",
    "AssetHead",
    "Creator",
    "DocumentHead",
    "Kind",
    "Meta",
    "is_extension",
    "kind_fault",
    "language_fault",
    "own_document_key",
    "split_head",
    "stripped",
    "without_extensions",
]

#: The language this Scenet reads: the major version a document's `scenet:` names.
LANGUAGE = 1

#: The key a document's language is written under.
VERSION_KEY = "scenet"

#: The key naming the JSON Schema an editor checks the document with.
SCHEMA_KEY = "$schema"

#: The key under which a document says its title, its rights and who made it.
META_KEY = "meta"

#: The key saying which language a document's words are written in.
LANGUAGE_KEY = "language"

#: The most characters a language tag has: far more than any language needs, and a bound,
#: since a book's Core repeats it on every panel.
LANGUAGE_CHARACTERS = 100

#: The key saying which kind of document it is.
KIND_KEY = "kind"

#: The keys a later version of the language will read, refused until then.
NOT_YET_KEYS = ("include", "defaults")

#: The keys every document has of its own: a puppet file and an artwork contract too.
ASSET_KEYS = (VERSION_KEY, SCHEMA_KEY, META_KEY)

#: The keys a panel, a scene and a comic script's front matter have of their own.
DOCUMENT_KEYS = (*ASSET_KEYS, LANGUAGE_KEY, KIND_KEY, *NOT_YET_KEYS)


class Kind(StrEnum):
    """Which kind of document it is: one panel, a scene of panels, or a book of scenes.

    A document is read by its shape whether it says or not: one with `panels:` is a scene,
    and one without is a panel. Books are for a later version of the language.
    """

    PANEL = "panel"
    """One panel: a document with no `panels:`."""
    SCENE = "scene"
    """Panels under `panels:`, and the pages they are laid out on."""
    BOOK = "book"
    """Reserved for a later version of the language, which reads books."""


def is_extension(key: object) -> bool:
    """Whether a key is an extension's, which every mapping takes and nobody reads.

    Example:
        >>> from scenet.namespace import is_extension
        >>> is_extension("x-tool"), is_extension("X-tool"), is_extension("xtool")
        (True, False, False)
    """
    return isinstance(key, str) and key.startswith(EXTENSION_PREFIX)


def without_extensions(node: object) -> object:
    """A document's value with every extension key taken out, at every depth.

    In lists too, where a mapping in a list -- a script event -- is a mapping like any other.

    Example:
        >>> from scenet.namespace import without_extensions
        >>> without_extensions([{"say": {"by": "a", "x-take": 2}, "x-id": 1}])
        [{'say': {'by': 'a'}}]
    """
    if isinstance(node, dict):
        return {
            key: without_extensions(value) for key, value in node.items() if not is_extension(key)
        }
    if isinstance(node, list):
        return [without_extensions(item) for item in node]
    return node


def stripped(data: dict[str, Any]) -> dict[str, Any]:
    """A document's top-level mapping with every extension key taken out, at every depth."""
    return {key: without_extensions(value) for key, value in data.items() if not is_extension(key)}


def split_head(
    data: dict[str, Any], keys: Collection[str]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """A document's own keys, and the rest of it, each in the order it was written."""
    head = {key: value for key, value in data.items() if key in keys}
    rest = {key: value for key, value in data.items() if key not in keys}
    return head, rest


def whole(value: object) -> object:
    """A number written with a point but none after it, `1.0`, as the whole number it is.

    JSON has one kind of number, so a JSON Schema's `integer` is any number with nothing
    after its point, and a document that writes `scenet: 1.0` is of language 1 to an editor.
    So it is to Scenet. `1.5` is no whole number, and is left for validation to refuse.

    Example:
        >>> from scenet.namespace import whole
        >>> whole(1.0), whole(1.5), whole(True)
        (1, 1.5, True)
    """
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def language_fault(head: dict[str, Any]) -> RuleViolationError | None:
    """The fault of a document written for a later language than this one, or None.

    Found before anything else, and alone: what a later language means by its keys is not
    this one's to say, so nothing more is checked.

    Example:
        >>> from scenet.namespace import language_fault
        >>> str(language_fault({"scenet": 2})).split(";")[0]
        'written for Scenet language 2'
        >>> language_fault({"scenet": 1}) is None
        True
    """
    value = whole(head.get(VERSION_KEY))
    if not isinstance(value, int) or isinstance(value, bool) or value <= LANGUAGE:
        return None
    return RuleViolationError(
        f"written for Scenet language {echo(str(value))}; this is language {LANGUAGE}. Compile it "
        f"with a later Scenet, one that reads language {echo(str(value))}",
        rule="language-version",
        loc=(VERSION_KEY,),
    )


def _not_yet(key: str, value: object, purpose: str, instead: str) -> object:
    """Refuse a key kept for a later language, unless it is written as `null`: not written."""
    if value is None:
        return None
    raise RuleViolationError(
        f"'{key}' is not yet in the language: a later version will read it, {purpose}. "
        f"Delete it; {instead}",
        rule="not-yet",
    )


def _no_include(value: object) -> object:
    """Refuse an `include`, kept for a later language."""
    return _not_yet(
        "include",
        value,
        "to read one document into another",
        "write here what it would include",
    )


def _no_defaults(value: object) -> object:
    """Refuse `defaults`, kept for a later language."""
    return _not_yet(
        "defaults",
        value,
        "to give the panels of a scene what they share",
        "in a scene, a key written beside `panels:` is a default every panel inherits",
    )


def _no_book(value: Kind) -> Kind:
    """Refuse `kind: book`, kept for a later language."""
    if value is Kind.BOOK:
        raise RuleViolationError(
            "'kind: book' is not yet in the language: a later version will read books. "
            "Write `kind: scene` for a scene, or leave `kind` out",
            rule="not-yet",
        )
    return value


#: The language a document is written in: a whole number, at least 1. One later than this
#: language is refused by :func:`language_fault`, which the schema says as a maximum.
Version = Annotated[
    StrictInt, Field(ge=1, json_schema_extra={"maximum": LANGUAGE}), BeforeValidator(whole)
]

#: A key kept for a later language. Only `null`, which is not writing it, is accepted.
Reserved = Annotated[object, WithJsonSchema({"type": "null"})]


#: The most creators one document names.
CREATORS = 100

#: A date as ISO 8601 writes a year, a month of it or a day of it: `2024`, `2024-05`,
#: `2024-05-31`. Each month takes its own days, February 29 only in a leap year, and there
#: is no year 0000. All of it is in the pattern, so the schema refuses what Scenet refuses.
DATE_PATTERN = (
    r"^(?!0000)(?:[0-9]{4}(?:-(?:(?:0[13578]|1[02])(?:-(?:0[1-9]|[12][0-9]|3[01]))?"
    r"|(?:0[469]|11)(?:-(?:0[1-9]|[12][0-9]|30))?"
    r"|02(?:-(?:0[1-9]|1[0-9]|2[0-8]))?))?"
    r"|(?:[0-9]{2}(?:0[48]|[2468][048]|[13579][26])|(?:[02468][048]|[13579][26])00)-02-29)$"
)
_DATE = re.compile(DATE_PATTERN)


#: A language tag as BCP 47 writes one (RFC 5646, 2.1): a language of two or three letters,
#: then a script, a region, variants and extensions, each if need be; or a private one,
#: `x-...`. No registry is looked up. Two things the RFC's grammar has are left out: a
#: language of four to eight letters, since none is registered and `french` is a mistake for
#: `fr`, and the old irregular tags, `i-klingon`: the registry gives nearly all of them a
#: replacement, `tlh`, and `i-default`, `i-enochian` and `i-mingo` name no language a screen
#: reader speaks.
LANGUAGE_PATTERN = (
    r"^(?:[A-Za-z]{2,3}(?:-[A-Za-z]{3}){0,3}"
    r"(?:-[A-Za-z]{4})?"
    r"(?:-(?:[A-Za-z]{2}|[0-9]{3}))?"
    r"(?:-(?:[A-Za-z0-9]{5,8}|[0-9][A-Za-z0-9]{3}))*"
    r"(?:-[0-9A-WY-Za-wy-z](?:-[A-Za-z0-9]{2,8})+)*"
    r"(?:-[Xx](?:-[A-Za-z0-9]{1,8})+)?"
    r"|[Xx](?:-[A-Za-z0-9]{1,8})+)$"
)
_LANGUAGE_TAG = re.compile(LANGUAGE_PATTERN)


def _no_flag(value: object) -> object:
    """Refuse `true` and `false`, which a lettered line reads as words and a head does not."""
    if isinstance(value, bool):
        said = str(value).lower()
        raise ValueError(f"'{said}' is a flag, not text: quote it, or leave the key out")
    return value


def _not_blank(value: str) -> str:
    """Refuse text with nothing in it."""
    if not value.strip():
        raise ValueError("the text is empty or only white space: write it, or leave the key out")
    return value


def _a_date(value: str) -> str:
    """Refuse a `date` that is not a year, a month or a day."""
    if _DATE.fullmatch(value) is None:
        raise ValueError(
            f"'{echo(value)}' is not a date: write a year, `2024`, a month, `2024-05`, or a day, "
            "`2024-05-31`"
        )
    return value


def _a_language(value: str) -> str:
    """Refuse a `language` that is not a language tag."""
    if len(value) > LANGUAGE_CHARACTERS:
        raise RuleViolationError(
            f"a language tag has at most {LANGUAGE_CHARACTERS} characters, and this one "
            f"{len(value)}: write the shortest that says it, `fr`, `pt-BR`",
            rule=LIMIT_RULE,
        )
    if _LANGUAGE_TAG.fullmatch(value) is None:
        raise ValueError(
            f"'{echo(value)}' is not a language tag: write the language's code of two or three "
            "letters, `fr`, and if it matters a script or a region after a hyphen, `zh-Hant`, "
            "`pt-BR`"
        )
    return value


def _few(creators: tuple["Creator", ...]) -> tuple["Creator", ...]:
    """Refuse more creators than a document names."""
    if len(creators) > CREATORS:
        raise RuleViolationError(
            f"a document names at most {CREATORS} creators, and this one {len(creators)}",
            rule=LIMIT_RULE,
        )
    return creators


#: Text of `meta`: what a line of lettering may hold, since it is written into the SVG and
#: the PDF. A number is the text it was written as, as everywhere; a flag is refused.
MetaText = Annotated[
    SvgText,
    Field(
        max_length=LIMITS.characters_per_text,
        json_schema_extra={"type": ["string", "number"]},
    ),
    AfterValidator(_not_blank),
    Pattern(LETTERED_PATTERN),
    BeforeValidator(_no_flag),
]

#: A date, as text. A year written without quotes is a number in Scenet YAML, so the schema
#: takes a whole number too.
Date = Annotated[
    SvgText,
    AfterValidator(_a_date),
    Pattern(DATE_PATTERN),
    Field(json_schema_extra={"type": ["string", "integer"], "minimum": 1000, "maximum": 9999}),
    BeforeValidator(_no_flag),
]


#: The language a document's words are in: a BCP 47 language tag, kept as it was written.
#: No number and no flag is a tag, so the schema takes text alone: `Text` without what widens it.
LanguageTag = Annotated[
    str,
    BeforeValidator(as_written),
    AfterValidator(_a_language),
    Pattern(LANGUAGE_PATTERN),
    Field(json_schema_extra={"maxLength": LANGUAGE_CHARACTERS}),
    BeforeValidator(_no_flag),
]


class Creator(Strict):
    """One who made the document: a person or a studio, and what they did."""

    name: MetaText
    """Their name."""
    role: MetaText | None = None
    """What they did, in your words: `writer`, `artist`, `letterer`."""


class Meta(Strict):
    """What a document says of itself to whoever files it.

    The SVG of a page and the PDF hold it. No other key is taken, `x-` ones excepted.
    """

    title: MetaText | None = None
    """The title of the work."""
    rights: MetaText | None = None
    """Who holds which rights in it: a copyright notice or a licence."""
    identifier: MetaText | None = None
    """What identifies it, such as an ISBN or a URL."""
    creators: (
        Annotated[
            tuple[Creator, ...],
            AfterValidator(_few),
            Field(json_schema_extra={"maxItems": CREATORS}),
        ]
        | None
    ) = None
    """Who made it, each by name, with the role of each: at most 100."""
    date: Date | None = None
    """When it was made or published: a year, a month or a day, `2024`, `2024-05` or
    `2024-05-31`.
    """


def _a_mapping(value: object) -> object:
    """Refuse a `meta:` that is not a mapping, in the words every other mapping is refused."""
    if value is None or isinstance(value, dict | Meta):
        return value
    raise PydanticCustomError("dict_type", "Input should be a valid dictionary")


class AssetHead(Strict):
    """What any document says of itself: a puppet file and an artwork contract as well."""

    scenet: Version | None = None
    """The language the document is written in: the major version of the Scenet language,
    an integer, which is not the version of the package. Left out, it is 1. A document
    written for a later language is refused, with nothing else said of it.
    """
    schema_: Text | None = Field(
        default=None,
        alias=SCHEMA_KEY,
        title="Schema",
        description=(
            "The JSON Schema an editor checks the document with: a path or a URL. Scenet "
            "reads its own schema, whatever this says."
        ),
    )
    meta: Annotated[Meta | None, BeforeValidator(_a_mapping)] = None
    """What the document says of itself: its title, rights, identifier, creators and date.
    No other key is taken, `x-` ones excepted. The SVG of a page and the PDF hold it.
    """


class DocumentHead(AssetHead):
    """What a panel, a scene or a comic script's front matter says of itself."""

    language: LanguageTag | None = None
    """The language the document's words are written in, as a BCP 47 tag: `fr`, `pt-BR`,
    `zh-Hant`. A screen reader pronounces them in it. Left out, no output says one. It
    says nothing of `scenet`, the version of the Scenet language.
    """
    kind: Annotated[Kind, AfterValidator(_no_book)] | None = None
    """Which kind of document it is: `panel`, or `scene` for one with `panels:`. A document
    is read by its shape whether it says or not, so one that says it is a scene and has no
    `panels:` is refused, as is the other way round. `book` is kept for a later version of
    the language.
    """
    include: Annotated[Reserved, AfterValidator(_no_include)] = None
    """Kept for a later version of the language, which will read one document into
    another. Refused until then.
    """
    defaults: Annotated[Reserved, AfterValidator(_no_defaults)] = None
    """Kept for a later version of the language. Refused until then: in a scene, a key
    written beside `panels:` is a default every panel inherits.
    """

    def said(self) -> dict[str, Any]:
        """What `meta` says, each value as text, without the keys that say nothing.

        Example:
            >>> from scenet.namespace import DocumentHead
            >>> DocumentHead.model_validate({"meta": {"title": 1984, "date": None}}).said()
            {'title': '1984'}
        """
        return {} if self.meta is None else self.meta.model_dump(mode="json", exclude_none=True)


def kind_fault(
    head: dict[str, Any], shape: Kind, *, why: str | None = None
) -> RuleViolationError | None:
    """The fault of a document whose `kind` is not the kind its shape makes it, or None.

    Args:
        head: The document's own keys, as written.
        shape: What its shape makes it: a scene with `panels:`, a panel without.
        why: What to say in place of the message for its shape, for a comic script.

    Example:
        >>> from scenet.namespace import Kind, kind_fault
        >>> kind_fault({"kind": "scene"}, Kind.SCENE) is None
        True
        >>> kind_fault({"kind": "panel"}, Kind.SCENE).rule
        'document-kind'
    """
    written = head.get(KIND_KEY)
    # One that is not a kind, or a book, is the model's to refuse.
    if written not in (Kind.PANEL, Kind.SCENE) or written == shape:
        return None
    if why is None:
        why = (
            "this document says `kind: panel`, but it holds its panels under `panels:`, which "
            "makes it a scene: write `kind: scene`, or leave `kind` out"
            if shape is Kind.SCENE
            else "this document says `kind: scene`, but it has no `panels:`, so it is one "
            "panel: write `kind: panel`, or put its panels under `panels:`"
        )
    return RuleViolationError(why, rule="document-kind", loc=(KIND_KEY,))


def own_document_key(key: str, where: str) -> str:
    """Why a panel's own `scenet`, `meta` or `kind` is refused, and where to write it.

    Example:
        >>> from scenet.namespace import own_document_key
        >>> own_document_key("meta", "at the top of the document").endswith("the document")
        True
    """
    return (
        f"'{key}' says something of the whole document, so a panel cannot have one of its "
        f"own: write it once, {where}"
    )
