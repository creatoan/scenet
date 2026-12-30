"""Shared between the frontends.

Both syntaxes -- YAML documents and comic scripts -- produce the same
[`PanelIR`][scenet.ir.PanelIR], and both need the same two things on the way: a rewrite
of the surface conveniences into the IR's canonical shape, and a way to turn pydantic's
error list into a diagnostic a person can act on.

These lived in `yaml_front` and were imported into `script_front` through their private
names, which put a module's internals on another module's import line. Whichever
frontend came first would have owned them by accident. They belong here, where neither
does.
"""

import difflib
import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails

from scenet.compose import keys_at, keys_in, settle, staged_at
from scenet.errors import PanelSyntaxError, RuleViolationError
from scenet.findings import Diagnostic
from scenet.ir import (
    PUPPET_KEYS,
    RETIRED_KEYS,
    RETIRED_VALUES,
    FontWrittenAlone,
    PanelIR,
    Predicate,
    Relation,
    Side,
    retired_key,
    retired_value,
)
from scenet.limits import LIMIT_RULE, LIMITS, past
from scenet.nearest import nearest
from scenet.places import PLACES, Place
from scenet.safe_yaml import as_written, echo, echo_few, echo_quoted, mistyped
from scenet.steps import KEY, at_the_key

__all__ = [
    "EXAMPLES",
    "LANGUAGE_REFERENCE",
    "LAYOUT_KEYS",
    "NUMBER_EXAMPLES",
    "SITE",
    "Pruned",
    "as_staged",
    "errors_of",
    "expand_place",
    "normalise",
    "normalise_layout",
    "parse_relation",
    "parse_values",
    "pointed_at",
    "pruned",
    "said_by",
    "summarise",
    "value_at",
]

#: Where the documentation is published: the root, which serves the latest release. A message
#: read in a terminal or an editor has no folder of documentation beside it, so a path in the
#: repository would lead nowhere; a finding's help names a page of the site instead.
SITE = "https://creatoan.github.io/scenet/"

#: Where the language reference is published, which a finding's help names.
LANGUAGE_REFERENCE = f"{SITE}reference/language/"

# `alice left_of bob` -- subject, predicate, object, separated by whitespace.
RELATION_RE = re.compile(r"^\s*(\S+)\s+(\S+)\s+(\S+)\s*$")

# Verbs a script entry may be tagged with. Single-key mappings rather than a
# discriminator field, so a new verb costs the author nothing to adopt and costs this
# table one line.
KNOWN_VERBS = frozenset({"say", "caption", "sfx"})


#: A path in a document, in pydantic's `loc` form.
Loc = tuple[str | int, ...]


@dataclass(frozen=True, slots=True)
class Pruned:
    """A panel with the places its faults name deleted, and how to read a path back.

    What `scenet check` checks once a fault is reported: the rest of the panel, which a
    later stage can still say something about. Deleting a list's item moves every item after
    it, so a path into what is left is read back through :meth:`where`.

    Attributes:
        document: The panel, with each place deleted. The one given is not changed.
        removed: Each place deleted, as its fault named it: its `say` or `caption` step
            kept. `()` when a fault named the panel as a whole, which leaves nothing.
        kept: For each list that lost an item, by its path as written, the index as
            written of each item left, in order.
    """

    document: dict[str, Any]
    removed: tuple[Loc, ...] = ()
    kept: dict[Loc, tuple[int, ...]] = field(default_factory=dict[Loc, tuple[int, ...]])

    def where(self, path: Loc) -> Loc:
        """A path into the pruned panel, as the panel is written.

        Example:
            >>> from scenet.frontends.common import pruned
            >>> left = pruned(
            ...     {"script": [{"verb": "say"}, {"verb": "say", "by": "a"}]},
            ...     [("script", 0, "say", "text")],
            ... )
            >>> left.removed, left.where(("script", 0, "say", "by"))
            ((('script', 0, 'say'),), ('script', 1, 'say', 'by'))
        """
        written: list[str | int] = []
        for step in path:
            kept = self.kept.get(tuple(written))
            if isinstance(step, int) and kept is not None and 0 <= step < len(kept):
                written.append(kept[step])
            else:
                written.append(step)
        return tuple(written)


def pruned(
    document: dict[str, Any],
    locs: "list[Loc] | tuple[Loc, ...]",
    *,
    stand_in: Callable[[object], dict[str, Any]] | None = None,
) -> Pruned:
    """The document with what each path names deleted: the deepest part of it that is there.

    A path is followed as far as the document goes. A step naming a script entry's verb --
    `("script", 0, "say", "by")` -- is passed over, for an entry holds its verb as `verb`
    once read; a key the document leaves out stops the walk, so a missing field deletes what
    it is missing from, the list item or the member. Deleted in sorted order, each once, and
    a place inside another deleted place goes with it.

    Args:
        document: A panel, in surface form or as `normalise` writes it.
        locs: The places to delete, in pydantic's `loc` form.
        stand_in: What to leave where a script entry is deleted whole, given that entry, so
            that no entry after it moves. Left out, the entries after it move up.

    Example:
        >>> from scenet.frontends.common import pruned
        >>> pruned({"cast": {"a": {"pose": 5}, "b": {}}}, [("cast", "a", "pose")]).document
        {'cast': {'a': {}, 'b': {}}}
    """
    targets: list[Loc] = []
    removed: list[Loc] = []
    for loc in sorted(set(locs), key=_sort_key):
        target, reported = _deepest(document, loc)
        if not target:
            return Pruned({}, removed=((),))
        if any(target[: len(other)] == other for other in targets):
            continue
        targets = [other for other in targets if other[: len(target)] != target]
        targets.append(target)
        removed.append(reported)
    kept: dict[Loc, tuple[int, ...]] = {}
    script = document.get("script")
    if stand_in is not None and isinstance(script, list):
        written: list[Any] = script  # pyright: ignore[reportUnknownVariableType] -- parsed YAML
        document = {
            **document,
            "script": [
                stand_in(entry) if ("script", index) in targets else entry
                for index, entry in enumerate(written)
            ],
        }
        targets = [target for target in targets if target[:1] != ("script",) or len(target) != 2]
    left = _without(document, (), set(targets), kept)
    assert isinstance(left, dict)  # noqa: S101 -- a mapping copied is a mapping
    return Pruned(left, tuple(removed), kept)


def _sort_key(loc: Loc) -> tuple[tuple[bool, str | int], ...]:
    """A path's place in a sort: at each step an index before a key.

    Indexes sort by value and keys by text, and a number is never compared with a word.
    """
    return tuple((isinstance(step, str), step) for step in loc)


def _deepest(document: object, loc: Loc) -> tuple[Loc, Loc]:
    """The deepest place `loc` reaches in the document, and `loc` as far as it was followed."""
    node = document
    target: list[str | int] = []
    used = 0
    for step in loc:
        inside = _inside(node, step)
        if inside is not None:
            node = inside[0]
            target.append(step)
        elif not (isinstance(node, dict) and node.get("verb") == step):
            break
        used += 1
    return tuple(target), loc[:used]


def _inside(node: object, step: str | int) -> tuple[object] | None:
    """What `node` holds at `step`, if it holds anything there."""
    if isinstance(node, dict):
        mapping: dict[Any, Any] = node  # pyright: ignore[reportUnknownVariableType] -- parsed YAML
        return (mapping[step],) if step in mapping else None
    if isinstance(node, list) and isinstance(step, int):
        items: list[Any] = node  # pyright: ignore[reportUnknownVariableType] -- parsed YAML
        return (items[step],) if 0 <= step < len(items) else None
    return None


def value_at(document: object, path: Loc) -> tuple[object] | None:
    """What the document holds at `path`, in a tuple, or `None` where it holds nothing.

    Example:
        >>> from scenet.frontends.common import value_at
        >>> value_at({"script": [{"say": {"by": "a"}}]}, ("script", 0, "say", "by"))
        ('a',)
        >>> value_at({"script": []}, ("script", 0)) is None
        True
    """
    found: tuple[object] | None = (document,)
    for step in path:
        if found is None:
            return None
        found = _inside(found[0], step)
    return found


def _without(node: object, at: Loc, targets: set[Loc], kept: dict[Loc, tuple[int, ...]]) -> object:
    """A copy of `node` without the places in `targets`, noting the items each list keeps."""
    if isinstance(node, dict):
        return {
            key: _without(value, (*at, key), targets, kept)
            for key, value in node.items()
            if (*at, key) not in targets
        }
    if isinstance(node, list):
        indexes = tuple(index for index in range(len(node)) if (*at, index) not in targets)
        if len(indexes) != len(node):
            kept[at] = indexes
        return [_without(node[index], (*at, index), targets, kept) for index in indexes]
    return node


def parse_relation(text: str) -> Relation:
    """Parse `subject predicate object` into a relation.

    Written as a sentence rather than a mapping because staging is read far more often
    than it is written, and `alice left_of bob` is legible at a glance in a way that a
    three-key mapping is not.

    Args:
        text: One staging entry.

    Returns:
        The validated relation.

    Raises:
        PanelSyntaxError: The entry is not three whitespace-separated words, names an
            unknown predicate, or relates an actor to itself -- the last under rule
            `reflexive-relation`.

    Example:
        >>> from scenet.frontends.common import parse_relation
        >>> relation = parse_relation("alice left_of bob")
        >>> relation.subject, relation.predicate.value, relation.object
        ('alice', 'left_of', 'bob')
    """
    match = RELATION_RE.match(text)
    if not match:
        raise PanelSyntaxError(
            f"staging entry {echo_quoted(text)} is not of the form 'subject predicate object', "
            "three words: an actor id is one word, with no space in it"
        )
    subject, predicate_text, obj = match.groups()
    try:
        predicate = Predicate(predicate_text)
    except ValueError as exc:
        known = ", ".join(sorted(member.value for member in Predicate))
        raise PanelSyntaxError(
            f"in staging entry {echo_quoted(text)}: unknown predicate "
            f"{echo_quoted(predicate_text)}; known predicates are {known}"
        ) from exc
    try:
        return Relation(subject=subject, predicate=predicate, object=obj)
    except ValidationError as exc:
        # A check that knows its rule -- an actor related to itself -- keeps it, so the
        # finding is filed under `reflexive-relation` rather than a generic bad field.
        for error in exc.errors():
            broken = (error.get("ctx") or {}).get("error")
            if isinstance(broken, RuleViolationError):
                raise PanelSyntaxError(
                    f"in staging entry {echo_quoted(text)}: {broken}", rule=broken.rule
                ) from exc
        raise PanelSyntaxError(f"in staging entry {echo_quoted(text)}: {summarise(exc)}") from exc


def expand_place(setting: object) -> object:
    """Rewrite `place:` into the mass list it stands for.

    A preset is a library for convenience, never a second format -- so it is expanded
    here, in the frontend, exactly as a staging sentence is. Everything downstream sees
    one representation of a backdrop.

    Args:
        setting: The value of the `setting` key, exactly as the YAML parser produced it
            -- which is why this is `object` and not a mapping: rejecting a setting
            written as prose is half of what this function is for.

    Returns:
        The same mapping with `place` replaced by `masses`, or unchanged when no place
        was named. The input is not modified.

    Raises:
        PanelSyntaxError: `setting` is not a mapping (prose is not accepted), the place
            is not one the library has, `place` was given alongside `masses`, or an
            `image` beside a place, masses or a horizon.

    Example:
        >>> from scenet.frontends.common import expand_place
        >>> [mass.kind.value for mass in expand_place({"place": "shore"})["masses"]]
        ['sky', 'water', 'ground']
    """
    if not isinstance(setting, dict):
        raise PanelSyntaxError(
            "'setting' must be a mapping of horizon, masses, time, weather and image. A "
            "description in prose is not accepted: interpreting one needs language "
            "understanding, and guessing produces panels that are confidently wrong. "
            f"Name a place instead -- known places are {_known_places()}. To say in words "
            "what the panel shows, for a reader who cannot see it, write `description:`",
            loc=("setting",),
        )
    _image_stands_alone(setting)
    if "place" not in setting:
        return setting

    if "masses" in setting:
        raise PanelSyntaxError(
            "'setting' names a place and lists masses; a place *is* a mass list, so "
            "this asks two questions at once. Write one or the other. On a panel that "
            "inherits one of them, write it as `null` to leave it out -- "
            f"{LANGUAGE_REFERENCE}setting.html#settingplace prints what each place expands into",
            rule="conflicting-setting",
            loc=("setting", "place"),
        )
    try:
        place = Place(setting["place"])
    except ValueError as exc:
        raise PanelSyntaxError(
            f"unknown place {echo_quoted(setting['place'])}; known places are {_known_places()}",
            rule="unknown-place",
            loc=("setting", "place"),
        ) from exc

    # The `Mass` objects go in directly rather than as dicts, exactly as `parse_relation`
    # puts `Relation` objects into `staging`: pydantic accepts a model where its own type
    # is expected, and round-tripping through dicts would only invite the two to drift.
    expanded = {key: value for key, value in setting.items() if key != "place"}
    expanded["masses"] = list(PLACES[place])
    return expanded


#: What a picture cannot be written beside, and why, in the order they are reported. A
#: horizon is here because it places masses, and a picture brings none to place.
_BESIDE_AN_IMAGE = {
    "place": (
        "names a place and an image; the picture is the whole backdrop, and so is the "
        "place. On a panel that inherits the place, write `place: null` beside the image"
    ),
    "masses": (
        "lists masses and names an image; the picture is the whole backdrop, so write one "
        "or the other. On a panel that inherits the masses, write `masses: null`"
    ),
    "horizon": (
        "gives a horizon and names an image; a horizon says where masses meet the ground, "
        "and a picture has its own. On a panel that inherits it, write `horizon: null`"
    ),
}


def _image_stands_alone(setting: dict[Any, Any]) -> None:
    """Refuse a picture written beside a place, masses or a horizon.

    Reported at the other key, as a place beside masses is reported at the place: on a
    panel that inherits one of the two, that is the one a scene's default wrote, and
    the finding then points at it once rather than at every panel.
    """
    if setting.get("image") is None:
        return
    for key, why in _BESIDE_AN_IMAGE.items():
        if setting.get(key) is not None:
            raise PanelSyntaxError(
                f"'setting' {why}", rule="conflicting-setting", loc=("setting", key)
            )


def _figures_stand_alone(document: dict[str, Any]) -> None:
    """Refuse what a figure a picture draws cannot have: a puppet's keys, and a camera.

    Checked here, as a horizon beside a picture is, because in the IR a key written with
    its default value and a key not written look the same, and `facing: right` beside a
    figure is as much a slip as `facing: left`. Each is reported at the key that does not
    apply -- on a member inherited from a scene's defaults, that is where it was written.
    """
    cast = document.get("cast")
    if not isinstance(cast, dict):
        return
    members = [(actor, member) for actor, member in cast.items() if isinstance(member, dict)]
    for actor, member in members:
        if member.get("figure") is None:
            continue
        for key in ("reference", *PUPPET_KEYS):
            if member.get(key) is not None:
                why = (
                    "names a puppet and a figure the picture draws; it is one or the other"
                    if key == "reference"
                    else f"is a figure the picture draws, which nobody poses or places, so "
                    f"{key!r} does not apply to it"
                )
                raise PanelSyntaxError(
                    f"cast member {echo_quoted(actor)} {why}. Over an inherited member, "
                    f"write `{key}: null`",
                    rule="conflicting-cast",
                    loc=("cast", str(actor), key),
                )
    if not members or len(members) != len(cast):
        return
    if any(member.get("figure") is None for _, member in members):
        return
    camera = document.get("camera")
    if camera is None or camera == {}:
        return
    # A camera that is a mapping is not empty here, so it has a first key to point at.
    written = next(iter(camera)) if isinstance(camera, dict) else None
    raise PanelSyntaxError(
        "'camera' frames a cast that a picture draws, and the artist already framed it: "
        "the shot is whatever the picture shows. Remove it; on a panel that inherits one, "
        "write `camera: null`",
        rule="figure-staging",
        loc=("camera",) if written is None else ("camera", str(written)),
    )


def _known_places() -> str:
    return ", ".join(sorted(place.value for place in Place))


def normalise(data: dict[str, Any]) -> dict[str, Any]:
    """Rewrite surface conveniences into the IR's canonical shape.

    Three shapes differ between the surface syntax and the IR. Staging is written as
    sentences. Script entries are written as single-key mappings tagged by verb
    (`- say: {...}`, `- caption: {...}`) so that a new verb can be added without a
    discriminator field the author has to type; the tag is moved into the payload as
    `verb`, which is where the IR's event models expect to find it. And a setting may
    name a place, which stands for a list of masses.

    Args:
        data: A parsed top-level panel mapping, in surface form.

    Returns:
        A new mapping in the shape `PanelIR` validates. The input is not modified.

    Raises:
        PanelSyntaxError: `staging` or `script` is not a list, a script entry is not a
            single-key mapping, it names a verb that does not exist, or `setting` names
            a place that does not exist or lists masses alongside one.
    """
    result = dict(data)

    _rewrite_blocks(result)
    _figures_stand_alone(result)

    # Every fault below carries `loc`, the entry it is about. Pydantic has not seen the
    # document yet, so there is no other path to report -- and without one an editor
    # can only underline the whole document.
    if "staging" in result:
        raw = result["staging"]
        if not isinstance(raw, list):
            raise PanelSyntaxError(
                "'staging' must be a list of relation sentences", loc=("staging",)
            )
        relations: list[Any] = []
        for index, entry in enumerate(raw):
            if not isinstance(entry, str):
                relations.append(entry)
                continue
            try:
                relations.append(parse_relation(entry))
            except PanelSyntaxError as exc:
                raise PanelSyntaxError(exc.detail, rule=exc.rule, loc=("staging", index)) from exc
        result["staging"] = relations

    if "script" in result:
        raw = result["script"]
        if not isinstance(raw, list):
            raise PanelSyntaxError("'script' must be a list of narrative events", loc=("script",))
        events: list[Any] = []
        for index, entry in enumerate(raw):
            if not isinstance(entry, dict) or len(entry) != 1:
                raise PanelSyntaxError(
                    f"script entry {index} must be a single-key mapping such as "
                    f"'- say: {{by: alice, text: ...}}'",
                    loc=("script", index),
                )
            verb, payload = next(iter(entry.items()))
            if verb not in KNOWN_VERBS:
                known = ", ".join(sorted(KNOWN_VERBS))
                raise PanelSyntaxError(
                    f"script entry {index}: unknown verb {echo_quoted(verb)}; known verbs "
                    f"are {known}",
                    loc=("script", index),
                )
            if not isinstance(payload, dict):
                raise PanelSyntaxError(
                    f"script entry {index}: {echo_quoted(verb)} expects a mapping",
                    loc=("script", index),
                )
            # The tag is injected rather than dropped. Now that a script holds more than
            # one sort of event, discarding it would leave the union to be resolved by
            # which model happens to accept the keys -- guesswork, on documents whose
            # whole point is being unambiguous.
            events.append({**payload, "verb": verb})
        result["script"] = events

    return result


def _rewrite_blocks(document: dict[str, Any]) -> None:
    """Expand the conveniences inside whole blocks, in place on a copy of the document.

    A place stands for its masses, and one font file for a whole family.
    """
    for key, rewrite in (("setting", expand_place), ("lettering", _one_font_file)):
        if key in document:
            document[key] = rewrite(document[key])


def _one_font_file(lettering: object) -> object:
    """Rewrite `font: path` as `font: {regular: path}`, the whole family from one face.

    A path that reads as a number or a flag, `font: 1000`, is one too, as it is for `regular`,
    and is given as it was written. Anything not shaped as expected is passed through, for
    validation to judge.
    """
    font = as_written(lettering.get("font")) if isinstance(lettering, dict) else None
    if isinstance(lettering, dict) and isinstance(font, str):
        return {**lettering, "font": {"regular": FontWrittenAlone(font)}}
    return lettering


def as_staged(loc: Loc, staged: Sequence[int] | None) -> Loc:
    """A path in a panel, for the staging as written: `staged` is where each relation was.

    Example:
        >>> from scenet.frontends.common import as_staged
        >>> as_staged(("staging", 0, "object"), (2,)), as_staged(("script", 0), (2,))
        (('staging', 2, 'object'), ('script', 0))
    """
    index = loc[1] if len(loc) > 1 and loc[0] == "staging" else None
    if staged is None or not isinstance(index, int) or not 0 <= index < len(staged):
        return loc
    return ("staging", staged[index], *loc[2:])


def _at_its_key(error: ErrorDetails) -> ErrorDetails:
    """A pydantic error about a mapping's key, its last step told from a key named `[key]`.

    pydantic writes both alike. One about a key follows the key it is about, which is what it
    was given to validate; one about a key the author named so is of the value, or unknown.
    """
    loc = error["loc"]
    if (
        len(loc) < 3
        or loc[-1] != KEY
        or error["type"] == "extra_forbidden"
        or error.get("input") != loc[-2]
    ):
        return error
    return {**error, "loc": (*loc[:-1], KEY)}


def _staged(error: ErrorDetails, staged: Sequence[int] | None) -> ErrorDetails:
    """A pydantic error at its relation as written, and so the rule a validator broke in it."""
    context = error.get("ctx") or {}
    broken = context.get("error")
    moved: ErrorDetails = {**error, "loc": as_staged(error["loc"], staged)}
    if isinstance(broken, RuleViolationError):
        there = RuleViolationError(
            broken.detail, rule=broken.rule, loc=as_staged(broken.loc, staged)
        )
        moved["ctx"] = {**context, "error": there}
    return moved


def errors_of(
    exc: ValidationError,
    *,
    model: type[BaseModel] | None = None,
    within: Loc = (),
    inherited: Collection[str] = (),
    staged: Sequence[int] | None = None,
) -> list[ErrorDetails]:
    """Pydantic's error list in the language's words, without the echoes of a fault reported.

    Each message is Scenet's own: it names the key, says what to write and, for a value out of
    a closed set, the nearest one, which travels in the error's `ctx` with the set
    (:func:`said_by`). A rule a validator of the language raised keeps its message. Only the
    message changes: the error's type and location, which a finding's rule and path are made
    of, are pydantic's.

    Two echoes are dropped:

    - When an item of a `tuple[X, ...]` field with a minimum length fails, pydantic also
      reports the tuple as too short, counting only the items that passed: a tier with a
      bad height says "Tuple should have at least 1 item after validation, not 0" beside
      the real fault. A `list` does not do this. The echo names no fault of its own, so it
      is dropped whenever a deeper error explains it.
    - A misspelled required key is one mistake that pydantic reports twice: the unknown
      key, and the required key it should have been. When an unknown key closely matches
      a required one missing from the same mapping, the two become one finding about the
      unknown key, which says what it was meant to be.

    Given the `model` the document was read as, a key it does not have is said too, as the
    one place every report of it comes from: what was written, the nearest key the mapping
    takes, or else which keys it takes. A key may be one of the document's own, which
    `within` places: where the model's mapping is in the whole document, as
    `("cast", "alice")` for a cast member read on its own. A `model` also says the value an
    author could write. Without one, as for what is read from disk, no message quotes what was
    written there.

    Args:
        exc: The validation error pydantic raised.
        model: What the document was read as, to say its unknown keys; none leaves them.
        within: Where the model's mapping is in the whole document, if not at its top.
        inherited: The keys at the top of the mapping that a scene writes once, beside its
            `panels:`, for each panel to inherit: a key of these is judged against what a
            scene's top takes, not a panel.
        staged: Where each relation of the panel's `staging` was written, when `settle` dropped
            some of them (:func:`staged_at <scenet.compose.staged_at>`): each error is then at
            the relation the author wrote.

    Returns:
        Its errors, in pydantic's order, less the echoes.
    """
    errors = [_staged(_at_its_key(item), staged) for item in exc.errors()]
    errors = [
        error
        for error in errors
        if error["type"] != "too_short"
        or not any(
            len(other["loc"]) > len(error["loc"])
            and other["loc"][: len(error["loc"])] == error["loc"]
            for other in errors
        )
    ]
    errors = _in_our_words(errors, authored=model is not None)
    if model is not None:
        errors = _say_unknown_keys(errors, model, within, inherited)
    return _merge_misspellings(_name_the_limit(_name_what_replaced(_say_what_to_write(errors))))


#: Where in an error's `ctx` the keys a mapping takes, and the one nearest what was written, are
#: carried: under Scenet's own names, which no library uses.
_ALLOWED = "scenet_allowed"
_SUGGESTION = "scenet_suggestion"

#: Keys an author writes to put something at a place, which the language has no way to say.
COORDINATES = frozenset({"x", "y", "position", "width", "height"})

#: Why a coordinate is refused where something is placed.
NO_COORDINATES = "Scenet takes no coordinates; use `at:` or `prefer:`"

#: What to write for a width or a height of a panel or a page.
SIZE_INSTEAD = "write the size as `size: [width, height]`"


def unknown_key(key: str, allowed: tuple[str, ...] | None, suggestion: str | None) -> str:
    """What a finding says of a key the language does not have there.

    What was written, cut as every message repeating the document is, then the nearest key
    the mapping takes if one is near, or else which keys it takes, as many as twenty.

    Example:
        >>> from scenet.frontends.common import unknown_key
        >>> unknown_key("pos", ("pose", "at"), "pose")
        "unknown key 'pos'; did you mean 'pose'?"
        >>> unknown_key("colour", ("pose", "at"), None)
        "unknown key 'colour'; the keys here are pose, at"
    """
    said = f"unknown key '{echo(key)}'"
    # What it asks about is one the mapping takes: the message and the fields never differ.
    if suggestion is not None and (allowed is None or suggestion in allowed):
        return f"{said}; did you mean '{echo(suggestion)}'?"
    if allowed is None:
        return said
    if not allowed:
        return f"{said}; nothing is written here as a key"
    return f"{said}; the keys here are {', '.join(echo_few(allowed))}"


def _keys_here(
    model: type[BaseModel], within: Loc, stem: Loc, *, scene_top: bool
) -> tuple[str, ...] | None:
    """The keys the mapping at `stem` takes, `stem` being where pydantic says it is.

    `scene_top`: it is a panel's, but written once beside a scene's `panels:`, for each panel
    to inherit: there it is the scene's top, which takes `page`, `panels` and `direction`, and
    not `over`.
    """
    if scene_top:
        return keys_at((), {"panels": {}})
    if within:
        # A scene's panel is one that may be drawn `over` another, which no panel read alone is.
        return keys_at((*within, *stem), {"panels": {}} if within[0] == "panels" else None)
    return keys_at(stem) if model is PanelIR else keys_in(model, stem)


def _says_the_place(key: str, where: Loc) -> str | None:
    """Why a key is wrong where something is placed or sized, if it is a coordinate or a size."""
    if key in {"width", "height"} and where[-1:] in {("panel",), ("page",)}:
        return f"unknown key '{key}': {SIZE_INSTEAD}"
    on_a_member = len(where) >= 2 and where[-2] == "cast"
    on_an_entry = len(where) >= 3 and where[-3] == "script" and isinstance(where[-2], int)
    if key in COORDINATES and (on_a_member or on_an_entry):
        return f"unknown key '{key}': {NO_COORDINATES}"
    return None


def _say_unknown_keys(
    errors: list[ErrorDetails], model: type[BaseModel], within: Loc, inherited: Collection[str]
) -> list[ErrorDetails]:
    """Each key the language does not have, said in its own words, with the nearest key.

    A key near one the same mapping needs and lacks is that one misspelt, and the two
    errors are one: the lacking one is dropped. Else the nearest of what the mapping takes.
    """
    lacking = {
        index: error
        for index, error in enumerate(errors)
        if error["type"] == "missing" and error["loc"] and isinstance(error["loc"][-1], str)
    }
    dropped: set[int] = set()
    said: list[ErrorDetails] = []
    for error in errors:
        loc = tuple(error["loc"])
        if error["type"] != "extra_forbidden" or not loc or not isinstance(loc[-1], str):
            said.append(error)
            continue
        key, stem = loc[-1], loc[:-1]
        allowed = _keys_here(model, within, stem, scene_top=not stem and key in inherited)
        needed = {
            str(other["loc"][-1]): index
            for index, other in lacking.items()
            if index not in dropped and tuple(other["loc"][:-1]) == stem
        }
        meant = nearest(key, list(needed)) or (
            _WRITTEN_FOR[key] if _WRITTEN_FOR.get(key) in needed else None
        )
        place = _says_the_place(key, (*within, *stem))
        if meant is not None and (
            place is not None or (allowed is not None and meant not in allowed)
        ):
            meant = None
        if meant is not None:
            dropped.add(needed[meant])
        suggestion = (
            None
            if place is not None
            else meant or (nearest(key, allowed) if allowed is not None else None)
        )
        context = {**(error.get("ctx") or {}), _ALLOWED: allowed, _SUGGESTION: suggestion}
        said.append(
            {**error, "msg": place or unknown_key(key, allowed, suggestion), "ctx": context}
        )
    return [error for index, error in enumerate(said) if index not in dropped]


#: A value each key could hold, written as YAML, which a message says to write. Each is one the
#: language takes, which a test holds. A list of mappings holds one, which an item's message
#: says alone.
EXAMPLES: dict[str, str] = {
    "at": "top_left",
    "by": "alice",
    "camera": "{shot: close_up}",
    "cast": "{alice: {reference: alice}}",
    "columns": "[{panels: [{use: a}]}]",
    "description": '"A man waits"',
    "expression": "happy",
    "font": "{font: {regular: MyFont.ttf}}",
    "from": "bob",
    "gutter": "40",
    "insets": "[{use: b, at: top_left, scale: 0.3}]",
    "kind": "building",
    "lettering": "{size: 14}",
    "marks": "[plewds]",
    "masses": "[{kind: building}]",
    "page": "{size: [2000, 3000]}",
    "pages": "[{tiers: [{panels: [{use: a}]}]}]",
    "panel": "{size: [1000, 800]}",
    "panels": "[{use: a}]",
    "pose": "pointing",
    "reference": "alice",
    "regular": "MyFont.ttf",
    "script": "[{say: {by: alice, text: Hello}}]",
    "setting": "{horizon: high}",
    "size": "[1000, 800]",
    "staging": "[alice left_of bob]",
    "text": '"Hello"',
    "tiers": "[{panels: [{use: a}]}]",
    "use": "a",
}

#: As `EXAMPLES`, for a key that takes a number.
NUMBER_EXAMPLES: dict[str, str] = {
    "arc": "30",
    "gutter": "40",
    "height": "1.5",
    "margin": "10",
    "rotate": "10",
    "scale": "0.3",
    "size": "14",
    "slant": "10",
    "tier_gutter": "60",
    "width": "2",
}

#: What an item of a list is called, by the key of the list.
_ITEMS = {
    "bleed": "a side of 'bleed'",
    "columns": "a column",
    "insets": "an inset",
    "marks": "a mark",
    "masses": "a mass",
    "pages": "a page",
    "panels": "a panel placement",
    "script": "a script entry",
    "size": "a side of 'size'",
    "staging": "a staging entry",
    "tiers": "a tier",
}

#: Keys of mappings whose own keys are names an author chose, and what each is called.
_NAMED = {"cast": "cast member", "panels": "panel"}

#: What a say's `kind` is written as by someone who means a narrator's box, which is a caption.
_NARRATION = frozenset({"caption", "narration", "narrator"})

#: pydantic's types for a value that is not a mapping, not a list, and not a number.
_NOT_A_MAPPING = frozenset({"dict_type", "model_attributes_type", "model_type"})
_NOT_A_LIST = frozenset({"frozen_set_type", "list_type", "set_type", "tuple_type"})
_NOT_A_NUMBER = frozenset(
    {"float_parsing", "float_type", "int_parsing", "int_parsing_size", "int_type"}
)

#: A bound, the context key that holds it, and how it is said.
_SAID_BOUNDS = {
    "greater_than": ("gt", "must be more than {:g}"),
    "greater_than_equal": ("ge", "must be {:g} or more"),
    "less_than": ("lt", "must be less than {:g}"),
    "less_than_equal": ("le", "must be {:g} or less"),
}

#: Types whose whole message is the same whatever the value.
_SAID_PLAINLY = {
    "bool_parsing": "takes true or false",
    "bool_type": "takes true or false",
    "finite_number": "takes a finite number",
    "int_from_float": "takes a whole number",
    "string_pattern_mismatch": "is not written as this key takes it",
}


def parse_values(expected: str) -> tuple[str, ...]:
    """The values of a set, from how pydantic says them: `'a', 'b' or 'c'`.

    Example:
        >>> from scenet.frontends.common import parse_values
        >>> parse_values("'low', 'eye_level' or 'high'")
        ('low', 'eye_level', 'high')
    """
    return tuple(re.findall(r"'([^']*)'", expected))


def _without_branches(loc: Loc) -> Loc:
    """`loc` without the step pydantic adds for the branch of `bleed` it tried.

    `bleed` is true, false or a list of sides, and pydantic says which of the two a fault is
    of, as a step no document has.
    """
    return tuple(
        step
        for index, step in enumerate(loc)
        # The slice is empty at the first step, which follows nothing.
        if not (
            loc[index - 1 : index] == ("bleed",)
            and isinstance(step, str)
            and (step == "bool" or "[" in step)
        )
    )


def _subject(loc: Loc, authored: bool) -> str:
    """What the value at `loc` is called: its key, or what it is an item or a member of.

    A list's item and a named member have names of the language's only in a document an
    author wrote: a Core's `panels` are no placements.
    """
    if not loc:
        return "the document"
    last, parent = loc[-1], loc[-2] if len(loc) > 1 else None
    if isinstance(last, int):
        item = _ITEMS.get(str(parent)) if authored else None
        return item or f"an item of '{echo(str(parent))}'"
    if at_the_key(last):
        # pydantic's step for a key is followed by this one: the mapping is the one before.
        return f"a name in '{echo(str(loc[len(loc) - 3]))}'"
    if authored and isinstance(parent, str) and parent in _NAMED:
        return f"{_NAMED[parent]} '{echo(last)}'"
    return f"'{echo(last)}'"


def _example(loc: Loc, examples: dict[str, str], authored: bool) -> str:
    """`'key: value'`, to say for the key at `loc`; `""` if there is nothing to say.

    Nothing is said of a key with no example, or for a document no author wrote.
    """
    for key in loc[-1:] if authored else ():
        example = examples.get(str(key))
        if example is not None:
            return f"'{key}: {example}'"
    return ""


def _as_in(loc: Loc, examples: dict[str, str], authored: bool) -> str:
    """`, as in 'key: value'`, after what a value is."""
    said = _example(loc, examples, authored)
    return f", as in {said}" if said else ""


def _to_write(loc: Loc, authored: bool) -> str:
    """`: write 'key: value'`, after what is missing or too long."""
    said = _example(loc, EXAMPLES, authored)
    return f": write {said}" if said else ""


def _left_out(loc: Loc, authored: bool) -> str:
    """What a key left out, or a value of a pair, is: what needs it, and what to write."""
    holder, key = _subject(loc[:-1], authored), loc[-1]
    if isinstance(key, int):
        return f"{holder} is missing a value{_to_write(loc[:-1], authored)}"
    if key == "reference" and loc[-3:-2] == ("cast",):
        return (
            f"{holder} needs 'reference', a puppet, or 'figure', a drawing"
            f"{_to_write(loc, authored)}"
        )
    return f"{holder} needs '{echo(key)}'{_to_write(loc, authored)}"


def _item_shape(what: str, listed: str, authored: bool) -> str:
    """What an item of a list that is no mapping is: a mapping, or in `staging` a sentence."""
    shape = "a sentence" if listed == "staging" else "a mapping"
    example = EXAMPLES.get(listed) if authored else None
    # A list's example holds one item, which is said without its brackets.
    return f"{what} is {shape}" + ("" if example is None else f", as in '{example[1:-1]}'")


def _wrong_shape(loc: Loc, authored: bool) -> str:
    """What a value that is no mapping is: what it is instead, with an example."""
    what = _subject(loc, authored)
    if not loc:
        return f"{what} is a mapping of keys"
    last, parent = loc[-1], loc[-2] if len(loc) > 1 else None
    if isinstance(last, int):
        return _item_shape(what, str(parent), authored)
    if parent == "cast":
        example = f", as in '{echo(last)}: {{reference: alice}}'" if authored else ""
        return f"{what} is a mapping{example}"
    return f"{what} takes a mapping{_as_in(loc, EXAMPLES, authored)}"


def _nearest_values(written: object, offered: tuple[str, ...]) -> tuple[str | None, list[str]]:
    """The one value to suggest, if one is, and the values a message asks about.

    The nearest by spelling, or else those that `written` is the first word of, which no
    spelling makes near: `left` for `left_edge` and `left_third`.
    """
    if not isinstance(written, str):
        return None, []
    near = nearest(written, offered)
    if near is not None:
        return near, [near]
    begun = [value for value in offered if value.startswith(f"{written.casefold()}_")]
    return (begun[0] if len(begun) == 1 else None), begun


def _either(values: list[str]) -> str:
    """`'a'`, `'a' or 'b'`, `'a', 'b' or 'c'`."""
    quoted = [f"'{value}'" for value in values]
    return quoted[0] if len(quoted) == 1 else f"{', '.join(quoted[:-1])} or {quoted[-1]}"


def _out_of_set(
    what: str, loc: Loc, written: object, offered: tuple[str, ...]
) -> tuple[str, dict[str, Any]]:
    """What a value out of a closed set is, and what its finding allows and suggests."""
    suggestion, near = _nearest_values(written, offered)
    said = f"{what} is one of {', '.join(echo_few(offered))}"
    narrator = str(written).casefold() in _NARRATION
    if loc[-2:] == ("say", "kind") and narrator:
        said += (
            "; for a narrator's box, write a caption entry instead: "
            "'- caption: {text: \"Meanwhile\"}'"
        )
    elif near:
        said += f"; did you mean {_either(near)}?"
    return said, {_ALLOWED: offered, _SUGGESTION: suggestion}


def _items(count: int, noun: str = "item") -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def _of_a_type(kind: str, loc: Loc, written: object, authored: bool) -> str | None:
    """What a key left out, or a value of another type, is; `None` for any other fault."""
    what = _subject(loc, authored)
    if kind == "missing":
        return _left_out(loc, authored)
    if kind in _NOT_A_MAPPING:
        return _wrong_shape(loc, authored)
    if kind in _NOT_A_LIST:
        return f"{what} takes a list{_as_in(loc, EXAMPLES, authored)}"
    if kind in _NOT_A_NUMBER:
        return f"{what} takes a number{_as_in(loc, NUMBER_EXAMPLES, authored)}"
    return _not_text(loc, written, authored) if kind == "string_type" else None


def _not_text(loc: Loc, written: object, authored: bool) -> str:
    """What a value that is no text is."""
    what = _subject(loc, authored)
    if isinstance(written, bool):
        return f"{what} takes text, not true or false: put it in quotes"
    if isinstance(written, (int, float)):
        return f"{what} takes text, not a number: put it in quotes"
    return f"{what} takes text{_as_in(loc, EXAMPLES, authored)}"


def _of_a_measure(kind: str, loc: Loc, context: dict[str, Any], authored: bool) -> str | None:
    """What a value past a bound, or of too few or too many, is; `None` for any other fault."""
    what = _subject(loc, authored)
    if kind in _SAID_BOUNDS:
        key, how = _SAID_BOUNDS[kind]
        return f"{what} {how.format(context[key])}"
    if kind == "too_short":
        return f"{what} needs at least {_items(context['min_length'])}"
    if kind == "too_long":
        return (
            f"{what} takes at most {_items(context['max_length'])}, "
            f"not {context['actual_length']}{_to_write(loc, authored)}"
        )
    if kind == "string_too_short":
        return f"{what} needs at least {_items(context['min_length'], 'character')}"
    if kind == "string_too_long":
        return f"{what} takes at most {_items(context['max_length'], 'character')}"
    return None


def _words_for(error: ErrorDetails, authored: bool) -> tuple[str, dict[str, Any]]:
    """What a fault pydantic found is, in the language's words, and what to add to its `ctx`."""
    kind, context = error["type"], error.get("ctx") or {}
    loc = _without_branches(tuple(error["loc"]))
    what = _subject(loc, authored)
    written = error.get("input")
    if loc[-1:] == ("bleed",) and kind in {"bool_type", "tuple_type"}:
        sides = ", ".join(side.value for side in Side)
        return f"{what} is true, false, or a list of sides: {sides}", {}
    if kind in {"enum", "literal_error"}:
        return _out_of_set(what, loc, written, parse_values(str(context["expected"])))
    if kind == "extra_forbidden":
        said = "unknown key"
    elif kind == "union_tag_not_found":
        said = f"{what} needs {context['discriminator']}"
    elif kind == "union_tag_invalid":
        offered = ", ".join(echo_few(parse_values(str(context["expected_tags"]))))
        said = f"{context['discriminator']} is one of {offered}, not '{echo(context['tag'])}'"
    else:
        said = (
            _of_a_type(kind, loc, written, authored)
            or _of_a_measure(kind, loc, context, authored)
            or f"{what} {_SAID_PLAINLY.get(kind, 'does not take this value')}"
        )
    return said, {}


#: The kinds of error whose message Scenet wrote, so it is kept as it is: what a validator of
#: the language raises, and the custom kinds the package makes. A new custom kind is named here,
#: or its words are replaced by `_words_for`'s; `tests/test_own_words.py` reads the source for it.
OUR_OWN_KINDS = frozenset(
    {"value_error", "assertion_error", "part_kind", "puppet_value", "out_of_range"}
)


def _in_our_words(errors: list[ErrorDetails], *, authored: bool) -> list[ErrorDetails]:
    """Each message pydantic wrote, in the language's words; `ctx` carries what it allows.

    A rule a validator of the language raised says its own, and is kept.
    """
    worded: list[ErrorDetails] = []
    for error in errors:
        if error["type"] in OUR_OWN_KINDS:
            worded.append(error)
            continue
        said, added = _words_for(error, authored)
        changed = error.copy()
        changed["msg"] = said
        if added:
            # Only a value out of a set adds anything, and nothing reads what pydantic put there.
            changed["ctx"] = added
        worded.append(changed)
    return worded


def said_by(error: ErrorDetails) -> dict[str, Any]:
    """The `allowed` and the `suggestion` of the finding an error becomes, if it carries them.

    What :func:`errors_of` puts in the `ctx` of an unknown key or a value out of a closed set,
    as the keywords of a :class:`Diagnostic <scenet.diagnostics.Diagnostic>`: nothing for any
    other error.
    """
    context = error.get("ctx") or {}
    found: dict[str, Any] = {}
    if context.get(_ALLOWED) is not None:
        found["allowed"] = tuple(context[_ALLOWED])
    if context.get(_SUGGESTION) is not None:
        found["suggestion"] = context[_SUGGESTION]
    return found


def pointed_at(rule: str, path: Loc) -> Loc:
    """Where in the text a finding is written: its path, or for an unknown key, the key.

    The path of a finding is what says what is wrong and where, and a fingerprint is made of
    it: it never changes. Only where it is looked for does. An unknown key is the key, not its
    value, which may be a mapping of keys that are all right.

    Example:
        >>> from scenet.frontends.common import pointed_at
        >>> pointed_at("unknown-key", ("cast", "alice", "pos"))
        ('cast', 'alice', 'pos', '[key]')
        >>> pointed_at("invalid-field", ("cast", "alice", "pos"))
        ('cast', 'alice', 'pos')
    """
    if rule == "unknown-key" and path and isinstance(path[-1], str) and not at_the_key(path[-1]):
        return (*path, KEY)
    return path


#: pydantic's errors for a bound, and the context key that holds the bound.
_BOUNDS = {"less_than_equal": "le", "too_long": "max_length", "string_too_long": "max_length"}


def _limit_of(error: ErrorDetails) -> str | None:
    """Which of the language's limits a bound pydantic enforced is, if it is one."""
    key = _BOUNDS.get(error["type"])
    bound = (error.get("ctx") or {}).get(key) if key is not None else None
    if bound is None:
        return None
    loc = tuple(error["loc"])
    if error["type"] == "less_than_equal":
        # A side: a scene's page, which is validated on its own, or else a panel's.
        name = "page_side" if loc[:1] == ("page",) else "panel_side"
    else:
        last = next((step for step in reversed(loc) if isinstance(step, str)), "")
        name = {
            "cast": "actors_per_panel",
            "script": "events_per_panel",
            "pages": "pages_per_document",
        }.get(last, "characters_per_text")
    return name if getattr(LIMITS, name) == bound else None


def _name_the_limit(errors: list[ErrorDetails]) -> list[ErrorDetails]:
    """Say which of the language's limits a value is past, and the limit.

    pydantic says "List should have at most 50 items", which is true and names no limit: the
    finding is rule `limit`, and says what is bounded, by how much, and how much it is.
    """
    named: list[ErrorDetails] = []
    for error in errors:
        name = _limit_of(error)
        if name is None:
            named.append(error)
            continue
        written = error.get("input")
        value = written if isinstance(written, (int, float)) else len(written)  # type: ignore[arg-type]  # a bound list, mapping or string
        named.append({**error, "type": LIMIT_RULE, "msg": past(name, value, getattr(LIMITS, name))})
    return named


def _name_what_replaced(errors: list[ErrorDetails]) -> list[ErrorDetails]:
    """Say what to write for a value or a key the language took before 1.0.

    `shot: wide` fails as any unknown shot does, and `insets: [{size: 0.2}]` as an unknown
    key beside a missing `scale`: both are one spelling that moved, so each becomes one
    finding, where it is written, naming what replaced it.
    """
    dropped: set[int] = set()
    said: dict[int, ErrorDetails] = {}
    replaced: dict[int, str] = {}
    for index, error in enumerate(errors):
        loc = tuple(error["loc"])
        if not loc or not isinstance(loc[-1], str):
            continue
        message = None
        if error["type"] == "enum":
            message = retired_value(loc[-1], error.get("input"))
            if message is not None:
                replaced[index] = RETIRED_VALUES[loc[-1]][str(error.get("input"))]
        elif error["type"] == "extra_forbidden" and len(loc) >= 3 and isinstance(loc[-2], int):
            within = loc[-3]
            message = retired_key(within, loc[-1]) if isinstance(within, str) else None
            if message is not None:
                instead = RETIRED_KEYS[str(within)][loc[-1]]
                replaced[index] = instead
                dropped |= {
                    other
                    for other, sibling in enumerate(errors)
                    if sibling["type"] == "missing"
                    and tuple(sibling["loc"]) == (*loc[:-1], instead)
                }
        if message is not None:
            said[index] = {**error, "msg": message}
            context = error.get("ctx") or {}
            if _ALLOWED in context and index in replaced:
                # What replaced it is what to write, whatever is nearest in what it takes.
                said[index]["ctx"] = {
                    **context,
                    _SUGGESTION: replaced[index]
                    if replaced[index] in (context[_ALLOWED] or ())
                    else None,
                }
    return [said.get(index, error) for index, error in enumerate(errors) if index not in dropped]


#: pydantic's error for text in a yes-or-no or a number field: which it was, and the name
#: pydantic gives that branch of a union in an error's location.
_EXPECTED = {
    "bool_type": ("bool", "bool"),
    "float_type": ("number", "float"),
    "int_type": ("number", "int"),
}


def _say_what_to_write(errors: list[ErrorDetails]) -> list[ErrorDetails]:
    """Say what to write for text a yes-or-no or a number field was given.

    `hollow: yes` and `margin: 1_0` are text in Scenet YAML, which pydantic calls "not a
    valid boolean" -- true, and no help. Where the text spells a yes, a no or a number
    some other reader would take, the message says what to write instead
    (:func:`mistyped <scenet.safe_yaml.mistyped>`).

    A field that is a yes-or-no or something else -- a placement's `bleed`, `true` or a list
    of sides -- fails in both, and pydantic reports each, under a location naming the
    branch. The text `yes` was meant for the yes-or-no, so it becomes one finding, at the
    field.
    """
    rewritten: dict[int, ErrorDetails] = {}
    dropped: set[int] = set()
    for index, error in enumerate(errors):
        kind = _EXPECTED.get(error["type"])
        written = error.get("input")
        if kind is None or not isinstance(written, str):
            continue
        expected, branch = kind
        message = mistyped(written, expected)
        if message is None:
            continue
        loc = tuple(error["loc"])
        if loc and loc[-1] == branch:
            # A union's branch: the field is the one before it, and so are its siblings.
            loc = loc[:-1]
            dropped |= {
                other
                for other, sibling in enumerate(errors)
                if other != index
                and len(sibling["loc"]) == len(loc) + 1
                and tuple(sibling["loc"][:-1]) == loc
            }
        said = error.copy()
        said["loc"] = loc
        said["msg"] = message
        rewritten[index] = said
    return [
        rewritten.get(index, error) for index, error in enumerate(errors) if index not in dropped
    ]


#: Words an author writes for a key, which no spelling makes close: `speaker:` for `by:`.
_WRITTEN_FOR = {"speaker": "by"}


def _merge_misspellings(errors: list[ErrorDetails]) -> list[ErrorDetails]:
    """Fold each missing key into the unknown key in the same mapping that misspells it.

    Or that is another word for it (`_WRITTEN_FOR`), which the message then names: the
    path does, but a message read alone would not.
    """
    missing = {
        index: error
        for index, error in enumerate(errors)
        if error["type"] == "missing" and error["loc"] and isinstance(error["loc"][-1], str)
    }
    dropped: set[int] = set()
    merged: list[ErrorDetails] = []
    for error in errors:
        key = error["loc"][-1] if error["loc"] else None
        if _ALLOWED in (error.get("ctx") or {}):
            merged.append(error)  # said already, and merged with what it was meant for
            continue
        if error["type"] == "extra_forbidden" and isinstance(key, str):
            candidates = {
                str(other["loc"][-1]): index
                for index, other in missing.items()
                if index not in dropped and other["loc"][:-1] == error["loc"][:-1]
            }
            meant = difflib.get_close_matches(key, list(candidates), n=1, cutoff=0.75)
            written_for = _WRITTEN_FOR.get(key)
            if meant:
                dropped.add(candidates[meant[0]])
                renamed = error.copy()
                renamed["msg"] = f"{error['msg']}; did you mean '{meant[0]}'?"
                merged.append(renamed)
                continue
            if written_for in candidates:
                dropped.add(candidates[written_for])
                renamed = error.copy()
                renamed["msg"] = f"{error['msg']}; did you mean '{written_for}' for '{key}'?"
                merged.append(renamed)
                continue
        merged.append(error)
    return [error for index, error in enumerate(merged) if index not in dropped]


#: pydantic error types that deserve their own rule. Everything else that pydantic
#: raises at field level is reported as `invalid-field`, which is honest: the catalogue
#: should not grow a rule per validator in a library this project does not own.
PYDANTIC_RULES = {
    "missing": "missing-field",
    "extra_forbidden": "unknown-key",
    # Not pydantic's own: `_name_the_limit` names a bound that is one of the language's.
    LIMIT_RULE: LIMIT_RULE,
}


def rule_for_pydantic(error: ErrorDetails) -> tuple[str, tuple[str | int, ...]]:
    """Decide which rule a pydantic error belongs to, and where it points.

    A `RuleViolationError` raised inside a validator survives in `ctx["error"]`, carrying
    the rule it broke and the path it knew about -- which is the only way a model-level
    validator can report anything more precise than "the document".

    Here rather than in `diagnostics`, which imports the frontends: the comic-script
    frontend needs the same answer to say which rule a panel broke, and where.
    `diagnostics` adds its own check that the catalogue has the rule.

    Example:
        >>> from scenet.frontends.common import rule_for_pydantic
        >>> rule_for_pydantic({"type": "missing", "loc": ("cast",), "msg": "", "input": None})
        ('missing-field', ('cast',))
    """
    original = (error.get("ctx") or {}).get("error")
    if isinstance(original, RuleViolationError):
        return original.rule, original.loc or tuple(error["loc"])
    return PYDANTIC_RULES.get(str(error["type"]), "invalid-field"), tuple(error["loc"])


def findings_of(
    exc: ValidationError,
    *,
    model: type[BaseModel] | None = None,
    within: Loc = (),
    inherited: Collection[str] = (),
    staged: Sequence[int] | None = None,
) -> tuple[Diagnostic, ...]:
    """Every fault pydantic found, as the findings `scenet check` reports.

    What a :exc:`PanelSyntaxError <scenet.errors.PanelSyntaxError>` built from a failed
    validation carries as its `findings`, so a caller has each fault as data, and not only
    the first. `model` and `within` are those of :func:`errors_of`, and say an unknown key
    in the language's words, with the keys the mapping takes and the nearest. `staged` is
    where each relation was written, as :func:`errors_of` takes it.

    Example:
        >>> from pydantic import ValidationError
        >>> from scenet import PanelIR
        >>> from scenet.frontends.common import findings_of
        >>> try:
        ...     PanelIR.model_validate({"cmaera": {}, "panel": {"size": [0, 10]}})
        ... except ValidationError as exc:
        ...     print([(item.rule, item.path) for item in findings_of(exc)])
        [('panel-geometry', ('panel',)), ('unknown-key', ('cmaera',))]
    """
    found: list[Diagnostic] = []
    for error in errors_of(exc, model=model, within=within, inherited=inherited, staged=staged):
        rule, loc = rule_for_pydantic(error)
        # pydantic prefixes a message from a validator with "Value error, ", which is noise
        # in a language's finding.
        message = str(error["msg"]).removeprefix("Value error, ")
        found.append(Diagnostic(rule=rule, message=message, path=loc, **said_by(error)))
    return tuple(found)


def first_fault(exc: ValidationError) -> tuple[str | None, tuple[str | int, ...]]:
    """The rule and place of the first fault pydantic found, as `scenet check` orders them.

    A :exc:`PanelSyntaxError <scenet.errors.PanelSyntaxError>` lists every fault in its
    message, and carries one as data: this one, so a caller can match it by rule and point
    at its value, as a comic script's error already could.

    Example:
        >>> from pydantic import ValidationError
        >>> from scenet import PanelIR
        >>> from scenet.frontends.common import first_fault
        >>> try:
        ...     PanelIR.model_validate({"cast": {"a": {"reference": "alice", "at": "x"}}})
        ... except ValidationError as exc:
        ...     print(first_fault(exc))
        ('invalid-field', ('cast', 'a', 'at'))
    """
    errors = errors_of(exc)
    if not errors:  # pragma: no cover -- pydantic raises with at least one error
        return None, ()
    return rule_for_pydantic(errors[0])


#: What pydantic finds wrong with a value only once the rest of its panel is there: a key
#: left out, and a validator's rule, which may be over several keys. Every other fault is
#: the value's own -- its type, its words, its bounds, a key it does not have.
_NEEDS_THE_PANEL = OUR_OWN_KINDS | {"missing"}


def faults_of_defaults(defaults: dict[str, Any]) -> list[ErrorDetails]:
    """The faults a scene's defaults have as they are written, whichever panels inherit them.

    A default is checked as part of every panel that inherits it. One that every panel
    overrides is inherited by none, and is still written: the scene's schema refuses
    `camera: ''` beside `panels:` whatever the panels say, so the frontend does too. A
    default need not be whole, so what needs the rest of a panel is left to the panels.

    Args:
        defaults: Everything beside `panels:` that the panels inherit, lowered.

    Returns:
        pydantic's errors about the defaults' own values, in its order; none when a
        default needs a panel to be read at all.
    """
    settled, dropped = settle(defaults)
    try:
        PanelIR.model_validate(normalise(settled))
    except PanelSyntaxError:
        # A fault the frontend finds while rewriting -- an image beside a place -- is one
        # it finds in a panel that inherits the default, as it always has.
        return []
    except ValidationError as exc:
        return [
            error
            for error in errors_of(
                exc, model=PanelIR, inherited=defaults, staged=staged_at(defaults, dropped)
            )
            if error["type"] not in _NEEDS_THE_PANEL
        ]
    return []


def check_defaults(defaults: dict[str, Any], source: Path | None) -> None:
    """Refuse a scene's defaults over a fault in their own values.

    Raises:
        PanelSyntaxError: Naming each fault, and carrying the first one's rule and place.
    """
    faults = faults_of_defaults(defaults)
    if faults:
        rule, loc = rule_for_pydantic(faults[0])
        raise PanelSyntaxError(
            _summary(faults, "scene defaults"), source=source, rule=rule, loc=loc
        )


def summarise(
    exc: ValidationError,
    *,
    what: str = "panel",
    model: type[BaseModel] | None = None,
    within: Loc = (),
    inherited: Collection[str] = (),
    staged: Sequence[int] | None = None,
    most: int | None = None,
) -> str:
    """Flatten pydantic's error list into something a human can act on.

    pydantic's default rendering is accurate but verbose; for a language error the useful
    part is the location and the reason, one line each.

    Args:
        exc: The validation error pydantic raised.
        what: What failed to validate, for the first line: `panel`, or `Panel Core`.
        model: What it was read as, to say an unknown key as :func:`errors_of` does.
        within: Where the model's mapping is in the whole document, if not at its top.
        inherited: The keys a scene writes beside its `panels:`, as :func:`errors_of` takes them.
        staged: Where each relation of its staging was written, as :func:`errors_of` takes it.
        most: How many problems to list, for a summary that is one finding's message; every
            one, if not given.

    Returns:
        A multi-line diagnostic, one line per problem, each naming where it is.
    """
    errors = errors_of(exc, model=model, within=within, inherited=inherited, staged=staged)
    return _summary(errors, what, most)


def spelled_place(loc: Loc) -> str:
    """Where a fault is, as a message says it: each step cut as every echo of the document is.

    Example:
        >>> from scenet.frontends.common import spelled_place
        >>> spelled_place(("cast", "ana", "pose")), spelled_place(())
        ('cast.ana.pose', '<root>')
    """
    return ".".join(echo(str(step)) for step in loc) or "<root>"


def _summary(errors: list[ErrorDetails], what: str, most: int | None = None) -> str:
    """`summarise`, of errors already taken from their exception."""
    lines: list[str] = []
    for error in errors:
        # A model-level validator reports `loc=()` -- the whole document -- because
        # pydantic gives it no way to say which field it was unhappy about. The two
        # checks that matter most here knew the exact path all along, and a
        # `RuleViolationError` carries it through validation in `ctx["error"]`. Without this
        # every unresolved actor id and every ordering cycle reported `at <root>`.
        original = (error.get("ctx") or {}).get("error")
        loc = (
            original.loc
            if isinstance(original, RuleViolationError) and original.loc
            else error["loc"]
        )
        location = spelled_place(_without_branches(tuple(loc)))
        # pydantic prefixes messages raised by custom validators with "Value error, ",
        # which is noise to somebody reading a language diagnostic.
        message = error["msg"].removeprefix("Value error, ")
        lines.append(f"  at {location}: {message}")
    if most is not None and len(lines) > most:
        lines[most:] = [f"  and {len(lines) - most} more"]
    return f"invalid {what}:\n" + "\n".join(lines)


#: Keys a scene may carry beside `panels:` that lay its panels out rather than being a
#: default every panel inherits.
LAYOUT_KEYS = ("page", "pages")


def normalise_layout(data: dict[str, Any]) -> dict[str, Any]:
    """Rewrite the surface form of `page:` and `pages:` into what `PageLayout` validates.

    One convenience: a panel in a tier or a column may be written as its name alone, which
    stands for `{use: name}`. Anything not shaped as expected is passed through untouched,
    so the model's validation reports it with its location rather than this guessing.

    Args:
        data: The whole scene document.

    Returns:
        A mapping holding only the layout keys, in canonical form.
    """
    layout = {key: data[key] for key in LAYOUT_KEYS if key in data}
    pages = layout.get("pages")
    if not isinstance(pages, list):
        return layout
    normalised: list[Any] = []
    for page in pages:
        tiers = page.get("tiers") if isinstance(page, dict) else None
        if not isinstance(tiers, list):
            normalised.append(page)
            continue
        rewritten: list[Any] = []
        for tier in tiers:
            if isinstance(tier, dict):
                tier = _with_named_panels(tier)  # noqa: PLW2901 -- a copy, never the caller's
                columns = tier.get("columns")
                if isinstance(columns, list):
                    tier["columns"] = [
                        _with_named_panels(column) if isinstance(column, dict) else column
                        for column in columns
                    ]
            rewritten.append(tier)
        normalised.append({**page, "tiers": rewritten})
    layout["pages"] = normalised
    return layout


def _with_named_panels(holder: dict[str, Any]) -> dict[str, Any]:
    """A copy of a tier or column, each bare name under its `panels:` made `{use: name}`.

    A name is text as written, so `1` and `true` name the panels `1` and `true`
    (:func:`as_written <scenet.safe_yaml.as_written>`); `null` names none, and is left for
    validation to refuse.
    """
    panels = holder.get("panels")
    if not isinstance(panels, list):
        return {**holder}
    return {
        **holder,
        "panels": [
            {"use": entry} if isinstance(entry, str | int | float) else entry for entry in panels
        ],
    }
