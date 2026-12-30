"""Machine-readable diagnostics, in SARIF.

A compiler failure is prose on stderr. That is right for a person and useless for
anything else: CI cannot annotate a pull request with it, an editor cannot draw a
squiggle under it, and an agent repairing its own output cannot tell which of five
things went wrong.

**This matters more here than the published JSON Schema does.** The checks that catch
what a generator actually gets wrong are `model_validator` methods in
:mod:`scenet.ir <scenet.ir>` -- every actor id resolving to a cast member, the
`left_of`/`right_of` graph being acyclic -- and neither is expressible in JSON Schema at
all. Structured diagnostics are what make a generate/validate/repair loop work, whether
the thing doing the repairing is a person pasting an error back into a chat window or a
tool call.

.. rubric:: Why SARIF

`SARIF 2.1.0 <https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html>`__ is
an OASIS standard. GCC emits it under `-fdiagnostics-format=sarif`, MSVC and Clang emit it,
and GitHub code scanning ingests it directly. A bespoke `{"errors": [...]}` shape would
be one nobody else can read.

**2.1.0, not 2.2.** 2.2 is still a draft, and 2.1.0 documents are forward-consumable by
2.2 processors, so there is nothing to gain by chasing it.

**Hand-built, not `sarif-python-om`.** The document is one run, one driver and a handful
of results; the object model would be a runtime dependency and a licence-gate entry to
build a few nested dicts. `cli.py` already assembles JSON Schema by hand for the same
reason. If the emitted subset grows past a page of code, revisit it.

.. rubric:: Determinism

Byte-identical output for identical input is a project non-negotiable, and it reaches
this module: results come back in source order, rules are emitted sorted by id, and
`partialFingerprints` are content-derived rather than positional -- so a finding keeps
its identity when a comment is added above it, and an alert is not re-raised as new on
every unrelated edit.
"""

import dataclasses
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, cast

import yaml
from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails

from scenet import __version__, limits
from scenet.assets.artwork import load_contract, pictureless, undrawn
from scenet.assets.contract import (
    PuppetLibrary,
    PuppetSpec,
    default_library,
    is_puppet_file,
    load_puppet_file,
)
from scenet.compose import (
    DIRECTION_KEY,
    NOT_DEFAULTS,
    PANELS_SHAPE,
    kind_of,
    lowered,
    merge,
    own_direction,
    relation_text,
    resolve_beneath,
    resolve_overrides,
    settle,
    staged_at,
    without_nulls,
)
from scenet.emphasis import plain
from scenet.errors import (
    CompositionError,
    RuleViolationError,
    ScenetError,
    ScriptSyntaxError,
    UnknownExpressionError,
    UnknownPoseError,
    UnknownPuppetError,
)
from scenet.findings import (
    Diagnostic,
    allowed_shown,
    fingerprint_of,
    reported_path,
    suggestion_shown,
    uri_of,
)
from scenet.frontends.common import (
    LANGUAGE_REFERENCE,
    LAYOUT_KEYS,
    PYDANTIC_RULES,
    SITE,
    Pruned,
    as_staged,
    errors_of,
    faults_of_defaults,
    normalise,
    normalise_layout,
    pointed_at,
    pruned,
    rule_for_pydantic,
    said_by,
    spelled_place,
    value_at,
)
from scenet.frontends.positions import (
    DOCUMENT_START,
    KEY,
    Origins,
    Position,
    Region,
    locate,
    syntax_error_region,
    whole_line,
)
from scenet.frontends.registry import Frontend, frontend_for, frontend_named
from scenet.frontends.script_front import (
    FRONT_MATTER,
    PanelLines,
    RefusedPanel,
    ScriptDocument,
    line_written,
    normalise_text,
    note_findings,
    parse_script_document,
)
from scenet.frontends.yaml_front import panel_at, panels_written
from scenet.images import IMAGE_RULE, load_image
from scenet.ir import (
    CROSS_FIELD_LATER,
    IDENTIFIERS,
    CaptionEvent,
    PageLayout,
    PanelIR,
    SayEvent,
    check_placements,
    cross_field_faults,
)
from scenet.lettering import (
    FONT_RULE,
    MISSING_GLYPH_RULE,
    Font,
    draw_lettering,
    measured,
    missing_glyphs,
    typeface_for,
)
from scenet.limits import LIMIT_RULE, LIMITS, past
from scenet.namespace import (
    DOCUMENT_KEYS,
    DocumentHead,
    Kind,
    kind_fault,
    language_fault,
    own_document_key,
    split_head,
    stripped,
)
from scenet.paths import Folder, MarkerError, NamedFileError, read_bounded, reading_within
from scenet.pipeline import CompileNoteRule, compile_ir, compile_text
from scenet.safe_yaml import ProfileError, carrier, describe, echo, is_json_file, load
from scenet.solve.page import resolve_frames
from scenet.solve.text import Typeface

__all__ = [
    "COMPILE_NOTES",
    "RULES",
    "Diagnostic",
    "Position",
    "Region",
    "Rule",
    "diagnose",
    "diagnose_file",
    "diagnose_source",
    "help_uri",
    "to_sarif",
]

#: Where the tool describes itself, for the SARIF driver block.
INFORMATION_URI = "https://github.com/creatoan/scenet"

#: A released version, whose documentation stays at an address of its own.
_RELEASED = re.compile(r"(\d+\.\d+)\.\d+")

#: Prefix on every emitted `ruleId`. Namespacing keeps Scenet's rules distinct from
#: those of every other tool whose results land in the same code-scanning database.
RULE_NAMESPACE = "scenet"

#: The fingerprint scheme's name and version. Versioned because changing how a
#: fingerprint is computed re-raises every existing alert as new, so the day that
#: becomes necessary it should at least be visible in the output.
FINGERPRINT_KEY = "scenetDiagnostic/v2"


@dataclass(frozen=True, slots=True)
class Rule:
    """One thing a document can be wrong about.

    GitHub requires `id`, `shortDescription`, `fullDescription` and `help` on every rule,
    and rejects empty strings for them, so all four are mandatory here too.

    Attributes:
        summary: One line, shown as the alert title.
        description: What the rule checks and why it exists.
        help: What to do about it.
        level: `error` for a contradiction, which the compiler cannot build past; `note`
            for a house limit, which a letterer works to and a document can exceed and
            still compile. Only an error makes `scenet check` fail.
    """

    summary: str
    description: str
    help: str
    level: Literal["error", "note"] = "error"


_RULES: dict[str, Rule] = {
    "syntax": Rule(
        summary="The document is not valid YAML",
        description=(
            "The file could not be parsed at all, so nothing further could be checked. "
            "Usually an unclosed bracket or quote, or a line indented inconsistently "
            "with the ones around it -- and a line that matches none of the blocks still open "
            "above it is said to be, with how far in the line it likely goes with is. A tab "
            "where YAML expects a space -- it never accepts one in indentation -- is said to "
            "be one, and so is a key that is a list or a mapping rather than a name. A comic "
            "script's front matter is YAML too, and is read the same way."
        ),
        help="Fix the reported position; YAML errors cascade, so re-check after each fix.",
    ),
    "duplicate-key": Rule(
        summary="A key is written twice in one mapping",
        description=(
            "YAML requires every key in a mapping to be unique, but the parser Scenet "
            "reads it with builds the document anyway and keeps only the last value -- so "
            "a panel, a cast member or a pose written twice would lose the first without "
            "a word, and the rest would compile. Keys are compared as written, so `1` and "
            "`1.0` are two keys, and `no` and `'no'` are one. In a comic script, the same "
            "goes for a directive written twice in one panel, and for an `@script:` "
            "directive, which would replace the panel's cues. In the list form of `panels` "
            "or `cast`, two items that give themselves one `name` or one `id` are the same "
            "key written twice."
        ),
        help=(
            "Delete or rename one of the two; the message says which lines, or which items, "
            "they are."
        ),
    ),
    "yaml-tag": Rule(
        summary="A YAML tag is written",
        description=(
            "Scenet YAML has no tags (`!!binary`, `!!str`, `!!set`, or any `!custom`): a "
            "value means what it says. A tag made a value something it does not look like "
            "-- `!!binary aGVsbG8=` lettered `hello` -- and made the reader build whatever "
            "type it named, a confusion for an author and an attack surface for a compiler "
            "that reads untrusted documents. Where the language expects text, a number or "
            "`true` is the text it looks like anyway, so `!!str` is never needed."
        ),
        help="Delete the tag. To make a value text, quote it.",
    ),
    "yaml-anchor": Rule(
        summary="A YAML anchor or alias is written",
        description=(
            "Scenet YAML has no anchors (`&name`) or aliases (`*name`). Reuse is the "
            "language's own -- a scene's defaults, and `over:` -- and an alias expands "
            "wherever it is used, without bound: a few lines can stand for a document too "
            "big to hold. An unquoted value that starts with `*`, as Markdown stresses a "
            "word, is an alias too."
        ),
        help=(
            "Write the value out where it is used, or inherit it with `over:` or a scene's "
            "defaults. For a line that starts with `*`, quote it, or stress the word with "
            "underscores: `_told_`."
        ),
    ),
    "yaml-merge-key": Rule(
        summary="A YAML merge key is written",
        description=(
            "Scenet YAML has no merge key. `<<:` copied another mapping's keys into this "
            "one in YAML 1.1 and is a key like any other in YAML 1.2, so what it meant "
            "depended on which reader read it. A scene's defaults and `over:` say what a "
            "panel inherits, in the language's own terms."
        ),
        help="Write the keys out, or inherit them with `over:` or a scene's defaults.",
    ),
    "not-a-mapping": Rule(
        summary="The document is not a mapping",
        description=(
            "A panel document is a mapping of top-level keys -- panel, camera, cast, "
            "staging, script. A list or a bare scalar cannot be one."
        ),
        help="Wrap the content in top-level keys, or check you meant to compile this file.",
    ),
    "unknown-key": Rule(
        summary="Unknown key",
        description=(
            "Validation is strict everywhere: unknown keys are rejected rather than "
            "ignored. A misspelled key that was silently dropped would produce a panel "
            "that is subtly wrong with no indication of why, which for a language meant "
            "to be precise is the worst possible failure. The one exception is a key that "
            "starts with `x-`, in lower case: an extension, which a tool writes to annotate "
            "a document and Scenet ignores, in any mapping. A key written where the "
            "language has it but not there is unknown too, and said to be: a description "
            "or a script beside `panels:`, which no panel inherits, and a document's own "
            "keys -- `scenet`, `meta`, `kind` -- on one of its panels."
        ),
        help=f"Check the spelling against every key there is: {LANGUAGE_REFERENCE}keys.html.",
    ),
    "missing-field": Rule(
        summary="A required field is missing",
        description="The value is required and was not supplied.",
        help="Add the field. `scenet schema` prints the full shape the compiler accepts.",
    ),
    "invalid-field": Rule(
        summary="A field has the wrong shape or value",
        description=(
            "The key is known but what it holds is not what the language accepts there "
            "-- a string where a number belongs, or a value outside the allowed set."
        ),
        help=(
            "Check the field's type and permitted values on its card, from "
            f"{LANGUAGE_REFERENCE}keys.html."
        ),
    ),
    "invalid-identifier": Rule(
        summary="An actor id or a panel name does not follow the identifier grammar",
        description=(
            "An actor id and a panel name are one to 64 letters, digits, `_` and `-`, with "
            "the marks that accent a letter, and start with a letter or a digit: `alice`, "
            "`Zoé`, `健`, `2-1`. A space would split a staging sentence, and a panel's name "
            "becomes part of a file name. `.`, `/`, `:`, `#` and `@` are reserved for "
            "references between documents, `chapter/panel` and `file#panel`. So are the words "
            "a staging sentence reads as its verb (`left_of`, `looking_at`, ...) and a comic "
            "script reads as a caption or a sound effect (`CAP`, `CAPTION`, `SFX`, and their "
            "French twins), in any case. No id starts with `x-`, which marks an extension "
            "key: under `cast:` or `panels:`, one is ignored, never an actor or a panel. An "
            "id written as a value, `by:`, is text: a number there is quoted."
        ),
        help=(
            "Rename it, in every place it is written: `old man` could be `old_man`, `a/b` "
            "`a-b`. The message says which part of the grammar the name breaks."
        ),
    ),
    "language-version": Rule(
        summary="The document is written for a later version of the language",
        description=(
            "`scenet:` at the top of a document -- a panel, a scene, a puppet, an artwork "
            "contract, a comic script's front matter -- names the language it is written in: "
            "the Scenet language's major version, a whole number, which is not the version "
            "of the package. Left out, it is 1. A document of a later language than this "
            "Scenet reads is not one of this language with mistakes in it, so nothing else "
            "in it is checked: this is its one finding."
        ),
        help=(
            "Compile it with a Scenet that reads its language, or write it in this one and "
            "set `scenet:` to the language this Scenet reads, which the message names."
        ),
    ),
    "limit": Rule(
        summary="A size, a count or a length is past the language's limit",
        description=(
            "Every size, count and length in the language has a limit, generous for real "
            "comics: a panel or a page at most a metre on a side, fifty cast members in a "
            "panel, a hundred lines in its script, two thousand characters in a text, ten "
            "thousand panels and a thousand pages in a document, and the bytes and pixels "
            "of the files a document names. Without them one line could make the compiler "
            "work without end: rain over a panel a million units wide was a hundred million "
            "streaks. The finding says which limit, and the value past it; the language "
            "reference lists them all."
        ),
        help=(
            "Bring the value under the limit: a smaller panel, its unit a tenth of a "
            "millimetre printed; fewer people in one panel, or the scene split over several; "
            "a shorter line; a smaller picture or font file."
        ),
    ),
    "not-yet": Rule(
        summary="A key kept for a later version of the language is written",
        description=(
            "Some keys are kept for a later version of the language, so that a document "
            "written today cannot mean something else by them then: `include`, to read one "
            "document into another, `defaults`, and `kind: book`. Today they do nothing, "
            "and a key that did nothing would lose what it holds without a word, so each is "
            "refused where it is written. Written as `null`, a key is not written at all."
        ),
        help=(
            "Delete it. Write here what an `include` would bring in; a default of a scene "
            "is any key written beside `panels:`; a book is not yet, so lay the panels out "
            "as a scene's pages."
        ),
    ),
    "document-kind": Rule(
        summary="The document says it is a kind it is not",
        description=(
            "`kind:` at the top of a document says which kind it is: `panel`, or `scene` "
            "for one with `panels:`. A document is read by its shape whether it says or "
            "not, so `kind` only confirms it -- and one that says it is a scene with no "
            "`panels:`, a panel with them, or a comic script that says it is a panel, says "
            "two things, of which one is wrong. From Python, `compile_panel` compiles a "
            "document of one panel and refuses any other kind -- a scene, even of one panel, "
            "or a comic script -- under this rule too, before compiling anything."
        ),
        help=(
            "Write the kind the document is, or leave `kind` out: the message says which. "
            "A comic script is always a scene. From Python, compile a scene or a script with "
            "`scenet.compile`, which returns every panel."
        ),
    ),
    "panel-geometry": Rule(
        summary="The panel has no usable area",
        description=(
            "Panel dimensions must be positive, and the margins must leave something "
            "between them. A panel with no interior has nothing to compose in."
        ),
        help="Give the panel a positive size, and a margin smaller than half its shorter side.",
    ),
    "unknown-actor": Rule(
        summary="Reference to an actor that is not in the cast",
        description=(
            "Every actor id named in `staging` or `script` must exist in `cast`. This is "
            "the check no JSON Schema can perform -- the value is a perfectly good "
            "string, it just does not resolve -- and it is among the most common faults "
            "in generated documents."
        ),
        help="Correct the id, or add the actor to `cast`. The message lists the cast.",
    ),
    "unbalanced-emphasis": Rule(
        summary="Emphasis opened with an underscore is never closed",
        description=(
            "A word written between underscores in dialogue or a caption is stressed, and "
            "lettered in bold italic. An underscore that opens a span -- nothing "
            "alphanumeric before it, something other than a space after it -- needs one "
            "that closes it. Without one the compiler would have to guess where the "
            "stress ends, and setting the rest of the line in bold italic is a confident "
            "wrong answer."
        ),
        help=(
            "Add the closing `_` after the last stressed word, or write `\\_` for an "
            "underscore that is not emphasis."
        ),
    ),
    "reflexive-relation": Rule(
        summary="A relation relates an actor to itself",
        description=(
            "No predicate in the language means anything reflexively, so an actor "
            "placed left of itself is always a typo for a second actor's id."
        ),
        help="Name a different actor as the object of the relation.",
    ),
    "caption-speaker": Rule(
        summary="A caption that is not `spoken` names a speaker",
        description=(
            "`by` names who says an off-panel line, so only a `spoken` caption has one. A "
            "`locale` box states a place and a time, a `monologue` is a voice nobody hears "
            "and an `editorial` one is the writer's: none of them is said by anybody, so a "
            "speaker named on one is a mistake rather than a field to ignore."
        ),
        help="Remove `by`, or make the caption `kind: spoken` if somebody off panel says it.",
    ),
    "ordering-cycle": Rule(
        summary="Horizontal ordering contains a cycle",
        description=(
            "`left_of` and `right_of` are resolved into a linear order before the "
            "solver runs, because Cassowary is a linear solver and cannot express the "
            "disjunction 'A left of B or B left of A'. A cycle has no linear order and "
            "so no solution."
        ),
        help="Remove one of the relations in the cycle; the message names an actor on it.",
    ),
    "composition": Rule(
        summary="An `over:` chain cannot be resolved",
        description=(
            "A panel inherits from one that does not exist, or the chain is cyclic and "
            "so has no fixed point to resolve to."
        ),
        help="Check the panel name in `over:` and that the chain terminates.",
    ),
    "page-layout": Rule(
        summary="A page cannot lay out what it says",
        description=(
            "`pages:` lays the panels of a scene out in tiers. Each placement must name a "
            "panel `panels:` defines, a panel can be on one page once, and the margins and "
            "gutters must leave room for every tier and every panel in it. A tier holds "
            "`panels:` or `columns:`, and two columns that are both stacks may not stand "
            "side by side, because readers go across them rather than down. Two insets "
            "in one panel must stay a gutter clear of each other. A slant leans the "
            "gutters between a tier's panels, so it needs two panels or more, no columns "
            "and no insets, and must leave every panel some width at its top and bottom. A "
            "panel bleeds only on a side of its frame that reaches the page's margin. A "
            "document with pages needs panels to lay out."
        ),
        help=(
            "Check the panel names in `pages:`, place each panel once, put a panel that "
            "spans the tier between two stacks, move or shrink an inset, lean a slant "
            "less, bleed only on a side at the page's edge, or shrink the margin and "
            "gutters in `page:`."
        ),
    ),
    "panel-direction": Rule(
        summary="A panel names a reading direction of its own",
        description=(
            "`direction` says which way the whole comic is read -- `ltr` from the top left, "
            "`rtl` from the top right, as manga are -- so it is written once for the "
            "document: beside `panels:` in a scene, in a comic script's front matter. A "
            "page read one way holding a panel read the other has no order a reader could "
            "follow, so a panel under `panels:` that writes `direction`, even the document's "
            "own, and a script's `@direction:`, are refused."
        ),
        help="Delete it from the panel, and write `direction` once for the whole document.",
    ),
    "duplicate-panel": Rule(
        summary="Two panels in a comic script have the same name",
        description=(
            "Panels are named by their PANEL heading, and by their PAGE heading as well "
            "when panel numbers start again on each page. Two panels that still share a "
            "name -- PANEL 1 twice on one page, or twice with no PAGE heading between "
            "them -- cannot both be kept, and dropping one without a word would lose "
            "whatever it held."
        ),
        help=(
            "Number the panels straight through, or put a PAGE heading before each page "
            "whose numbering starts again."
        ),
    ),
    "unknown-place": Rule(
        summary="Reference to a place the library does not have",
        description=(
            "`setting.place` names a preset that does not exist. The counterpart of "
            "`unknown-pose`: the key is a real field and the value is a perfectly good "
            "string, it just does not resolve to a place the compiler can expand."
        ),
        help=(
            "Check the name against the list of places: "
            f"{LANGUAGE_REFERENCE}setting.html#settingplace."
        ),
    ),
    "conflicting-setting": Rule(
        summary="A setting says what is behind the cast twice",
        description=(
            "A place *is* a mass list -- the preset expands into exactly what an author "
            "could have written -- so naming one and listing the other asks two "
            "questions at once, and the compiler will not guess which was meant. A "
            "supplied `image` is a whole backdrop of its own, so it stands alone too: "
            "beside a place, masses, or a horizon, which only says where masses meet the "
            "ground."
        ),
        help=(
            "Keep one of the place, the masses and the image. On a panel that inherits "
            "one, write it as `null` to leave it out. What each place expands into is at "
            f"{LANGUAGE_REFERENCE}setting.html#settingplace."
        ),
    ),
    "unknown-puppet": Rule(
        summary="Reference to a character the library does not contain",
        description=(
            "A cast member's `reference` names a puppet that is not installed. In a comic script, "
            "a member a panel introduces with its own `@cast:` directive is reported at that "
            "directive's line; a member declared in the front matter is reported there."
        ),
        help=(
            "Check the name against the shipped library, or name a puppet of your own by "
            "its file, relative to the document: `reference: puppets/name.puppet.yaml`."
        ),
    ),
    "puppet-file": Rule(
        summary="A puppet file a cast member names cannot be read",
        description=(
            "A cast member's `reference` that ends in `.puppet.yaml` names a puppet file, "
            "read relative to the folder the document is in, as a font or a picture is. It "
            "must be a relative path written with `/`, the file must be there, and it must "
            "be a puppet: YAML that declares its landmarks, joints, parts, anchors and face, "
            "each joint it names declared. A document compiled from text with no file "
            "behind it has no folder, and so can name no puppet file unless the file is "
            "sent with it. A fault inside the file is reported in it, at the key that is "
            "wrong, when the document was checked as a file."
        ),
        help=(
            "Check the path against the document's folder, write it relative to that "
            "folder, or fix the puppet where the finding points and check it against "
            "`scenet schema --puppet`. Writing one is walked through at "
            f"{SITE}howto/add_your_own_character.html."
        ),
    ),
    "unknown-pose": Rule(
        summary="Reference to a pose the character does not have",
        description=(
            "A cast member's `pose` names one its puppet does not declare. The key is "
            "spelled correctly -- `pose` is a real field -- but the value does not "
            "resolve to anything the referenced character can do."
        ),
        help="Check the name against the puppet's declared poses.",
    ),
    "unknown-expression": Rule(
        summary="Reference to an expression the character does not have",
        description=(
            "A cast member's `expression` names one its puppet does not declare. The "
            "counterpart of `unknown-pose`: an expression is selected by name exactly "
            "as a pose is."
        ),
        help="Check the name against the puppet's declared expressions.",
    ),
    "image-file": Rule(
        summary="A supplied picture cannot be read",
        description=(
            "`setting.image` names a picture to draw behind the cast, read relative to the "
            "folder the document is in. It must be a relative path written with `/`, the "
            "file must be there, and it must be a PNG or JPEG whose header gives its size "
            "and whose EXIF does not turn it -- renderers disagree on obeying that. A "
            "PNG's colour type and bit depth must be a pair PNG defines, and its image "
            "data whole too: enough of it for that size, readable, and each row filtered "
            "in a way PNG defines. A JPEG must have the end marker a file "
            "cut short has lost; its data is not decoded. A "
            "document compiled from text with no file behind it has no folder, and so can "
            "name no picture unless the picture is sent with it."
        ),
        help=(
            "Check the path against the document's folder, write it relative to that "
            "folder, or save the picture as a PNG or JPEG with its pixels upright. Save "
            "again, or copy again, one whose data is not all there."
        ),
    ),
    "artwork-contract": Rule(
        summary="A picture's artwork contract cannot be read",
        description=(
            "A panel that casts a figure a supplied picture draws reads the picture's "
            "artwork contract, beside it and named after it: `art/p01.png` has its "
            "contract at `art/p01.art.yaml`. It must be there, and be YAML holding the "
            "picture's `size`, its `figures` and its `keep_out` regions, in the picture's "
            "own pixels. The size must be the picture's, every point must lie on the "
            "picture, and every region must be a simple polygon. A fault inside the "
            "contract is reported in it, when the document was checked as a file."
        ),
        help=(
            "Put the contract beside its picture with the picture's name, measure it on "
            "this picture, and check it against `scenet schema --artwork`. The debug "
            "overlay (`scenet build --debug`) draws what it declares over the panel."
        ),
    ),
    "unknown-figure": Rule(
        summary="A figure the panel's picture does not draw",
        description=(
            "A cast member's `figure` names a figure in the artwork contract of the "
            "panel's picture. A panel with no picture has nobody for a figure to be. A "
            "figure its picture does not declare is simply not in that panel, as a "
            "member written `(OP)` is not; a line spoken by it there, or a sound made by "
            "it, is reported, with the figures the picture does draw."
        ),
        help=(
            "Check the name against the contract's `figures`, name the picture with "
            "`setting.image`, or say the line from off panel, leaving the member out of "
            "this panel's cast."
        ),
    ),
    "conflicting-cast": Rule(
        summary="A cast member is a puppet and a figure, or a cast mixes the two",
        description=(
            "A cast member is a puppet Scenet poses (`reference`) or a figure a supplied "
            "picture draws (`figure`), never both. Nobody poses or places a figure, so a "
            "puppet's `pose`, `expression`, `marks`, `at` and `facing` do not apply to "
            "one. A cast is all puppets or all figures, since staging and the camera would "
            "place a puppet over a painted face they cannot see; and one figure is one "
            "person, played by one cast member."
        ),
        help=(
            "Keep `reference` or `figure`. On a member inherited from a scene's defaults, "
            "write the other as `null`, and the same for a puppet's keys."
        ),
    ),
    "figure-staging": Rule(
        summary="Staging or a camera for figures a picture draws",
        description=(
            "The artist already framed, placed and staged everybody a picture draws, so a "
            "staging relation naming a figure has nothing to place, and a `camera` on a "
            "panel whose cast is all figures has nothing to frame: the shot is whatever "
            "the picture shows. Either would be a key with no effect, and this language "
            "reports slips."
        ),
        help=(
            "Remove the relation, or the `camera`. On a panel that inherits a camera, "
            "write `camera: null`."
        ),
    ),
    "font-file": Rule(
        summary="A declared font file cannot be read, or cannot draw its letters",
        description=(
            "`lettering.font` names font files, read relative to the folder the document "
            "is in. Each must be a relative path, the file must be there, and it must be a "
            "TrueType or OpenType font with a Unicode character map, since lettering is "
            "measured against it. Its glyphs may expand only so far: a face is too large to "
            "letter with when a glyph of it has more than 16,384 points and parts, nests more "
            "than 64 deep or draws a contour of more than 3,000 points, or when the letters it "
            "is read with, or that print embeds, add up to more than 8,000,000 points and "
            "parts, when its character maps list more than 500,000 entries, or when its kerning "
            "tables expand to more than 2,000,000 entries. What its tables say they hold, and "
            "what a web font unpacks to, are bounded too, before room is made for it. A face "
            "that draws letters from variable composites, with its `VARC` table, is refused "
            "too. So is one whose only outlines are in the `GLYF` table, where the installed "
            "fontTools is older than 4.68. A face with fewer outlines than glyphs, or whose table "
            "of where they are runs backwards or past their end, is damaged: a letter of it would "
            "be drawn as nothing. "
            "A face can read and still fail at a letter the document writes: each is drawn as "
            "the document is checked, after its glyphs are counted together against the same "
            "8,000,000, and one that is too large, or damaged, is named. "
            "A document compiled from text with no file behind it has "
            "no folder, and so can name no font. In a comic script, "
            "a font a panel names in its own `@lettering:` directive "
            "is reported at that directive's line."
        ),
        help=(
            "Check the path against the document's folder, write it relative to that "
            "folder, or point it at a .ttf or .otf file. Where the finding names a letter, "
            "or says the letters add up to too much, write without that letter or letter in "
            "another face."
        ),
    ),
    "missing-glyph": Rule(
        summary="A character has no glyph in the face that letters it",
        description=(
            "Lettering is measured and drawn from the same font, so a character that font "
            "cannot draw would be measured as a blank and drawn as nothing. Every balloon, "
            "caption and sound effect is read in the face that letters each of its "
            "characters -- regular for dialogue, italic for most captions, bold italic for "
            "a stressed word, the display face for a sound effect, or the face standing in "
            "for one the document did not name -- and a character that face has no glyph "
            "for, other than `.notdef`, is one finding at the text naming each, with its "
            "code point. The quotation marks Scenet adds to a `spoken` caption are read "
            "too, and said to be Scenet's. A letter and the combining marks after it are "
            "lettered as the one letter they make when the face has it; a mark of any other is "
            "a character of its own. A space may be missing: a face that "
            "lacks one sets it as wide as its own word space. So may a default-ignorable "
            "character such as a zero-width joiner or a variation selector, which a face "
            "that lacks it letters at no width. Neither is drawn."
        ),
        help=(
            "Letter the text in a face that has the character, named in `lettering.font`, "
            "or write the text without it. An accented letter reads the same written as one "
            "precomposed character (`\u00e9`, U+00E9) or as a letter and a combining mark, so "
            "writing it the other way does not help."
        ),
    ),
    "layout": Rule(
        summary="No layout satisfies the panel's constraints",
        description=(
            "Nothing is misspelled and nothing is missing, but the solver found no layout "
            "for the panel. No valid document is known to reach it: every staging order, "
            "left to right and front to back, is checked before the solver runs, a "
            "crowded panel makes the camera step back, and a panel with nobody in it "
            "compiles. Panel bounds are deliberately not required, so a merely crowded "
            "panel is not this."
        ),
        help=(
            "Relax or remove the staging relations the message names, and report the "
            "document: a check before the solver should have found what is wrong with it."
        ),
    ),
    "balloon-placement": Rule(
        summary="A balloon or caption has no legal position",
        description=(
            "Every candidate position covered a face, left the panel, overlapped a "
            "box already placed, or would have broken reading order. A shout or a thought "
            "takes a larger balloon than speech does for the same words, since its outline "
            "cuts the corners of the text."
        ),
        help=(
            "Shorten the line, widen the panel, letter smaller with `lettering.size`, or split "
            "the line across two panels."
        ),
    ),
    "sfx-placement": Rule(
        summary="A sound effect has no legal position",
        description=(
            "A sound effect may cover a figure, and balloons may cover it, but it may never "
            "cover a face, leave the panel, lie under an inset or overlap another sound "
            "effect. Every candidate position -- around its source, around the zone it "
            "prefers, and the middle of every zone -- did one of those."
        ),
        help="Make it smaller or shorter, drop its rotation or arc, or give the panel more room.",
    ),
    "off-panel-speaker": Rule(
        summary="A line is spoken from off panel by somebody drawn in the panel",
        description=(
            "An off-panel speaker is somebody nobody draws: their balloon's tail ends on the "
            "frame, on their side, because there is no mouth in the panel to point at. So "
            "they are never in the panel's cast. A line marked `off_panel` whose speaker is "
            "in the cast contradicts itself, and so does one speaker both on and off panel "
            "in the same panel."
        ),
        help="Leave the speaker out of this panel's cast, or drop off_panel.",
    ),
    "dropped-relation": Rule(
        summary="A shared staging relation does not apply in a panel its actor is left out of",
        description=(
            "A comic script's `ALICE (OP)` leaves Alice out of that panel: she is in the "
            "scene, not in the frame. `cast: {alice: null}` leaves her out of a panel that "
            "would otherwise inherit her, in YAML or in a script's `@cast:`. A relation stated "
            "for every panel -- `ALICE left_of BOB`, `ALICE looking_at BOB` -- cannot hold "
            "where she is not drawn, so it is left out of that panel. A note, since that "
            "changes what the panel stages: Bob is placed, and looks, without her. All but "
            "`BOB looking_at ALICE` while she speaks from off panel there: Bob turns toward "
            "her side of the frame, and nothing is noted."
        ),
        help="Nothing to do if that is what the panel means; otherwise draw her in it.",
        level="note",
    ),
    "word-limit": Rule(
        summary="A balloon, caption or panel holds more words than a letterer fits well",
        description=(
            "Dark Horse's script format asks for 'approximately 25 words per balloon, and "
            "about 50 words per panel, max'. It is a house limit, not a contradiction: the "
            "panel still compiles, so this is a note, and `scenet check` passes. Words are "
            "counted as they are lettered: anything between spaces that holds a letter or a "
            "digit, so `--` and an ellipsis are not words, and emphasis markers add none. A "
            "panel counts its balloons and captions; a sound effect is not counted."
        ),
        help="Split the balloon in two, or carry the rest of the words to the next panel.",
        level="note",
    ),
    "panel-count": Rule(
        summary="A comic script's PAGE heading states a count its panels do not match",
        description=(
            "Dark Horse's script format labels each page with how many panels it has, "
            "`PAGE ONE (five panels)`. When the panels under it number something else, a "
            "panel heading has often been missed, or written so that it reads as prose -- "
            "and nothing else would say so. A note, not an error: the panels that are there "
            "still compile."
        ),
        help="Correct the count, or the panel heading that was not read as one.",
        level="note",
    ),
    "looks-like-dialogue": Rule(
        summary="A line in a comic script is set like dialogue but is not read as dialogue",
        description=(
            "A line is set nearly as dialogue is, and is read as something else, which its "
            "message names: a cue with nothing said under it; a cast member's name in "
            "another case, `Maya`, or with a mark, `@MAYA`; a cue for two speakers; a name "
            "nobody in the cast has; prose after a blank line in a speech; a line in a "
            "panel that letters nothing; or a line of dialogue or a caption outside any "
            "panel. Read as written, nothing is lost, but a line meant as dialogue would "
            "not be lettered as one, so it is pointed out."
        ),
        help=(
            "If it is dialogue, write a cue in capitals, inside a panel, with the line "
            "under it and no blank line between; if not, ignore it."
        ),
        level="note",
    ),
    "looks-like-emphasis": Rule(
        summary="A word in a comic script's lettering is between stars, which are lettered",
        description=(
            "Stars stay in the balloon as they are written, since `*sigh*` is lettered so "
            "in comics. A writer who means a stressed word, `I *told* you.`, would see the "
            "stars and no stress."
        ),
        help=("To stress the word, write it between underscores: `I _told_ you.`"),
        level="note",
    ),
    "unread-parenthetical": Rule(
        summary="A parenthetical in a comic script is not lettered or drawn",
        description=(
            "A cue's parenthetical, or one on a line of its own under it, holds a word that"
            " Scenet does not letter by, `(angrily)`; a pause, `(beat)`; or one that does "
            "not apply where it is written. The speech is lettered without it."
        ),
        help=(
            "If it is for the artist, ignore this. If it is to be said, write it as a "
            "sentence, with a full stop; if it says how a balloon is lettered, use one of "
            "the words Scenet reads, on the cue's line."
        ),
        level="note",
    ),
    "looks-like-heading": Rule(
        summary="A line in a comic script opens like a heading but is not read as one",
        description=(
            "A line opens as `PANEL 2 Maya climbs.` does, with a heading's word in capitals "
            "and a number, and goes on as no heading may; or names pages that are no spread, "
            "`PAGES 4-9`; or is `PANEL 2 (wide)` with no blank line between it and a speech; or "
            "is in lower case under a line of text, as `pages 4 and 5.` is when a sentence is "
            "wrapped; or has a word for its name, `Page turn.`, without `PAGE` in capitals. It "
            "is read as text, so the lines under it stay in the panel above."
        ),
        help=(
            "If it is a heading, write it as the note says: with a full stop after its number, "
            "`PANEL 2. Maya climbs.`, with a blank line above it, or in capitals. If it is a "
            "sentence, nothing is wrong."
        ),
        level="note",
    ),
    "looks-like-directive": Rule(
        summary="A line in a comic script is set like a directive but sets nothing",
        description=(
            "A line opens with the name of a directive, `@shot medium_shot`, in capitals or "
            "not, but has no colon after it, or has no value on its line. It is read as text, "
            "and nothing is set. Any other name after an `@` is somebody's, and is not noted."
        ),
        help=(
            "Write the directive with a colon, and its value on the same line: `@shot: "
            "medium_shot`."
        ),
        level="note",
    ),
    "pages-as-one-page": Rule(
        summary="A heading that names several pages is laid out as one page",
        description=(
            "A heading opens a spread, `PAGES TWO-THREE` or `PAGE 2-3`, or names more pages, "
            "`PAGE 4-9`. Its panels are laid out on one page, as wide as any other, named by "
            "both numbers. A later version may lay a spread out as two facing pages."
        ),
        help=(
            "Nothing is wrong with a spread. To lay the panels out on a page each, give each "
            "page a heading of its own, `PAGE 4`."
        ),
        level="note",
    ),
    "file-read": Rule(
        summary="A file a call names cannot be read",
        description=(
            "A document, a puppet or a font handed to a function by its path -- "
            "`scenet.compile`, `load_puppet`, `scenet build` -- is not there, or the system "
            "refuses to read it. The error is a `FileReadError`, an `OSError` too, and says "
            "what the system said. A file a document names beside it is that document's "
            "fault, and has a rule of its own: `font-file`, `image-file`, `puppet-file`."
        ),
        help="Check the path, and that the file can be read.",
    ),
    "core-document": Rule(
        summary="A Panel Core or a Page Core does not read back",
        description=(
            "`PanelCore.from_json` and `PageCore.from_json` read what `to_json` wrote, and "
            "nothing else: text that is not JSON, or JSON that is not a Core of that kind, "
            "or one of a format version this release cannot read, is refused, naming each "
            "field at fault. The error is a `CoreSyntaxError`."
        ),
        help=(
            "Hand it a Core as `to_json` writes it. A Core written by a later release may "
            "need that release to read it."
        ),
    ),
    "render-input": Rule(
        summary="A renderer was not handed what the drawing needs",
        description=(
            "The Core is fine; the call is not. A Core lettered in a font that is not one "
            "Scenet ships was rendered without that font's bytes in `resources=`, or with "
            "another file's bytes under its digest; a picture embedded or printed without "
            "its bytes in `resources=`, or with another file's under its digest; a page "
            "placing a panel that was not given; nothing to draw; panels read in two "
            "directions laid side by side; or a picture the print PDF cannot carry. The "
            "error is a `RenderError`."
        ),
        help=(
            "Hand the renderer what the compile handed back, `Book.resources` as "
            "`resources=`, and every panel a page places."
        ),
    ),
    "host-limits": Rule(
        summary="A host asked for limits that are none",
        description=(
            "A `Limits` may only tighten the language's own limits, so that a document one "
            "host builds every other host builds too. One not above zero, or past the "
            "language's, is refused. The error is a `LimitsError`."
        ),
        help="Ask for a limit above zero and at most the language's, which the message gives.",
    ),
    "server-options": Rule(
        summary="A server was started with options its transport cannot honour",
        description=(
            "`--root` and `--output` give a client the server's own disk, which only a "
            "server on stdio, launched by the one client it serves, can safely do. Over "
            "Streamable HTTP, whose clients share no disk with the server and whom nothing "
            "authenticates, `serve` refuses them. The error is a `ScenetError`."
        ),
        help="Start the server on stdio to give it a root or an output directory, or omit them.",
    ),
    "internal": Rule(
        summary="The compiler failed in a way it does not have a rule for",
        description=(
            "A Scenet error reached the checker without a more specific rule. Worth "
            "reporting: either the document found something genuinely new, or a rule "
            "is missing from the catalogue."
        ),
        help="Please open an issue with the document that produced it.",
    ),
}

#: Every rule Scenet can report, keyed by its bare identifier.
#:
#: These identifiers are **stable across releases**. A `ruleId` that changes silently
#: closes every alert that referenced the old one and opens a duplicate under the new
#: one, so renaming one is a breaking change even though nothing stops compiling.
RULES: Mapping[str, Rule] = MappingProxyType(_RULES)

_COMPILE_NOTES: dict[CompileNoteRule, Rule] = {
    "camera-retreated": Rule(
        summary="The camera stepped back so the cast would fit in the frame",
        description=(
            "A shot type is a crop landmark and a headroom, in head-heights, so a close-up "
            "of one person is a fixed scale. Two people side by side at that scale can be "
            "wider than the panel. So can one figure at a shot that crops it at its feet "
            "-- a person pointing in a narrow panel, a dog -- which a close-up would let "
            "run off the edges. And figures on one ground line have their feet level, so "
            "a short one beside a tall one, or somebody seated beside somebody standing, can "
            "drop below the frame at a shot composed on the tall head, or lose its feet at a "
            "long or full shot. Everyone shorter than the tallest is shown at least down to "
            "the line of the next closer shot: at a medium shot, to the chest. Rather than "
            "crop somebody out, the camera retreats -- keeps the shot's headroom, at a smaller "
            "scale -- and the note says by how much, as a share of the framing that was "
            "asked for, and what it retreated for."
        ),
        help=(
            "If it retreated for the width, widen the panel or stage fewer people in it. "
            "If for a shared ground line, a wider panel changes nothing: ask for a looser "
            "shot, or drop `ground_shared_with` so that each figure is framed alone. Or "
            "accept it, if a slightly looser shot is fine."
        ),
        level="note",
    ),
    "curved-tail": Rule(
        summary="A balloon's tail bends around a face",
        description=(
            "A tail runs from its balloon to the speaker's mouth, or to the frame for a voice "
            "from off panel. When a straight one would cross somebody's face, it bends around "
            "it instead. Nothing is wrong, but a bent tail is usually a sign that the balloon "
            "sits far from its speaker, or that the panel is crowded."
        ),
        help=(
            "Let the balloon sit on its speaker's side -- drop its `prefer`, or ask for the "
            "zone nearer the speaker -- or give the panel more room."
        ),
        level="note",
    ),
    "cropped-mouth": Rule(
        summary="A speaking figure's mouth is cropped out of the panel by the picture's fit",
        description=(
            "`fit: cover` fills the panel with a supplied picture and crops what overhangs. "
            "When that crops the mouth of a figure who speaks, the balloon's tail cannot "
            "reach it, so it stops on the frame, aimed at where the mouth is."
        ),
        help="Write `fit: contain`, which shows the whole picture, or reshape the panel.",
        level="note",
    ),
    "cropped-marks": Rule(
        summary="A character's marks run off the panel at this framing",
        description=(
            "Emanata -- plewds, motion lines, a question mark -- are drawn outside the head, "
            "and the camera frames by the body: it makes no room for them, which is what "
            "keeps them from ever moving anybody. A tight shot can therefore crop them, and "
            "a mark that vanished without a word would be a surprise."
        ),
        help="Ask for a looser shot, or give the marks to somebody they fit around.",
        level="note",
    ),
    "cropped-feet": Rule(
        summary="A long or full shot cuts a figure at the feet",
        description=(
            "A shot is composed on the first of the cast, and a figure that shares no ground "
            "with them is framed alone, its head under the top of the panel. So one much "
            "taller than the first -- an adult written after a child or a dog -- runs off "
            "the bottom, at a `long_shot` or a `full_shot`, which are asked for to show the "
            "whole body. At a tighter shot the body is cut by what the shot is, and nothing "
            "is said."
        ),
        help=(
            "Write `ground_shared_with` between the figure and the first of the cast, under "
            "`staging:`, so that the camera keeps everybody's feet in; or ask for a tighter "
            "shot, such as `medium_full_shot`. Or keep it, if the cut is what you mean."
        ),
        level="note",
    ),
    "inset-covers-face": Rule(
        summary="An inset is drawn over a face",
        description=(
            "An inset is set into a corner of its panel and drawn over it. The panel's art "
            "is staged and framed as if the inset were not there -- only its lettering keeps "
            "clear -- so an inset can cover a face as easily as a patch of sky."
        ),
        help=(
            "Set the inset into another corner, make it smaller, or frame the panel so that "
            "nobody's face is in that corner."
        ),
        level="note",
    ),
    "slant-cuts-face": Rule(
        summary="A slanted gutter cuts across a face",
        description=(
            "A slanted tier leans the gutters between its panels. Each panel is staged and "
            "framed in its bounding box as usual and then cut to its outline, as a margin "
            "would cut it; the camera does not know the cut is there, so it can fall across "
            "a face."
        ),
        help=(
            "Lean the tier less, or frame the shot so the face is clear of the cut: a looser "
            "shot, or the face further from the slanted side."
        ),
        level="note",
    ),
    "crowded-lettering": Rule(
        summary="The lettering did not fit as it is normally set, so it is set more closely",
        description=(
            "Every balloon and caption is set in its best shape, with a clear margin, at the "
            "panel's type size. When there is no place in the panel for all of them so, the "
            "lettering gives way rather than the panel being refused, and in this order: a line "
            "is broken otherwise, the boxes are packed towards where reading starts, the margins "
            "come down, and last the type of the whole panel is set smaller, never under 15.75 "
            "units, 4.5 points in print. The first way in which it all fits, with no tail or burst "
            "drawn over other words, is taken, and the note names what was given up. When it all "
            "fits but no way, smaller type included, keeps every tail off the words, the note says "
            "that words are drawn over. A `lettering.size` you wrote is never changed. When "
            "nothing is enough, the panel is refused as `balloon-placement`."
        ),
        help=(
            "Use fewer words or a wider panel, or split the lines across two panels. Or keep it, "
            "if it reads well enough."
        ),
        level="note",
    ),
    "italic-stand-in": Rule(
        summary="No italic face is named, so the regular face stands in for it",
        description=(
            "Every caption but a `spoken` one is lettered in italic. `lettering.font` names "
            "the faces a document is lettered in; when it names a regular face and no "
            "italic, those captions are set in the regular face. It is the document's own "
            "face that stands in, not the shipped italic: a family mixing two typefaces "
            "would not be one family."
        ),
        help="Name the italic face beside the regular one, as `italic:` in `lettering.font`.",
        level="note",
    ),
    "bold-italic-stand-in": Rule(
        summary="No bold italic face is named, so another face stands in for it",
        description=(
            "A stressed word, written between underscores, is lettered in bold italic. When "
            "`lettering.font` names no bold italic face, stressed words are set in its italic "
            "face, or its regular one if it names no italic either -- so the stress is not "
            "seen."
        ),
        help="Name the bold italic face, as `bold_italic:` in `lettering.font`.",
        level="note",
    ),
}

#: Every note the compiler gives, keyed by its stable name: what it means and what to do.
#:
#: A compile note is not a finding of `scenet check`: the document is valid, and the
#: compiler decided something it did not literally ask for -- a camera that stepped back, a
#: tail that bends. `scenet build` prints it as a `note:` line, and
#: :attr:`CompileResult.notes <scenet.pipeline.CompileResult.notes>` gives it with its name.
#: The names are as stable as the rules' ids.
COMPILE_NOTES: Mapping[CompileNoteRule, Rule] = MappingProxyType(_COMPILE_NOTES)

#: pydantic error types that deserve their own rule, kept beside the frontends' shared
#: reading of an error (`frontends.common.rule_for_pydantic`).
_PYDANTIC_RULES = PYDANTIC_RULES


def rule_named(rule: str) -> Rule:
    """What a rule means, whether a check reports it or the compiler notes it.

    Args:
        rule: A rule's bare id: a key of :data:`RULES <scenet.diagnostics.RULES>` or of
            :data:`COMPILE_NOTES <scenet.diagnostics.COMPILE_NOTES>`.

    Returns:
        Its entry.

    Raises:
        KeyError: Neither holds it.
    """
    return RULES[rule] if rule in RULES else COMPILE_NOTES[cast("CompileNoteRule", rule)]


def reference_uri(entry: str) -> str:
    """The address of an entry of the reference, in the documentation of this version.

    The site keeps each release's documentation under its minor version, `/v0.18/`, so what an
    old report links to still speaks of the Scenet that wrote it. It never serves a release
    candidate's, and a source tree has none: those are sent to the latest release's.

    Args:
        entry: The page, from `reference/`, and the entry on it: `mcp.html#notes`.
    """
    released = _RELEASED.fullmatch(__version__)
    version = f"v{released[1]}/" if released else ""
    return f"{SITE}{version}reference/{entry}"


def help_uri(rule: str) -> str:
    """Where a rule or a compile note is explained: its entry in the diagnostics reference.

    The entry says why it happens and how to fix it, and shows a document that gives it
    beside the same document fixed. SARIF carries it as each rule's `helpUri`.

    Args:
        rule: A rule's bare id, as :data:`RULES <scenet.diagnostics.RULES>` keys it, or a
            compile note's name.

    Returns:
        The entry's address on the published site, in the documentation of the installed
        version. A release candidate has none there, and gives the latest release's.

    Example:
        >>> from scenet.diagnostics import help_uri
        >>> help_uri("unknown-key").endswith("/reference/diagnostics.html#unknown-key")
        True
    """
    return reference_uri(f"diagnostics.html#{rule}")


def _rule_for_pydantic(error: ErrorDetails) -> tuple[str, tuple[str | int, ...]]:
    """Decide which rule a pydantic error belongs to, and where it points.

    A `RuleViolationError` raised inside a validator survives in `ctx["error"]`, carrying the
    rule it broke and the path it knew about -- which is the only way a model-level
    validator can report anything more precise than "the document".

    A rule the catalogue does not have is reported as `internal`: passed through, it ended
    `to_sarif` in a `KeyError` when it looked the rule up.
    """
    rule, loc = rule_for_pydantic(error)
    return (rule if rule in RULES else "internal"), loc


def _from_validation_error(
    exc: ValidationError,
    text: str,
    source: Path | None,
    *,
    prefix: tuple[str | int, ...] = (),
    model: type[BaseModel] | None = None,
    inherited: Collection[str] = (),
) -> list[Diagnostic]:
    """Turn pydantic's error list into findings, one per error.

    `prefix` places the finding within the whole document: pydantic validates one panel
    and reports paths relative to it, but a panel inside a `panels:` sequence needs its
    own name in front of that, or every finding in a scene points at the top level. `model`
    is what the document was read as, which says an unknown key in the language's words, as
    `build` does, and is found at the key.
    """
    found: list[Diagnostic] = []
    for rule, loc, message, said in _faults_of(
        exc, model=model, within=prefix, inherited=inherited
    ):
        path = prefix + loc
        found.append(
            Diagnostic(
                rule=rule,
                message=message,
                path=path,
                source=source,
                region=locate(text, pointed_at(rule, path)) or DOCUMENT_START,
                **said,
            )
        )
    return found


def _faults_of(
    exc: ValidationError,
    *,
    model: type[BaseModel] | None = None,
    within: tuple[str | int, ...] = (),
    inherited: Collection[str] = (),
) -> list[tuple[str, tuple[str | int, ...], str, dict[str, Any]]]:
    """Each error pydantic found: its rule, where it points, what it says, and what it allows."""
    return [
        # pydantic prefixes messages from custom validators with "Value error, ", which
        # is noise in a language diagnostic.
        (
            *_rule_for_pydantic(error),
            str(error["msg"]).removeprefix("Value error, "),
            said_by(error),
        )
        for error in errors_of(exc, model=model, within=within, inherited=inherited)
    ]


def _nearest(text: str, path: tuple[str | int, ...]) -> Region:
    """Where the value at `path` is written, or else the nearest thing above it that is.

    An error's path can name a key the document leaves out -- a panel's `cast`, when the
    panel has none -- or a panel by the name a list form never writes.
    """
    for end in range(len(path), -1, -1):
        found = locate(text, path[:end])
        if found is not None:
            return found
    return DOCUMENT_START


def _read_mapping(text: str, source: Path | None) -> tuple[dict[str, Any] | None, list[Diagnostic]]:
    """Parse the document far enough to know it is a mapping.

    Everything here fails the same way -- one finding, and nothing further can be
    checked -- so it is separated from the validation that follows, where several
    findings come back at once.

    Args:
        text: The document source.
        source: Path it came from.

    Returns:
        The mapping and an empty list, or `None` and the single finding explaining why.
    """
    size = len(text.encode("utf-8", "surrogatepass"))
    if size > LIMITS.document_bytes:
        return None, [
            Diagnostic(
                rule=LIMIT_RULE,
                message=past("document_bytes", size, LIMITS.document_bytes),
                source=source,
                region=DOCUMENT_START,
            )
        ]
    try:
        data = load(text, as_json=is_json_file(source))
    except ProfileError as exc:
        # Located at exactly the text at fault: for a repeated key, the second, which is
        # the one to delete or rename; the message names the line of the first.
        return None, [
            Diagnostic(rule=exc.rule, message=exc.summary, source=source, region=_span(exc))
        ]
    except yaml.YAMLError as exc:
        written = carrier(text, as_json=is_json_file(source))
        return None, [
            Diagnostic(
                rule="syntax",
                message=f"invalid {written}: {describe(exc)}",
                source=source,
                region=syntax_error_region(exc),
            )
        ]

    if data is None:
        return None, [
            Diagnostic(
                rule="syntax",
                message="panel source is empty",
                source=source,
                region=DOCUMENT_START,
            )
        ]

    if not isinstance(data, dict):
        return None, [
            Diagnostic(
                rule="not-a-mapping",
                message=f"expected a mapping at the top level, found {kind_of(data)}",
                source=source,
                region=locate(text, ()) or DOCUMENT_START,
            )
        ]

    # Nothing past here reads an extension key, at any depth.
    return stripped(data), []


def _span(exc: ProfileError) -> Region:
    """The text a refusal of the YAML profile covers, as a finding's region."""
    return Region(
        start=Position(line=exc.line, column=exc.column),
        end=Position(line=exc.end_line, column=exc.end_column),
    )


def _asset_diagnostic(
    rule: str,
    exc: ScenetError,
    text: str,
    source: Path | None,
    path: tuple[str | int, ...],
) -> Diagnostic:
    """Build a `Diagnostic` from a caught asset-lookup error, at a specific path."""
    return Diagnostic(
        rule=rule,
        message=exc.detail,
        path=path,
        source=source,
        region=locate(text, path) or DOCUMENT_START,
    )


def _diagnose_setting(
    panel: PanelIR,
    text: str,
    source: Path | None,
    *,
    prefix: tuple[str | int, ...],
    base: Folder | None,
) -> list[Diagnostic]:
    """Read the picture a panel is drawn over, and report it when it cannot be read.

    Part of the cheap pass, as a font is: reading a header is not solving a panel. The
    message never names the panel, so a picture a scene's default names is one fault
    however many panels inherit it.
    """
    if panel.setting.image is None:
        return []
    try:
        load_image(panel.setting.image, base, loc=("setting", "image"))
    except ScenetError as exc:
        path = (*prefix, "setting", "image")
        return [
            Diagnostic(
                rule=IMAGE_RULE,
                message=exc.detail,
                path=path,
                source=source,
                region=locate(text, path) or DOCUMENT_START,
            )
        ]
    return []


def _diagnose_figures(
    panel: PanelIR,
    text: str,
    source: Path | None,
    *,
    prefix: tuple[str | int, ...],
    base: Folder | None,
) -> list[Diagnostic]:
    """Read the contract of the picture a cast of figures is drawn by, and hold it to the cast.

    Part of the cheap pass, as the picture is: reading a contract is not solving a panel.
    Nothing is reported when the picture itself cannot be read -- `image-file` already
    says so, and one fault is one finding.

    A fault inside the contract is reported in it when the document was checked as a
    file, since the file it is in is then one the author can open beside it; checked as
    text -- the playground, a model over MCP -- it is reported where the picture is named,
    the line the author can see, with the contract's own line in the message.
    """
    if not panel.figures():
        return []
    if panel.setting.image is None:
        return [_located(pictureless(panel), text, source, prefix=prefix)]
    try:
        image = load_image(panel.setting.image, base, loc=("setting", "image"))
    except ScenetError:
        return []
    try:
        loaded = load_contract(image, base, loc=("setting", "image"))
    except ScenetError as exc:
        return [_file_fault(exc, text, source, prefix=prefix, base=base)]
    return [
        _located(fault, text, source, prefix=prefix)
        for fault in undrawn(panel, loaded.contract, image.href)
    ]


def _file_fault(
    exc: ScenetError,
    text: str,
    source: Path | None,
    *,
    prefix: tuple[str | int, ...],
    base: Folder | None,
) -> Diagnostic:
    """A contract or a puppet file that cannot be read: in it, when checked as a file.

    Anything else -- a path that cannot be read, a file that is not there, a document
    checked as text -- is reported where the document names the file.
    """
    found = named_file_finding(exc, source=source, base=base)
    if found is not None:
        return found
    return _located(exc, text, source, prefix=prefix)


def _location(item: Diagnostic, uri: str) -> dict[str, Any]:
    """Where a SARIF result is: its file and region, and the panel it is in when it is in one."""
    location: dict[str, Any] = {
        "physicalLocation": {
            "artifactLocation": {"uri": uri},
            "region": _region_json(item.region or DOCUMENT_START),
        }
    }
    if item.panel is not None:
        location["logicalLocations"] = [
            {"name": item.panel, "fullyQualifiedName": f"panels.{item.panel}", "kind": "object"}
        ]
    return location


def named_file_finding(
    exc: ScenetError, *, source: Path | None, base: Folder | None
) -> Diagnostic | None:
    """A fault in a file the document names, as a finding in that file.

    Shared by `check` and `build`, so that a broken contract or puppet file is said the
    same way, with its line, by both. `None` when there is no such file to open: the
    document was checked as text, or the error is of another kind.
    """
    if isinstance(exc, NamedFileError) and source is not None and isinstance(base, Path):
        return exc.in_its_file(base)
    return None


def _located(
    exc: ScenetError, text: str, source: Path | None, *, prefix: tuple[str | int, ...]
) -> Diagnostic:
    """A finding for an error that knows where in the panel it is."""
    path = (*prefix, *exc.loc)
    return Diagnostic(
        rule=exc.rule,
        message=exc.detail,
        path=path,
        source=source,
        region=locate(text, path) or DOCUMENT_START,
    )


def _diagnose_cast(
    panel: PanelIR,
    text: str,
    source: Path | None,
    *,
    prefix: tuple[str | int, ...],
    library: PuppetLibrary | None,
    base: Folder | None,
) -> list[Diagnostic]:
    """Resolve every cast member against the puppet library, or the puppet file it names.

    The IR does not know the puppet library exists -- `CastMember.reference`, `.pose`
    and `.expression` are plain strings, and validating them is what tells `pointing`
    from `smirking`. This runs after `PanelIR.model_validate` succeeds, so it only sees
    a cast that is otherwise well-formed. A check is handed the library its document
    resolved once; called alone, it reads the shipped one itself.

    Every actor is checked, not just the first, mirroring `_diagnose_scene`'s reasoning:
    a panel with three bad references should report three findings. A puppet file is read
    once, however many members it draws, and a fault in it is one finding.
    """
    puppets = panel.puppets()
    if not puppets:
        return []
    library = library or default_library()

    found: list[Diagnostic] = []
    files: dict[str, PuppetSpec | None] = {}
    for actor_id, reference in puppets.items():
        member = panel.cast[actor_id]
        actor_path = (*prefix, "cast", actor_id)
        if is_puppet_file(reference):
            if reference not in files:
                try:
                    files[reference] = load_puppet_file(
                        reference, base, loc=("cast", actor_id, "reference")
                    )
                except ScenetError as exc:
                    files[reference] = None
                    found.append(_file_fault(exc, text, source, prefix=prefix, base=base))
            spec = files[reference]
            if spec is None:
                continue
        else:
            try:
                spec = library.get(reference)
            except UnknownPuppetError as exc:
                found.append(
                    _asset_diagnostic(
                        "unknown-puppet", exc, text, source, (*actor_path, "reference")
                    )
                )
                continue

        try:
            spec.pose_angles(member.pose)
        except UnknownPoseError as exc:
            found.append(
                _asset_diagnostic("unknown-pose", exc, text, source, (*actor_path, "pose"))
            )

        # Guarded exactly as `resolve` guards it: a puppet that declares no
        # expressions at all was never asked to have `neutral`, which is what
        # `CastMember.expression` defaults to.
        if spec.expressions:
            try:
                spec.expression_states(member.expression)
            except UnknownExpressionError as exc:
                found.append(
                    _asset_diagnostic(
                        "unknown-expression", exc, text, source, (*actor_path, "expression")
                    )
                )

    return found


def _folder(source: Path | None, base: Folder | None) -> Folder | None:
    """The folder declared files are read from: given, or the document's own."""
    if base is not None:
        return base
    return source.parent if source is not None else None


def _diagnose_script_letters(
    text: str,
    document: ScriptDocument,
    source: Path | None,
    lines: list[str],
    reduced: Mapping[str, "_Reduced"],
    *,
    base: Folder | None,
) -> list[Diagnostic]:
    """Each speech, caption and sound effect of a script with a letter its face cannot draw.

    Read before the cast is resolved, as `build` checks them, at the line of the cue. A
    panel whose fonts cannot be read is skipped: its `font-file` finding says why. So is
    one whose lettering a fault took away, which would read them against a face the
    author never chose.
    """
    found: list[Diagnostic] = []
    for name, panel in document.panels.items():
        written = document.lines[name]
        if name in reduced and reduced[name].took(("lettering",)):
            continue
        try:
            missing = _missing_glyphs(panel, base)
        except ScenetError:
            continue
        found += [
            Diagnostic(
                rule=MISSING_GLYPH_RULE,
                message=item.message,
                path=("panels", name, *item.path),
                source=source,
                region=whole_line(lines, written.events[int(item.path[1])]),
            )
            for item in _kept(
                reduced,
                name,
                [
                    # With the panel's own source: read back takes another's for a finding
                    # in another file, and leaves its place in the reduced panel.
                    Diagnostic(rule=MISSING_GLYPH_RULE, message=message, path=path, source=source)
                    for path, message in missing
                ],
            )
        ]
    return found


#: The font a check was given in place of the regular face, as `compile(font=)` takes it. Set
#: around one check, and read by the few places that read a face or compile.
_FONT: ContextVar[Font | None] = ContextVar("scenet_checked_font", default=None)


def _lettered(panel: PanelIR, base: Folder | None) -> Typeface:
    """The family a panel is lettered in, the font the check was given its regular face."""
    family = typeface_for(panel.lettering, base).typeface
    font = _FONT.get()
    return family if font is None else dataclasses.replace(family, regular=measured(font))


def _missing_glyphs(panel: PanelIR, base: Folder | None) -> list[tuple[tuple[str | int, ...], str]]:
    """Each text of a panel with a letter its face cannot draw: what `build` refuses.

    Called once every font the panel names has been read, so reading them again is the
    cache's answer, and cannot fail.
    """
    return missing_glyphs(panel.script, _lettered(panel, base))


def _diagnose_lettering(
    panel: PanelIR,
    text: str,
    source: Path | None,
    *,
    prefix: tuple[str | int, ...],
    base: Folder | None,
) -> list[Diagnostic]:
    """Read every font file a panel declares, and report the first that cannot be read.

    One that reads and then cannot draw a letter of the panel is reported too.

    Part of the cheap pass: opening a file is not solving a panel, and a missing font is
    the kind of fault `build` would otherwise report with no location at all.

    The finding points where the face was written -- at the face under `font:` in a
    mapping, at `font:` itself when one file was given for the whole family.
    """
    if panel.lettering.font is None:
        return []
    try:
        family = _lettered(panel, base)
        # A letter a face lacks is said first, as `build` says it: that pass comes after.
        if not missing_glyphs(panel.script, family):
            draw_lettering(
                panel.script, family, panel.lettering.font, given=_FONT.get() is not None
            )
    except ScenetError as exc:
        path = (*prefix, *(exc.loc or ("lettering", "font")))
        return [
            Diagnostic(
                rule=FONT_RULE,
                message=exc.detail,
                path=path,
                source=source,
                region=locate(text, path) or DOCUMENT_START,
            )
        ]
    return []


#: Dark Horse's house limits: "Captions and dialogue should be limited to approximately
#: 25 words per balloon, and about 50 words per panel, max."
WORDS_PER_BALLOON = 25
WORDS_PER_PANEL = 50


def word_count(text: str) -> int:
    """How many words a line letters.

    A word is anything between spaces that holds a letter or a digit, counted on the text
    as it is lettered: `--` and an ellipsis are punctuation, and the underscores marking
    emphasis are not lettered at all.

    Example:
        >>> from scenet.diagnostics import word_count
        >>> word_count("I _told_ you -- twice ...")
        4
    """
    return sum(1 for token in plain(text).split() if any(char.isalnum() for char in token))


def _over_the_word_limits(panel: PanelIR) -> list[tuple[tuple[str | int, ...], str]]:
    """Where a panel's lettering runs past Dark Horse's limits, and by how much.

    Returns:
        Each place, as a path within the panel, with what to say about it -- the panel as a
        whole first, then each balloon or caption over its own limit, in script order.
    """
    found: list[tuple[tuple[str | int, ...], str]] = []
    total = 0
    for index, event in enumerate(panel.script):
        if not isinstance(event, SayEvent | CaptionEvent):
            # A sound effect is part of the picture, not lettering to be read.
            continue
        count = word_count(event.text)
        total += count
        if count > WORDS_PER_BALLOON:
            what = "balloon" if isinstance(event, SayEvent) else "caption"
            found.append(
                (
                    ("script", index, event.verb, "text"),
                    f"this {what} holds {count} words; Dark Horse asks for about "
                    f"{WORDS_PER_BALLOON} a balloon or caption at most",
                )
            )
    if total > WORDS_PER_PANEL:
        found.insert(
            0,
            (
                ("script",),
                f"this panel's balloons and captions hold {total} words; Dark Horse asks "
                f"for about {WORDS_PER_PANEL} a panel at most",
            ),
        )
    return found


def _errors(found: list[Diagnostic]) -> list[Diagnostic]:
    """The findings that are errors: what stops a document compiling, or a check passing."""
    return [item for item in found if item.level == "error"]


#: How many times a panel is reduced and read again before its check gives up: enough for
#: every fault a document holds in practice, and a bound on a document that is nothing else.
_REDUCTIONS = 32

#: The rules of the checks across fields that read a picture's figures against the cast.
_FIGURE_RULES = frozenset({"conflicting-cast", "figure-staging"})

#: The keys of a cast member that make it a puppet or a figure.
_KINDS = frozenset({"reference", "figure"})


def _whole(rule: str, loc: tuple[str | int, ...]) -> tuple[str | int, ...]:
    """What a fault `normalise` found is about, where it points at one key of it.

    A camera over figures is reported at its first key, but every key of it is the same
    fault; a member naming a puppet and a figure is reported at `reference`, but which
    of the two it is, nobody can say, so nothing else about it is either.
    """
    if rule == "figure-staging" and loc[:1] == ("camera",):
        return ("camera",)
    if rule == "conflicting-cast" and len(loc) == 3 and loc[2] == "reference":
        return loc[:2]
    return loc


def _cut_whole(loc: tuple[str | int, ...]) -> tuple[str | int, ...]:
    """A place deleted, a script entry's by its index alone when the whole entry was.

    An entry once read holds its verb as a key beside the others, so a path that ends at the
    verb, `("script", 0, "say")`, names all of it. What stands in for it is of another verb,
    and must be found under the place deleted.
    """
    return loc[:2] if loc[:1] == ("script",) and len(loc) == 3 else loc


def _in_place_of_written(entry: object) -> dict[str, Any]:
    """What stands where a script entry was deleted, as a document writes one.

    So the entries after it keep the index the author gave them, in every message that says
    one. A caption, which needs nobody cast; and never lettered, for a panel with a fault is
    not compiled, nor its words counted. Nothing said of it is reported: it is at a place
    deleted.
    """
    del entry  # one `normalise` refused: it says nothing of the entries beside it
    return {"caption": {"text": "x"}}


def _in_place_of_read(entry: object) -> dict[str, Any]:
    """The same, as `normalise` writes one: for a caption, of its kind and its speaker.

    A run of one speaker's captions closes its quotation on the last alone, so the caption
    before it is lettered by them.
    """
    said: dict[str, Any] = entry if isinstance(entry, dict) else {}  # pyright: ignore[reportUnknownVariableType] -- parsed YAML
    kept = ("kind", "by") if said.get("verb") == "caption" else ()
    return {"verb": "caption", "text": "x", **{key: said[key] for key in kept if key in said}}


class _Reduced:
    """A panel checked stage by stage, each fault reported and then deleted from a copy.

    So one run reports every fault: a fault stops its own stage, never a later one,
    which checks what is left. A path into what is left is read back to the panel as
    written, for deleting a list's item moves the items after it -- but for a script's
    entries, which messages count: one deleted has a stand-in left in its place. What a
    later stage would say of a place a fault was deleted from is not said: it would be the
    deletion's doing.
    """

    def __init__(
        self,
        prefix: tuple[str | int, ...],
        text: str,
        source: Path | None,
        inherited: Collection[str] = (),
        staged: Sequence[int] | None = None,
    ) -> None:
        self.prefix = prefix
        # Where each relation of the panel's staging was written, if some were dropped with
        # somebody the panel leaves out.
        self.staged = staged
        self.inherited = inherited
        self.text = text
        self.source = source
        self.found: list[Diagnostic] = []
        self.removed: list[tuple[str | int, ...]] = []
        self._written: dict[str, Any] = {}
        self._rounds: list[Pruned] = []
        self._stood_in: set[str] = set()

    def back(self, path: tuple[str | int, ...]) -> tuple[str | int, ...]:
        """A path into the reduced panel, as the panel is written."""
        for round_ in reversed(self._rounds):
            path = round_.where(path)
        return as_staged(path, self.staged)

    def took(self, path: tuple[str | int, ...]) -> bool:
        """Whether anything at or under `path` was deleted."""
        return any(removed[: len(path)] == path for removed in self.removed)

    def _cut(
        self,
        document: dict[str, Any],
        locs: list[tuple[str | int, ...]],
        stand_in: Callable[[object], dict[str, Any]] | None = None,
    ) -> Pruned | None:
        """Delete what the faults name, or `None` when one names the panel as a whole."""
        cut = pruned(document, locs, stand_in=stand_in)
        if () in cut.removed:
            return None
        self.removed += [_cut_whole(self.back(loc)) for loc in cut.removed]
        self._rounds.append(cut)
        return cut

    def _stand_in(self, document: dict[str, Any]) -> dict[str, Any]:
        """The document with a stand-in for each cast member deleted whole, where it can.

        A line naming a deleted member is the deletion's doing, but the line goes on: a
        sentence that also names somebody nobody casts must still say so, and a check
        stops at the first name it does not know. So the member's name stays known, as a
        copy of a puppet the panel keeps -- whatever is said of the copy is under a place
        deleted, and not said. Once a name: deleted again, it was the name that was wrong.
        Not beside figures, which a puppet would make a mixed cast.
        """
        cast = document.get("cast")
        if not isinstance(cast, dict) or not cast:
            return document
        members = list(cast.values())  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType] -- parsed YAML
        first = members[0]
        if not all(
            isinstance(member, dict) and member.get("figure") is None for member in members
        ) or not isinstance(first, dict):
            return document
        reference = first.get("reference")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType] -- parsed YAML
        if not isinstance(reference, str):
            return document
        names = sorted(
            {
                name
                for removed in self.removed
                if len(removed) == 2
                and removed[0] == "cast"
                and (name := str(removed[1])) not in cast
                and name not in self._stood_in
                and IDENTIFIERS.problem(name) is None
            }
        )
        if not names:
            return document
        self._stood_in.update(names)
        return {**document, "cast": {**cast, **{name: {"reference": reference} for name in names}}}

    def _deleted(self, rule: str, loc: tuple[str | int, ...]) -> bool:
        """Whether a finding at `loc`, as written, is about something the reduction deleted.

        At or under a deleted place, or above one; or a member deleted whole, named again,
        or any name once the whole cast was: there is nobody to know it against. But a
        script too long is so as written, for one of its entries deleted still counts.
        """
        counted = rule == LIMIT_RULE and loc == ("script",)
        return any(
            loc[: len(removed)] == removed or (removed[: len(loc)] == loc and not counted)
            for removed in self.removed
        ) or (rule == "unknown-actor" and (("cast",) in self.removed or self._names_one_gone(loc)))

    def _report(
        self, rule: str, message: str, loc: tuple[str | int, ...], *, at: bool = False
    ) -> None:
        written = self.back(loc)
        if self._deleted(rule, written):
            return
        finding = self._finding(rule, message, written, at=at)
        if finding is not None:
            self.found.append(finding)

    def _finding(
        self,
        rule: str,
        message: str,
        loc: tuple[str | int, ...],
        *,
        at: bool,
        said: dict[str, Any] | None = None,
    ) -> Diagnostic | None:
        """The finding for a fault at `loc`, as written; `at`: one validation found.

        Located in the document, at the key for an unknown one; `None` for one already said.
        `said` is what it allows and suggests.
        """
        del at  # a YAML finding's path says where it is
        path = (*self.prefix, *loc)
        return Diagnostic(
            rule=rule,
            message=message,
            path=path,
            source=self.source,
            region=locate(self.text, pointed_at(rule, path)) or DOCUMENT_START,
            **(said or {}),
        )

    def _unusable(self, data: dict[str, Any]) -> list[Diagnostic]:
        """Why `normalise` failed, if a cast key is no actor id: the keys say it better."""
        cast = data.get("cast")
        return _unusable_keys(
            cast if isinstance(cast, dict) else {}, (*self.prefix, "cast"), self.text, self.source
        )

    def _first_validation(self, exc: ValidationError) -> list[Diagnostic]:
        """What the first validation refuses, each fault its own finding, as written.

        Reported as a panel `normalise` took nothing from always was: then read back, but
        for a cast key `normalise`'s failure already had checked.
        """
        said = {(item.rule, item.path) for item in self.found}
        return [
            item
            for item in self.read_back(
                _from_validation_error(
                    exc,
                    self.text,
                    self.source,
                    prefix=self.prefix,
                    model=PanelIR,
                    inherited=self.inherited,
                )
            )
            if (item.rule, item.path) not in said
        ]

    def count_the_cast(self) -> None:
        """Say a cast past its limit, as many as are written, once the panel is reduced.

        Validation counts who is left, and one deleted may have been the one too many; what it
        says of a cast somebody was deleted from is not said, for it would count wrong.
        """
        cast = self._written.get("cast")
        count = len(cast) if isinstance(cast, dict) else 0  # pyright: ignore[reportUnknownArgumentType] -- parsed YAML
        if count <= LIMITS.actors_per_panel or any(
            item.rule == LIMIT_RULE and item.path[-1:] == ("cast",) for item in self.found
        ):
            return
        message = past("actors_per_panel", count, LIMITS.actors_per_panel)
        finding = self._finding(LIMIT_RULE, message, ("cast",), at=True)
        if finding is not None:
            self.found.append(finding)

    def normalised(self, data: dict[str, Any]) -> dict[str, Any] | None:
        """The panel in the IR's shape, each fault normalising finds reported and deleted.

        `None` when one cannot be deleted, or there are more than `_REDUCTIONS`.
        """
        self._written = self._as_written(data)
        for _ in range(_REDUCTIONS):
            try:
                return normalise(data)
            except ScenetError as exc:
                if not self.found:
                    # An actor id with a space in it breaks the staging sentence that names
                    # it, which is all `normalise` can say: the cast's keys say why.
                    self.found += self._unusable(data)
                self._report(exc.rule, exc.detail, exc.loc)
                cut = (
                    self._cut(data, [_whole(exc.rule, exc.loc)], _in_place_of_written)
                    if exc.loc
                    else None
                )
                if cut is None:
                    return None
                data = self._stand_in(cut.document)
        return None

    def validated(self, normalised: dict[str, Any]) -> PanelIR | None:
        """The panel validated, each fault of the first validation reported and deleted.

        A later validation only deletes what it refuses: a fault there was caused by a
        deletion, or hidden behind one the first reported, and is not the author's to read
        twice. The checks across the panel's fields wait for valid fields, then report
        every fault they find, each deleted in turn. `None` when what is left cannot be
        checked further.
        """
        try:
            panel = PanelIR.model_validate(normalised, context=CROSS_FIELD_LATER)
        except ValidationError as exc:
            self.found += self._first_validation(exc)
            reduced = self._reduced(
                normalised, [rule_for_pydantic(error)[1] for error in errors_of(exc)], later=True
            )
            if reduced is None:
                return None
            panel, normalised = reduced
        except ScenetError as exc:
            finding = self._finding(exc.rule, exc.detail, (), at=False)
            if finding is not None:
                self.found.append(finding)
            return None
        every = cross_field_faults(panel)
        if not every:
            return panel
        # A name cut for a fault of its own is somebody, as written; and who is a puppet
        # and who a figure is not as written once a member, or what makes it one, was cut.
        figures_unjudged = any(
            removed[:1] == ("cast",) and (len(removed) <= 2 or removed[2] in _KINDS)
            for removed in self.removed
        )
        for fault in cross_field_faults(panel, cut=self.cut_names()):
            if not (figures_unjudged and fault.rule in _FIGURE_RULES):
                self._report(fault.rule, fault.detail, fault.loc, at=True)
        # Every fault deleted at once, those of the names cut too: then the panel is valid.
        reduced = self._reduced(normalised, [fault.loc for fault in every], later=False)
        return None if reduced is None else reduced[0]

    def _reduced(
        self, normalised: dict[str, Any], locs: list[tuple[str | int, ...]], *, later: bool
    ) -> tuple[PanelIR, dict[str, Any]] | None:
        """The panel once what `locs` name is deleted, and what validation then refuses.

        Silently: the faults at `locs` are reported already. All but a script too long, which
        validation says only once each entry is right. With `later`, the checks across
        the panel's fields wait, as they do for its first validation.
        """
        for _ in range(_REDUCTIONS):
            cut = self._cut(normalised, locs, _in_place_of_read)
            if cut is None:
                return None
            normalised = self._stand_in(cut.document)
            try:
                panel = PanelIR.model_validate(
                    normalised, context=CROSS_FIELD_LATER if later else None
                )
            except ValidationError as exc:
                locs = [rule_for_pydantic(error)[1] for error in errors_of(exc)]
                if ("script",) in locs:
                    self.found += [
                        item
                        for item in self._first_validation(exc)
                        if item.rule == LIMIT_RULE and item.path[-1:] == ("script",)
                    ]
            except ScenetError:
                return None
            else:
                return panel, normalised
        return None

    def cut_names(self) -> frozenset[str]:
        """The names the reduction cut, each somebody as written, though no longer cast.

        A member deleted whole, and somebody heard from off panel in a line deleted -- the
        line's `off_panel` the mistake, or something else in it: either way, a figure may
        look at them. Not who speaks in any other line deleted, who is somebody only if the
        cast says so. The whole cast deleted, no name is judged at all (`_deleted`).
        """
        names: set[str] = set()
        for removed in self.removed:
            if len(removed) == 2 and removed[0] == "cast":
                names.add(str(removed[1]))
            elif removed[:1] == ("script",) and len(removed) >= 2:
                names.update(self._heard(removed[:2]))
        return frozenset(names)

    def _as_written(self, data: dict[str, Any]) -> dict[str, Any]:
        """The panel with each staging relation at the index it was written at."""
        staging = data.get("staging")
        if not self.staged or not isinstance(staging, list):
            return data
        relations: list[object] = [None] * (max(self.staged) + 1)
        for index, relation in zip(self.staged, staging, strict=True):  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType] -- parsed YAML
            relations[index] = relation
        return {**data, "staging": relations}

    def _heard(self, at: tuple[str | int, ...]) -> set[str]:
        """Who speaks from off panel in the line at `at`, as written."""
        written = value_at(self._written, at)
        line = None if written is None else written[0]
        if not isinstance(line, dict):
            return set()
        return {
            name
            for body in line.values()  # pyright: ignore[reportUnknownVariableType] -- parsed YAML
            if isinstance(body, dict)
            and body.get("off_panel", False) is not False  # pyright: ignore[reportUnknownMemberType] -- parsed YAML
            and isinstance(name := body.get("by"), str)  # pyright: ignore[reportUnknownMemberType] -- parsed YAML
        }

    def _names_one_gone(self, loc: tuple[str | int, ...]) -> bool:
        """Whether what is written at `loc` names a cast member the reduction deleted.

        Not one with a stand-in, whose name stays known: a finding there is about another.
        """
        gone = {
            str(removed[1])
            for removed in self.removed
            if len(removed) == 2 and removed[0] == "cast"
        } - self._stood_in
        written = value_at(self._written, loc)
        return (
            written is not None
            and isinstance(written[0], str)
            and bool(gone & set(written[0].split()))
        )

    def read_back(self, found: list[Diagnostic]) -> list[Diagnostic]:
        """Later findings, each at its place as written, but for any where a fault was deleted."""
        if not self._rounds and self.staged is None:
            return found
        kept: list[Diagnostic] = []
        for item in found:
            if item.source != self.source:
                # A finding in another file -- an artwork contract -- has a path inside that
                # file, not under the panel: nothing to read back.
                kept.append(item)
                continue
            loc = self.back(item.path[len(self.prefix) :])
            if self._deleted(item.rule, loc):
                continue
            path = (*self.prefix, *loc)
            kept.append(
                item
                if path == item.path
                else dataclasses.replace(
                    item,
                    path=path,
                    region=locate(self.text, pointed_at(item.rule, path)) or DOCUMENT_START,
                )
            )
        return kept


def _diagnose_panel(
    data: dict[str, Any],
    text: str,
    source: Path | None,
    *,
    prefix: tuple[str | int, ...],
    library: PuppetLibrary | None = None,
    deep: bool = False,
    base: Folder | None = None,
    beneath: dict[str, Any] | None = None,
    inherited: Collection[str] = (),
) -> list[Diagnostic]:
    """Validate one panel mapping and report everything that is wrong with it, in one run.

    Stage by stage: what `normalise` refuses, then what validation refuses, then
    the names -- puppets, poses, places, figures, the letters a face has. A fault stops
    its own stage and no later one: it is reported, deleted from a copy of the panel, and
    what is left goes on (`_Reduced`). Only validation's first answer is reported; what it
    refuses once a fault is deleted is deleted too, unsaid, for the deletion caused it or the
    first answer already said it. A later finding about a deleted place, or about a member
    deleted whole, is not reported, and the figures and the letters are not checked once
    the setting or the lettering they are read against was cut. Word limits and `--deep`
    still wait for a panel with no error.

    Args:
        data: The panel, in surface form.
        text: The whole document, for locating positions.
        source: Path it came from.
        prefix: Path to this panel within the document, so a finding inside a sequence
            points at the panel it is in rather than at the top level.
        library: Puppet library to resolve cast references against: the one the whole
            document resolved. Left out, the shipped one, read for this panel alone.
        deep: Also run the full compiler once the cheap checks come back clean, to
            reach `layout` and `balloon-placement` -- rules the cheap pass cannot
            produce because they only surface once the solver runs.
        base: The document's folder, which declared font files are read from.
        beneath: The same panel with no removal written, for `settle`.
        inherited: The keys it takes from what its scene writes beside `panels:`.

    Returns:
        Findings, unsorted.
    """
    merged = data
    data, dropped = settle(merged, beneath=beneath)
    notes = [
        Diagnostic(
            rule="dropped-relation",
            message=(
                f"'{echo(relation_text(item.relation))}' does not apply in this panel, which "
                f"leaves {echo(item.actor)} out of it"
            ),
            path=(*prefix, "staging", item.index),
            source=source,
            region=locate(text, (*prefix, "staging", item.index)) or DOCUMENT_START,
        )
        for item in dropped
    ]
    reduced = _Reduced(prefix, text, source, inherited, staged_at(merged, dropped))
    normalised = reduced.normalised(data)
    panel = reduced.validated(normalised) if normalised is not None else None
    reduced.count_the_cast()
    if panel is None:
        return reduced.found

    found = notes + reduced.found
    named = _diagnose_cast(panel, text, source, prefix=prefix, library=library, base=base)
    lettering = _diagnose_lettering(panel, text, source, prefix=prefix, base=base)
    named += lettering
    if not lettering and not reduced.took(("lettering",)):
        # Before the cast is resolved, as `build` checks them: a wrong cast does not hide
        # letters no face draws. Not when the reduction took the lettering away, which
        # would read them against a face the author never chose.
        named += [
            Diagnostic(
                rule=MISSING_GLYPH_RULE,
                message=message,
                path=prefix + path,
                source=source,
                region=locate(text, prefix + path) or DOCUMENT_START,
            )
            for path, message in _missing_glyphs(panel, base)
        ]
    named += _diagnose_setting(panel, text, source, prefix=prefix, base=base)
    if not reduced.took(("setting",)):
        # A picture deleted leaves its figures with nothing to be drawn by: not a fault
        # the author made.
        named += _diagnose_figures(panel, text, source, prefix=prefix, base=base)
    found += reduced.read_back(named)
    if _errors(found):
        # A cast that does not resolve is not a document `--deep` can usefully
        # compile -- it would fail on the same reference with a worse location.
        return found

    found += [
        Diagnostic(
            rule="word-limit",
            message=message,
            path=prefix + path,
            source=source,
            region=locate(text, prefix + path) or DOCUMENT_START,
        )
        for path, message in _over_the_word_limits(panel)
    ]
    if _errors(found):
        # The compile would refuse the same letters, and say it again.
        return found

    if deep:
        try:
            compile_ir(panel, library=library, font=_FONT.get(), base=base)
        except ScenetError as exc:
            path = (*prefix, *exc.loc)
            found.append(
                Diagnostic(
                    rule=exc.rule,
                    message=exc.detail,
                    path=path,
                    source=source,
                    region=_nearest(text, path),
                )
            )

    return found


def _unusable_keys(
    mapping: dict[Any, Any], path: tuple[str | int, ...], text: str, source: Path | None
) -> list[Diagnostic]:
    """One `invalid-identifier` finding at each key of `mapping` that is not an identifier."""
    found: list[Diagnostic] = []
    for name in mapping:
        problem = IDENTIFIERS.problem(str(name))
        if problem is not None:
            at = (*path, str(name), KEY)
            found.append(
                Diagnostic(
                    rule="invalid-identifier",
                    message=problem,
                    path=at,
                    source=source,
                    region=locate(text, at) or DOCUMENT_START,
                )
            )
    return found


def _not_defaults(data: dict[str, Any], text: str, source: Path | None) -> list[Diagnostic]:
    """A description or a script beside `panels:`, each as one finding where it is written.

    A description says what one picture shows, and a script what one panel says, so neither
    is a default: the panels are checked without them, as `build` refuses them before
    reading the panels.
    """
    return [
        Diagnostic(
            rule="unknown-key",
            message=why,
            path=(key,),
            source=source,
            region=locate(text, pointed_at("unknown-key", (key,))) or DOCUMENT_START,
        )
        for key, why in NOT_DEFAULTS.items()
        if key in data
    ]


def _broken(fault: RuleViolationError, text: str, source: Path | None) -> Diagnostic:
    """A rule the frontend found broken, at the path it names: a finding where it is."""
    return Diagnostic(
        rule=fault.rule,
        message=str(fault),
        path=fault.loc,
        source=source,
        region=locate(text, fault.loc) or DOCUMENT_START,
    )


def _diagnose_head(
    head: dict[str, Any], text: str, source: Path | None, *, shape: Kind
) -> list[Diagnostic]:
    """The document's own keys, each fault where it is written, as the frontend reads them.

    A document of a later language never gets here: that is its one finding.
    """
    try:
        DocumentHead.model_validate(head)
    except ValidationError as exc:
        return _from_validation_error(exc, text, source, model=DocumentHead)
    fault = kind_fault(head, shape)
    return [] if fault is None else [_broken(fault, text, source)]


def _at_the_panels_masses(
    item: Diagnostic,
    panels: dict[str, Any],
    name: str,
    text: str,
    source: Path | None,
) -> Diagnostic | None:
    """A place the scene wrote and masses a panel adds beneath it, found at those masses.

    The panel that wrote the masses made the conflict, so it is found there, not at the
    default. A panel over it writes none of its own: it is found at the masses it was
    handed from, which is the finding the panel it is over already has.
    """
    if (
        item.rule != "conflicting-setting"
        or item.path != ("panels", name, "setting", "place")
        or item.source != source
    ):
        return None
    seen: set[str] = set()
    current: object = name
    while isinstance(current, str) and current not in seen and current in panels:
        seen.add(current)
        own = panels[current]
        setting = own.get("setting") if isinstance(own, dict) else None
        if isinstance(setting, dict):
            if "place" in setting:
                return None
            if "masses" in setting:
                path = ("panels", current, "setting", "masses")
                return dataclasses.replace(
                    item,
                    path=path,
                    panel=current,
                    source=source,
                    region=locate(text, path) or DOCUMENT_START,
                )
        current = own.get("over") if isinstance(own, dict) else None
    return None


def _at_the_relation_written(
    item: Diagnostic,
    panels: dict[str, Any],
    name: str,
    text: str,
    source: Path | None,
) -> Diagnostic | None:
    """A dropped relation, with the region of the line that writes it.

    The panel keeps the path, but the relation is written by the nearest panel up its
    `over` chain that has a `staging` of its own; none does, and it is a default the
    caller finds.
    """
    if item.rule != "dropped-relation" or item.source != source or not item.path:
        return None
    index = item.path[-1]
    seen: set[str] = set()
    current: object = name
    while isinstance(current, str) and current not in seen and current in panels:
        seen.add(current)
        own = panels[current]
        if not isinstance(own, dict):
            return None
        if isinstance(own.get("staging"), list):
            where = locate(text, ("panels", current, "staging", index))
            return dataclasses.replace(item, region=where) if where else None
        current = own.get("over")
    return None


def _diagnose_scene(
    data: dict[str, Any],
    text: str,
    source: Path | None,
    *,
    library: PuppetLibrary | None,
    deep: bool,
    whole: bool,
    base: Folder | None = None,
) -> list[Diagnostic]:
    """Validate a `panels:` sequence, one panel at a time.

    Mirrors `parse_scene`: anything alongside `panels` is a default every panel inherits,
    and `over:` chains are resolved before validation. Every panel is checked rather than
    stopping at the first bad one -- a scene with three broken panels should report three
    findings, not one and two more runs.

    A paged scene is compiled whole by the deep pass, which reads the document as written.
    `whole` is whether nothing found before this keeps it from compiling: else the compile would
    stop there, and say it again.
    """
    panels = data["panels"]

    # `build` validates the page layout before it reads a single panel, so a layout that
    # is malformed is a fault whatever is wrong with `panels:`. Every early return below
    # carries it, or a document that `check` calls fixed would still stop `build`.
    def layout_shape() -> list[Diagnostic]:
        return _diagnose_layout(data, text, source, panels=None)[0]

    if not isinstance(panels, dict):
        return [
            Diagnostic(
                rule="invalid-field",
                message=PANELS_SHAPE,
                path=("panels",),
                source=source,
                region=locate(text, ("panels",)) or DOCUMENT_START,
            ),
            *layout_shape(),
        ]

    if len(panels) > LIMITS.panels_per_document:
        # One finding, before any panel is read: checking each of a million is the cost the
        # limit is there to stop.
        return [
            Diagnostic(
                rule=LIMIT_RULE,
                message=past("panels_per_document", len(panels), LIMITS.panels_per_document),
                path=("panels",),
                source=source,
                region=locate(text, ("panels",)) or DOCUMENT_START,
            ),
            *layout_shape(),
        ]
    found: list[Diagnostic] = []
    for name, document in panels.items():
        if not isinstance(document, dict):
            found.append(
                Diagnostic(
                    rule="invalid-field",
                    message=f"panel '{echo(str(name))}' must be a mapping",
                    path=("panels", name),
                    source=source,
                    region=locate(text, ("panels", name)) or DOCUMENT_START,
                )
            )
    # A panel that is not a mapping cannot be composed, but the others are still each
    # checked for what `build` refuses before composing: a name, a direction, a document key.
    unreadable = bool(found)
    readable = {name: document for name, document in panels.items() if isinstance(document, dict)}

    # A panel's name is an identifier: it is part of the name of every file the panel is
    # written to, and what a page or an `over:` names it by. Each panel is checked all the
    # same, so a fault inside one with a bad name is found in the same run.
    found.extend(_unusable_keys(panels, ("panels",), text, source))

    # A panel's own direction is one finding where it is written, and the panel is then
    # checked as the document's, so a fault elsewhere in it is still found.
    own = [name for name, document in readable.items() if DIRECTION_KEY in document]
    found.extend(
        Diagnostic(
            rule="panel-direction",
            message=own_direction("beside `panels:`"),
            path=("panels", name, DIRECTION_KEY),
            source=source,
            region=locate(text, ("panels", name, DIRECTION_KEY)) or DOCUMENT_START,
        )
        for name in own
    )
    # So is one of the document's own keys, its language and the rest: each one finding,
    # and the panel checked without it.
    found.extend(
        Diagnostic(
            rule="unknown-key",
            message=own_document_key(key, "at the top of the document"),
            path=("panels", name, key),
            source=source,
            region=locate(text, pointed_at("unknown-key", ("panels", name, key))) or DOCUMENT_START,
        )
        for name, document in readable.items()
        for key in DOCUMENT_KEYS
        if key in document
    )
    # A description or a script beside `panels:` is refused before composing, too.
    found.extend(_not_defaults(data, text, source))
    if unreadable:
        return [*found, *layout_shape()]
    taken = (DIRECTION_KEY, *DOCUMENT_KEYS)
    panels = {
        name: {key: value for key, value in document.items() if key not in taken}
        for name, document in panels.items()
    }

    try:
        composed = resolve_overrides(panels)
    except CompositionError as exc:
        path = exc.loc or ("panels",)
        return [
            *found,
            Diagnostic(
                rule="composition",
                message=exc.detail,
                path=path,
                source=source,
                region=locate(text, path) or DOCUMENT_START,
            ),
            *layout_shape(),
        ]

    layout_found, layout = _diagnose_layout(data, text, source, panels=list(composed))
    found.extend(layout_found)
    # A panel on a page is compiled at its frame's size, not its own, so the deep pass
    # for a paged scene compiles the whole book once at the end instead of each panel
    # at a size it will never be drawn at.
    paged = layout is not None and bool(layout.pages)

    # `page:` and `pages:` lay the panels out; they are not defaults every panel inherits.
    defaults = {
        key: value
        for key, value in data.items()
        if key != "panels" and key not in NOT_DEFAULTS and key not in LAYOUT_KEYS
    }
    standing = resolve_beneath(panels)
    entries = _scene_entries(
        composed,
        panels,
        defaults,
        standing,
        text,
        source=source,
        library=library,
        deep=deep and not paged,
        base=base,
    )
    # Looked for in a set: a finding in every panel, compared with each before it, would make
    # the check quadratic.
    said = set(found)
    for item in _once_at_the_default(entries):
        if item not in said:
            said.add(item)
            found.append(item)
    found.extend(_unread_defaults(defaults, found, text, source))

    if deep and paged and whole and not _errors(found):
        try:
            compile_text(
                text, syntax="yaml", source=source, base=base, library=library, font=_FONT.get()
            )
        except ScenetError as exc:
            # The panel the error names, and the place in it: compiled as a whole document,
            # every error raised compiling one of its panels says which.
            path = exc.loc or ("pages",)
            fault = Diagnostic(
                rule=exc.rule,
                message=exc.detail,
                path=path,
                source=source,
                region=_nearest(text, path),
            )
            found.append(_met_in(fault, exc.panel, names=list(panels)))
    return found


_Entry = tuple[Diagnostic, str | None]


def _scene_entries(
    composed: Mapping[str, dict[str, Any]],
    panels: dict[str, Any],
    defaults: dict[str, Any],
    standing: Mapping[str, dict[str, Any]],
    text: str,
    *,
    source: Path | None,
    library: PuppetLibrary | None,
    deep: bool,
    base: Folder | None,
) -> list[_Entry]:
    """Every panel's findings, each with the panel's name when it is a fault in a default.

    A fault in a default is rewritten to the default's own path; `_once_at_the_default`
    then merges what the panels found there.
    """
    entries: list[_Entry] = []
    origins = Origins(shared=defaults, panels=composed, written=panels)
    for name, document in composed.items():
        merged = merge(defaults, document) if defaults else document
        beneath = merge(defaults, standing[name]) if defaults else standing[name]
        prefix = ("panels", name)
        for item in _diagnose_panel(
            merged,
            text,
            source,
            prefix=prefix,
            library=library,
            deep=deep,
            base=base,
            beneath=beneath,
            inherited=defaults.keys() - document.keys(),
        ):
            # A fault in a default is inherited by every panel that does not override
            # it, so checking panel by panel finds it once per panel, located at the
            # panel. It is one fault, written once: report it there, once.
            # A finding located in another file -- an artwork contract -- has a path
            # inside that file, and is one fault however many panels read it.
            item = _at_the_panels_masses(item, panels, name, text, source) or item  # noqa: PLW2901
            item = _at_the_relation_written(item, panels, name, text, source) or item  # noqa: PLW2901
            rest = item.path[len(prefix) :] if item.source == source else ()
            writer = origins.writer(name, rest) if rest else name
            if writer is None:
                if item.rule == "dropped-relation":
                    # A dropped relation is about one panel: another panel may drop the
                    # same shared relation for another actor, so its path keeps the
                    # panel's name and only its region moves to where it is written.
                    entries.append(
                        (
                            dataclasses.replace(item, region=locate(text, rest) or DOCUMENT_START),
                            None,
                        )
                    )
                else:
                    shared = dataclasses.replace(
                        item,
                        path=rest,
                        panel=None,  # a default is no one panel's
                        source=source,
                        region=locate(text, pointed_at(item.rule, rest)) or DOCUMENT_START,
                    )
                    entries.append((shared, name))
            elif writer != name and item.path[1] == name and item.rule != "dropped-relation":
                # Taken from a panel this one is `over:`, and one fault where that one writes it.
                path = ("panels", writer, *rest)
                region = locate(text, pointed_at(item.rule, path)) or DOCUMENT_START
                entries.append((dataclasses.replace(item, path=path, region=region), name))
            else:
                # A finding inside another file -- an artwork contract -- is at the same
                # path however many panels read that file.
                entries.append((item, name if item.source != source else None))
    return entries


def _unread_defaults(
    defaults: dict[str, Any], found: list[Diagnostic], text: str, source: Path | None
) -> list[Diagnostic]:
    """The faults in a scene's defaults that no panel's check found.

    A default every panel overrides was read by none of them, and is written all the same.
    One a panel inherits is in `found` already, where it is written.
    """
    # pydantic reports a value once, so only what the panels found is found twice; and a
    # fault of a default's own value is never a validator's, so no message says so.
    seen = {(item.rule, item.path) for item in found}
    unread: list[Diagnostic] = []
    for error in faults_of_defaults(defaults):
        rule, path = rule_for_pydantic(error)
        if (rule, path) not in seen:
            unread.append(
                Diagnostic(
                    rule=rule,
                    message=str(error["msg"]),
                    path=path,
                    source=source,
                    region=locate(text, pointed_at(rule, path)) or DOCUMENT_START,
                    **said_by(error),
                )
            )
    return unread


def _diagnose_layout(
    data: dict[str, Any],
    text: str,
    source: Path | None,
    *,
    panels: Sequence[str] | None,
) -> tuple[list[Diagnostic], PageLayout | None]:
    """Check `page:` and `pages:`, the same way the frontend reads them.

    Args:
        data: The whole scene document.
        text: Its source, for locating findings.
        source: Path it came from.
        panels: The names `panels:` defines, which every placement must be one of; `None`
            when `panels:` is not readable, which checks the layout's own shape alone.

    Returns:
        The findings, and the validated layout -- `None` when there is none to speak of,
        or when it did not validate.
    """
    layout = {key: data[key] for key in LAYOUT_KEYS if key in data}
    raw = normalise_layout(without_nulls(layout, PageLayout))
    if not raw:
        return [], None
    try:
        layout = PageLayout.model_validate(raw)
    except ValidationError as exc:
        return _from_validation_error(exc, text, source, model=PageLayout), None
    if panels is None:
        return [], layout
    try:
        check_placements(layout, panels)
        # Insets that overlap are only found once the frames are worked out, which is
        # plain arithmetic and cheap, so the cheap pass does it too.
        for index, page in enumerate(layout.pages):
            resolve_frames(layout.page, page, index=index)
    except RuleViolationError as exc:
        return [
            Diagnostic(
                rule=exc.rule,
                message=str(exc),
                path=exc.loc,
                source=source,
                region=locate(text, exc.loc) or DOCUMENT_START,
            )
        ], layout
    return [], layout


def diagnose_source(
    text: str,
    *,
    source: Path | None = None,
    base: Folder | None = None,
    library: PuppetLibrary | None = None,
    deep: bool = False,
    root: Path | None = None,
) -> list[Diagnostic]:
    """Check a document and report everything wrong with it, without raising.

    Runs the same validation the compiler does. Where the compiler raises on the first
    fault, this collects: pydantic reports every field error at once, so a document with
    four mistakes yields four findings rather than one and three more compilations.

    Beyond IR validation, every cast member's `reference`, `pose` and `expression` is
    resolved against a puppet library -- the IR alone cannot tell `pointing` from
    `smirking`, so without this a document with a nonsense pose reports clean here and
    then fails `build` with no rule and no location. The library is read once per call.

    What the compiler decides is not here, `deep` or not: a camera that stepped back, a tail
    that bent. :func:`scenet.check <scenet.checks.check>` with `deep` gives those too, and is
    what `scenet check` and `scenet build` print.

    Args:
        text: The document source, in the YAML surface syntax.
        source: Path it came from, used for the reported file and the fingerprint, and
            the folder the font files it declares are read from.
        base: That folder, when it is not the one `source` is in, or there is no
            `source`.
        library: Puppet library to resolve cast references, poses and expressions
            against. Defaults to the two shipped puppets, exactly as `build` does.
        deep: Also run the full compiler on any panel that passes every cheap check,
            to additionally catch `layout` and `balloon-placement` -- at the cost of a
            real compile, including font metrics. Off by default so `check` stays the
            cheap pass it is documented as.
        root: The folder every file the document names must be inside. Defaults to the
            nearest folder at or above the document's that holds a `scenet.toml`, else
            the document's own; with `base=` a folder, to that folder.

    Returns:
        Findings in source order. Empty means the document is valid.

    Example:
        >>> from scenet.diagnostics import diagnose_source
        >>> found = diagnose_source("panel: {size: [0, 10]}")
        >>> found[0].rule
        'panel-geometry'
    """
    try:
        with reading_within(root=root, base=base, source=source):
            return _diagnose_source(text, source=source, base=base, library=library, deep=deep)
    except MarkerError as exc:
        return [_marker_finding(exc)]


def _diagnose_source(
    text: str,
    *,
    source: Path | None = None,
    base: Folder | None = None,
    library: PuppetLibrary | None = None,
    deep: bool = False,
) -> list[Diagnostic]:
    """The body of :func:`diagnose_source`, inside its root."""
    written, refused = _read_mapping(text, source)
    if written is None:
        return refused
    head, data = split_head(written, DOCUMENT_KEYS)
    # A document of a later language is not this one's to read: that is all there is to say.
    later = language_fault(head)
    if later is not None:
        return [_broken(later, text, source)]
    # The keyed collections, lowered to the mapping form the rest reads, before anything is
    # merged; each item at fault is one finding, and is left out of what is checked.
    lowering = lowered(data)
    names = panels_written(lowering)
    forms = [
        Diagnostic(
            rule=fault.rule,
            message=fault.message,
            path=fault.loc,
            panel=names.get(fault.loc[:2]),
            source=source,
            region=locate(text, fault.loc) or DOCUMENT_START,
        )
        for fault in lowering.faults
    ]
    checked = _diagnose_lowered(
        head,
        lowering.document,
        text,
        source,
        base=base,
        library=library,
        deep=deep,
        formed=not forms,
    )
    # Each finding at the value as the document writes it: `cast[2].at` in a list form, whose
    # panel is named by the item it is in. A finding in another file -- an artwork contract --
    # has a path of its own.
    return _in_source_order(
        forms
        + [
            dataclasses.replace(item, path=path, panel=panel_at(item, path, names))
            if item.source == source
            else item
            for item in checked
            for path in (lowering.where(item.path),)
        ]
    )


def _diagnose_lowered(
    head: dict[str, Any],
    data: dict[str, Any],
    text: str,
    source: Path | None,
    *,
    base: Folder | None,
    library: PuppetLibrary | None,
    deep: bool,
    formed: bool,
) -> list[Diagnostic]:
    """`diagnose_source`, once its keyed collections are lowered: `formed` if with no fault."""
    base = _folder(source, base)
    # Once per document, not once per panel: every panel resolves its cast against it.
    library = library or default_library()

    # A document with a top-level `panels:` key is a sequence, and validating it as a
    # single panel reports `panels` as an unknown key -- a confident, wrong diagnostic on
    # every valid scene file in the repository. The frontend has always made this
    # distinction; the checker has to make it too.
    if "panels" in data:
        found = _diagnose_head(head, text, source, shape=Kind.SCENE)
        whole = formed and not _errors(found)
        return found + _diagnose_scene(
            data, text, source, library=library, deep=deep, whole=whole, base=base
        )
    found = _diagnose_head(head, text, source, shape=Kind.PANEL)

    # Without `panels:` there is nothing for a page to lay out. Said as a page-layout
    # finding, as the frontend says it, rather than as an unknown key on a single panel;
    # and the panel is checked without it, so a fault `build` finds once the pages are
    # gone is found in the same run.
    misplaced = [key for key in LAYOUT_KEYS if key in data]
    if misplaced:
        path: tuple[str | int, ...] = (misplaced[0],)
        panel = {key: value for key, value in data.items() if key not in LAYOUT_KEYS}
        return [
            *found,
            *_diagnose_panel(panel, text, source, prefix=(), library=library, deep=deep, base=base),
            Diagnostic(
                rule="page-layout",
                message=(
                    "`page:` and `pages:` lay out the panels of a scene, so a document with "
                    "them needs a `panels:` mapping"
                ),
                path=path,
                source=source,
                region=locate(text, path) or DOCUMENT_START,
            ),
        ]

    return found + _diagnose_panel(
        data, text, source, prefix=(), library=library, deep=deep, base=base
    )


def _in_source_order(found: list[Diagnostic]) -> list[Diagnostic]:
    """Sort findings by where they are, so output does not depend on validator order.

    Ties break on the rule and then the message, so two findings at the same position
    still come out in the same order on every run.
    """
    return sorted(
        found,
        key=lambda item: (
            item.region.start if item.region else Position(0, 0),
            item.rule,
            item.message,
        ),
    )


def diagnose_script(
    text: str,
    *,
    source: Path | None = None,
    base: Folder | None = None,
    library: PuppetLibrary | None = None,
    deep: bool = False,
    root: Path | None = None,
) -> list[Diagnostic]:
    """Check a comic script.

    The script frontend is line-oriented and hand-written, so reading the script stops at
    the first fault rather than collecting -- there is no equivalent of pydantic's
    error list to gather, so at most one finding of that kind is ever returned, with the
    first fault of the panels above it when one of them does not validate.

    Once it is read, each panel is validated as a YAML panel is, and one that does not
    validate is reduced as one is: every fault reported, each in the words `build` would
    use for it, then deleted, and what is left checked again. A fault in the front
    matter, which every panel inherits, is reported once. The result is the same
    `PanelIR` per panel that the YAML frontend produces -- the `cast:` block accepts
    `pose:` and `expression:` here too -- so it is resolved against the puppet library
    the same way, and can report several findings if several panels have a bad
    reference.

    Positions for a parse fault are lines only: a script line is prose, and pointing
    at a column within it would imply a precision the parser does not have. Cast
    findings carry the same structural path a YAML document's would.

    Args:
        text: The script source.
        source: Path it came from, whose folder declared font files are read from.
        base: That folder, in place of the one `source` is in.
        library: Puppet library to resolve cast references, poses and expressions
            against. Defaults to the two shipped puppets.
        deep: Also run the full compiler on any panel that passes every cheap check.
            See `diagnose_source`.
        root: The folder every file the document names must be inside. Defaults to the
            nearest folder at or above the document's that holds a `scenet.toml`, else
            the document's own; with `base=` a folder, to that folder.

    Returns:
        Findings in source order, empty if the script is valid.
    """
    try:
        with reading_within(root=root, base=base, source=source):
            return _diagnose_script(text, source=source, base=base, library=library, deep=deep)
    except MarkerError as exc:
        return [_marker_finding(exc)]


def _script_fault(exc: ScriptSyntaxError, source: Path | None, lines: list[str]) -> Diagnostic:
    """The finding for a fault reading a script stops at, at its line."""
    return Diagnostic(
        rule=exc.rule,
        message=exc.detail,
        path=exc.loc,
        source=source,
        region=whole_line(lines, exc.line or 1)
        if exc.columns is None or exc.line is None
        else Region(
            start=Position(line=exc.line, column=exc.columns[0]),
            end=Position(line=exc.line, column=exc.columns[1]),
        ),
        allowed=exc.findings[0].allowed,
        suggestion=exc.findings[0].suggestion,
    )


def _diagnose_script(
    text: str,
    *,
    source: Path | None = None,
    base: Folder | None = None,
    library: PuppetLibrary | None = None,
    deep: bool = False,
) -> list[Diagnostic]:
    """The body of :func:`diagnose_script`, inside its root."""
    lines = normalise_text(text).split("\n")
    refused: dict[str, RefusedPanel] = {}
    try:
        document = parse_script_document(text, source=source, refused=refused)
    except ScriptSyntaxError as exc:
        found = [_script_fault(exc, source, lines)]
        if refused:
            # A panel above the one where the reading stopped does not validate, and is what
            # `build` stops at.
            try:
                parse_script_document(text, source=source)
            except ScriptSyntaxError as first:
                found.append(_script_fault(first, source, lines))
        return _in_source_order(found)
    except ScenetError as exc:
        return [
            Diagnostic(
                rule=exc.rule,
                message=exc.detail,
                source=source,
                region=DOCUMENT_START,
            )
        ]

    base = _folder(source, base)
    # Once per document, not once per panel: every panel resolves its cast against it.
    library = library or default_library()
    # Each panel that did not validate, reduced: its faults, then the names of what is left.
    found, document, reduced = _salvaged(text, document, refused, source)
    found += _diagnose_script_cast(text, document, source, reduced, library=library, base=base)
    found += _diagnose_script_lettering(text, document, source, reduced, base=base)
    found += _diagnose_script_letters(text, document, source, lines, reduced, base=base)
    found += _diagnose_script_setting(text, document, source, reduced, base=base)
    found += _diagnose_script_figures(text, document, source, reduced, base=base)
    # Each at the value as the script writes it, `cast[2].pose` in a list form. A finding in
    # another file has a path of its own.
    written_at = document._origins.as_written  # pyright: ignore[reportPrivateUsage]  # the frontend's, for a finding's place
    found = [
        dataclasses.replace(item, path=written_at(item.path)) if item.source == source else item
        for item in found
    ]
    if _errors(found):
        return _in_source_order(found)
    panels = document.panels

    # What reading the script noticed: a cue with nothing said under it, a page whose
    # stated count its panels do not match.
    found += note_findings(document.notes, text, source)
    for name, panel in panels.items():
        written = document.lines[name]
        for path, message in _over_the_word_limits(panel):
            event = path[1] if len(path) > 1 else None
            line = written.events[event] if isinstance(event, int) else written.heading
            found.append(
                Diagnostic(
                    rule="word-limit",
                    message=message,
                    path=("panels", name, *path),
                    source=source,
                    region=whole_line(lines, line),
                )
            )

    if deep:
        # Compiled exactly as `scenet build` compiles it, so the two cannot disagree.
        try:
            compile_text(
                text, syntax="script", source=source, base=base, library=library, font=_FONT.get()
            )
        except ScenetError as exc:
            fault = Diagnostic(
                rule=exc.rule,
                message=exc.detail,
                path=exc.loc,
                panel=exc.panel,
                source=source,
                region=whole_line(lines, document.lines[exc.panel].heading)
                if exc.panel in document.lines
                else DOCUMENT_START,
            )
            found.append(_met_in(fault, exc.panel))

    return _in_source_order(found)


@dataclass(frozen=True, slots=True)
class _Script:
    """What every panel of a script is reduced against, read once for the whole script.

    Read once, not once a panel: reading the front matter normalises the whole text, so
    once a panel would make a script of many panels that do not validate quadratic.
    """

    document: ScriptDocument
    #: The front matter, padded to the file's lines (`_script_front_matter`), and what it
    #: declares.
    front: str
    declared: dict[str, Any]
    #: The script's lines, normalised.
    lines: list[str]


class _ScriptReduced(_Reduced):
    """A script panel that did not validate, reduced as a YAML panel is.

    Each fault is said as `build` says one: at its line, in its PANEL, at the path
    validation gives it -- so the error `build` raises is word for word one of them. A
    fault in the front matter, which every panel inherits, is said once.
    """

    def __init__(
        self,
        name: str,
        written: PanelLines,
        script: _Script,
        source: Path | None,
        said: set[tuple[str, tuple[str | int, ...], str]],
        *,
        staged: Sequence[int],
    ) -> None:
        super().__init__((), script.front, source, staged=staged)
        self.name = name
        self.page = script.lines
        self.origins = script.document._origins  # pyright: ignore[reportPrivateUsage]  # the frontend's, for a finding's place
        self.panels = script.document.lines
        self.said = said
        # What this panel says of a value it does not write, at the path of the one that does.
        self.taken: list[Diagnostic] = []

    def _finding(
        self,
        rule: str,
        message: str,
        loc: tuple[str | int, ...],
        *,
        at: bool,
        said: dict[str, Any] | None = None,
    ) -> Diagnostic | None:
        # The path names the panel, as every other finding in a panel's directives does;
        # a fault in the front matter is in no panel: it is at the front matter's own path,
        # and said once for all of them (see `_once_at_the_default`), as is one in a panel
        # that others are over.
        writer = self.origins.writer(self.name, loc)
        shared = writer is None
        if shared:
            # By the place itself: two long ones can be shown alike, cut.
            if (rule, loc, message) in self.said:
                return None
            self.said.add((rule, loc, message))
        line, where = line_written(self.panels, self.origins, self.name, loc)
        finding = Diagnostic(
            rule=rule,
            message=f"line {line}: {where}, at {spelled_place(loc)}: {message}"
            if at
            else f"line {line}: {where}: {message}",
            path=loc if shared else ("panels", writer, *loc),
            panel=None if shared else self.name,
            source=self.source,
            region=whole_line(self.page, line),
            **(said or {}),
        )
        if writer != self.name:
            self.taken.append(finding)
        return finding

    def _unusable(self, data: dict[str, Any]) -> list[Diagnostic]:
        del data  # a script's cast keys were read as names before any panel was
        return []

    def _first_validation(self, exc: ValidationError) -> list[Diagnostic]:
        found: list[Diagnostic] = []
        for rule, loc, message, said in _faults_of(exc, model=PanelIR):
            written = self.back(loc)
            if self._deleted(rule, written):
                continue
            finding = self._finding(rule, message, written, at=True, said=said)
            if finding is not None:
                found.append(finding)
        return found


def _salvaged(
    text: str, document: ScriptDocument, refused: dict[str, RefusedPanel], source: Path | None
) -> tuple[list[Diagnostic], ScriptDocument, dict[str, _Reduced]]:
    """Every fault of each panel that did not validate, and the document with what is left.

    A panel reduced to nothing to check is left out; each other is checked by its names
    as one that validated is, but for what its reduction says was deleted.
    """
    if not refused:
        return [], document, {}
    front, declared = _script_front_matter(text)
    script = _Script(document, front, declared, normalise_text(text).split("\n"))
    said: set[tuple[str, tuple[str | int, ...], str]] = set()
    found: list[_Entry] = []
    reductions: dict[str, _Reduced] = {}
    panels: dict[str, PanelIR] = {}
    for name, written in document.lines.items():
        if name in document.panels:
            panels[name] = document.panels[name]
            continue
        reduced = _ScriptReduced(name, written, script, source, said, staged=refused[name].staged)
        normalised = reduced.normalised(refused[name].document)
        panel = reduced.validated(normalised) if normalised is not None else None
        reduced.count_the_cast()
        found += [(item, name if item in reduced.taken else None) for item in reduced.found]
        reductions[name] = reduced
        if panel is not None:
            panels[name] = panel
    return (
        _once_at_the_default(found),
        dataclasses.replace(document, panels=panels),
        reductions,
    )


def _kept(
    reductions: Mapping[str, _Reduced], name: str, found: list[Diagnostic]
) -> list[Diagnostic]:
    """A panel's findings, but for any about a place its reduction deleted."""
    reduced = reductions.get(name)
    return found if reduced is None else reduced.read_back(found)


def _placed_in_script(
    item: Diagnostic, name: str, document: ScriptDocument, lines: list[str], source: Path | None
) -> _Entry:
    """What one panel of a script says of a path in it, where the script writes that value.

    A finding in another file, or in the front matter, is there already. One in a panel is at
    the line that writes it: of this panel, or of the one it is over, which is then one fault
    however many panels take it.
    """
    origins = document._origins  # pyright: ignore[reportPrivateUsage]  # the frontend's, for a finding's place
    writer = origins.writer(name, item.path)
    if item.source != source or writer is None:
        return item, name
    line, _ = line_written(document.lines, origins, name, item.path)
    placed = dataclasses.replace(
        item, path=("panels", writer, *item.path), region=whole_line(lines, line)
    )
    return placed, None if writer == name else name


def _script_front_matter(text: str) -> tuple[str, dict[str, Any]]:
    """A script's front matter as a YAML document whose positions are the file's.

    The whole script is not YAML, so nothing can be located in it directly. The front
    matter is, and padding it with one empty line per line that precedes it in the file
    makes every mark it yields a line and column a person would recognise.

    Returns:
        The padded YAML, and what it holds -- both empty when there is no front matter.
    """
    normalised = normalise_text(text)
    match = FRONT_MATTER.match(normalised)
    if not match:
        return "", {}
    padded = "\n" * normalised.count("\n", 0, match.start(1)) + match.group(1) + "\n"
    # parse_script has already loaded this successfully, so it cannot fail here; nor can
    # lowering its cast, which it lowered too.
    loaded = load(padded)
    return padded, lowered(stripped(loaded)).document if isinstance(loaded, dict) else {}


def _without_panel(message: str, panel: str) -> str:
    """A script panel's message without the `line N: in PANEL x, at loc:` it begins with."""
    return re.sub(
        rf"^line \d+: (?:once )?in PANEL {re.escape(panel)}(?:, at [^:]+)?: ", "", message
    )


def _met_in(item: Diagnostic, first: str | None, *, names: Sequence[str] = ()) -> Diagnostic:
    """A fault at the value of one panel, with `first`, the panel that has it.

    When that is not the panel whose value it is, but one that is over it, the message says
    which: the value may be right where it is written. `names` are the document's panels, in
    order, for a path that gives a panel's index in a list.
    """
    if first is None or item.path[:1] != ("panels",) or len(item.path) == 1:
        return item
    at = item.path[1]
    if first != (names[at] if isinstance(at, int) else at) and not _says_panel(item.message):
        item = dataclasses.replace(item, message=f"{_in_panels([first])}: {item.message}")
    return dataclasses.replace(item, panel=first)


def _says_panel(message: str) -> bool:
    """Whether a message begins with the panel or panels that have the fault."""
    return re.match(r"in panels? |line \d+: once in PANEL ", message) is not None


def _in_panels(names: Sequence[str]) -> str:
    """`in panel two`, `in panels two and three`: the first `_PANELS_SAID`, then how many more."""
    shown = [echo(name) for name in names[:_PANELS_SAID]]
    if len(names) > len(shown):
        shown.append(f"{len(names) - len(shown)} more")
    if len(shown) == 1:
        return f"in panel {shown[0]}"
    return f"in panels {', '.join(shown[:-1])} and {shown[-1]}"


#: How many panels a fault in a default says the messages of, and in how many characters past
#: the first, before how many more differ.
_PANELS_SAID = 5
_PANELS_LENGTH = 1_100


def _once_at_the_default(entries: Iterable[_Entry]) -> list[Diagnostic]:
    """The findings of a document's panels, a fault in a default reported once.

    An entry is a finding and the name of the panel that found it, or `None` for one that is
    about no default. A fault in what every panel inherits -- a scene's top-level `cast` or
    `staging`, a script's front matter, a picture's contract -- is found by each panel that
    reads it, and is one fault where it is written: one finding at the default's own path,
    whatever the panels say. When the panels' messages differ -- an actor one of them does not
    cast, a reference one of them changes -- the finding says each distinct one, with the
    panel that found it: `in panel p1: ...; in panel p2: ...`. A message every panel agrees on
    is unchanged. So the fingerprint of the alert, which is its rule, path and file, never
    depends on what the panels hold; and the order is the document's. This is the only place
    such findings are merged.

    It assumes that panels finding one rule at one default's path are finding one fault in
    it, as they are when each reads the same inherited value; two faults a panel finds in one
    value would be merged the same way.
    Nor does it merge a finding tied to no panel that comes before an identical single-message
    panel finding of the same rule and path: that would be kept twice. No call site produces
    that order.

    The finding keeps what the first panel's said it allows and suggests only when every
    panel's finding agrees on both, as they do when each reads the same inherited value; a
    set the panels do not agree on is said by none, as no one of them is the document's.
    """
    first: dict[tuple[str, tuple[str | int, ...], Path | None], Diagnostic] = {}
    said_by_all: dict[
        tuple[str, tuple[str | int, ...], Path | None],
        set[tuple[tuple[str, ...] | None, str | None]],
    ] = {}
    # Each distinct message, and the panels that say it, in the order they do.
    told: dict[tuple[str, tuple[str | int, ...], Path | None], dict[str, list[str]]] = {}
    # In the order found, each once: a dictionary, whose keys are not gone through to find one.
    found: dict[Diagnostic | tuple[str, tuple[str | int, ...], Path | None], None] = {}
    entries = list(entries)
    taken = {(item.rule, item.path, item.source) for item, panel in entries if panel is not None}
    for item, finder in entries:
        key = (item.rule, item.path, item.source)
        panel = finder
        if panel is None and key in taken and item.path[:1] == ("panels",):
            # The panel's own, which another that is over it has too.
            panel = str(item.path[1])
        if panel is None:
            found.setdefault(item)
            continue
        said_by_all.setdefault(key, set()).add((item.allowed, item.suggestion))
        said = told.setdefault(key, {})
        if not said:
            found[key] = None
        if not said or item.path[:2] == ("panels", panel):
            first[key] = item
        message = _without_panel(item.message, panel)
        said.setdefault(message, []).append(panel)
    merged: list[Diagnostic] = []
    shared: set[Diagnostic] = set()
    for entry in found:
        if isinstance(entry, Diagnostic):
            if entry not in shared:
                merged.append(entry)
            continue
        item, said = first[entry], told[entry]
        if len(said_by_all[entry]) > 1:
            item = dataclasses.replace(item, allowed=None, suggestion=None)
        having = [panel for panels in said.values() for panel in panels]
        own = next((panel for panel in having if item.path[:2] == ("panels", panel)), None)
        # Where the panel that writes the value has the fault, putting it right there does so in
        # the panels that take it. Where it has not, each that has the fault is said.
        borrowed = own is None and item.path[:1] == ("panels",)
        if len(said) > 1 or (borrowed and len(having) > 1):
            each = [
                f"{_in_panels(panels if borrowed else panels[:1])}: {message}"
                for message, panels in list(said.items())[:_PANELS_SAID]
            ]
            while len(each) > 1 and sum(map(len, each)) > _PANELS_LENGTH:
                each.pop()
            others = len(set().union(*list(said.values())[len(each) :]))
            if others:
                each.append(f"and otherwise in {others} more panel{'' if others == 1 else 's'}")
            item = dataclasses.replace(item, message="; ".join(each))
        merged.append(_met_in(item, own or having[0]))
        shared.add(item)
    return merged


def _diagnose_script_setting(
    text: str,
    document: ScriptDocument,
    source: Path | None,
    reduced: Mapping[str, _Reduced],
    *,
    base: Folder | None,
) -> list[Diagnostic]:
    """Read a script's pictures, reporting a front-matter fault once, where it is.

    As `_diagnose_script_lettering`, with one difference: a picture a panel names in its
    own `@setting:` directive is reported at that directive's line.
    """
    front, _ = _script_front_matter(text)
    lines = normalise_text(text).split("\n")
    found: list[_Entry] = []
    for name, panel in document.panels.items():
        found += (
            _placed_in_script(item, name, document, lines, source)
            for item in _kept(
                reduced, name, _diagnose_setting(panel, front, source, prefix=(), base=base)
            )
        )
    return _once_at_the_default(found)


def _diagnose_script_figures(
    text: str,
    document: ScriptDocument,
    source: Path | None,
    reduced: Mapping[str, _Reduced],
    *,
    base: Folder | None,
) -> list[Diagnostic]:
    """Check a script's figures against its pictures' contracts, each fault once, where it is.

    A finding inside a contract stays there. One about the front matter -- its picture,
    or a figure it casts -- is reported once, against the front matter; one about a panel
    at the line that gives it, an `@setting:` directive or the line spoken. Not a panel
    whose setting a fault took away, which leaves its figures nothing to be drawn by.
    """
    front, _ = _script_front_matter(text)
    lines = normalise_text(text).split("\n")
    found: list[_Entry] = []
    for name, panel in document.panels.items():
        if name in reduced and reduced[name].took(("setting",)):
            continue
        found += (
            _placed_in_script(item, name, document, lines, source)
            for item in _kept(
                reduced, name, _diagnose_figures(panel, front, source, prefix=(), base=base)
            )
        )
    return _once_at_the_default(found)


def _diagnose_script_lettering(
    text: str,
    document: ScriptDocument,
    source: Path | None,
    reduced: Mapping[str, _Reduced],
    *,
    base: Folder | None,
) -> list[Diagnostic]:
    """Read a script's fonts, reporting each fault where it is declared.

    Every panel inherits the front matter, so a bad font there is found once and points
    into the front matter. A font a panel declares itself in an `@lettering:` directive
    keeps its panel's name and points at that directive.
    """
    front, _ = _script_front_matter(text)
    lines = normalise_text(text).split("\n")
    found: list[_Entry] = []
    for name, panel in document.panels.items():
        found += (
            _placed_in_script(item, name, document, lines, source)
            for item in _kept(
                reduced,
                name,
                _diagnose_lettering(panel, front, source, prefix=(), base=base),
            )
        )
    return _once_at_the_default(found)


def _diagnose_script_cast(
    text: str,
    document: ScriptDocument,
    source: Path | None,
    reduced: Mapping[str, _Reduced],
    *,
    library: PuppetLibrary | None,
    base: Folder | None,
) -> list[Diagnostic]:
    """Resolve a script's cast, reporting each fault at its declaration.

    Every panel inherits the front-matter cast, so a bad member there is found in each
    panel but reported once, against the front matter. A member introduced by a panel's
    `@cast:` keeps its panel name and points at that directive. A fault inside a puppet
    file stays in that file, once however many panels cast it.
    """
    front, declared = _script_front_matter(text)
    cast = declared.get("cast")
    shared = cast if isinstance(cast, dict) else {}

    lines = normalise_text(text).split("\n")
    found: list[_Entry] = []
    for name, panel in document.panels.items():
        found += (
            _placed_in_script(item, name, document, lines, source)
            for item in _kept(
                reduced,
                name,
                _diagnose_cast(panel, front, source, prefix=(), library=library, base=base),
            )
        )

    # A member who speaks from off panel wherever they appear is in no panel's cast, so
    # no panel above checked them -- and a typo in their puppet would go unseen. They are
    # checked here on their own, against the front matter.
    unseen = {
        actor: member
        for actor, member in shared.items()
        if all(actor not in panel.cast for panel in document.panels.values())
    }
    if unseen:
        try:
            alone = PanelIR.model_validate(normalise({"cast": unseen}))
        except (ValidationError, ScenetError):
            # a malformed member is reported where the panels are validated
            return _once_at_the_default(found)
        found.extend(
            (item, None)
            for item in _diagnose_cast(alone, front, source, prefix=(), library=library, base=base)
        )
    return _once_at_the_default(found)


def diagnose_file(
    path: Path,
    *,
    library: PuppetLibrary | None = None,
    deep: bool = False,
    root: Path | None = None,
) -> list[Diagnostic]:
    """Check a document on disk, choosing the frontend by extension.

    As :func:`diagnose` checks the same text in the syntax its extension names.

    Args:
        path: The file to check.
        library: Puppet library to resolve cast references, poses and expressions
            against. Defaults to the two shipped puppets.
        deep: Also run the full compiler on any panel that passes every cheap check.
            See `diagnose_source`.
        root: The folder every file the document names must be inside, and the document
            too. Defaults to the nearest folder at or above the document's that holds a
            `scenet.toml`, else the document's own.

    Returns:
        Findings in source order, empty if the document is valid.

    Raises:
        OSError: The file cannot be read, or is not a regular file, or is larger than
            :data:`DOCUMENT_BYTES <scenet.limits.DOCUMENT_BYTES>`. Not reported as a
            finding, because a file that cannot be opened is a problem with the invocation
            rather than with a panel. Bytes that are not UTF-8 are a `syntax` finding: that
            is the document's fault.
    """
    frontend = frontend_for(path)
    data = read_bounded(path, limits.DOCUMENT_BYTES, what="a document")
    try:
        text = data.decode()
    except UnicodeDecodeError as exc:
        # What `build` says of the same file, so the two agree on it.
        message = (
            f"not UTF-8 text: byte {exc.start} is {data[exc.start]:#04x}; save the file as UTF-8"
        )
        return [Diagnostic(rule="syntax", message=message, source=path)]
    return diagnose(text, syntax=frontend.name, source=path, library=library, deep=deep, root=root)


def diagnose(
    text: str,
    *,
    syntax: str,
    source: Path | None = None,
    base: Folder | None = None,
    library: PuppetLibrary | None = None,
    deep: bool = False,
    root: Path | None = None,
    font: Font | None = None,
) -> list[Diagnostic]:
    """Check a document written in the syntax named, as `scenet check` checks it.

    :func:`diagnose_source` for `yaml` and `json`, `diagnose_script` for `script`:
    whichever check the syntax's frontend names. A frontend that names none is checked by
    parsing it -- the error it raises, or what reading it noticed -- and with `deep` by
    compiling it.

    Args:
        text: The document.
        syntax: The name of the syntax it is written in: `yaml`, `json` or `script`.
        source: Path it came from, as :func:`diagnose_source` takes it.
        base: The folder the files it names are read from, as :func:`diagnose_source`
            takes it.
        library: Puppet library to resolve cast references, poses and expressions against.
        deep: Also compile it, as :func:`diagnose_source` says.
        root: The folder every file the document names must be inside.
        font: A font to letter in, in place of the regular face.

    Returns:
        Findings in source order, empty if the document is valid.

    Raises:
        SourceError: No syntax is called `syntax`.

    Example:
        >>> from scenet.diagnostics import diagnose
        >>> [item.rule for item in diagnose("panel: {size: [0, 10]}", syntax="yaml")]
        ['panel-geometry']
    """
    frontend = frontend_named(syntax)
    given = _FONT.set(font)
    try:
        if frontend.check is not None:
            return frontend.check(
                text, source=source, base=base, library=library, deep=deep, root=root
            )
        with reading_within(root=root, base=base, source=source):
            return _diagnose_by_parsing(
                frontend, text, source=source, base=base, library=library, deep=deep
            )
    except MarkerError as exc:
        return [_marker_finding(exc)]
    finally:
        _FONT.reset(given)


def _diagnose_by_parsing(
    frontend: Frontend,
    text: str,
    *,
    source: Path | None,
    base: Folder | None,
    library: PuppetLibrary | None,
    deep: bool,
) -> list[Diagnostic]:
    """The check of a syntax with none of its own: what parsing it, then compiling it, says."""
    found: list[Diagnostic] = []
    try:
        found += frontend.parse(text, source=source).findings
        if deep:
            compile_text(
                text,
                syntax=frontend.name,
                source=source,
                base=base,
                library=library,
                font=_FONT.get(),
            )
    except ScenetError as exc:
        return _in_source_order([*found, *_findings_of(exc, frontend, text, source)])
    return _in_source_order(found)


def _findings_of(
    exc: ScenetError, frontend: Frontend, text: str, source: Path | None
) -> list[Diagnostic]:
    """An error's findings, each placed where its frontend can say it is written."""
    return [
        dataclasses.replace(
            item,
            source=item.source or source,
            region=item.region
            or (
                frontend.locate(text, pointed_at(item.rule, item.path)) if frontend.locate else None
            )
            or DOCUMENT_START,
        )
        for item in exc.findings
    ]


def _marker_finding(exc: MarkerError) -> Diagnostic:
    """A `scenet.toml` that holds something, located in it."""
    line = Position(line=exc.line, column=1)
    return Diagnostic(
        rule=exc.kind,
        message=exc.reason,
        source=exc.marker,
        region=Region(start=line, end=Position(line=exc.line + 1, column=1)),
    )


def to_sarif(found: list[Diagnostic], *, root: Path | None = None) -> dict[str, Any]:
    """Build a SARIF 2.1.0 document from a list of findings.

    Only the rules actually referenced are emitted. The catalogue is small enough that
    emitting all of it would be harmless, but a consumer showing "14 rules, 1 result"
    invites the reader to wonder what the other thirteen did.

    Args:
        found: The findings, in the order they should appear.
        root: Directory to report paths relative to: the working directory when `None`. A
            file outside it is reported as `outside/`, a digest of its folder and its name,
            so that no `uri` is absolute or climbs out of the root. A message still quotes
            a path as the document wrote it.

    Returns:
        A JSON-serialisable SARIF document. A clean run still produces a full document
        with an empty `results` list -- a consumer needs the run to know the tool passed,
        or a clean check is indistinguishable from a check that never ran.
    """
    used = sorted({item.rule for item in found})
    index_of = {rule: index for index, rule in enumerate(used)}

    described = {name: rule_named(name) for name in used}
    rules = [
        {
            "id": f"{RULE_NAMESPACE}/{name}",
            "name": name,
            "shortDescription": {"text": described[name].summary},
            "fullDescription": {"text": described[name].description},
            "helpUri": help_uri(name),
            "help": {
                "text": f"{described[name].help} Explained, with an example and its fix: "
                f"{help_uri(name)}",
                "markdown": f"{described[name].help} [Explained, with an example and its fix]"
                f"({help_uri(name)}).",
            },
            "defaultConfiguration": {"level": described[name].level},
        }
        for name in used
    ]

    # A file is looked up once, however many findings are in it: each look-up asks the
    # system about every folder above the file, and two a finding was most of the time a
    # long report took. By the path as written, which is what a look-up answers for.
    written = {str(item.source): item.source for item in found if item.source is not None}
    files = {name: reported_path(source, root=root) for name, source in written.items()}
    results = []
    for item in found:
        file = "" if item.source is None else files[str(item.source)]
        results.append(
            {
                "ruleId": f"{RULE_NAMESPACE}/{item.rule}",
                "ruleIndex": index_of[item.rule],
                "level": item.level,
                "message": {"text": item.message},
                "locations": [_location(item, uri_of(file or "<string>"))],
                "partialFingerprints": {FINGERPRINT_KEY: fingerprint_of(item, file)},
                **_properties(item),
            }
        )

    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "scenet",
                        "version": __version__,
                        "informationUri": INFORMATION_URI,
                        "rules": rules,
                    }
                },
                # Required whenever there are results (section 3.14.27). PyYAML's marks
                # index a Python `str`, so a column is a code point, which an editor
                # counting UTF-16 code units has to convert past an emoji.
                "columnKind": "unicodeCodePoints",
                "results": results,
            }
        ],
    }


def _properties(item: Diagnostic) -> dict[str, Any]:
    """A result's `properties`: the values that would have been taken, and the nearest.

    Nothing at all for a finding that has neither, so a result is what it was before. Each
    value is cut as a message's echo of the document is.
    """
    extra: dict[str, Any] = {}
    allowed, suggestion = allowed_shown(item), suggestion_shown(item)
    if allowed is not None:
        extra["allowed"] = allowed
    if suggestion is not None:
        extra["suggestion"] = suggestion
    return {"properties": extra} if extra else {}


def _region_json(region: Region) -> dict[str, int]:
    """A SARIF region, with every bound at least 1.

    GitHub rejects a region whose numbers are below one, and a zero-width region is not
    useful to look at, so an end that did not come out after its start is nudged.
    """
    start_line = max(region.start.line, 1)
    start_column = max(region.start.column, 1)
    end_line = max(region.end.line, start_line)
    end_column = max(region.end.column, start_column + 1 if end_line == start_line else 1)
    return {
        "startLine": start_line,
        "startColumn": start_column,
        "endLine": end_line,
        "endColumn": end_column,
    }
