"""A frontend for comic script, the format writers already use.

Checked before building this: Fountain has no native panel, caption or SFX support,
and there is no standardised comic script format at all. But the informal industry
convention is stable across publishers -- `PANEL 1`, a prose description, a character
cue in capitals, the dialogue beneath it -- so that is what this parses. Dark Horse
publishes its own house format, and it is read as written: `PAGE ONE (five panels)`,
`Panel 1.` with its description, `CAP:` and `CAP/NAME`, numbered lettering, Markdown
around any of it. So is a French script: `PLANCHE 1`, `CASE 2`, `RÉCITATIF :`, the
*échelle des plans*. Each PAGE heading is a page.

**The honest limitation.** A prose description like "Alice and Bob face each other on
a rainy street corner" cannot be compiled. Turning that into staging needs natural
language understanding, and guessing would produce panels that are confidently wrong
-- far worse than refusing. So descriptions are preserved but not interpreted -- each one
is its panel's `description`, read out as written by accessible output -- and anything the
compiler must know is declared explicitly: cast and staging in a front-matter block,
per-panel settings as `@` directives. ::

    ---
    cast:
      ALICE: {reference: alice, at: left_third}
      BOB:   {reference: bob,   at: right_third}
    staging:
      - ALICE left_of BOB
    ---

    PANEL 1
    @shot: full_shot
    CAPTION: Midnight. The docks.
    Alice and Bob face each other on a rainy street corner.

    ALICE
    You forgot your umbrella!

    BOB (whisper)
    I know.
"""

import copy
import re
import unicodedata
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any, Protocol

import yaml
from pydantic import ValidationError

from scenet.compose import (
    DESCRIPTION_KEY,
    DIRECTION_KEY,
    NOT_A_DEFAULT,
    OVER_KEY,
    SCRIPT_KEY,
    Lowered,
    looks_toward,
    lowered,
    merge,
    names,
    on_their_side,
    own_direction,
    relation_text,
    resolve_beneath,
    resolve_overrides,
    settle,
)
from scenet.errors import CompositionError, PanelSyntaxError, ScriptSyntaxError
from scenet.findings import Diagnostic
from scenet.frontends.common import (
    as_staged,
    errors_of,
    normalise,
    normalise_layout,
    pointed_at,
    rule_for_pydantic,
    said_by,
    spelled_place,
    summarise,
)
from scenet.frontends.positions import (
    DOCUMENT_START,
    KEY,
    Origins,
    Region,
    locate,
    whole_line,
)
from scenet.identifiers import LABEL_WORDS
from scenet.ir import (
    IDENTIFIERS,
    BalloonKind,
    CameraAngle,
    CaptionKind,
    CastMember,
    Direction,
    DocumentIR,
    PageLayout,
    PanelIR,
    SfxSize,
    ShotType,
    Side,
    retired_value,
    unholdable,
)
from scenet.limits import LIMIT_RULE, LIMITS, past
from scenet.namespace import (
    DOCUMENT_KEYS,
    EXTENSION_PREFIX,
    DocumentHead,
    Kind,
    is_extension,
    kind_fault,
    language_fault,
    own_document_key,
    split_head,
    stripped,
    without_extensions,
)
from scenet.paths import read_document
from scenet.safe_yaml import ProfileError, describe, echo, echo_quoted, load

# Leading blank lines are tolerated. A script pasted out of an editor or produced by a
# templating step very often starts with one, and refusing it would be a baffling
# failure for a file that looks identical to a working one.
FRONT_MATTER = re.compile(r"^\s*---[ \t]*\n(.*?)\n---[ \t]*\n", re.DOTALL)
# The label is everything up to an optional trailing colon or full stop -- `PANEL 1:` and
# Dark Horse's `Panel 1.` both name panel `1`. A greedy `\S+` used to take the colon, so
# the panel was called `1:` and `scenet build` wrote a file Windows cannot hold.
#
# A label of two words is one only when they make a number, `PANEL TWENTY ONE`, as a PAGE
# heading's is.
PANEL_HEADING = re.compile(
    r"^(?P<keyword>PANEL|CASE|VIGNETTE)\s+(?P<label>[^\s:]+?(?:\s+[^\s:]+?)??)\s*(?:[.:]\s*)?$",
    re.IGNORECASE,
)
# Dark Horse's `Panel 1. Alice and Bob on a corner.`: the description on the heading's own
# line, after a full stop, a colon, a dash or a spaced hyphen.
PANEL_WITH_DESCRIPTION = re.compile(
    r"^(?P<keyword>PANEL|CASE|VIGNETTE)\s+(?P<label>[^\s.:\u2014\u2013-]+(?:[\s-]+[^\s.:\u2014\u2013-]+)??)\s*(?:[.:\u2014\u2013]|\s-)\s*(?P<description>\S.*)$",
    re.IGNORECASE,
)
# `PANEL 1 (wide)`, and `PANEL 1 (wide). Maya waits.`: a note in parentheses after the label,
# which opens the panel's description, as written. Nothing else may follow it without a
# separator, so that `Panel 2 (the wide one) is the last.` stays the sentence it is.
PANEL_WITH_NOTE = re.compile(
    r"^(?P<keyword>PANEL|CASE|VIGNETTE)\s+(?P<label>[^\s.:()\u2014\u2013-]+(?:[\s-]+[^\s.:()\u2014\u2013-]+)??)\s*"
    r"(?P<description>\([^)]*\)(?:\s*[.:\u2014\u2013-]\s*\S.*)?)\s*[.:]?$",
    re.IGNORECASE,
)
# A label a panel with a description on its line may have: `1`, `4B`, `C`.
NUMBER_LIKE = re.compile(r"\d+[^\W\d_]?|[^\W\d_]")
# A Roman numeral, well formed: `IV`, `XII`, and not `IIX`. It names what it is on as written.
ROMAN_NUMERAL = re.compile(r"(?=.)M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")
# Dark Horse's `PAGE ONE (five panels)`. The label may be several words when they make a
# number, `PAGE TWENTY ONE`; the parenthetical may state the count, or be a note.
#
# Every part can match a given stretch in one way only, because a script is untrusted
# input and backtracking is not free. Words are split on whitespace alone: a word already
# takes a hyphen, so `TWENTY-ONE` is one word, and when a hyphen could also part two
# words, `PAGE !-!-!-…(` split in exponentially many ways before failing (CodeQL
# py/redos). The tail takes trailing space once, after whatever it follows, where three
# optional runs of it in a row made a long blank line cubic.
#
# Each word is as short as the line allows, as PANEL_HEADING's label is, so a closing full
# stop ends the heading rather than the label: `Page 4B.` is page `4B`, and
# `PAGE TWENTY ONE.` is twenty-one rather than a sentence. A full stop the line needs
# inside a word stays there, as in `PAGE 3.5`.
PAGE_HEADING = re.compile(
    r"^(?P<keyword>PAGE|PLANCHE)\s+(?P<label>[^\s:()]+?(?:\s+[^\s:()]+?)*?)\s*(?:\((?P<note>[^)]*)\)\s*)?(?:[.:]\s*)?$",
    re.IGNORECASE,
)
# `PAGE 1, PANEL 1`: both headings on one line, with a comma, a dash, a full stop, a colon or
# only a space between them. Each half is then read as the heading it is alone, and the line is
# a heading only when both labels are numbers: `Page three case closed` is prose. The
# second word of the page's label is taken only when the line needs it, `PAGE TWENTY ONE`.
PAGE_AND_PANEL = re.compile(
    r"^(?P<page>(?:PAGE|PLANCHE)\s+[^\s:.,()]+(?:\s+[^\s:.,()]+)??\s*(?:\([^)]*\)\s*)?)"
    r"(?:[,.:;\u2014\u2013-]\s*)?(?P<panel>(?:PANEL|CASE|VIGNETTE)\s.*)$",
    re.IGNORECASE,
)
# `PAGES TWO-THREE (double-page spread)`, `PLANCHES 2-3`: a spread, whose two numbers
# `_spread` tells apart. Until a spread is a layout of its own, it is one page. `PAGE 2-3` is
# one too, by PAGE_HEADING.
SPREAD_HEADING = re.compile(
    r"^(?P<keyword>PAGES|PLANCHES)\s+(?P<label>[^\s:()][^:()]*)(?:\((?P<note>[^)]*)\)\s*)?[.:]?$",
    re.IGNORECASE,
)
# What stands between the two numbers of a spread. `TWENTY-ONE` holds a hyphen too, so each
# is tried in turn.
SPREAD_SEPARATOR = re.compile(r"[-\u2013\u2014/&,]|\s(?:AND|TO|ET|À)\s", re.IGNORECASE)
# A heading's word in capitals and a number, on a line that is no heading for want of a
# separator, or of a label Scenet reads: `PANEL 2 Maya climbs.`, `PLANCHE 2-3`.
UNREAD_HEADING = re.compile(
    r"^(?P<keyword>PAGES?|PLANCHES?|PANEL|CASE|VIGNETTE)\s+#?(?P<label>[0-9]+|[^\W\d_]+)"
)
# The first number of a label that is more than one, `2-3-4`.
LEADING_DIGITS = re.compile(r"\d+")
# A page heading's word, whatever follows it.
PAGE_WORD = re.compile(r"^(?:PAGE|PLANCHE)S?\b", re.IGNORECASE)
# A panel heading's word, whatever follows it.
PANEL_WORD = re.compile(r"^(?:PANEL|CASE|VIGNETTE)\b", re.IGNORECASE)
# The count in a PAGE heading's parenthetical: `five panels`, `1 panel`, `six cases`.
PANEL_COUNT = re.compile(
    r"^(?P<count>\w+(?:[\s-]\w+)*)\s+(?:panels?|cases?|vignettes?)$", re.IGNORECASE
)
# Markdown a writer may put around a label: `## PANEL 2`, `**PANEL 2**`, `**ALICE:**`.
MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+")
BOLD_LABEL = re.compile(r"^(\*\*|__)(\S(?:.*?\S)?)\1(.*)$")
# A Markdown horizontal rule, `---` or `* * *`, which reads as the blank line it looks like.
# `--` is two hyphens, Dark Horse's carry-over mark, and is not one.
HORIZONTAL_RULE = re.compile(r"^([-*_])(?:[ \t]*\1){2,}$")
DIRECTIVE = re.compile(r"^@(\w+)\s*:\s*(.+)$")
# `@x-note: ...`: an extension, which a tool writes and Scenet ignores, as it ignores an
# `x-` key in any mapping (#357). A directive is one of the panel's keys.
EXTENSION_DIRECTIVE = re.compile(rf"^@{re.escape(EXTENSION_PREFIX)}[^\s:]*\s*:")
# `@shot medium_shot`, `@Shot:`: a directive without its colon, or without its value. Only a
# directive's own name is one: `@claire_draws` is somebody's.
UNREAD_DIRECTIVE = re.compile(r"^@(?P<key>[A-Za-z]+)(?![\w-])")
# A cue is a character name in capitals, then any parentheticals -- `BOB (OP) (whisper)`, or
# one with commas, `BOB (OP, whisper)` -- and an optional colon. Any letter may start it,
# not only A to Z: `HÉLÈNE` is a name in capitals, and her lines used to be filed as prose.
# Whether the letters are capitals is `_looks_like_a_cue`'s test.
CUE = re.compile(r"^([^\W\d_][\w '.-]*?)\s*((?:\([^)]*\)\s*)*):?\s*$")
# A cue with its line after the colon: `ALICE: Hello.` Dialogue only when the name is in the
# panel's cast -- a writer's `NOTE: redraw this` is not -- or, in capitals, a note says why
# it was not.
#
# The name ends on something other than space, so the run after it is the `\s*`'s alone:
# when both could take it, a long gap was quadratic. A name never kept a trailing space
# anyway -- the shortest name was always preferred. CUE has the same shape, but only ever
# reads a line of forty characters or fewer.
INLINE_CUE = re.compile(
    r"^(?P<name>[^\W\d_](?:[\w '.-]*?[\w'.-])?)\s*(?P<mods>(?:\([^)]*\)\s*)*):\s*(?P<text>\S.*)$"
)
# `CAPTION: Midnight.`, `CAP (monologue):` with the text under it, and Dark Horse's
# `CAP/CHARACTER`, a caption carrying a character's speech. The text follows the colon, or
# runs on the lines under the label to a blank line. `CAPTAIN` is not `CAP`.
#
# No run of space here can be taken by two parts, for the reason PAGE_HEADING gives: the
# speaker and the text end on something other than space, and the space that ends the
# line is taken by whatever comes last rather than once more after it. A speaker of
# nothing but space, `CAP/ :`, is still one space, as it always was.
CAPTION_LABEL = re.compile(
    r"^(?:CAPTION|CAP|R[EÉ]CITATIF|NARRATIF|CARTOUCHE)(?!\w)\s*(?:/\s*(?P<speaker>[^():/]*?[^():/\s]|\s)\s*)?(?P<mods>(?:\([^)]*\)\s*)*)"
    r"(?:(?P<colon>:)\s*(?P<text>(?:.*\S)?)\s*)?$",
    re.IGNORECASE,
)
# `SFX: BLAM`, optionally `SFX (BOB, large): BLAM` -- who it comes from, how loud. The
# sound on the same line.
#
# Space is taken once after each part rather than before and after an optional one, for
# the reason PAGE_HEADING gives: two optional runs in a row made a long line quadratic
# here, and three made the bare form below cubic.
SFX_LINE = re.compile(r"^(?:SFX|ONOMATOP[EÉ]E)\s*(?:\(([^)]*)\)\s*)?:\s*(.+)$", re.IGNORECASE)
# Dark Horse's form: `SFX:` as a cue, the sound on the next line. Without this it is a
# character called SFX, and the sound would be lettered in a balloon.
BARE_SFX = re.compile(r"^(?:SFX|ONOMATOP[EÉ]E)\s*(?:\(([^)]*)\)\s*)?(?::\s*)?$", re.IGNORECASE)
# Blambot: "Each item in the lettering area should be numbered." `1. ALICE:`, `2) CAP:`.
BALLOON_NUMBER = re.compile(r"^\d+[.)]?\s+")

# `1. Wide shot of the pier.`: a panel numbered with no heading, in a script that has none.
NUMBERED_ITEM = re.compile(r"^(?P<number>\d+)[.)]\s+\S")

# Parentheticals a letterer would act on. Anything else is a performance note for the
# artist and is not something the compiler can represent.
KIND_MODIFIERS = {
    "whisper": BalloonKind.WHISPER,
    "whispering": BalloonKind.WHISPER,
    "shout": BalloonKind.SHOUT,
    "shouting": BalloonKind.SHOUT,
    "yell": BalloonKind.SHOUT,
    "yelling": BalloonKind.SHOUT,
    "thought": BalloonKind.THOUGHT,
    "thinking": BalloonKind.THOUGHT,
    # Dark Horse's `(burst)`; Blambot: "(BURST), meaning the dialogue is shouted and should
    # be in a burst balloon".
    "burst": BalloonKind.SHOUT,
    # French: a *bulle de pensée* is a thought balloon (Blankcomic's script example).
    "pensée": BalloonKind.THOUGHT,
    "pensee": BalloonKind.THOUGHT,
    # The BnF's *Les bulles de la BD*: a dotted outline when a character "murmure", and
    # *chuchoter* is to murmur (Larousse). A shout for one who "crie fort".
    "murmure": BalloonKind.WHISPER,
    "murmuré": BalloonKind.WHISPER,
    "chuchoté": BalloonKind.WHISPER,
    "chuchote": BalloonKind.WHISPER,
    "cri": BalloonKind.SHOUT,
    "crié": BalloonKind.SHOUT,
    "crie": BalloonKind.SHOUT,
}

# A voice over: Blambot's "CAPTION (VOICE OVER), meaning the character is speaking, but is
# not in the location shown in the current panel". On a cue, the line is a spoken caption by
# that character; on a caption, it is the spoken kind.
VOICE_OVER = {"v.o.", "vo", "voice over", "voice-over", "voiceover"}

# Off panel: Dark Horse's `(OP)`, Blambot's `(OFF)`, the screenplay's `(O.S.)` and its older
# spelling `(O.C.)`. The speaker is in the scene but not in the frame.
OFF_PANEL = {
    "op",
    "off",
    "o.s.",
    "os",
    "o.c.",
    "oc",
    "off-panel",
    "off panel",
    "offpanel",
    # French cinema's *hors-champ*, out of the frame.
    "hors champ",
    "hors-champ",
}

# Dark Horse's `(small)`, and `(weak)`, which Blambot reads as "dialogue should be
# diminished": smaller type. Comicraft's weak lettering is also erratic; that hand is
# not drawn.
SMALL_TYPE = {
    "small",
    "weak",
    # The BnF again: type smaller than the rest reads as a character who "parle bas".
    "à voix basse",
    "a voix basse",
    "voix basse",
}

# The side of the frame an off-panel speaker is on, when a cue names it: `(OP, left)`.
SIDES = {side.value: side for side in Side}

# Labels a line starts with that are never a speaker: a cast member called `CAP` would be
# read as a caption every time it spoke. Compared without regard to case. Reserved in YAML
# too, as every identifier's grammar reserves them (`scenet.identifiers`).
RESERVED_NAMES = frozenset(LABEL_WORDS)

# Quotation marks a writer puts around speech, which the compiler adds itself where they
# belong. Spelled as code points, so no editor turns one into another.
_DOUBLE_QUOTE = '"'
_OPENING_QUOTES = (_DOUBLE_QUOTE, chr(0x201C), chr(0x00AB))
_CLOSING_QUOTES = (_DOUBLE_QUOTE, chr(0x201D), chr(0x00BB))
_QUOTE_PAIRS = tuple(zip(_OPENING_QUOTES, _CLOSING_QUOTES, strict=True))
# French typography spaces the inside of guillemets, often with a no-break space.
_QUOTE_SPACE = " " + chr(0x00A0) + chr(0x202F)

# `(CONT'D)` and its French `(SUITE)`: the speech goes on from the last balloon, which asks
# nothing of the letterer. Compared folded.
CONTINUES = {"cont d", "contd", "cont", "continued", "suite"}

# A pause, which an actor plays and a letterer never letters. A closed list, compared folded:
# any other parenthetical inside a line may be something said.
BEATS = {"beat", "a beat", "long beat", "pause", "un temps", "temps"}

# A line that says a panel is silent on purpose, so that nothing is taken for missing. Folded.
SILENT_MARKS = {
    "no copy",
    "no dialogue",
    "no dialog",
    "silent",
    "silent panel",
    "muette",
    "case muette",
    "sans texte",
    "sans paroles",
}

# Other words writers use for `CAPTION` and `SFX`. Unlike those they are nobody's reserved
# name: where the panel casts somebody called `SOUND`, `SOUND: Hello.` is their line.
OTHER_LABELS = {"narration": "CAPTION", "fx": "SFX", "sound": "SFX"}
OTHER_LABEL = re.compile(
    r"^(?P<word>NARRATION|FX|SOUND)(?!\w)\s*(?:/\s*(?P<speaker>[^():/]*?[^():/\s])\s*)?"
    r"(?P<mods>(?:\([^)]*\)\s*)*)(?:(?P<colon>:)\s*(?P<text>.*))?$",
    re.IGNORECASE,
)

# A parenthetical alone on its line, `(whispering)`, and one that is a whole sentence,
# `(He's lying.)`, which is something said.
ASIDE = re.compile(r"^\([^()]*\)$")
SENTENCE_END = re.compile(r"[.!?\u2026]\s*\)$")
# A parenthetical inside a line, to look for a pause in.
INNER_ASIDE = re.compile(r"\((?P<words>[^()]*)\)\s*")
# Between the names of a cue for several speakers, `MAYA & THEO`.
JOINT = re.compile(r"\s*[&/+,]\s*")
# A name and a colon with something after it, in prose: `Junior: Die, you dirty rat!`.
NAMED_LINE = re.compile(r"^(?P<name>[^\W\d_][\w'-]*(?: [\w'-]+){0,2})\s?:\s?\S")

# The parenthetical on a CAPTION line, which says what the box is doing. Spelled the
# same as the IR's own vocabulary, since a writer typing `(monologue)` means the thing
# the letterers call a monologue.
CAPTION_KINDS = {kind.value: kind for kind in CaptionKind}

# How loud an SFX is, as its parenthetical may say.
SFX_SIZES = {size.value: size for size in SfxSize}

# The *échelle des plans*, rung for rung against `shot_types.md`, compared folded. *Gros
# plan* is cut above the shoulders, at the face (BnF, *Créer une BD*; Ac-Lyon; French
# Wikipedia's ladder puts *plan rapproché épaule* between it and *plan rapproché*), so it is
# `big_close_up`, and the shoulders' own rung is `close_up`. OQLF puts *gros plan* at the
# shoulders; that divergence is recorded in `write_a_comic_script.md`. *Plan général* and
# *plan italien* are left out rather than collapse two rungs into one.
FRENCH_SHOTS = {
    "plan d ensemble": "long_shot",
    "pe": "long_shot",
    "plan moyen": "full_shot",
    "pm": "full_shot",
    "plan americain": "cowboy_shot",
    "pa": "cowboy_shot",
    "plan rapproche taille": "medium_shot",
    "plan mi moyen": "medium_shot",
    "prt": "medium_shot",
    "pmm": "medium_shot",
    "plan rapproche poitrine": "medium_close_up",
    "plan rapproche": "medium_close_up",
    "prp": "medium_close_up",
    "pr": "medium_close_up",
    "plan rapproche epaule": "close_up",
    "plan epaule": "close_up",
    "gros plan": "big_close_up",
    "gp": "big_close_up",
    "tres gros plan": "extreme_close_up",
    "tgp": "extreme_close_up",
}

# *Plongée* looks down on the subject, *contre-plongée* up at it.
FRENCH_ANGLES = {
    "plongee": "high",
    "contre plongee": "low",
    "angle normal": "eye_level",
}

# Directives that name a camera property rather than a top-level panel key.
CAMERA_DIRECTIVES = {"shot", "angle"}

# Every name a directive may have: a panel's own keys, but for its script, which the cues write,
# and its direction, which the front matter does.
_DIRECTIVE_KEYS = (
    frozenset(PanelIR.model_fields) - {"script", DIRECTION_KEY} - frozenset(DOCUMENT_KEYS)
) | {*CAMERA_DIRECTIVES, OVER_KEY, "tiers"}

# Page numbers as scripts spell them. Dark Horse's format writes `PAGE ONE`, and a page
# that repeats its panel numbers is named after the page, so `PAGE TWO` has to give the
# `2` a writer would say aloud. A closed table rather than a dependency: page counts are
# small, and the runtime is eight packages on purpose.
_UNIT_WORDS = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_TEN_WORDS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_UNITS = {word: value for value, word in enumerate(_UNIT_WORDS)}
_TENS = {word: 10 * value for value, word in enumerate(_TEN_WORDS, start=2)}


# French numbers to twenty, for `PLANCHE UNE` and `(six cases)`: a page holds no more.
_FRENCH_NUMBERS = {
    word: value
    for value, word in enumerate(
        (
            "zero",
            "un",
            "deux",
            "trois",
            "quatre",
            "cinq",
            "six",
            "sept",
            "huit",
            "neuf",
            "dix",
            "onze",
            "douze",
            "treize",
            "quatorze",
            "quinze",
            "seize",
            "dix sept",
            "dix huit",
            "dix neuf",
            "vingt",
        )
    )
} | {"une": 1}


def _folded(text: str) -> str:
    """Text as French names are compared, so a writer's spelling need not be exact.

    Lower case, no accents, no apostrophes, hyphens or full stops, single spaces.

    Example:
        >>> from scenet.frontends.script_front import _folded
        >>> _folded("Plan d'Ensemble"), _folded("contre-plongée"), _folded("P.A.")
        ('plan d ensemble', 'contre plongee', 'pa')
    """
    decomposed = unicodedata.normalize("NFD", text.lower())
    plain = "".join(character for character in decomposed if not unicodedata.combining(character))
    for mark in ("'", chr(0x2019), "-"):
        plain = plain.replace(mark, " ")
    return " ".join(plain.replace(".", "").split())


@dataclass
class _PanelDraft:
    """One panel being accumulated as the script is read.

    A typed accumulator rather than a bare dict: the script body contributes several
    kinds of thing -- dialogue, captions, directives, prose -- and keeping them apart
    until the end makes it obvious that prose is never interpreted: it reaches the
    compiler only as the panel's `description`, which nothing is drawn from.
    """

    #: The file line of the PANEL heading, which is where a fault found only once the
    #: whole panel is assembled -- a bad `@shot:` value, say -- gets reported.
    line: int
    #: What follows `PANEL`: `1` for `PANEL 1`.
    label: str
    #: The page it is on, as `_page_label` reads the PAGE heading above it, or `None`
    #: before the first one. Only used to tell apart panels whose labels repeat.
    page: str | None = None
    settings: dict[str, Any] = field(default_factory=dict)
    camera: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    description: list[str] = field(default_factory=list)
    #: The file line each event was written on, in step with `events`: a cue's line for
    #: a speech, not the line of its text, since the cue is what names the speaker.
    event_lines: list[int] = field(default_factory=list)
    #: Where each directive was written, by the path in the panel it sets: `("camera",
    #: "shot")` for `@shot:`, `("setting",)` for `@setting:`.
    directive_lines: dict[tuple[str, ...], int] = field(default_factory=dict)
    #: The file line each line of `description` was written on, in step with it.
    description_lines: list[int] = field(default_factory=list)
    #: Where each member of an `@cast:` written as a list was, by its path in the panel.
    listed: dict[tuple[str | int, ...], tuple[str | int, ...]] = field(default_factory=dict)
    #: The lines that say the panel is silent, `NO COPY`, and whether each looks like a cue.
    silent: list[tuple[str, int, bool]] = field(default_factory=list)
    #: The events an `(OP)` on a line of its own, or joined by a semicolon, put off panel, and
    #: where it is. Such a mark never makes a script fail: see `_settle_off_panel`.
    asides_off: dict[int, tuple[str, int]] = field(default_factory=dict)
    #: The sounds written `FX (THEO)`, by event. Such a name never makes a script fail: see
    #: `_without_loose_sources`.
    loose_sources: set[int] = field(default_factory=set)
    #: The lettering with words between stars, by event, the line that holds them, and the first.
    starred: list[tuple[int, int, str]] = field(default_factory=list)

    def describe(self, prose: str, line: int) -> None:
        """Add a line of prose, remembering the line it was written on."""
        self.description.append(prose)
        self.description_lines.append(line)

    def add(self, event: dict[str, Any], line: int) -> None:
        """Append an event, remembering the line it was written on."""
        self.events.append(event)
        self.event_lines.append(line)

    def line_of(self, loc: tuple[str | int, ...]) -> int:
        """The file line that holds whatever `loc`, a path within the panel, points at.

        An event is on its own line, and a value a directive set is on the directive's.
        Anything else -- the front matter's cast, say -- was not written in this panel,
        and is reported at its heading.

        Example:
            >>> from scenet.frontends.script_front import _PanelDraft
            >>> draft = _PanelDraft(line=4, label="1")
            >>> draft.add({"say": {}}, 6)
            >>> draft.directive_lines[("camera", "shot")] = 5
            >>> [
            ...     draft.line_of(loc)
            ...     for loc in [("script", 0, "say", "by"), ("camera", "shot"), ("cast", "A", "at")]
            ... ]
            [6, 5, 4]
        """
        return _line_of(loc, self.line, self.event_lines, self.directive_lines)

    def as_document(self) -> dict[str, Any]:
        """The panel as a document, its prose as its `description`.

        The prose is never interpreted -- nothing is drawn from it -- but it is already a
        text rendering of the panel, which is what a reader who cannot see it needs. Its
        lines are one paragraph, with the Markdown markers a writer may have put round a
        word taken off. A `@description:` directive says something else, and wins.
        """
        document: dict[str, Any] = dict(self.settings)
        if self.camera:
            document["camera"] = {**document.get("camera", {}), **self.camera}
        document["script"] = self.events
        if self.description and DESCRIPTION_KEY not in document:
            document[DESCRIPTION_KEY] = _without_markdown(" ".join(self.description))
        return document


def _line_of(
    loc: tuple[str | int, ...],
    heading: int,
    events: Sequence[int],
    directives: Mapping[tuple[str, ...], int],
) -> int:
    """The line an event or a directive is on, or else the panel's heading: `line_of`."""
    event = loc[1] if len(loc) > 1 and loc[0] == "script" else None
    if isinstance(event, int) and 0 <= event < len(events):
        return events[event]
    written = [key for key in directives if loc[: len(key)] == key]
    if written:
        return directives[max(written, key=len)]
    return heading


#: A cue is short, or a description in capitals would be one.
LONGEST_CUE = 40


def _long_cue(line: str) -> str | None:
    """The name of a cue made long by its parentheticals alone, or None if it is not one.

    `MAYA (whispering, to herself, on the stairs)` is a cue only when `MAYA` is cast, which
    the caller knows: `THE LAMP (old, cracked, and dark for thirty years)` is as long.
    """
    if len(line) <= LONGEST_CUE:
        return None
    name, opening, rest = line.partition("(")
    if not opening or not _looks_like_a_cue(name.strip()):
        return None
    return name.strip() if re.fullmatch(r"(?:[^()]*\)\s*(?:\(|(?=:?$)))+:?", rest) else None


def _looks_like_a_cue(line: str) -> bool:
    """Whether a line is a character cue rather than prose.

    Cues are conventionally set in capitals, which is the only signal available, so
    the line must also be short to avoid mistaking a shouted description for a cue.

    Only the *name* is tested for capitals. The parenthetical is a performance note
    and is conventionally lower case -- `BOB (whisper)` is a cue, and testing the
    whole line would silently drop every piece of modified dialogue in the script.

    A line that opens like a heading, `PLANCHE 2-3`, is nobody's name, and is noted as a
    heading that is not read.
    """
    if not line or len(line) > LONGEST_CUE or _unread_heading(line) is not None:
        return False
    match = CUE.match(line)
    if not match:
        return False
    letters = [character for character in match.group(1) if character.isalpha()]
    return bool(letters) and all(character.isupper() for character in letters)


def _split_front_matter(text: str, source: Path | None) -> tuple[dict[str, Any], str, int]:
    """Peel off the YAML front-matter block, if there is one.

    Returns:
        The front matter, the body after it, and how many lines of the file the front
        matter occupied -- so a fault in the body can be reported against the line a
        person sees in their editor, not against the line within the body.
    """
    match = FRONT_MATTER.match(text)
    if not match:
        return {}, text, 0
    consumed = text.count("\n", 0, match.end())
    # Read with one empty line for each line of the file above it, so every line YAML
    # names -- a repeated key's, a syntax error's, in its message as in its mark -- is the
    # file's, not the block's (#261).
    padded = "\n" * text.count("\n", 0, match.start(1)) + match.group(1)
    try:
        loaded = load(padded)
    except ProfileError as exc:
        # The cast is what usually repeats.
        raise ScriptSyntaxError(
            f"line {exc.line}: in the front matter, {exc.summary}",
            source=source,
            line=exc.line,
            rule=exc.rule,
            columns=(exc.column, exc.end_column) if exc.end_line == exc.line else None,
        ) from exc
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        line = mark.line + 1 if mark is not None else None
        raise ScriptSyntaxError(
            f"{f'line {line}: ' if line else ''}invalid front matter: {describe(exc)}",
            source=source,
            line=line,
            rule="syntax",
        ) from exc
    if loaded is None:
        return {}, text[match.end() :], consumed
    if not isinstance(loaded, dict):
        raise ScriptSyntaxError("front matter must be a mapping", source=source)
    # Nothing past here reads an extension key, at any depth.
    return stripped(loaded), text[match.end() :], consumed


#: More than any count a script holds: what a number of more than nine digits reads as.
_TOO_MANY = 10**9


def _count(digits: str) -> int:
    r"""The number a run of decimal digits spells, or `_TOO_MANY` for one that large or larger.

    Python reads no integer of more than 4,300 digits, and an author may write one. The
    digits may be any script's, as `\d` and `int` take them.

    Example:
        >>> from scenet.frontends.script_front import _count
        >>> _count("007"), _count("9" * 5000)
        (7, 1000000000)
    """
    spelled = "".join(str(unicodedata.decimal(digit)) for digit in digits).lstrip("0")
    return int(spelled or "0") if len(spelled) <= 9 else _TOO_MANY


def _number_value(token: str) -> int | None:
    """The number a page or panel label spells, if it spells one.

    Digits, or English number words up to ninety-nine, however they are joined: `TWO`,
    `twenty-one`, `TWENTY ONE`. A number no page could count to is `_TOO_MANY`.

    Example:
        >>> from scenet.frontends.script_front import _number_value
        >>> [_number_value(token) for token in ("TWO", "twenty-one", "Twenty One", "07", "3A")]
        [2, 21, 21, 7, None]
    """
    if token.isascii() and token.isdigit():
        return _count(token)
    french = _FRENCH_NUMBERS.get(" ".join(_folded(token).split()))
    if french is not None:
        return french
    words = token.lower().replace("-", " ").split()
    if len(words) == 1 and words[0] in _UNITS:
        return _UNITS[words[0]]
    if len(words) == 1:
        return _TENS.get(words[0])
    if len(words) == 2 and words[0] in _TENS and 1 <= _UNITS.get(words[1], 0) <= 9:
        return _TENS[words[0]] + _UNITS[words[1]]
    return None


def _number_label(token: str) -> str:
    """How a page or a panel is named.

    Digits are read as a number, so `07` and `7` are one page. English number words --
    `TWO`, `twenty-one` -- become the digits a writer would say aloud, so `Panel One` and
    `PANEL 1` are the same panel. Anything else, `3A` say, is kept exactly as written.

    Example:
        >>> from scenet.frontends.script_front import _number_label
        >>> [_number_label(token) for token in ("TWO", "twenty-one", "07", "3A")]
        ['2', '21', '7', '3A']
    """
    if token.isascii() and token.isdigit():
        # Read as text, so a number of any length is a label like any other.
        return token.lstrip("0") or "0"
    value = _number_value(token)
    return token if value is None else str(value)


#: The name the highlighting tests have always read page labels with.
_page_label = _number_label


#: Markdown's markers round a word: `**bold**` and `__bold__`, then `*italic*` and
#: `_italic_`. Only round a word, so `snake_case` and `2*3*4` keep theirs.
_MARKDOWN_EMPHASIS = (
    re.compile(r"(?<![\w*])\*\*(?=\S)(.+?)(?<=\S)\*\*(?![\w*])"),
    re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)"),
    re.compile(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])"),
    re.compile(r"(?<!\w)_(?=\S)(.+?)(?<=\S)_(?!\w)"),
)


def _without_markdown(prose: str) -> str:
    """Prose with the emphasis markers taken off, which a screen reader would read out.

    Example:
        >>> from scenet.frontends.script_front import _without_markdown
        >>> _without_markdown("**Alice** looks _up_ at *Bob*, past snake_case and 2*3*4.")
        'Alice looks up at Bob, past snake_case and 2*3*4.'
    """
    for pattern in _MARKDOWN_EMPHASIS:
        prose = pattern.sub(r"\1", prose)
    return prose


def _check_prose(prose: str, number: int, source: Path | None) -> str:
    """A line of prose, refused at its own line if an SVG cannot hold it.

    Prose was never written anywhere, so a stray control character in it was harmless. It
    is the panel's description now, which goes into the SVG; reported here, the finding
    names the line it is on rather than the panel's heading.
    """
    # Whitespace first, as the description itself is read: Word's U+000B is a space.
    problem = unholdable(" ".join(prose.split()))
    if problem is not None:
        raise ScriptSyntaxError(
            f"line {number}: this panel's description {problem}",
            source=source,
            line=number,
        )
    return prose


def _recognisable(line: str) -> str:
    """A line with the Markdown a writer may have put around its label taken off.

    Writers keep scripts in Markdown, so `## PANEL 2` and `**PANEL 2**` are headings, and
    `**ALICE:**` a cue. The markers are stripped, then the convention is read; this is
    only what a line is recognised as, and the text itself is never rewritten.

    Example:
        >>> from scenet.frontends.script_front import _recognisable
        >>> [_recognisable(line) for line in ("## PANEL 2", "**ALICE:** Hi.", "__PANEL 3__")]
        ['PANEL 2', 'ALICE: Hi.', 'PANEL 3']
    """
    line = MARKDOWN_HEADING.sub("", line)
    bold = BOLD_LABEL.match(line)
    if bold is not None:
        line = (bold.group(2) + bold.group(3)).strip()
    return line


@dataclass(frozen=True, slots=True)
class _PageHeading:
    """A PAGE heading: its name, as written and as read, and the count it promises."""

    keyword: str
    label: str
    written: str
    count: int | None = None
    count_text: str = ""
    #: Any other parenthetical, `(at night)`: a note on the page, kept as written.
    note: str = ""
    #: The two numbers its label joins, `PAGE 2-3` or `PAGE 4-9`, if it does.
    numbers: tuple[int, int] | None = None
    #: Whether a sentence may go on so, `pages 4 and 5.` (`_Headings`).
    longer: bool = False


def _read_page_heading(line: str) -> _PageHeading | None:
    """Read a PAGE heading, or return None if the line is not one.

    Dark Horse's `PAGE ONE (five panels)`: the parenthetical states how many panels the
    page has. Any other parenthetical -- `(splash)` -- is a note for the artist, kept as a
    note on the page. A label of several words is a heading only when the words make a
    number, `PAGE TWENTY ONE`, or two; `PAGE THREE IS WHERE IT BEGINS` is not one.

    `PAGE` always opens one page: `PAGE 2-3` is a spread, and `PAGE 4-9` a page of that name.
    `PAGES` opens a spread alone, since `Pages 1-22` is how long a script is.
    """
    match = PAGE_HEADING.match(line)
    if match is None:
        return _read_pages_heading(line)
    written, keyword = match.group("label"), match.group("keyword")
    several = any(character.isspace() for character in written)
    # `Page 1/22` is the first of 22, and one page.
    numbers = None if {"/", ","} & {*written} else _two_numbers(written)
    if (
        (several or keyword.upper() != "PAGE")
        and numbers is None
        and _number_value(written) is None
        and not NUMBER_LIKE.fullmatch(written)
        and not _is_roman(written, keyword)
    ):
        return None
    count, count_text, note = _parenthetical(match.group("note"))
    return _PageHeading(
        keyword=keyword,
        label=_number_label(written) if numbers is None else f"{numbers[0]}-{numbers[1]}",
        written=written,
        count=count,
        count_text=count_text,
        note=note,
        numbers=numbers,
        longer=several and numbers is not None,
    )


def _is_roman(label: str, keyword: str) -> bool:
    """Whether a label is a Roman numeral, in capitals as `Page IV`, or all lower, `page iv`.

    `Page mix` is prose, though `MIX` is 1009.
    """
    return ROMAN_NUMERAL.fullmatch(label.upper() if keyword.islower() else label) is not None


def _parenthetical(written: str | None) -> tuple[int | None, str, str]:
    """What a PAGE heading's parenthetical says: a count and its words, or a note.

    Example:
        >>> from scenet.frontends.script_front import _parenthetical
        >>> [_parenthetical(text) for text in ("five panels", "at night", None)]
        [(5, 'five panels', ''), (None, '', '(at night)'), (None, '', '')]
    """
    words = (written or "").strip()
    stated = PANEL_COUNT.match(words)
    count = _number_value(stated.group("count")) if stated is not None else None
    if count is not None:
        return count, words, ""
    return None, "", f"({words})" if words else ""


def _read_pages_heading(line: str) -> _PageHeading | None:
    """Read `PAGES TWO-THREE`, a spread, or return None if the line is not one.

    It is one page, named by both its numbers, as `PAGE 2-3` is.
    """
    match = SPREAD_HEADING.match(line)
    numbers = _spread(match.group("label")) if match is not None else None
    if match is None or numbers is None:
        return None
    count, count_text, note = _parenthetical(match.group("note"))
    return _PageHeading(
        keyword=match.group("keyword"),
        label=f"{numbers[0]}-{numbers[1]}",
        written=match.group("label").strip().rstrip(".").rstrip(),
        count=count,
        count_text=count_text,
        note=note,
        numbers=numbers,
        longer=True,
    )


def _spread(label: str) -> tuple[int, int] | None:
    """The two pages a spread's label names, or None: they follow each other, `2-3`.

    `Pages 1-22` on a title page is how long the script is, and `PAGES 4-9` six pages.

    Example:
        >>> from scenet.frontends.script_front import _spread
        >>> [_spread(text) for text in ("TWO-THREE", "2 AND 3", "TWENTY-TWENTY-ONE", "4-9")]
        [(2, 3), (2, 3), (20, 21), None]
    """
    numbers = _two_numbers(label)
    return numbers if numbers is not None and numbers[1] == numbers[0] + 1 else None


def _two_numbers(label: str) -> tuple[int, int] | None:
    """The two numbers a label joins, `4-9`, the second the greater. None for any other.

    `VINGT-DEUX`, a number Scenet does not read, is not the pages 20 and 2.
    """
    label = label.strip().rstrip(".")
    if len(label) > _LONGEST_SPREAD or _number_value(label) is not None:
        return None
    for separator in SPREAD_SEPARATOR.finditer(label):
        first = _number_value(label[: separator.start()].strip())
        last = _number_value(label[separator.end() :].strip())
        if first is not None and last is not None and first < last < _TOO_MANY:
            return first, last
    return None


#: No spread's label is longer: `SEVENTY-SEVEN AND SEVENTY-EIGHT` is 31 characters.
_LONGEST_SPREAD = 40


@dataclass(frozen=True, slots=True)
class _Heading:
    """What a line set as a heading would open, wherever it stands: a page, a panel or both."""

    page: _PageHeading | None = None
    draft: _PanelDraft | None = None
    #: Whether a sentence may go on so: `PANEL 2 (wide)`, `PANEL TWENTY ONE`, `PAGES 2-3`.
    longer: bool = False
    #: The word the line opens with, as written.
    keyword: str = ""

    @property
    def labels(self) -> list[str]:
        """The names of what it opens."""
        return [opened.label for opened in (self.page, self.draft) if opened is not None]

    @property
    def numbered(self) -> bool:
        """Whether each has a number: `2`, `4B`, `2-3` or `IV`, but not `A`."""
        return all(
            any(character.isdigit() for character in label) or _is_roman(label, self.keyword)
            for label in self.labels
        )

    @property
    def is_word(self) -> bool:
        """Whether its label is a word, `PAGE ALPHA`: no number, nor the one letter of `PANEL A`."""
        return not self.numbered and any(len(label) > 1 for label in self.labels)


@dataclass(slots=True)
class _Headings:
    """Which lines of a script are headings, asked of each in turn.

    A sentence wrapped by hand may go on with a heading's words, so where a line stands and
    how it is set both count:

    - `PAGE 2` and `PANEL 2`, alone or with a description after a full stop, are headings
      wherever they stand, and so is `Panel two`, or `panel 2` in Markdown, `## panel 2`.
    - The longer forms -- `PANEL 2 (wide)`, `PANEL TWENTY ONE`, `PAGES 2-3`, `PAGE 1, PANEL 2`
      -- are never one in a speech: `Case six (the empty one).` under a cue is what somebody
      says. A blank line ends a speech.
    - A number may be Roman, `Page IV`, in capitals unless the whole heading is not.
    - In lower case, `pages 4 and 5.`, a line is one only with a number, and with nothing but a
      blank line or a heading above it.
    - A label that is a word, `PAGE ALPHA`, asks for `PAGE` in capitals: `Page turn.` is prose.

    It is worked out from the text alone, so that the scan for casts and the reading of the
    panels open the same ones.
    """

    #: The page open, which a panel heading alone is on.
    page: str | None = None
    #: Whether a panel is open, outside of which nothing is spoken.
    in_panel: bool = False
    #: Whether the line above is not blank and is no heading.
    started: bool = False
    #: Whether a cue or a caption's label is above, with no blank line since.
    speech: bool = False

    def blank(self) -> None:
        """A blank line: a paragraph or a speech ends."""
        self.started = self.speech = False

    def read(self, written: str, number: int) -> tuple[_PageHeading | None, _PanelDraft | None]:
        """The page and the panel a line opens; neither, if it is no heading."""
        line = _recognisable(written)
        heading = _find_heading(line, number, self.page)
        if heading is None or not self.opens(line, heading, marked=line != written):
            self.started = True
            if SFX_LINE.match(line):
                self.speech = False
            elif self.in_panel and _opens_speech(line):
                self.speech = True
            return None, None
        self.blank()
        self.in_panel = heading.draft is not None
        if heading.page is not None:
            self.page = heading.page.label
        return heading.page, heading.draft

    def opens(self, line: str, heading: _Heading, *, marked: bool) -> bool:
        """Whether a line set as a heading is one here. `marked` is with Markdown round it."""
        if heading.longer and self.speech:
            return False
        if heading.is_word:
            return _first_word(line).isupper()
        return marked or _has_capitals(line) or (heading.numbered and not self.started)

    def unread(self, written: str) -> str | None:
        """How to write a line that is no heading but looks like one, or None if it does not.

        Asked before `read`, which moves on to the next line.
        """
        line = _recognisable(written)
        marked = line != written
        heading = _find_heading(line, 0, self.page)
        if heading is None:
            return _heading_advice(line)
        if self.opens(line, heading, marked=marked):
            return None
        if heading.is_word:
            # `Page turn.` is a sentence, unless it stands as a heading does.
            alone = line[0].isupper() and (marked or not self.started)
            word = _first_word(line).upper()
            return f"If it is a heading, write '{word}' in capitals" if alone else None
        if heading.longer and self.speech:
            return "If it is a heading, a blank line above it makes it one"
        if not heading.numbered:
            return None
        return "If it is a heading, a blank line above it or a capital makes it one"


def _first_word(line: str) -> str:
    """The word a heading opens with, as written."""
    return line.split(maxsplit=1)[0]


def _has_capitals(line: str) -> bool:
    """Whether a heading's word, or each of its two, `Page 1, Panel 2`, has a capital."""
    both = PAGE_AND_PANEL.match(line)
    return line[:1].isupper() and (both is None or both.group("panel")[0].isupper())


def _opens_speech(line: str) -> bool:
    """Whether the lines under this one may be spoken, or lettered in a caption.

    Whoever is in the cast: a line set as a cue is taken for one, since a heading missed is
    noted, and words lost from a balloon are not.
    """
    rest = BALLOON_NUMBER.sub("", line)
    return (
        _looks_like_a_cue(rest)
        or _long_cue(rest) is not None
        or _other_label(rest, frozenset()) is not None
        or any(pattern.match(rest) for pattern in (INLINE_CUE, CAPTION_LABEL, BARE_SFX))
    )


def _find_heading(line: str, number: int, page: str | None) -> _Heading | None:
    """What a line set as a heading opens: a page, a panel, or both, `PAGE 1, PANEL 1`.

    `page` is the page already open, which a panel heading alone is on. Whether the line is a
    heading where it stands is for `_Headings` to say.
    """
    keyword = line.partition(" ")[0]
    both = PAGE_AND_PANEL.match(line)
    if both is not None:
        heading = _read_page_heading(both.group("page").strip())
        # Both labels are numbers here, whatever the keyword: `Page three panel layout` is prose.
        if heading is not None and not _Heading(page=heading, keyword=keyword).is_word:
            draft = _read_panel_heading(both.group("panel"), number, heading.label, strict=True)
            if draft is not None:
                return _Heading(page=heading, draft=draft, longer=True, keyword=keyword)
    heading = _read_page_heading(line)
    if heading is not None:
        return _Heading(page=heading, longer=heading.longer, keyword=heading.keyword)
    draft = _read_panel_heading(line, number, page)
    if draft is None:
        return None
    return _Heading(draft=draft, longer=_is_longer(line), keyword=keyword)


def _is_longer(line: str) -> bool:
    """Whether a panel's heading says more than a word and a number before its description."""
    bare = PANEL_HEADING.match(line)
    if PANEL_WITH_NOTE.match(line):
        return True
    if bare is not None:
        return len(bare.group("label").split()) > 1
    described = PANEL_WITH_DESCRIPTION.match(line)
    return described is not None and not described.group("label").isalnum()


def _read_panel_heading(
    line: str, number: int, page: str | None, *, strict: bool = False
) -> _PanelDraft | None:
    """Read a PANEL heading, opening the panel it names, or return None if it is not one.

    Dark Horse writes the description on the heading's own line, `Panel 1. Alice and Bob
    on a corner.`. With a description after it, the label must look like a number --
    digits, digits and a letter, one letter, or a number in words -- so that `Panel
    shows Alice.` stays the sentence it is. A note after the label, `PANEL 1 (wide)`, asks
    for the same and opens the description. `strict` asks it of a label alone too.
    """
    # A note first: a label alone takes any mark but a space, so `1(wide)` would be one.
    described = PANEL_WITH_NOTE.match(line)
    if described is None or not _is_a_number(described):
        bare = PANEL_HEADING.match(line)
        # `CASE` and `VIGNETTE` are words too: `CASE CLOSED` is a cue, not a panel.
        if bare is not None and (_is_a_number(bare) or (not strict and _is_one_word(bare))):
            return _PanelDraft(line=number, label=_number_label(bare.group("label")), page=page)
        described = PANEL_WITH_DESCRIPTION.match(line)
    if described is None or not _is_a_number(described):
        return None
    draft = _PanelDraft(line=number, label=_number_label(described.group("label")), page=page)
    draft.describe(described.group("description").strip(), number)
    return draft


def _is_a_number(heading: re.Match[str]) -> bool:
    """Whether a panel heading's label is a number: `2`, `4B`, `C`, `TWENTY ONE` or `IV`."""
    keyword, label = heading.group("keyword", "label")
    return (
        NUMBER_LIKE.fullmatch(label) is not None
        or _number_value(label) is not None
        or _is_roman(label, keyword)
    )


def _is_one_word(heading: re.Match[str]) -> bool:
    """Whether a heading is `PANEL` and any one word, which names a panel alone on its line."""
    return heading.group("keyword").upper() == "PANEL" and len(heading.group("label").split()) == 1


def _unread_heading(line: str) -> re.Match[str] | None:
    """How a line that is no heading opens like one: its word in capitals, and a number."""
    heading = UNREAD_HEADING.match(line)
    if heading is None:
        return None
    label = heading.group("label")
    # `PANEL I love.` is a sentence, and `PANEL II Maya climbs.` lacks its full stop.
    roman = len(label) > 1 and _is_roman(label, heading.group("keyword"))
    return heading if roman or _number_value(label) is not None else None


def _heading_advice(line: str) -> str | None:
    """How to write a line that opens like a heading, so that it is one; None for any other.

    What it says to write is read wherever the line stands, and names the panel or the pages
    the line does.
    """
    spread = SPREAD_HEADING.match(line) if line[:1].isupper() else None
    numbers = _two_numbers(spread.group("label")) if spread is not None else None
    heading = _unread_heading(line)
    if heading is None:
        return _pages_advice(line, numbers) if numbers is not None else None
    rest = line[heading.start("label") :]
    label, digits = _leading_label(rest), LEADING_DIGITS.match(rest)
    # `PANEL 2-3 The sea.` has digits, and no one number: what its first page or panel is.
    first = echo(_number_label(digits.group())) if label is None and digits is not None else None
    if heading.group("keyword") in {"PANEL", "CASE", "VIGNETTE"}:
        return _panel_advice(heading.group("keyword"), label, first)
    numbers = numbers or _leading_numbers(rest)
    if numbers is not None:
        return _pages_advice(line, numbers)
    if first is not None:
        return _one_heading_each(line, first)
    if label is None:
        return "Write its number in digits, alone on its line"
    return f"Write '{_page_word(line)} {echo(_number_label(label))}' alone on its line"


def _panel_advice(keyword: str, label: str | None, first: str | None) -> str:
    """How to write a panel's heading: `label` is its number, `first` the first of several."""
    if first is not None:
        return (
            "Give each panel a heading of its own, its number followed by a full stop, as "
            f"'{keyword} {first}. Maya climbs the stairs.'"
        )
    if label is None:
        return "Write its number in digits, with a full stop after it"
    written = f"{keyword} {_number_label(label)}"
    return f"Put a full stop after the number, as '{written}. Maya climbs the stairs.'"


def _page_word(line: str) -> str:
    """The word for one page in the language of a line that opens with it, or its plural."""
    return "PLANCHE" if line.upper().startswith("PLANCHE") else "PAGE"


def _pages_advice(line: str, numbers: tuple[int, int]) -> str:
    """How to write a heading that names two pages: a spread, or a heading for each page."""
    word, (first, last) = _page_word(line), numbers
    if last == first + 1:
        return f"Write '{word}S {first}-{last}' alone on its line, with a blank line above it"
    return _one_heading_each(line, str(first))


def _as_one_page(page: _PageHeading, numbers: tuple[int, int]) -> str:
    """What the note on a heading that joins two numbers says: a spread, or one page's name."""
    first, last = numbers
    named = f"{page.keyword} {echo(page.written)}"
    if last == first + 1:
        return (
            f"{named} is a spread, which is laid out as one page for now, named {page.label}: its "
            "panels share one page's tiers"
        )
    return (
        f"{named} is read as one page, named {page.label}. If it means pages {first} to {last}, "
        f"give each a heading, as '{_page_word(page.keyword)} {first}'"
    )


def _one_heading_each(line: str, first: str) -> str:
    """How to write pages that are no spread, `PAGES 4-9` or `PAGES 2-3-4`."""
    word = _page_word(line)
    return (
        f"Two pages in a row are a spread, as '{word}S 2-3'. Give any others a heading each, as "
        f"'{word} {first}'"
    )


def _leading_label(text: str) -> str | None:
    """The number a heading's label opens with: `2`, `1A`, `TWENTY ONE`. None if it is unclear.

    `VINGT-DEUX` is, since French numbers are read up to twenty: `VINGT` is not what it says.
    """
    words = [word.strip("#,;:.!?\u2026") for word in text[:_LONGEST_SPREAD].split()[:2]]
    if not words or _number_value(" ".join(words)) is not None:
        return " ".join(words) or None
    first = words[0]
    if first[:1].isdigit():
        return first if NUMBER_LIKE.fullmatch(first) else None
    joined = len(words) == 2 and _number_value(words[1]) is not None
    return first if _number_value(first) is not None and not joined else None


def _leading_numbers(text: str) -> tuple[int, int] | None:
    """The two numbers a line's text opens with, `2-3 The coast.`, the second the greater."""
    text = text[:_LONGEST_SPREAD]
    for separator in SPREAD_SEPARATOR.finditer(text):
        first = _number_value(text[: separator.start()].strip())
        last = _number_value(_leading_label(text[separator.end() :]) or "")
        if first is not None and last is not None and first < last < _TOO_MANY:
            return first, last
    return None


@dataclass(frozen=True, slots=True)
class ScriptNote:
    """Something the script frontend noticed that is worth saying but is not a fault.

    Attributes:
        rule: Catalogue identifier, a rule whose level is `note`.
        message: What was noticed, phrased for whoever wrote the script.
        line: One-based line it is on.
        path: Where it is, structurally, so a finding's fingerprint survives an edit above
            it: `("panels", ...)` with the panel's name and what in it, or the page's.
    """

    rule: str
    message: str
    line: int
    path: tuple[str | int, ...] = ()


@dataclass
class _Note:
    """A note while the script is still being read, before its panels have their names."""

    rule: str
    message: str
    line: int
    draft: _PanelDraft | None = None
    tail: tuple[str | int, ...] = ()


class _Notes:
    """The notes of a script being read, in the order they were made.

    A script may have one on every line, so nothing here goes through them all for each.
    """

    def __init__(self) -> None:
        self.made: list[_Note] = []
        # How many notes of each rule each line of each panel has, so that each has a path of
        # its own.
        self.on_lines: dict[tuple[int, str, int], int] = {}
        # The panels that have any note, by `id`: every draft outlives the reading.
        self.panels: set[int] = set()

    def add(self, note: _Note) -> None:
        """Keep a note."""
        self.made.append(note)
        if note.draft is not None:
            self.panels.add(id(note.draft))

    def add_in(self, draft: _PanelDraft, rule: str, message: str, number: int) -> None:
        """Note a line of a panel, at a path no other of its rule there has."""
        seen = self.on_lines.get((id(draft), rule, number), 0)
        self.on_lines[id(draft), rule, number] = seen + 1
        tail: tuple[str | int, ...] = ("line", number - draft.line)
        self.add(_Note(rule, message, number, draft=draft, tail=(*tail, seen) if seen else tail))

    def about(self, draft: _PanelDraft) -> bool:
        """Whether a panel has a note."""
        return id(draft) in self.panels


@dataclass
class _Reading:
    """Everything reading a script body found."""

    drafts: dict[str, _PanelDraft]
    notes: list[ScriptNote]
    title_page: list[str]
    page_notes: dict[str, list[str]]
    pages: list["_PageDraft"]


@dataclass
class _PageDraft:
    """One page being accumulated: its panels, and the tiers `@tiers:` gave them, if any."""

    label: str
    line: int
    drafts: list[_PanelDraft] = field(default_factory=list)
    tiers: list[int] | None = None
    tiers_line: int = 0


@dataclass
class _Pending:
    """A label waiting for its text on the next line: a cue, a caption or a sound effect.

    Attributes:
        verb: The event it will be: `say`, `caption` or `sfx`.
        payload: Its fields so far, everything but the text.
        line: Where the label is, which is where the event is reported from.
        name: A cue's speaker, to say who had nothing to say; or the word a label is
            written with, for a label that is no error when nothing follows it.
        words: What a cue's parentheticals asked for, which one on the line under it adds
            to; `None` for a label that is no cue.
        off: The mark that put the speaker off panel, and its line, if it is not one of those
            the cue itself was refused by.
        gives_way: Whether a cue under it is a cue, and not its text: where the script was
            read so before this was a label, or before a parenthetical was no speech.
    """

    verb: str
    payload: dict[str, Any]
    line: int
    name: str = ""
    words: list[str] | None = None
    off: tuple[str, int] | None = None
    gives_way: bool = False


class _Reader:
    """The script body, read line by line into panel drafts.

    The order lines are tested in is the format, so it is spelled out here once:

    1. A blank line, or a Markdown horizontal rule, ends whatever was being written.
    2. A PAGE and a PANEL heading on one line, then a PAGE heading, then a PANEL heading --
       after `#` markers and `**` are stripped.
    3. Outside any panel -- before the first heading, or between a PAGE heading and its
       first PANEL -- prose is the title page or a note on the page; anything that would
       belong to a panel is refused.
    4. Inside one, a directive; then a label with its text on the line (a caption, a sound
       effect, with its text on the line or under it, or a cue whose name is in the
       panel's cast with its line after it), which wins even over a label waiting for its
       text; then the line a label is waiting for, whatever it looks like; then a
       continuation of the speech or caption being written; then a cue alone on its line;
       then prose. A balloon number before a label is set aside first.
    """

    def __init__(
        self, source: Path | None, cast: frozenset[str], panel_casts: list[frozenset[str]]
    ) -> None:
        self.source = source
        self.cast = cast
        # Each panel's own cast, from its `@cast:` directives, in heading order: a line's
        # speaker may be cast further down the panel.
        self.panel_casts = panel_casts
        self.drafts: list[_PanelDraft] = []
        self.current: _PanelDraft | None = None
        self.page: str | None = None
        self.notes = _Notes()
        self.title_page: list[str] = []
        self.page_notes: dict[str, list[str]] = {}
        # A label waiting for its text on the next line.
        self.pending: _Pending | None = None
        # The speech or caption being written. Everything up to a blank line is one
        # balloon or box, so a line a writer wrapped by hand belongs to it.
        self.writing: dict[str, Any] | None = None
        # Whether what is being written is somebody's speech, rather than a caption.
        self.speaking = False
        # The parentheticals alone on their line that wait to see whether more is said under
        # them: with more they are for the artist, and with nothing they are what is said.
        self.held: list[tuple[str, int]] = []
        # A note about the last line, given only if a line of text follows it.
        self.maybe: tuple[str, int] | None = None
        # Whether a blank line has just ended a speech, and the panels already told so.
        self.after_speech = False
        self.told: set[int] = set()
        # A name in capitals outside any panel, which is a cue if a line follows it.
        self.loose_cue: tuple[str, int] | None = None
        # The path of the stretch being read, for the notes said of it: `()` before any
        # page, then `("page", label, k)`, k counting the pages of that label before it --
        # labels may repeat, `PAGE ONE` and `PAGE 1` among them -- and how many pages of
        # each label there have been.
        self.stretch: tuple[str | int, ...] = ()
        self.page_labels: dict[str, int] = {}
        # How many cues of each name each stretch outside the panels has noted so far, so
        # that each note has a path of its own.
        self.loose_cues: dict[tuple[tuple[str | int, ...], str], int] = {}
        # How many lines each stretch outside the panels has had noted, by rule, for the same.
        self.noted_outside: dict[tuple[tuple[str | int, ...], str], int] = {}
        # The open PAGE heading, if it stated a count, and the panels under it so far.
        self.page_heading: tuple[int, _PageHeading] | None = None
        # Every page, in order, with the panels under its heading.
        self.pages: list[_PageDraft] = []
        self.panels_on_page = 0
        self.headings = _Headings()
        # The lines noted as page headings that are not read, for an error their absence gives.
        self.unread_pages: list[tuple[int, str]] = []
        # Who is cast by their folded name, `maya` for `Maya`: by the front matter, and in the
        # open panel once a line has asked. Each name is folded once, and each panel's cast
        # worked out once, since a script may ask on every line.
        self.ids = _by_folded_name(cast)
        self.panel_cast: frozenset[str] | None = None
        self.panel_ids: Mapping[str, str] | None = None

    def read(self, body: str, offset: int) -> None:
        """Read every line of the body, `offset` lines into the file."""
        # Split on line feeds alone: `splitlines` also breaks at a line or paragraph
        # separator, a form feed and more, which an editor shows inside one line, so
        # every line number after one was wrong.
        for number, raw in enumerate(body.split("\n"), start=offset + 1):
            self.line(raw.strip(), number)
        self.end_of_item()
        self.end_of_page()

    def line(self, written: str, number: int) -> None:
        """Read one line, stripped of surrounding whitespace."""
        if not written or HORIZONTAL_RULE.match(written):
            # A blank line ends a dialogue block, so a cue never reaches across one and
            # picks up the next panel's description as its speech. A Markdown rule is a
            # visible blank line.
            self.headings.blank()
            spoke = self.speaking or (self.after_speech and not written)
            self.end_of_item()
            # A rule is a break the writer drew, and a blank line may be a slip.
            self.after_speech = spoke and not written
            return
        line = _recognisable(written)
        if self.heading(line, written, number):
            self.after_speech = False
            return
        if self.current is None:
            self.outside(line, written, number)
        else:
            self.inside(line, written, number, self.current)

    def heading(self, line: str, written: str, number: int) -> bool:
        """Open a page or a panel, or both, if the line is a heading."""
        advice = self.headings.unread(written)
        page, draft = self.headings.read(written, number)
        if page is None and draft is None:
            self.unread(line, number, advice)
            return False
        self.end_of_item()
        if page is not None:
            # `PAGE 1, PANEL 2` under PAGE 1 is on the page already open.
            if draft is None or self.page != page.label:
                self.open_page(page, number)
            elif self.page_heading is None and page.count is not None:
                self.page_heading = (number, page)
            if page.note:
                self.page_notes.setdefault(page.label, []).append(page.note)
        if draft is None:
            return True
        for prose in draft.description:
            _check_prose(prose, number, self.source)
        self.current = draft
        self.panel_cast = self.panel_ids = None
        self.drafts.append(draft)
        if self.pages:
            self.pages[-1].drafts.append(draft)
        self.panels_on_page += 1
        return True

    def open_page(self, page: _PageHeading, number: int) -> None:
        """Close the page being read, and open this one."""
        self.end_of_page()
        self.page = page.label
        seen = self.page_labels.get(page.label, 0)
        self.page_labels[page.label] = seen + 1
        self.stretch = ("page", page.label, seen)
        self.pages.append(_PageDraft(label=page.label, line=number))
        self.current = None
        self.page_heading = (number, page) if page.count is not None else None
        self.panels_on_page = 0
        if page.numbers is not None:
            self.notes.add(
                _Note(
                    "pages-as-one-page", _as_one_page(page, page.numbers), number, tail=self.stretch
                )
            )

    def unread(self, line: str, number: int, advice: str | None) -> None:
        """Note a line set like a heading or a directive that is not read as one."""
        if advice is not None:
            if PAGE_WORD.match(line):
                self.unread_pages.append((number, line))
            word = _first_word(line).upper()
            self.note_line(
                "looks-like-heading",
                f"{echo_quoted(line)} opens like a {word} heading, but is not read as one: it "
                f"is read as {self.read_as()}. {advice}",
                number,
            )
            return
        directive = UNREAD_DIRECTIVE.match(line)
        if directive is None or DIRECTIVE.match(line):
            return
        key = directive.group("key").lower()
        if key not in _DIRECTIVE_KEYS or key in self.ids_here():
            return
        self.note_line(
            "looks-like-directive",
            f"'@{directive.group('key')}' is set like a directive, but has no colon or no value, "
            f"so the line is read as {self.read_as()}. Write '@{key}: ' and its value on one line"
            f"{self.where_it_goes(key)}",
            number,
        )

    def ids_here(self) -> Mapping[str, str]:
        """Who is cast where the reader is, by their folded name."""
        own = frozenset[str]() if self.current is None else self.panel_casts[len(self.drafts) - 1]
        if not own:
            return self.ids
        if self.panel_ids is None:
            ids = {**self.ids}
            for folded, name in _by_folded_name(own).items():
                ids[folded] = min(name, ids.get(folded, name))
            self.panel_ids = ids
        return self.panel_ids

    def where_it_goes(self, key: str) -> str:
        """Where a directive is to be written, if not on the line it is on."""
        if key == "tiers":
            here = self.current is None and self.page is not None
            return "" if here else ", right after a PAGE heading"
        return "" if self.current is not None else ", under the PANEL heading it is for"

    def read_as(self) -> str:
        """What a line that is no label is read as, where the reader is."""
        if self.current is None:
            return "part of the title page" if self.page is None else "a note on the page"
        if self.pending is not None:
            return "the text of the label above"
        return "part of the speech above" if self.writing is not None else "prose"

    def noted(self, number: int) -> bool:
        """Whether a line has a note already."""
        return any(note.line == number for note in self.notes.made[-2:])

    def note_line(self, rule: str, message: str, number: int) -> None:
        """Note a line, at a path that names its panel, or the stretch outside any."""
        if self.current is not None:
            self.notes.add_in(self.current, rule, message, number)
            return
        seen = self.noted_outside.get((self.stretch, rule), 0)
        self.noted_outside[self.stretch, rule] = seen + 1
        self.notes.add(_Note(rule, message, number, tail=(*self.stretch, "outside", rule, seen)))

    def outside(self, line: str, written: str, number: int) -> None:
        """A line before the first heading, or between a PAGE heading and its first PANEL.

        Dark Horse's format opens with the writer's name and address, so prose here is
        kept as the title page, or as a note on the page. A name in capitals with a line
        under it looks like a cue, and is noted, since nothing there is spoken; one in the
        cast is a forgotten PANEL heading, and is refused, as is anything else a panel
        would hold.
        """
        where = (
            "before the first PANEL heading"
            if self.page is None and not self.drafts
            else f"between PAGE {echo(self.page or '')} and its first PANEL heading"
        )
        if self.loose_cue is not None:
            name, at = self.loose_cue
            self.loose_cue = None
            # The path names the stretch the cue is in, then which of that name's cues
            # there it is: the line is no part of it, so a line added above moves none.
            # A cue of the same name added earlier in the same stretch shifts the ones
            # after it, which no path that names no line can avoid.
            seen = self.loose_cues.get((self.stretch, name), 0)
            self.loose_cues[self.stretch, name] = seen + 1
            self.notes.add(
                _Note(
                    "looks-like-dialogue",
                    f"'{echo(name)}' is set as a speaker's cue, with a line under it, but {where} "
                    "nothing is spoken: it is read as prose. If it is a speaker, put it under "
                    "a PANEL heading",
                    at,
                    tail=(*self.stretch, "outside", name, seen),
                )
            )
        self.confirm(number)
        if self.tiers(line, number):
            return
        if _other_label(line, self.cast) is None:
            self.near_a_cue(line, number, where=where)
        else:
            self.note_line(
                "looks-like-dialogue",
                f"{echo_quoted(line)} is set like a caption or a sound effect, but {where} "
                f"nothing is lettered: it is read as {self.read_as()}. If it is one, put it under "
                "a PANEL heading",
                number,
            )
        if any(pattern.match(line) for pattern in _BELONGS_TO_A_PANEL):
            raise ScriptSyntaxError(
                f"line {number}: {echo_quoted(written)} is {where}, so it belongs to no panel",
                source=self.source,
                line=number,
            )
        if _looks_like_a_cue(line):
            name = _cue_name(line)
            if name in self.cast:
                raise ScriptSyntaxError(
                    f"line {number}: {echo(name)} speaks {where}, so the line belongs to no "
                    "panel. Is a PANEL heading missing above it?",
                    source=self.source,
                    line=number,
                )
            self.loose_cue = (name, number)
        if self.page is None:
            self.title_page.append(written)
        else:
            self.page_notes.setdefault(self.page, []).append(written)

    def inside(self, line: str, written: str, number: int, current: _PanelDraft) -> None:
        """A line in a panel."""
        _no_tiers_here(line, number, self.source)
        after_speech, self.after_speech = self.after_speech, False
        if _apply_directive(line, current, number, self.source):
            # A directive leaves a waiting label waiting, but ends a speech.
            self.maybe = None
            if self.pending is None:
                self.finish()
            return
        labelled = self.unnumbered(line)
        if self.inline_label(labelled, number, current):
            self.maybe = None
            return
        if self.pending is not None and not (self.pending.gives_way and self.speaks(labelled)):
            self.fulfil(written, labelled, number, current)
            return
        # A line that looks like a cue still starts a new speech, so two speeches with no
        # blank line between them stay two speeches, as they always have.
        if self.writing is not None and not self.a_cue(labelled):
            self.confirm(number)
            self.near_a_cue(labelled, number)
            self.more(written, number, current)
            return
        self.finish()
        if self.silent(written, line, number, current) or self.cue_alone(labelled, number):
            self.maybe = None
            return
        # Prose. Never interpreted: it is the panel's description, read out as it is.
        self.confirm(number)
        self.near_a_cue(labelled, number)
        if after_speech and id(current) not in self.told:
            self.after_a_speech(number, current)
        current.describe(_check_prose(written, number, self.source), number)

    def a_cue(self, line: str) -> bool:
        """Whether a line alone is a cue: a name in capitals, or a cast one with a long note."""
        return _looks_like_a_cue(line) or _long_cue(line) in self.cast_here()

    def speaks(self, line: str) -> bool:
        """Whether a line is the cue of somebody of the cast, or of a voice off panel."""
        cue = _read_cue(line)
        if cue is None:
            return _long_cue(line) in self.cast_here()
        return cue[0] in self.cast_here() or any(word in OFF_PANEL for word in cue[1])

    def confirm(self, number: int) -> None:
        """Give the note that waited for a line of text, now that one follows."""
        if self.maybe is not None and self.maybe[1] < number:
            self.note_line("looks-like-dialogue", *self.maybe)
            self.maybe = None

    def after_a_speech(self, number: int, current: _PanelDraft) -> None:
        """Prose after a speech and a blank line, which may be more of the speech.

        One note a panel, since a screenplay writes action between speeches; none for a line
        that already has one, `NOTE: redraw this`.
        """
        if self.noted(number):
            return
        self.told.add(id(current))
        self.note_line(
            "looks-like-dialogue",
            "a blank line ended the speech above, so this line is read as prose, and so is any "
            "other in this panel after a speech and a blank line. If it is said, take the blank "
            "line out",
            number,
        )

    def silent(self, written: str, line: str, number: int, current: _PanelDraft) -> bool:
        """`NO COPY`, `SILENT`, `MUETTE`: a panel with nothing in it to letter, on purpose."""
        mark = line.removeprefix("(").removesuffix(".").removesuffix(")").removesuffix(".").strip()
        if _folded(mark) not in SILENT_MARKS or mark in self.cast_here():
            return False
        current.silent.append((written, number, _looks_like_a_cue(line)))
        current.describe(written, number)
        return True

    def near_a_cue(self, line: str, number: int, *, where: str = "") -> None:
        """Note a line set nearly as a cue is, which is not read as one.

        A line that names somebody of the cast and says something is noted at once. A name
        alone may be a line of prose, so it is noted only once a line of text follows it.
        `where` is the stretch outside the panels the line is in, where nobody speaks.
        """
        rest = BALLOON_NUMBER.sub("", line)
        near = _near_cue(rest, self.ids_here())
        if near is None and not where and NUMBERED_ITEM.match(line):
            near = _numbered_cue(rest)
        # A line noted already, `@SHOT:`, looks like one thing, and not like two.
        if near is None or self.noted(number):
            return
        why, how = (near.why, near.how) if not where else (_SPOKEN_OUTSIDE.format(where), _MOVE_IT)
        message = f"{echo_quoted(line)} {why}, so it is read as {self.read_as()}. {how}"
        if near.certain:
            self.note_line("looks-like-dialogue", message, number)
        else:
            self.maybe = (message, number)

    def tiers(self, line: str, number: int) -> bool:
        """`@tiers: 2 1 2` between a PAGE heading and its first panel: that page's tiers."""
        directive = DIRECTIVE.match(line)
        if directive is None or directive.group(1) != "tiers":
            return False
        page = self.pages[-1] if self.pages else None
        if page is None:
            _no_tiers_here(line, number, self.source)
            return False
        if page.tiers is not None:
            raise ScriptSyntaxError(
                f"line {number}: '@tiers' is written twice for PAGE {echo(page.label)}; the first "
                f"is on line {page.tiers_line}",
                source=self.source,
                line=number,
                rule="duplicate-key",
            )
        counts = [_count(count) for count in re.findall(r"\d+", directive.group(2))]
        if not counts or 0 in counts:
            raise ScriptSyntaxError(
                f"line {number}: '@tiers' is how many panels each tier holds, from the top, as "
                "'@tiers: 2 1 2'",
                source=self.source,
                line=number,
                rule="page-layout",
            )
        if _TOO_MANY in counts:
            raise ScriptSyntaxError(
                f"line {number}: '@tiers' places more panels than a page can hold: "
                f"{LIMITS.panels_per_page} at most",
                source=self.source,
                line=number,
                rule="page-layout",
            )
        page.tiers, page.tiers_line = counts, number
        return True

    def cast_here(self) -> frozenset[str]:
        """The open panel's cast: the front matter's, and what its own `@cast:` adds."""
        if self.panel_cast is None:
            # Most panels add nobody, and joining two sets copies them.
            own = self.panel_casts[len(self.drafts) - 1]
            self.panel_cast = self.cast | own if own else self.cast
        return self.panel_cast

    def may_speak(self, name: str, modifiers: list[str]) -> bool:
        """Whether `NAME: text` is a line here: its speaker is cast, or is not drawn at all.

        Somebody who speaks from off panel, or in voice over, is not drawn, so need not be in
        the cast: `PHONE (OP): Ring.` is a line, as `PHONE (OP)` above it would be.
        """
        unseen = any(word in OFF_PANEL or word in VOICE_OVER for word in modifiers)
        return unseen or name in self.cast_here()

    def unnumbered(self, line: str) -> str:
        """A line with a balloon number taken off, when what follows it is a label.

        Otherwise the line stands as written: `1 MORE TIME`, wrapped onto a line of its
        own, is the end of a speech, not a numbered cue for a character called MORE TIME.
        """
        number = BALLOON_NUMBER.match(line)
        if number is None:
            return line
        rest = line[number.end() :]
        inline = INLINE_CUE.match(rest)
        if (
            CAPTION_LABEL.match(rest)
            or _other_label(rest, self.cast_here())
            or SFX_LINE.match(rest)
            or BARE_SFX.match(rest)
            or (
                inline is not None
                and self.may_speak(inline.group("name").strip(), _modifiers(inline.group("mods")))
            )
            or (self.a_cue(rest) and (rest.endswith(":") or _cue_name(rest) in self.cast_here()))
        ):
            return rest
        return line

    def inline_label(self, line: str, number: int, current: _PanelDraft) -> bool:
        """A caption or a sound effect, or a cast member's cue with its line after it.

        These win even over a label waiting for its text: `BOB (whisper)` and then
        `CAPTION: Later.` is a caption, and Bob has nothing to say. `CAPTION` and `SFX`
        are never a speaker, so a caption or a sound effect with its text to follow wins
        too. A cue alone does not: the line under a cue is its line, whatever it looks
        like -- `OK.` is spoken.
        """
        if self.caption_or_sound(line, number, current):
            return True
        cue = INLINE_CUE.match(line)
        if cue is None:
            return False
        name = cue.group("name").strip()
        words, extra = _cue_words(cue.group("mods"))
        if not self.may_speak(name, words):
            self.not_a_speaker(name, number, current)
            return False
        self.finish()
        pending = self.cue(name, words, extra, number)
        text = self.spoken(self.opening(pending, cue.group("text"), number), number)
        if text:
            self.letter(pending, text, number, current)
        else:
            pending.gives_way = True
            self.pending = pending
        return True

    def caption_or_sound(self, line: str, number: int, current: _PanelDraft) -> bool:
        """A caption or a sound effect, with its text or before it, whatever it is called."""
        other = _other_label(line, self.cast_here())
        if other is not None and not self.needs_text():
            self.lettered_otherwise(other, number, current)
            return True
        caption = CAPTION_LABEL.match(line)
        if caption is not None:
            self.finish()
            fields = self.caption(caption, number)
            if not caption.group("text"):
                self.pending = _Pending("caption", fields, number)
                return True
            # A caption on its line is complete: the line under it is not more of it.
            current.add({"caption": {**fields, "text": caption.group("text")}}, number)
            self.stars(caption.group("text"), number, current)
            return True
        effect = _read_sfx(line, number, self.source)
        if effect is not None:
            self.finish()
            payload, text = effect
            if text is None:
                self.pending = _Pending("sfx", payload, number)
            else:
                current.add({"sfx": {**payload, "text": text}}, number)
            return True
        return False

    def needs_text(self) -> bool:
        """Whether the label above is refused with no text: a `CAPTION` or an `SFX` alone.

        `NARRATION: Later.` under one was its text before it was a label, and still is.
        """
        return self.pending is not None and not self.pending.name

    def lettered_otherwise(self, label: re.Match[str], number: int, current: _PanelDraft) -> None:
        """`NARRATION:`, a caption, or `FX:` and `SOUND:`, a sound effect.

        Each was prose before, so nothing about it refuses the script: what its parenthetical
        says that a caption or a sound cannot be is noted.
        """
        self.finish()
        words = [
            word.strip()
            for group in re.findall(r"\(([^)]*)\)", label.group("mods"))
            for word in group.split(",")
            if word.strip()
        ]
        word = label.group("word")
        verb, payload, unread = (
            _caption_fields(label.group("speaker"), words)
            if OTHER_LABELS[word.lower()] == "CAPTION"
            else _sound_fields(words, self.cast_here())
        )
        self.unlettered(unread, number, _FOR_THE_ARTIST)
        pending = _Pending(verb, payload, number, name=word)
        if label.group("text"):
            self.letter(pending, label.group("text"), number, current)
            # On its line a caption is complete, as `CAPTION: Midnight.` is.
            self.writing = None
        else:
            pending.gives_way = True
            self.pending = pending

    def not_a_speaker(self, name: str, number: int, current: _PanelDraft) -> None:
        """`NAME: text` in capitals with NAME not in the cast: read as it would otherwise be.

        A writer's `NOTE: redraw this` is not dialogue, and becomes prose. But it looks
        like dialogue, and a misspelled speaker looks exactly the same, so it is noted.
        A name in lower case -- `Later: they meet` -- is ordinary prose, and is not, unless
        somebody of the cast has it but for its case: `near_a_cue` notes that one.
        """
        letters = [character for character in name if character.isalpha()]
        if self.pending is not None or not letters or not all(c.isupper() for c in letters):
            return
        if _folded(name) in self.ids_here():
            return
        self.notes.add_in(
            current,
            "looks-like-dialogue",
            f"'{echo(name)}:' is set like a line of dialogue, but {echo(name)} is not in this "
            f"panel's cast, so the line is read as {self.read_as()}. If {echo(name)} speaks, "
            "add them to the cast",
            number,
        )

    def fulfil(self, written: str, line: str, number: int, current: _PanelDraft) -> None:
        """The line a label was waiting for: its text, whatever it looks like.

        Under a cue, a parenthetical alone on its line is how the line is said, as it would
        be on the cue's own line, and the cue still waits.
        """
        pending = self.pending
        if pending is None:  # pragma: no cover -- only called with one waiting
            return
        speech = pending.words is not None
        if speech and self.aside(written, number):
            pending.gives_way = True
            return
        cue = _read_cue(line)
        if cue is None or cue[0] not in self.cast_here():
            self.near_a_cue(line, number)
        else:
            who = echo(cue[0])
            message = (
                f"{echo_quoted(line)} is under the cue for {echo(pending.name)}, so it is what "
                f"{echo(pending.name)} says, with the lines under it. If {who} speaks, put a blank "
                "line above their cue"
                if speech
                else f"{echo_quoted(line)} is under a label with no text of its own, so it is the "
                f"label's text. If {who} speaks, write that text above their cue"
            )
            # `MAYA:` is dialogue whatever follows it; `MAYA` may be all that is meant.
            if line.endswith(":"):
                self.note_line("looks-like-dialogue", message, number)
            else:
                self.maybe = (message, number)
        text = written
        if speech:
            text = self.spoken(self.opening(pending, written, number), number)
        if not text:
            pending.gives_way = True
            return
        self.drop_held()
        self.letter(pending, text, number, current)

    def letter(self, pending: _Pending, text: str, number: int, current: _PanelDraft) -> None:
        """Letter a label's text, on `number`, as the event it was waiting to be."""
        self.pending = None
        payload = {**pending.payload, "text": text}
        current.add({pending.verb: payload}, pending.line)
        if pending.verb == "sfx" and pending.name and "from" in payload:
            current.loose_sources.add(len(current.events) - 1)
        if pending.off is not None and payload.get("off_panel") is not None:
            current.asides_off[len(current.events) - 1] = pending.off
        # A speech or a caption runs on to a blank line; a sound effect is one line.
        self.writing = payload if pending.verb != "sfx" else None
        self.speaking = pending.words is not None
        self.stars(text, number, current)

    def more(self, written: str, number: int, current: _PanelDraft) -> None:
        """A line wrapped onto the speech or the caption above it."""
        if self.writing is None:  # pragma: no cover -- only called with one being written
            return
        if self.speaking:
            if self.aside(written, number):
                return
            self.drop_held()
            written = self.spoken(written, number)
        if written:
            self.writing["text"] = f"{self.writing['text']} {written}"
            self.stars(written, number, current)

    def stars(self, text: str, number: int, current: _PanelDraft) -> None:
        """Remember a word between stars, which is lettered as it stands."""
        starred = _STARRED.search(text)
        if starred is not None:
            current.starred.append((len(current.events) - 1, number, starred.group()))

    def aside(self, written: str, number: int) -> bool:
        """A parenthetical alone on its line in a speech, unless it is what is said.

        One Scenet reads, `(whispering)`, says how the line under its cue is said. Any other
        is held: it is for the artist if more is said under it, `(wearily)`, and is itself what
        is said if nothing is. A whole sentence, `(He's lying.)`, is said.
        """
        if not ASIDE.match(written):
            return False
        base, extra = _cue_words(written)
        words = [*base, *extra]
        if any(_is_read(word) or _folded(word) in BEATS | CONTINUES for word in words):
            if self.pending is not None:
                self.deliver(self.pending, words, number)
            else:
                self.unlettered([w for w in words if _folded(w) in BEATS], number, _A_PAUSE)
                self.unlettered(
                    [w for w in words if _folded(w) not in BEATS | CONTINUES],
                    number,
                    "is written inside a speech, whose balloon is of one kind. Write it on the "
                    "cue's line, or give what follows a cue of its own",
                )
            return True
        if SENTENCE_END.search(written) or not words:
            return False
        self.held.append((written, number))
        return True

    def drop_held(self) -> None:
        """More is said after the parentheticals held: they were for the artist."""
        for written, number in self.held:
            self.unlettered([written[1:-1].strip()], number, _FOR_THE_ARTIST)
        self.held = []

    def opening(self, pending: _Pending, text: str, number: int) -> str:
        """A line of speech less the deliveries that open it, as in `(whispering) Come closer`.

        Only where every word of one is known: `(sigh) I know.` is said as it is written.
        """
        start = 0
        known: dict[str, None] = {}
        off = bool(OFF_PANEL.intersection(pending.words or []))
        while (found := INNER_ASIDE.match(text, start)) is not None:
            base, extra = _cue_words(found.group())
            words = [*base, *extra]
            # A side is one only beside an off-panel mark.
            off = off or bool(OFF_PANEL.intersection(words))
            if not words or not all(
                (_is_read(word) and (word not in SIDES or off))
                or _folded(word) in BEATS | CONTINUES
                for word in words
            ):
                break
            known.update(dict.fromkeys(words))
            start = found.end()
        self.deliver(pending, list(known), number)
        return text[start:]

    def spoken(self, text: str, number: int) -> str:
        """What is said on a line, less any pause written in it, `Viens. (un temps) Vite.`."""
        pauses = [
            found for found in INNER_ASIDE.finditer(text) if _folded(found.group("words")) in BEATS
        ]
        said, start = "", 0
        for pause in pauses:
            said = f"{said}{text[start : pause.start()].rstrip()}"
            start = pause.end()
            spaced = pause.group()[-1].isspace() or text[start : start + 1].isalnum()
            if said and spaced and start < len(text) and not said[-1].isspace():
                said += " "
        # Two of the same on a line are one note: each says all there is to say.
        words = dict.fromkeys(pause.group("words").strip() for pause in pauses)
        self.unlettered(list(words), number, _A_PAUSE)
        return f"{said}{text[start:]}"

    def unlettered(self, words: Sequence[str], number: int, why: str) -> None:
        """Note the words of a parenthetical that nothing is lettered or drawn for."""
        for word in words:
            self.note_line("unread-parenthetical", f"'({echo(word)})' {why}", number)

    def deliver(self, pending: _Pending, words: Sequence[str], number: int) -> None:
        """Add to a cue what a parenthetical apart from its own first ones asks for.

        One that cannot be added -- a second kind of balloon, a whisper in voice over -- is
        noted and left out: on the cue's own line it is an error, but a script that wrote it
        elsewhere was accepted, and lettered, before this was read at all.
        """
        # A side is one only beside an off-panel mark, wherever in the parenthetical that is.
        for word in sorted(words, key=lambda word: word in SIDES):
            if _folded(word) in CONTINUES:
                continue
            if _folded(word) in BEATS:
                self.unlettered([word], number, _A_PAUSE)
                continue
            have = pending.words or []
            if not _is_read(word) or (
                word in SIDES
                and (not OFF_PANEL.intersection(have) or any(side in have for side in SIDES))
            ):
                self.unlettered([word], number, _FOR_THE_ARTIST)
                continue
            try:
                verb, payload = _line_for(pending.name, [*have, word], number, self.source)
            except ScriptSyntaxError:
                self.unlettered(
                    [word], number, f"cannot be added to what {echo(pending.name)}'s cue says"
                )
                continue
            if word in OFF_PANEL and not OFF_PANEL.intersection(have):
                pending.off = (word, number)
            pending.verb, pending.payload, pending.words = verb, payload, [*have, word]

    def cue_alone(self, line: str, number: int) -> bool:
        """A cue on a line of its own, its line to follow."""
        long = _long_cue(line)
        if long is not None and long in self.cast_here():
            # Prose before it was read as a cue, so nothing in it may refuse the script.
            words = _cue_words(line[len(long) :])
            self.pending = self.cue(long, [], [*words[0], *words[1]], number)
            return True
        cue = _read_cue(line)
        if cue is None:
            return False
        self.pending = self.cue(cue[0], *_cue_words(line[len(cue[0]) :]), number)
        return True

    def cue(self, name: str, words: list[str], extra: list[str], number: int) -> _Pending:
        """A cue waiting for its line: what its parentheticals ask for, each read or noted."""
        # A side is left to `deliver`, which reads one beside an off-panel mark, whichever is first.
        base = [word for word in words if _is_read(word) and word not in SIDES]
        verb, payload = _line_for(name, base, number, self.source)
        pending = _Pending(verb, payload, number, name=name, words=base)
        others = dict.fromkeys(word for word in words if word not in base)
        self.deliver(pending, [*others, *extra], number)
        return pending

    def caption(self, label: re.Match[str], number: int) -> dict[str, Any]:
        """A caption's fields from its label: the kind, and who speaks it, if anyone."""
        speaker = (label.group("speaker") or "").strip() or None
        kind = _caption_kind(
            speaker, _modifiers(label.group("mods")), number, self.source, self.cast_here()
        )
        return {"kind": kind.value, **({"by": speaker} if speaker else {})}

    def abandon(self) -> None:
        """A label with nothing under it: its next line was blank, a heading or a label."""
        pending = self.pending
        self.pending = None
        if pending is None or self.current is None:
            return
        if self.held:
            # Nothing was said under them, so they are what is said.
            written, number = " ".join(text for text, _ in self.held), self.held[-1][1]
            self.held = []
            self.letter(pending, written, number, self.current)
            return
        if pending.verb == "sfx" and not pending.name:
            raise ScriptSyntaxError(
                f"line {pending.line}: an SFX cue with no sound after it; write the sound on "
                "the next line, or after the colon, as 'SFX: BLAM'",
                source=self.source,
                line=pending.line,
            )
        if pending.verb == "caption" and not pending.name:
            raise ScriptSyntaxError(
                f"line {pending.line}: a caption with no text; write it after the colon, as "
                "'CAPTION: Midnight.', or on the line under the label",
                source=self.source,
                line=pending.line,
            )
        self.notes.add(_nothing_said(pending.name, pending.line, self.current))

    def end_of_item(self) -> None:
        """A blank line, a heading or the end: whatever was being written is finished."""
        self.finish()
        self.loose_cue = self.maybe = None

    def finish(self) -> None:
        """What was being written is finished: a speech, a caption, or a label with no text."""
        self.abandon()
        if self.held and self.writing is not None:
            self.writing["text"] = " ".join(
                [self.writing["text"], *(text for text, _ in self.held)]
            )
        self.held = []
        self.writing = None
        self.speaking = False

    def end_of_page(self) -> None:
        """Hold a page to the count its heading stated, now that its panels are known."""
        if self.page_heading is None:
            return
        line, page = self.page_heading
        self.page_heading = None
        found = self.panels_on_page
        if page.count == found:
            return
        follow = "panel follows" if found == 1 else "panels follow"
        self.notes.add(
            _Note(
                "panel-count",
                f"PAGE {echo(page.written)} says {echo(page.count_text)}, but {found} {follow} it. "
                "A panel heading may have been missed, or read as prose",
                line,
                tail=self.stretch,
            )
        )

    def reading(self) -> _Reading:
        """What was read, with every panel named and its speech as it will be lettered."""
        for draft in self.drafts:
            for event in draft.events:
                _take_off_quotes(event)
            _settle_off_panel(draft, self.notes)
            _note_stars(draft, self.notes)
            _settle_silence(draft, self.notes)
        drafts = _name_panels(self.drafts, self.source, self.unread_pages)
        _check_panel_names(drafts, self.source)
        names = {id(draft): name for name, draft in drafts.items()}
        notes = [
            ScriptNote(
                rule=note.rule,
                message=f"line {note.line}: {note.message}",
                line=note.line,
                path=("panels", names[id(note.draft)], *note.tail) if note.draft else note.tail,
            )
            for note in self.notes.made
        ]
        return _Reading(drafts, notes, self.title_page, self.page_notes, self.pages)


def _by_folded_name(names: Iterable[str]) -> dict[str, str]:
    """Names by how they are compared, `maya` for `Maya`; the first, where two are the same."""
    ids: dict[str, str] = {}
    for name in names:
        folded = _folded(name)
        ids[folded] = min(name, ids.get(folded, name))
    return ids


#: What a note says of a line of dialogue outside the panels.
_SPOKEN_OUTSIDE = "is set like a line of dialogue, but {} nothing is spoken"
_MOVE_IT = "If it is one, put it under a PANEL heading"

#: Why a parenthetical is not lettered, as its note ends.
_FOR_THE_ARTIST = (
    "is not a word Scenet letters by, so it is left to the artist, and nothing is lettered or "
    "drawn for it"
)
_A_PAUSE = (
    "is a pause, which is never lettered. To show it, end the speech there and give what follows "
    "a cue of its own"
)


def _is_read(word: str) -> bool:
    """Whether a word of a cue's parentheticals changes what is lettered."""
    return any(
        word in table for table in (KIND_MODIFIERS, VOICE_OVER, OFF_PANEL, SMALL_TYPE, SIDES)
    )


def _cue_words(parentheticals: str) -> tuple[list[str], list[str]]:
    """The words of a cue's parentheticals: parted by commas, and by a semicolon or a slash.

    The second kind were one word nobody read, `whisper; cont'd`, so they are kept apart: a
    word in them can add to the cue, and never refuse it. A slash parts words only when one of
    them is read: `(w/ a smile)` is one.

    Example:
        >>> from scenet.frontends.script_front import _cue_words
        >>> _cue_words("(OP, whisper)"), _cue_words("(whisper; CONT'D) (w/ a smile)")
        ((['op', 'whisper'], []), (['w/ a smile'], ['whisper', "cont'd"]))
    """
    words: list[str] = []
    extra: list[str] = []
    for word in _modifiers(parentheticals):
        parts = [part.strip() for part in re.split(r"[;/]", word) if part.strip()]
        if len(parts) > 1 and any(_is_read(p) or _folded(p) in CONTINUES | BEATS for p in parts):
            extra.extend(parts)
        else:
            words.append(word)
    return words, extra


def _other_label(line: str, cast: frozenset[str]) -> re.Match[str] | None:
    """A line that opens with another word for a label, which nobody cast is called."""
    found = OTHER_LABEL.match(line)
    if found is None or found.group("word") in cast:
        return None
    word, speaker = found.group("word"), found.group("speaker")
    # Alone with no colon it is a label only in capitals: `sound` may end a wrapped line.
    if found.group("colon") is None and not word.isupper():
        return None
    if speaker is not None and (
        OTHER_LABELS[word.lower()] != "CAPTION" or IDENTIFIERS.problem(speaker) is not None
    ):
        return None
    return found


def _caption_fields(
    speaker: str | None, words: Sequence[str]
) -> tuple[str, dict[str, Any], list[str]]:
    """A caption written `NARRATION`: its fields, and the words of its parenthetical unread."""
    kinds = {word: CAPTION_KINDS.get(word.lower()) for word in words}
    kinds |= {word: CaptionKind.SPOKEN for word in words if word.lower() in VOICE_OVER}
    # Only a spoken caption names who speaks it.
    may = {CaptionKind.SPOKEN} if speaker else set(CaptionKind)
    kind = next((kind for kind in kinds.values() if kind in may), None)
    unread = [word for word in words if kinds[word] is None or kinds[word] is not kind]
    kind = kind or (CaptionKind.SPOKEN if speaker else CaptionKind.LOCALE)
    return "caption", {"kind": kind.value, **({"by": speaker} if speaker else {})}, unread


def _sound_fields(
    words: Sequence[str], cast: frozenset[str]
) -> tuple[str, dict[str, Any], list[str]]:
    """A sound effect written `FX` or `SOUND`: its fields, and what is unread of its words."""
    payload: dict[str, Any] = {}
    unread: list[str] = []
    for word in words:
        key = "size" if word.lower() in SFX_SIZES else "from"
        if key in payload or (key == "from" and word not in cast):
            unread.append(word)
        else:
            payload[key] = word.lower() if key == "size" else word
    return "sfx", payload, unread


@dataclass(frozen=True, slots=True)
class _NearCue:
    """Why a line is nearly a cue, and how to write one.

    Attributes:
        why: What is wrong with it, after the line itself.
        how: What to write instead.
        certain: Whether it is dialogue whatever follows it.
    """

    why: str
    how: str
    certain: bool


def _near_cue(line: str, ids: Mapping[str, str]) -> _NearCue | None:
    """How a line that is no cue is set nearly as one, or None if it is not.

    A cast member's name in another case, `Maya`; several names, `MAYA & THEO`; Fountain's
    `@MAYA` and `MAYA ^`; a parenthesis never closed, or a square bracket. `ids` is who is
    cast, by their folded name.
    """
    if len(line) > _LONGEST_NEAR_CUE:
        # A cue with its line may be long; only its name is looked at.
        line = line[:_LONGEST_NEAR_CUE]
    plain = _as_a_cue(line)
    inline = INLINE_CUE.match(plain)
    alone = CUE.match(plain)
    found = inline.group("name") if inline is not None else alone.group(1) if alone else None
    who = ids.get(_folded(found)) if found is not None else None
    if who is not None:
        return _NearCue(
            f"names {echo(who)}, but a name alone on its line is a cue only in capitals"
            if found == who and plain == line
            else f"names {echo(who)}, but is not set as a cue",
            f"If {echo(who)} speaks, write '{echo(who)}: ' and the line after it",
            certain=inline is not None or plain != line or line.endswith(":"),
        )
    if plain != line and alone is not None and _looks_like_a_cue(plain):
        return _NearCue(
            "is set nearly as a cue is",
            f"If somebody speaks, write the cue as '{echo(plain)}'",
            certain=line.startswith("@") or line.endswith("^"),
        )
    return _joint_cue(line, ids)


def _numbered_cue(rest: str) -> _NearCue | None:
    """How `1. ZED`, less its number, is a cue but for a cast that has no `ZED`, or None.

    `1 MORE TIME`, with no mark after the number, is the end of a sentence.
    """
    inline = INLINE_CUE.match(rest)
    name = inline.group("name") if inline is not None else rest
    if not _looks_like_a_cue(name):
        return None
    who = echo(_cue_name(name))
    return _NearCue(
        f"is set as a numbered cue, but {who} is not in this panel's cast",
        f"If {who} speaks, add them to the cast",
        certain=inline is not None,
    )


#: No line that is nearly a cue has more than this before what is said.
_LONGEST_NEAR_CUE = 120


def _as_a_cue(line: str) -> str:
    """A line with what keeps it from being a cue put right.

    Fountain's marks, square brackets, a typographic apostrophe, a full-width colon, and a
    parenthesis never closed.
    """
    plain = line.removeprefix("@").removesuffix("^").strip()
    for written, meant in (("[", "("), ("]", ")"), (chr(0x2019), "'"), (chr(0xFF1A), ":")):
        plain = plain.replace(written, meant)
    return f"{plain})" if plain.count("(") == plain.count(")") + 1 else plain


def _joint_cue(line: str, ids: Mapping[str, str]) -> _NearCue | None:
    """A cue for several speakers, `MAYA & THEO`, alone on its line or with its line."""
    before, colon, _ = line.partition(":")
    before = before.partition("(")[0].strip()
    names = JOINT.split(before)
    if len(names) < 2 or not all(names) or names[0].rstrip(".").upper() in _SLUGLINES:
        return None
    known = all(_folded(name) in ids for name in names)
    loose = re.search(r"[&/]", before) is not None and all(_looks_like_a_cue(n) for n in names)
    if not known and not loose:
        return None
    # A list of the cast is prose unless something is said or it is all in capitals.
    capitals = before == before.upper()
    if not capitals and not colon:
        return None
    return _NearCue(
        "is a cue for several speakers, and a balloon has one",
        "Give each a cue and a line of their own",
        certain=known or bool(colon),
    )


#: What a slugline opens with: `INT./EXT. LIGHTHOUSE` is two places, not two speakers.
_SLUGLINES = {"INT", "EXT", "I", "E"}

#: A word between stars, one or two on each side.
_STARRED = re.compile(r"(?<![\w*])(\*{1,2})(?=[^\s*])[^*]+(?<=[^\s*])\1(?![\w*])")


def _note_stars(draft: _PanelDraft, notes: _Notes) -> None:
    """Note the words written between stars, which are lettered with their stars.

    Not where they are the whole of it: `*sigh*` is a sound in a balloon, as comics set it.
    """
    # Asked once of each text, which may have such words on every line.
    beside = {
        event: any(map(str.isalnum, _STARRED.sub("", _text_of(draft.events[event]))))
        for event in dict.fromkeys(event for event, _, _ in draft.starred)
    }
    for event, number, words in draft.starred:
        if beside[event]:
            notes.add_in(
                draft,
                "looks-like-emphasis",
                f"{echo_quoted(words)} is lettered with its stars. To stress it, write it between "
                f"underscores, {echo_quoted(f'_{words.strip(chr(42))}_')}",
                number,
            )


def _text_of(event: dict[str, Any]) -> str:
    """What an event letters, whichever its verb is."""
    (payload,) = event.values()
    return str(payload["text"])


def _settle_off_panel(draft: _PanelDraft, notes: _Notes) -> None:
    """Take back an off-panel mark from beside a cue, where the panel draws its speaker.

    On the cue's own line, `MAYA (OP)` in a panel that draws Maya is an error. Under it, or
    after a semicolon, the mark was not read before, and the script was accepted: it is noted.
    """
    own = draft.settings.get("cast")
    drawn = (
        {name for name, member in own.items() if member is not None}
        if isinstance(own, dict)
        else set()
    )
    for index, event in enumerate(draft.events):
        if "say" in event and "off_panel" not in event["say"]:
            drawn.add(event["say"]["by"])
        elif "sfx" in event and "from" in event["sfx"] and index not in draft.loose_sources:
            drawn.add(event["sfx"]["from"])
    for index, (word, number) in draft.asides_off.items():
        say = draft.events[index]["say"]
        if say["by"] in drawn:
            del say["off_panel"]
            why = f"does not apply, since this panel draws {echo(say['by'])}"
            message = f"'({echo(word)})' {why}"
            notes.add_in(draft, "unread-parenthetical", message, number)


def _settle_silence(draft: _PanelDraft, notes: _Notes) -> None:
    """Hold a panel that letters nothing to what it says, and a silent one to its silence.

    A panel marked silent that letters something has a cue with nothing under it, as it always
    had. One that letters nothing, and says nothing of it, may hold dialogue that was not read:
    its first line that looks like any is noted, unless a line of it already is.
    """
    if draft.events:
        cues = {number: written for written, number, cue in draft.silent if cue}
        for number, written in cues.items():
            notes.add(_nothing_said(written, number, draft))
        prose = list(zip(draft.description, draft.description_lines, strict=True))
        draft.description = [text for text, number in prose if number not in cues]
        draft.description_lines = [number for _, number in prose if number not in cues]
        return
    if draft.silent or notes.about(draft):
        return
    for index, (prose, number) in enumerate(
        zip(draft.description, draft.description_lines, strict=True)
    ):
        followed = number + 1 in draft.description_lines[index + 1 : index + 2]
        if number != draft.line and _may_be_said(prose, followed=followed):
            notes.add_in(
                draft,
                "looks-like-dialogue",
                f"nothing is lettered in this panel, and {echo_quoted(prose)} is set like "
                "somebody's line. If it is, cast them in the front matter and write their name "
                "in capitals above the line; if the panel is silent, write 'NO COPY' in it",
                number,
            )
            return


def _may_be_said(prose: str, *, followed: bool) -> bool:
    """Whether a line of prose is set like dialogue: `Junior: Die!`, or a name over a line."""
    named = NAMED_LINE.match(prose)
    words = named.group("name").split() if named is not None else prose.split()
    if named is None and (not followed or len(words) > 3 or not prose[-1].isalnum()):
        return False
    return all(word[0].isupper() for word in words)


def _nothing_said(name: str, number: int, draft: _PanelDraft) -> _Note:
    """The note of a cue with nothing under it."""
    return _Note(
        "looks-like-dialogue",
        f"{echo(name)} is a cue with nothing said under it: the line after it is "
        "blank, or is not a line of dialogue. Write the line under the cue, or delete it",
        number,
        draft=draft,
        tail=("cue", number - draft.line),
    )


def _no_tiers_here(line: str, number: int, source: Path | None) -> None:
    """Refuse `@tiers:` anywhere but right after a PAGE heading, before its first panel."""
    directive = DIRECTIVE.match(line)
    if directive is not None and directive.group(1) == "tiers":
        raise ScriptSyntaxError(
            f"line {number}: '@tiers' lays out a page's panels, so it belongs right after a "
            "PAGE heading, before its first panel",
            source=source,
            line=number,
            rule="page-layout",
        )


def default_tiers(count: int) -> list[int]:
    """How many panels each tier of a page holds, when the script does not say.

    Dark Horse leaves "exact panel layout" to the artist, and the compiler is the artist,
    so it follows a fixed rule: three tiers at most up to nine panels -- the lettering
    height of a page assumes three -- with an odd panel in a tier of its own in the middle,
    and beyond nine, rows of three with the extras in the earlier tiers.

    Example:
        >>> from scenet.frontends.script_front import default_tiers
        >>> [default_tiers(count) for count in (1, 4, 5, 7, 10)]
        [[1], [2, 2], [2, 1, 2], [2, 3, 2], [3, 3, 2, 2]]
    """
    fixed = {
        1: [1],
        2: [1, 1],
        3: [1, 1, 1],
        4: [2, 2],
        5: [2, 1, 2],
        6: [2, 2, 2],
        7: [2, 3, 2],
        8: [3, 2, 3],
        9: [3, 3, 3],
    }
    if count in fixed:
        return fixed[count]
    rows = -(-count // 3)
    base, extra = divmod(count, rows)
    return [base + 1 if row < extra else base for row in range(rows)]


def _layout(reading: _Reading, page_format: object, source: Path | None) -> PageLayout:
    """The pages a script's PAGE headings lay its panels out on.

    Raises:
        ScriptSyntaxError: Rule `page-layout`, for `@tiers:` that do not add up to the
            page's panels, or a page format that does not validate.
    """
    names = {id(draft): name for name, draft in reading.drafts.items()}
    pages = []
    for page in reading.pages:
        if not page.drafts:
            continue
        panels = [names[id(draft)] for draft in page.drafts]
        counts = page.tiers or default_tiers(len(panels))
        if sum(counts) != len(panels):
            raise ScriptSyntaxError(
                f"line {page.tiers_line}: '@tiers' places {sum(counts)} panels, but PAGE "
                f"{echo(page.label)} has {len(panels)}",
                source=source,
                line=page.tiers_line,
                rule="page-layout",
            )
        tiers, start = [], 0
        for count in counts:
            tiers.append({"panels": panels[start : start + count]})
            start += count
        pages.append({"tiers": tiers})
    data: dict[str, Any] = {"pages": pages}
    if page_format is not None:
        data["page"] = page_format
    try:
        return PageLayout.model_validate(normalise_layout(data))
    except ValidationError as exc:
        raise ScriptSyntaxError(
            f"invalid page format: {summarise(exc, most=5)}", source=source, rule="page-layout"
        ) from exc


#: Lines only a panel can hold, refused outside one: a directive, a caption, a sound.
_BELONGS_TO_A_PANEL = (DIRECTIVE, CAPTION_LABEL, SFX_LINE, BARE_SFX)


def _cue_name(line: str) -> str:
    """The name a cue line gives, which `_looks_like_a_cue` has already accepted."""
    cue = CUE.match(line)
    return cue.group(1).strip() if cue is not None else line


def _modifiers(parentheticals: str | None) -> list[str]:
    """Every word in a label's parentheticals, in the order written, lower case.

    `(OP) (whisper)` and `(OP, whisper)` say the same. Collected into a list, never a set,
    so what is reported about them does not depend on how a set iterates.

    Example:
        >>> from scenet.frontends.script_front import _modifiers
        >>> _modifiers("(OP) (Whisper, burst)")
        ['op', 'whisper', 'burst']
    """
    return [
        part.strip().lower()
        for group in re.findall(r"\(([^)]*)\)", parentheticals or "")
        for part in group.split(",")
        if part.strip()
    ]


def _line_for(
    name: str, modifiers: list[str], number: int, source: Path | None
) -> tuple[str, dict[str, Any]]:
    """What a cue's line is: a balloon of some kind, or a voice over's spoken caption.

    Raises:
        ScriptSyntaxError: Rule `invalid-field`, for two kinds of balloon at once, or a
            voice over with a kind of balloon it does not have.
    """
    kinds = list(
        dict.fromkeys(KIND_MODIFIERS[word] for word in modifiers if word in KIND_MODIFIERS)
    )
    off_panel = any(word in OFF_PANEL for word in modifiers)
    if any(word in VOICE_OVER for word in modifiers):
        if off_panel:
            raise ScriptSyntaxError(
                f"line {number}: {echo(name)} speaks in voice over, as a caption, and from off "
                "panel, as a balloon; a line is one or the other",
                source=source,
                line=number,
            )
        small = [word for word in modifiers if word in SMALL_TYPE]
        if kinds or small:
            what = kinds[0].value if kinds else small[0]
            raise ScriptSyntaxError(
                f"line {number}: {echo(name)} speaks in voice over, which is lettered as a caption "
                f"and has no balloon to be {what} in",
                source=source,
                line=number,
            )
        return "caption", {"by": name, "kind": CaptionKind.SPOKEN.value}
    if len(kinds) > 1:
        raise ScriptSyntaxError(
            f"line {number}: {echo(name)}'s line cannot be both {kinds[0].value} and "
            f"{kinds[1].value}; a balloon has one kind",
            source=source,
            line=number,
        )
    kind = kinds[0] if kinds else BalloonKind.SPEECH
    payload: dict[str, Any] = {"by": name, "kind": kind.value}
    if any(word in SMALL_TYPE for word in modifiers):
        payload["size"] = "small"
    if off_panel:
        # A side is only a side beside a marker: `(left)` alone is a note for the artist.
        side = next((SIDES[word] for word in modifiers if word in SIDES), None)
        payload["off_panel"] = side.value if side is not None else True
    return "say", payload


def _caption_kind(
    speaker: str | None,
    modifiers: list[str],
    number: int,
    source: Path | None,
    cast: Collection[str] = (),
) -> CaptionKind:
    """A caption's kind from its parentheticals: spoken, if it names a speaker and no kind.

    Raises:
        ScriptSyntaxError: An unknown kind, or two.
    """
    kinds: list[CaptionKind] = []
    for word in modifiers:
        if word in VOICE_OVER:
            kinds.append(CaptionKind.SPOKEN)
        elif word in CAPTION_KINDS:
            kinds.append(CAPTION_KINDS[word])
        else:
            known = ", ".join([*sorted(CAPTION_KINDS), "voice over"])
            who = next((name for name in sorted(cast) if _folded(name) == _folded(word)), None)
            if who is not None:
                known += f". A caption {echo(who)} speaks is written 'CAP/{echo(who)}:'"
            raise ScriptSyntaxError(
                f"line {number}: unknown caption kind '{echo(word)}'; known kinds are {known}",
                source=source,
                line=number,
            )
    distinct = list(dict.fromkeys(kinds))
    if len(distinct) > 1:
        raise ScriptSyntaxError(
            f"line {number}: a caption cannot be both {distinct[0].value} and {distinct[1].value}",
            source=source,
            line=number,
        )
    if distinct:
        return distinct[0]
    return CaptionKind.SPOKEN if speaker else CaptionKind.LOCALE


def _take_off_quotes(event: dict[str, Any]) -> None:
    """The quotation marks a writer put around speech, which the lettering adds itself.

    A balloon takes no quotation marks, so one enclosing pair is taken off, when nothing
    inside is quoted. A spoken caption's are the compiler's to add -- one opening each box,
    one closing the speaker's last -- so the writer's opening mark is taken off, and its
    closing one with it. French typography's spaces inside guillemets go too.
    """
    if "say" in event:
        event["say"]["text"] = _unquoted(event["say"]["text"])
    elif "caption" in event and event["caption"].get("kind") == CaptionKind.SPOKEN.value:
        event["caption"]["text"] = _unquoted_spoken(event["caption"]["text"])


def _unquoted(text: str) -> str:
    """Speech without one enclosing pair of quotation marks, if nothing inside is quoted."""
    for opening, closing in _QUOTE_PAIRS:
        if text.startswith(opening) and text.endswith(closing):
            inner = text[1:-1].strip(_QUOTE_SPACE)
            if inner and not any(mark in inner for mark in (*_OPENING_QUOTES, *_CLOSING_QUOTES)):
                return inner
    return text


def _unquoted_spoken(text: str) -> str:
    """A spoken caption without the writer's opening mark, nor its closing one if it has one.

    Blambot's run opens every box with a quote and closes only the last, so a box may well
    open and not close.
    """
    if not text.startswith(_OPENING_QUOTES):
        return text
    inner = text[1:].lstrip(_QUOTE_SPACE)
    if inner.endswith(_CLOSING_QUOTES):
        closed = inner[:-1].rstrip(_QUOTE_SPACE)
        if not any(mark in closed for mark in (*_OPENING_QUOTES, *_CLOSING_QUOTES)):
            inner = closed
    return inner or text


@dataclass
class _ScannedPanel:
    """What the cast pre-pass needs of a panel: where it is, whom it casts, what it is over."""

    page: str | None
    label: str
    cast: set[str] = field(default_factory=set)
    over: str | None = None


def _panel_casts(body: str) -> list[frozenset[str]]:
    """Each panel's cast from its `@cast:` directives, and what it inherits by `@over:`.

    In the order of the headings. Read before the panels are, because a cue on one line may
    name a cast member a directive further down the same panel adds, or the panel it is over.
    """
    scanned: list[_ScannedPanel] = []
    headings = _Headings()
    for raw in body.split("\n"):
        written = raw.strip()
        if not written or HORIZONTAL_RULE.match(written):
            headings.blank()
            continue
        line = _recognisable(written)
        draft = headings.read(written, 0)[1]
        if draft is not None:
            scanned.append(_ScannedPanel(page=draft.page, label=draft.label))
        directive = DIRECTIVE.match(line)
        if directive is None or not scanned:
            continue
        if directive.group(1) == OVER_KEY:
            scanned[-1].over = directive.group(2).strip()
        elif directive.group(1) == "cast":
            try:
                members = load(directive.group(2).strip())
            except yaml.YAMLError:
                continue  # reported, at its line, when the panel itself is read
            if isinstance(members, dict):
                scanned[-1].cast.update(str(name) for name in members if not is_extension(name))
    return _inherited_casts(scanned)


def _inherited_casts(scanned: list[_ScannedPanel]) -> list[frozenset[str]]:
    """Each scanned panel's cast, with that of every panel up its `@over:` chain."""
    labels = [panel.label for panel in scanned]
    paged = len(set(labels)) != len(labels)
    names = [f"{panel.page}-{panel.label}" if paged else panel.label for panel in scanned]
    by_name = dict(zip(names, scanned, strict=True))

    def cast_of(panel: _ScannedPanel, seen: frozenset[str]) -> frozenset[str]:
        if panel.over is None:
            return frozenset(panel.cast)
        label = _number_label(panel.over)
        here = f"{panel.page}-{label}" if panel.page is not None else None
        parent = by_name.get(here or "") or by_name.get(label)
        if parent is None or parent.label in seen:
            # A missing parent or a cycle is reported when the panels are composed.
            return frozenset(panel.cast)
        return frozenset(panel.cast) | cast_of(parent, seen | {panel.label})

    return [cast_of(panel, frozenset()) for panel in scanned]


def _unusable_name(cast: object) -> tuple[str, str] | None:
    """The first cast member whose id is not an identifier, and what is wrong with it.

    `CAP` is a label, so a cast member called it could never speak; `DR. NO` holds a
    reserved character. The grammar is every frontend's (`scenet.identifiers`).
    """
    if not isinstance(cast, dict):
        return None
    for name in cast:
        problem = IDENTIFIERS.problem(str(name))
        if problem is not None:
            return str(name), problem
    return None


def _check_panel_names(drafts: dict[str, _PanelDraft], source: Path | None) -> None:
    """Refuse a panel whose name is not an identifier, at its heading.

    A name is the heading's label, or its page's and its own, `2-1`: `PANEL 1.5` and
    `PAGE 3.5` give names with a reserved full stop in them.

    Raises:
        ScriptSyntaxError: Rule `invalid-identifier`, at the first such panel's heading.
    """
    for name, draft in drafts.items():
        problem = IDENTIFIERS.problem(name)
        if problem is not None:
            raise ScriptSyntaxError(
                f"line {draft.line}: PANEL {echo(draft.label)}: {problem}",
                source=source,
                line=draft.line,
                rule="invalid-identifier",
            )


def _read_script(
    body: str, source: Path | None, *, offset: int = 0, cast: frozenset[str] = frozenset()
) -> _Reading:
    """Read the script body into panel drafts, and what was noticed along the way.

    Args:
        body: The script after its front matter.
        source: The file, for error messages.
        offset: Lines of the file before the body, added to every reported line number.
        cast: The front matter's cast, which tells a forgotten PANEL heading from a title.
    """
    reader = _Reader(source, cast, _panel_casts(body))
    reader.read(body, offset)
    return reader.reading()


def _name_panels(
    drafts: list[_PanelDraft], source: Path | None, unread_pages: Sequence[tuple[int, str]]
) -> dict[str, _PanelDraft]:
    """Name every panel, by its page as well as its number when the numbers repeat.

    Some writers number panels straight through a script; publishers' formats start again
    at `Panel 1` on every page. A script whose labels never repeat keeps them as names,
    exactly as before pages meant anything. Otherwise every panel is named
    `page-panel` -- `2-1` for PANEL 1 under PAGE TWO -- so the names stay uniform.

    A panel that still cannot be told apart is reported, never overwritten: that used to
    lose the earlier panel without a word. The error names a line of `unread_pages` that
    stands before it, since the page that line does not open may be all that is missing.

    Raises:
        ScriptSyntaxError: Rule `duplicate-panel`, at the heading that repeats, or at a
            panel that has no page to be named by.
    """
    labels = [draft.label for draft in drafts]
    if len(set(labels)) == len(labels):
        return {draft.label: draft for draft in drafts}

    seen: dict[tuple[str | None, str], _PanelDraft] = {}
    for draft in drafts:
        first = seen.setdefault((draft.page, draft.label), draft)
        if first is not draft:
            where = f" on page {echo(draft.page)}" if draft.page is not None else ""
            raise ScriptSyntaxError(
                f"line {draft.line}: PANEL {echo(draft.label)} appears twice{where}; the first is "
                f"on line {first.line}. Number panels straight through, or start each page "
                f"with a PAGE heading{_opens_no_page(unread_pages, first.line, draft.line)}",
                source=source,
                line=draft.line,
                rule="duplicate-panel",
            )

    named: dict[str, _PanelDraft] = {}
    for draft in drafts:
        if draft.page is None:
            raise ScriptSyntaxError(
                f"line {draft.line}: panel numbers repeat, so each panel is named by its "
                f"page, and PANEL {echo(draft.label)} comes before any PAGE heading"
                f"{_opens_no_page(unread_pages, 0, draft.line)}",
                source=source,
                line=draft.line,
                rule="duplicate-panel",
            )
        named[f"{draft.page}-{draft.label}"] = draft
    return named


def _opens_no_page(unread_pages: Sequence[tuple[int, str]], after: int, before: int) -> str:
    """The first line between two others that looks like a PAGE heading and is not read as one."""
    for number, line in unread_pages:
        if after < number < before:
            return f"; line {number}, {echo_quoted(line)}, opens no page"
    return ""


def _apply_directive(line: str, draft: _PanelDraft, number: int, source: Path | None) -> bool:
    """Handle an `@key: value` line. Returns whether the line was one."""
    if EXTENSION_DIRECTIVE.match(line):
        # An extension: the line is the tool's, and nothing of the panel.
        return True
    directive = DIRECTIVE.match(line)
    if not directive:
        return False
    key, value = directive.group(1), directive.group(2).strip()
    if key in DOCUMENT_KEYS:
        raise ScriptSyntaxError(
            f"line {number}: {own_document_key(key, 'in the front matter')}",
            source=source,
            line=number,
            rule="unknown-key",
        )
    if key == "script":
        raise ScriptSyntaxError(
            f"line {number}: a panel's script is written by its cues, captions and sound "
            "effects; '@script:' would replace them. Write each line as a cue instead",
            source=source,
            line=number,
            rule="duplicate-key",
        )
    if key == DIRECTION_KEY:
        raise ScriptSyntaxError(
            f"line {number}: {own_direction('in the front matter')}",
            source=source,
            line=number,
            rule="panel-direction",
        )
    path = ("camera", key) if key in CAMERA_DIRECTIVES else (key,)
    first = draft.directive_lines.get(path)
    if first is not None:
        # The second used to replace the first without a word -- `@setting:` twice lost
        # the first one's weather -- which is the loss `duplicate-key` reports in YAML.
        raise ScriptSyntaxError(
            f"line {number}: '@{echo(key)}' is written twice in this panel; the first is on line "
            f"{first}. Write it once, with everything it sets",
            source=source,
            line=number,
            rule="duplicate-key",
        )
    draft.directive_lines[path] = number
    if key in CAMERA_DIRECTIVES:
        draft.camera[key] = _camera_word(key, value, number, source, draft.label)
        return True
    if key in (OVER_KEY, DESCRIPTION_KEY):
        # Kept as written. YAML would read the panel name `07` as the number 7, and a
        # description `9:14, and Alice waves` as a mapping -- or `9:14` as 554.
        draft.settings[key] = value
        return True
    try:
        draft.settings[key] = without_extensions(load(value))
    except ProfileError as exc:
        raise ScriptSyntaxError(
            f"line {number}: in directive '@{echo(key)}', {exc.summary}",
            source=source,
            line=number,
            rule=exc.rule,
        ) from exc
    except yaml.YAMLError as exc:
        raise ScriptSyntaxError(
            f"line {number}: cannot read directive '@{echo(key)}': {describe(exc)}",
            source=source,
            line=number,
        ) from exc
    if key == "cast":
        found = _directive_cast(draft.settings[key], number, source)
        draft.settings[key], draft.listed = found.document["cast"], found.written
    unusable = _unusable_name(draft.settings[key]) if key == "cast" else None
    if unusable is not None:
        raise ScriptSyntaxError(
            f"line {number}: {unusable[1]}",
            source=source,
            line=number,
            rule="invalid-identifier",
        )
    return True


def _directive_cast(cast: object, number: int, source: Path | None) -> Lowered:
    """An `@cast:` directive's value, its list form as the mapping form it stands for.

    Raises:
        ScriptSyntaxError: An item of the list at fault, at the directive's line.
    """
    found = lowered({"cast": cast})
    if found.faults:
        raise ScriptSyntaxError(
            f"line {number}: in directive '@cast', {found.faults[0].message}",
            source=source,
            line=number,
            rule=found.faults[0].rule,
        )
    return found


def _camera_word(key: str, value: str, number: int, source: Path | None, panel: str) -> str:
    """A shot or an angle as the language spells it, from English or from French.

    Raises:
        ScriptSyntaxError: Rule `invalid-field`, for a word that is neither, naming both
            the English and the French ones.
    """
    english = [item.value for item in (ShotType if key == "shot" else CameraAngle)]
    french = FRENCH_SHOTS if key == "shot" else FRENCH_ANGLES
    # `Close Up` and `close-up` are `close_up`: English is folded as French is.
    word = _folded(value.replace("_", " "))
    known = {_folded(name.replace("_", " ")): name for name in english} | french
    if word in known:
        return known[word]
    retired = retired_value(key, word.replace(" ", "_"), prefix="@")
    if retired is not None:
        raise ScriptSyntaxError(
            f"line {number}: in PANEL {echo(panel)}, {retired}",
            source=source,
            line=number,
        )
    named = sorted({_FRENCH_SPELLINGS.get(word, word) for word in french if len(word) > 3})
    raise ScriptSyntaxError(
        f"line {number}: in PANEL {echo(panel)}, unknown {key} '{echo(value)}'; known are "
        f"{', '.join(english)}, or in French {', '.join(named)}",
        source=source,
        line=number,
    )


# The French names as written, for a message: the table compares them folded.
_FRENCH_SPELLINGS = {
    "plan d ensemble": "plan d'ensemble",
    "plan americain": "plan américain",
    "plan rapproche taille": "plan rapproché taille",
    "plan mi moyen": "plan mi-moyen",
    "plan rapproche poitrine": "plan rapproché poitrine",
    "plan rapproche": "plan rapproché",
    "plan rapproche epaule": "plan rapproché épaule",
    "plan epaule": "plan épaule",
    "tres gros plan": "très gros plan",
    "plongee": "plongée",
    "contre plongee": "contre-plongée",
}


def _read_cue(line: str) -> tuple[str, list[str]] | None:
    """Parse a character cue -- its name and its modifiers -- or return None if not one."""
    if not _looks_like_a_cue(line):
        return None
    cue = CUE.match(line)
    if cue is None:  # pragma: no cover -- _looks_like_a_cue already matched
        return None
    return cue.group(1).strip(), _modifiers(cue.group(2))


def _read_sfx(
    line: str, number: int, source: Path | None
) -> tuple[dict[str, Any], str | None] | None:
    """Parse an `SFX` line, or return None if the line is not one.

    Returns:
        What the parenthetical said -- `from` and `size` -- and the sound, or `None` for
        the sound when it is on the next line, as Dark Horse's format writes it.

    Raises:
        ScriptSyntaxError: The parenthetical names two sources. A name that is not in the
            cast is reported by validation, as `unknown-actor`, like any other.
    """
    found = SFX_LINE.match(line) or BARE_SFX.match(line)
    if found is None:
        return None
    payload: dict[str, Any] = {}
    for item in (part.strip() for part in (found.group(1) or "").split(",")):
        if not item:
            continue
        if item.lower() in SFX_SIZES:
            payload["size"] = item.lower()
        elif "from" in payload:
            raise ScriptSyntaxError(
                f"line {number}: an SFX comes from one actor, not {echo_quoted(payload['from'])} "
                f"and {echo_quoted(item)}; the parenthetical takes a cast name and a size, as 'SFX "
                "(BOB, large): BLAM'",
                source=source,
                line=number,
            )
        else:
            payload["from"] = item
    return payload, (found.group(2).strip() if found.re is SFX_LINE else None)


def normalise_text(text: str) -> str:
    r"""A script as it is read, whatever the editor that saved it did.

    - **Line endings become line feeds.** Python's text mode does this silently when
      reading a file, which is why it took a browser to notice: the playground hands over
      the bytes it was given, and a script saved by a Windows editor -- or pasted from one
      -- arrives with CRLF. The front-matter pattern then does not match, the `---` fence
      is read as prose, and the whole document is rejected for having content before the
      first PANEL heading.
    - **A byte-order mark is dropped.** Some Windows editors still write one, and it hid
      the front matter in exactly the same way.
    - **Text is composed (NFC).** A macOS editor may store `É` as `E` and a combining
      accent, and a name typed that way in a cue is the same name the front matter
      composed; compared as stored, the cue named nobody.

    Example:
        >>> from scenet.frontends.script_front import normalise_text
        >>> normalise_text("\ufeffZOE\u0308\r\n") == "ZO\u00cb\n"
        True
    """
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    return unicodedata.normalize("NFC", text)


@dataclass(frozen=True, slots=True)
class PanelLines:
    """Where a script panel was written, for a finding about it to point at.

    Attributes:
        heading: The line of its PANEL heading.
        events: The line each entry of its `script` was written on, in order: a speech's
            cue, a caption's or a sound effect's own line.
        directives: The line each of its directives was written on, by the path in the
            panel it sets: `("setting",)` for `@setting:`.
        written: What its own directives set, as read and before the front matter is merged
            in: `{"cast": {"ALICE": {"pose": "pointing"}}}` for `@cast: {ALICE: {pose:
            pointing}}`. A fault at a path written here is the panel's, even where the front
            matter declares the same key.
        over: The name of the panel its `@over:` names, as the script names it -- `2-1` for
            `@over: 1` on page two -- or `None`.
    """

    heading: int
    events: tuple[int, ...]
    directives: Mapping[tuple[str, ...], int] = field(default_factory=dict[tuple[str, ...], int])
    written: Mapping[str, Any] = field(default_factory=dict[str, Any])
    over: str | None = None

    def line_of(self, loc: tuple[str | int, ...]) -> int:
        """The line that holds what `loc`, a path within the panel, points at.

        An event's own line, or the line of the directive that set the value; anything
        else, the front matter's say, was not written in the panel: its heading.

        Example:
            >>> from scenet.frontends.script_front import PanelLines
            >>> lines = PanelLines(heading=4, events=(6,), directives={("camera",): 5})
            >>> [lines.line_of(loc) for loc in [("script", 0), ("camera", "shot"), ("cast",)]]
            [6, 5, 4]
        """
        return _line_of(loc, self.heading, self.events, self.directives)


@dataclass(frozen=True, slots=True)
class ScriptDocument:
    """A comic script, read and validated, and where each of its panels was written.

    Attributes:
        panels: Panel name to scene graph, in the order the panels appear.
        lines: Panel name to the lines it was written on.
        notes: What reading it noticed that is worth saying but is not a fault -- a cue
            with nothing said under it, a page whose count its panels do not match.
        descriptions: Panel name to its prose, which is kept and never interpreted.
        title_page: The prose before the first heading: Dark Horse's format opens with the
            writer's name and address.
        page_notes: Page to the prose between its heading and its first panel.
        layout: The pages its PAGE headings lay its panels out on; none without them.
        meta: Its front matter's `meta:`, each value as text.
        language: Its front matter's `language:`, the language its words are written in.
    """

    panels: dict[str, PanelIR]
    lines: dict[str, PanelLines]
    notes: tuple[ScriptNote, ...] = ()
    descriptions: dict[str, tuple[str, ...]] = field(default_factory=dict)
    title_page: tuple[str, ...] = ()
    page_notes: dict[str, tuple[str, ...]] = field(default_factory=dict)
    layout: PageLayout = field(default_factory=PageLayout)
    meta: dict[str, Any] = field(default_factory=dict[str, Any])
    language: str | None = None
    #: Which of its values each panel's directives write, and which the front matter does.
    _origins: Origins = field(default_factory=Origins, repr=False, compare=False)

    @property
    def direction(self) -> Direction:
        """Which way the script is read: its front matter's, which every panel takes."""
        return next((panel.direction for panel in self.panels.values()), Direction.LTR)


def _front_matter_region(text: str, offset: int, path: tuple[str | int, ...]) -> Region:
    """Where in the file a key of the front matter is written, block style or flow style.

    Located in the front matter as YAML sees it, each marker line left blank so that every
    line is the file's. The block was read as YAML already, so it composes and the key is in
    it: the document's start is never where this points.
    """
    block = "\n".join(
        "" if written.strip() == "---" else written for written in text.split("\n")[:offset]
    )
    return locate(block, path) or DOCUMENT_START


def _check_front_matter_cast(cast: object, text: str, offset: int, source: Path | None) -> None:
    """Each member of the front matter's cast, checked once, where it is written.

    A panel draws only some of them, so a member no panel draws is checked by no
    panel: `at: nowhere` on one would otherwise build without a word.

    Raises:
        ScriptSyntaxError: The member's first fault, at its line in the front matter.
    """
    if not isinstance(cast, dict):
        return
    for actor, member in cast.items():
        if not isinstance(member, dict):
            continue
        try:
            CastMember.model_validate(member)
        except ValidationError as exc:
            first = errors_of(exc, model=CastMember, within=("cast", actor))[0]
            rule, loc = rule_for_pydantic(first)
            message = str(first["msg"]).removeprefix("Value error, ")
            where = spelled_place(("cast", actor, *loc))
            raise _front_matter_fault(
                f"in the front matter, at {where}: {message}",
                text,
                offset,
                ("cast", actor, *loc),
                rule=rule,
                source=source,
                said=said_by(first),
            ) from exc


def _front_matter_fault(
    message: str,
    text: str,
    offset: int,
    path: tuple[str | int, ...],
    *,
    rule: str,
    source: Path | None,
    said: dict[str, Any] | None = None,
) -> ScriptSyntaxError:
    """A fault of the front matter, at the key or the value `path` names, as its line says.

    `said` is what its finding allows and suggests, which the error's finding carries.
    """
    region = _front_matter_region(text, offset, pointed_at(rule, path))
    line = region.start.line
    fault = ScriptSyntaxError(
        f"line {line}: {message}",
        source=source,
        line=line,
        rule=rule,
        # A key written over two lines, `? "DR.` then `NO"`, has no one line's columns.
        columns=(
            (region.start.column, region.end.column)
            if region.end.line == region.start.line
            else None
        ),
    )
    if said:
        fault.findings = tuple(replace(item, **said) for item in fault.findings)
    return fault


def _check_direction(value: object, text: str, offset: int, source: Path | None) -> None:
    """Refuse a front matter `direction` that is neither `ltr` nor `rtl`, at its own line.

    Checked here rather than left to each panel's validation, which would report it at the
    first PANEL heading -- a line that does not hold it. `null` asks for the default.

    Raises:
        ScriptSyntaxError: Rule `invalid-field`.
    """
    if value is None or value in {direction.value for direction in Direction}:
        return
    allowed = " or ".join(f"'{direction.value}'" for direction in Direction)
    raise _front_matter_fault(
        f"'direction' is {allowed}, not {echo_quoted(value)}",
        text,
        offset,
        (DIRECTION_KEY,),
        rule="invalid-field",
        source=source,
    )


#: Why a comic script's front matter has no `script:`: its lines are written as cues.
NO_FRONT_MATTER_SCRIPT = (
    "a comic script's lines are its cues, captions and sound effects, each under its PANEL "
    "heading, so its front matter has no 'script'"
)

#: Why a comic script says it is a panel in vain.
A_SCRIPT_IS_A_SCENE = (
    "a comic script is a scene, whose panels are its PANEL headings, so its kind is `scene`: "
    "write `kind: scene`, or leave `kind` out"
)


def _check_head(
    front_matter: dict[str, Any], text: str, offset: int, source: Path | None
) -> tuple[dict[str, Any], DocumentHead]:
    """The front matter without the document's own keys, and those, each checked at its line.

    Raises:
        ScriptSyntaxError: A later language, alone; a key of the wrong shape; one kept for
            later; a kind no script is; or a `script:`.
    """
    head, rest = split_head(front_matter, DOCUMENT_KEYS)
    later = language_fault(head)
    if later is not None:
        raise _front_matter_fault(
            str(later), text, offset, later.loc, rule=later.rule, source=source
        )
    try:
        said = DocumentHead.model_validate(head)
    except ValidationError as exc:
        first = errors_of(exc, model=DocumentHead)[0]
        rule, loc = rule_for_pydantic(first)
        message = str(first["msg"]).removeprefix("Value error, ")
        raise _front_matter_fault(
            f"in the front matter, '{spelled_place(loc)}': {message}",
            text,
            offset,
            loc,
            rule=rule,
            source=source,
        ) from exc
    fault = kind_fault(head, Kind.SCENE, why=A_SCRIPT_IS_A_SCENE)
    if fault is not None:
        raise _front_matter_fault(
            str(fault), text, offset, fault.loc, rule=fault.rule, source=source
        )
    if SCRIPT_KEY in rest:
        raise _front_matter_fault(
            NO_FRONT_MATTER_SCRIPT, text, offset, (SCRIPT_KEY,), rule="unknown-key", source=source
        )
    return rest, said


@dataclass(frozen=True, slots=True)
class RefusedPanel:
    """A panel that did not validate, for a checker to find every fault of.

    Attributes:
        document: The panel as composed, not yet normalised.
        staged: Where each relation of its `staging` stood in the staging as written, since
            those about somebody the panel does not draw are gone from it.
    """

    document: dict[str, Any]
    staged: tuple[int, ...]


def parse_script_document(
    text: str, *, source: Path | None = None, refused: dict[str, RefusedPanel] | None = None
) -> ScriptDocument:
    r"""Parse comic script, keeping the line each panel and each of its events is on.

    `parse_script` is this, less the lines. A checker reporting a fault in a panel that
    did validate -- a balloon over the word limit, say -- needs to know where it is.

    Given `refused`, a panel that does not validate is no error: it is left out of
    `panels`, and put in `refused` by its name, as composed -- the front matter, `@over:`
    and its own directives merged, not yet normalised -- for a checker to find every
    fault of, with where each relation of its staging was written. Whatever stops the
    script being read at all is still raised.

    Example:
        >>> from scenet.frontends.script_front import parse_script_document
        >>> document = parse_script_document(
        ...     "---\ncast: {A: {reference: alice}}\n---\nPANEL 1\nA\nHi.\n"
        ... )
        >>> document.lines["1"]
        PanelLines(heading=4, events=(5,), directives={}, written={}, over=None)
    """
    # Anything that reaches here as a string gets the treatment a file would have had,
    # and the same whatever editor saved it.
    size = len(text.encode("utf-8", "surrogatepass"))
    if size > LIMITS.document_bytes:
        raise ScriptSyntaxError(
            past("document_bytes", size, LIMITS.document_bytes), source=source, rule=LIMIT_RULE
        )
    text = normalise_text(text)
    front_matter, body, offset = _split_front_matter(text, source)
    front_matter, head = _check_head(front_matter, text, offset, source)
    if "pages" in front_matter:
        raise _front_matter_fault(
            "a comic script's pages come from its PAGE headings, so its front matter has no "
            "`pages:`; `page:` sets their format",
            text,
            offset,
            ("pages",),
            rule="page-layout",
            source=source,
        )
    if DESCRIPTION_KEY in front_matter:
        # The front matter is merged under every panel, and a description says what one
        # picture shows.
        raise _front_matter_fault(
            NOT_A_DEFAULT, text, offset, (DESCRIPTION_KEY,), rule="unknown-key", source=source
        )
    _check_direction(front_matter.get(DIRECTION_KEY), text, offset, source)
    # The list form of the cast, as the mapping form it stands for (#356).
    found = lowered(front_matter)
    if found.faults:
        first = found.faults[0]
        raise _front_matter_fault(
            first.message, text, offset, first.loc, rule=first.rule, source=source
        )
    front_matter = found.document
    page_format = front_matter.pop("page", None)
    cast = front_matter.get("cast")
    unusable = _unusable_name(cast)
    if unusable is None:
        _check_front_matter_cast(cast, text, offset, source)
    if unusable is not None:
        name, problem = unusable
        # At the key, quoted or not, flow style or block.
        raise _front_matter_fault(
            problem, text, offset, ("cast", name, KEY), rule="invalid-identifier", source=source
        )
    reading = _read_script(
        body, source, offset=offset, cast=frozenset(cast if isinstance(cast, dict) else ())
    )
    panels = reading.drafts

    if not panels:
        raise _no_panels(body, offset, source)

    notes = list(reading.notes)
    layout = _layout(reading, page_format, source)
    validated, origins = _validate(panels, found, source, notes, refused=refused)
    return ScriptDocument(
        panels=validated,
        lines={
            name: PanelLines(
                heading=draft.line,
                events=tuple(draft.event_lines),
                directives=dict(draft.directive_lines),
                written=copy.deepcopy(draft.settings),
                # Resolved as `_composed` resolves it, which has refused any it could not.
                over=_over_target(target, name, draft, panels)
                if isinstance(target := draft.settings.get(OVER_KEY), str)
                else None,
            )
            for name, draft in panels.items()
        },
        notes=tuple(notes),
        descriptions={name: tuple(draft.description) for name, draft in panels.items()},
        title_page=tuple(reading.title_page),
        page_notes={page: tuple(lines) for page, lines in reading.page_notes.items()},
        layout=layout,
        meta=head.said(),
        language=head.language,
        _origins=origins,
    )


def _no_panels(body: str, offset: int, source: Path | None) -> ScriptSyntaxError:
    """A script with no panel: at the first line that may be meant as one, if any does.

    `PANEL 1 Maya climbs.`, which opens like a heading, or `1. Wide shot`, numbered as one.
    """
    headings = _Headings()
    for number, raw in enumerate(body.split("\n"), start=offset + 1):
        written = raw.strip()
        line = _recognisable(written)
        advice = headings.unread(written)
        if advice is not None and PANEL_WORD.match(line):
            return ScriptSyntaxError(
                f"line {number}: no PANEL headings found; {echo_quoted(line)} opens like one, but "
                f"is not read as one. {advice}",
                source=source,
                line=number,
            )
        numbered = NUMBERED_ITEM.match(line)
        if numbered is not None:
            heading = f"PANEL {numbered.group('number')}."
            return ScriptSyntaxError(
                f"line {number}: no PANEL headings found, and a number alone opens no panel; "
                f"write it '{echo(heading)}', with its description after it",
                source=source,
                line=number,
            )
        if written:
            headings.read(written, number)
        else:
            headings.blank()
    return ScriptSyntaxError("no PANEL headings found", source=source)


def note_findings(
    notes: Sequence[ScriptNote], text: str, source: Path | None
) -> tuple[Diagnostic, ...]:
    """A script's notes as findings: each its rule, its path, and the whole of its line.

    The one place a script's notes become findings, which `scenet check` reports and a
    compiled :class:`Book <scenet.pipeline.Book>` carries, so the two cannot disagree.
    """
    lines = normalise_text(text).split("\n")
    return tuple(
        Diagnostic(
            rule=note.rule,
            message=note.message,
            path=note.path,
            source=source,
            region=whole_line(lines, note.line),
        )
        for note in notes
    )


def parse_script_ir(text: str, *, source: Path | None = None) -> DocumentIR:
    r"""Parse a comic script into the IR every frontend returns.

    :func:`parse_script_document` less what only a checker needs -- the lines each panel
    was written on, its prose -- and with its notes as findings.

    Args:
        text: The script.
        source: Path it came from, prefixed to every error message and named by every
            finding.

    Returns:
        Its panels, the pages its PAGE headings lay them out on, its front matter's
        `meta:` and `language:`, and what reading it noticed.

    Raises:
        ScriptSyntaxError: The script cannot be parsed, or a panel does not validate.

    Example:
        >>> from scenet.frontends.script_front import parse_script_ir
        >>> document = parse_script_ir("---\ncast: {A: {reference: alice}}\n---\nPANEL 1\nA\n")
        >>> list(document.panels), [note.rule for note in document.findings]
        (['1'], ['looks-like-dialogue'])
    """
    document = parse_script_document(text, source=source)
    return DocumentIR(
        panels=document.panels,
        layout=document.layout,
        meta=document.meta,
        language=document.language,
        findings=note_findings(document.notes, text, source),
        form="script",
        _origins=document._origins,  # pyright: ignore[reportPrivateUsage]  # its own module's
    )


def parse_script(text: str, *, source: Path | None = None) -> dict[str, PanelIR]:
    r"""Parse a comic script into validated IR, one scene graph per panel, without compiling it.

    The comic-script format is the one writers already use: `PANEL` headings, a description,
    then each speaker's name in capitals over their line. Its front matter, between `---`
    lines, is YAML.

    Args:
        text: A comic script.
        source: Path the text came from, prefixed to every error message.

    Returns:
        Panel name to scene graph, in the order the panels appear.

    Raises:
        ScriptSyntaxError: The script cannot be parsed -- no `PANEL` heading, or dialogue
            before the first -- or a panel does not validate. Its `line` says where.

    Note:
        A page heading groups panels for reading only; a script has no page layout.

    Example:
        >>> from scenet import parse_script
        >>> panels = parse_script(
        ...     "---\ncast: {ALICE: {reference: alice}}\n---\n"
        ...     "PANEL 1\n\nALICE\nYou forgot your umbrella!\n"
        ... )
        >>> [event.text for event in next(iter(panels.values())).script]
        ['You forgot your umbrella!']

    See Also:
        :func:`compile <scenet.pipeline.compile>`, to compile it.
        :func:`load_script <scenet.frontends.script_front.load_script>`, to read a file.
    """
    return parse_script_document(text, source=source).panels


def _without_loose_sources(
    document: dict[str, Any],
    name: str,
    draft: _PanelDraft,
    notes: list[ScriptNote],
    off_panel: Collection[str],
) -> dict[str, Any]:
    """A panel whose `FX (THEO)` comes from nobody, where the panel does not draw Theo.

    `SFX (THEO)` is an error there. `FX (THEO)` was prose before it was a label, and the script
    was accepted: the name is noted.
    """
    cast = document.get("cast")
    drawn = {who for who, member in cast.items() if member is not None} if cast else set()
    script = list(document["script"])
    for index in sorted(draft.loose_sources):
        sound = script[index]["sfx"]
        source = sound["from"]
        if source in drawn and source not in off_panel:
            continue
        script[index] = {"sfx": {key: value for key, value in sound.items() if key != "from"}}
        line = draft.event_lines[index]
        notes.append(
            ScriptNote(
                rule="unread-parenthetical",
                message=(
                    f"line {line}: '({echo(source)})' does not apply, since PANEL {name} does not "
                    f"draw {echo(source)} for a sound to come from"
                ),
                line=line,
                path=("panels", name, "script", index, "sfx", "from"),
            )
        )
    return {**document, "script": script}


def _off_panel(
    document: dict[str, Any],
    name: str,
    draft: _PanelDraft,
    notes: list[ScriptNote],
    source: Path | None,
    *,
    written: tuple[int, ...],
) -> tuple[dict[str, Any], tuple[int, ...]]:
    """A panel with everybody who speaks from off panel in it left out of it.

    Off panel means in the scene but not in the frame. The front matter is the scene's
    cast, so `ALICE (OP)` leaves Alice out of this panel -- and out of every staging
    relation that names her, each with a note, since that changes what the panel stages.
    All but one kind: `BOB looking_at ALICE` still holds, since Bob may look toward the
    side of the frame she is heard from.
    It is worked out from the panel's own lines, after its `@over:` chain and the front
    matter are merged, so a panel over this one does not inherit her absence. Where she
    was written to stand, `at: left_third` say, is the side her tail ends on, unless the
    cue named one.

    Args:
        document: The panel, settled.
        name: The panel's name.
        draft: The panel as drafted, for its lines.
        notes: Where a note is added for each relation dropped.
        source: The script's file, for a refusal.
        written: Where each relation of the settled staging stood in the staging as
            written, so that a note names its entry and not its place in what is left.

    Returns:
        The panel, and where each relation still in its staging was written.

    Raises:
        ScriptSyntaxError: Rule `off-panel-speaker`, for a speaker the panel's own
            `@cast:` draws, or one who speaks both on and off panel in it.
    """
    speakers: dict[str, int] = {}
    drawn: dict[str, int] = {}
    for index, event in enumerate(draft.events):
        say = event.get("say")
        if say is None:
            continue
        side = speakers if say.get("off_panel", False) is not False else drawn
        side.setdefault(say["by"], index)
    own_cast = draft.settings.get("cast")
    for speaker, index in speakers.items():
        line = draft.event_lines[index]
        if speaker in drawn:
            later = draft.event_lines[max(index, drawn[speaker])]
            raise ScriptSyntaxError(
                f"line {later}: {echo(speaker)} speaks both on and off panel in PANEL "
                f"{echo(name)}; a speaker is drawn in a panel, or speaks from outside it",
                source=source,
                line=later,
                rule="off-panel-speaker",
            )
        if isinstance(own_cast, dict) and own_cast.get(speaker) is not None:
            raise ScriptSyntaxError(
                f"line {line}: {echo(speaker)} speaks from off panel, but this panel's own @cast: "
                "draws them; leave them out of it",
                source=source,
                line=line,
                rule="off-panel-speaker",
            )
    document = _without_loose_sources(document, name, draft, notes, speakers)
    cast = document.get("cast")
    leaving = [speaker for speaker in speakers if isinstance(cast, dict) and speaker in cast]
    if not leaving or not isinstance(cast, dict):
        return document, written
    document = {
        **document,
        "cast": {key: value for key, value in cast.items() if key not in leaving},
    }
    for index, event in enumerate(document["script"]):
        source_of = event["sfx"].get("from") if "sfx" in event else None
        if source_of in leaving:
            cue = draft.event_lines[speakers[source_of]]
            line = draft.event_lines[index]
            raise ScriptSyntaxError(
                f"line {line}: in PANEL {name}, a sound comes from {echo(source_of)}, who speaks "
                f"from off panel on line {cue}, so is not drawn here for a sound to come from. "
                "Write the sound with nobody's name",
                source=source,
                line=line,
                rule="unknown-actor",
                loc=("panels", name, "script", index, "sfx", "from"),
                panel=name,
            )
    document["script"] = [on_their_side(event, cast) for event in document["script"]]
    staging = document.get("staging")
    if isinstance(staging, list):
        kept = []
        left: list[int] = []
        for kept_at, relation in enumerate(staging):
            index = written[kept_at]
            named = next((speaker for speaker in leaving if names(relation, speaker)), None)
            if named is None or looks_toward(relation, named, leaving):
                kept.append(relation)
                left.append(index)
                continue
            line = draft.event_lines[speakers[named]]
            notes.append(
                ScriptNote(
                    rule="dropped-relation",
                    message=(
                        f"line {line}: '{echo(relation_text(relation))}' does not apply in PANEL "
                        f"{name}, where {echo(named)} speaks from off panel and is not drawn"
                    ),
                    line=line,
                    path=("panels", name, "staging", index),
                )
            )
        document["staging"] = kept
        written = tuple(left)
    return document, written


def _drawn(panels: dict[str, _PanelDraft]) -> dict[str, frozenset[str]]:
    """Who of the front matter's cast each panel draws.

    Who speaks in it, from off panel too -- `_off_panel` then takes them out of the picture,
    on the side they were written to stand -- who a sound comes from, whom its own `@cast:`
    or `@staging:` names, and whomever the panel it is drawn `@over:` draws. Nobody else: a panel of
    description, captions or sounds only is cast-less, an establishing shot or an insert,
    and a silent panel draws whom its `@cast:` names.
    """
    found: dict[str, frozenset[str]] = {}

    def of(name: str) -> frozenset[str]:
        if name in found:
            return found[name]
        draft = panels[name]
        named = {
            str(value)
            for event in draft.events
            for verb, key in (("say", "by"), ("sfx", "from"))
            if isinstance(inner := event.get(verb), dict) and (value := inner.get(key)) is not None
        }
        own = draft.settings.get("cast")
        if isinstance(own, dict):
            named |= set(own)
        staged = draft.settings.get("staging")
        for relation in staged if isinstance(staged, list) else ():
            words = relation.split() if isinstance(relation, str) else []
            if isinstance(relation, dict):
                words = [str(relation.get("subject")), str(relation.get("object"))]
            named |= set(words[:1] + words[-1:])
        target = draft.settings.get(OVER_KEY)
        if isinstance(target, str):
            # `_composed` has refused an `@over:` that names no panel, its own, or a loop.
            named |= of(_over_target(target, name, draft, panels))
        found[name] = frozenset(named)
        return found[name]

    for name in panels:
        of(name)
    return found


def _meant_by_case(
    panels: dict[str, _PanelDraft], front_matter: dict[str, Any]
) -> dict[str, frozenset[str]]:
    """Whom of the front matter's cast a speaker nobody casts has the name of, but for its case.

    `MAYA`, where `maya` is cast, is an `unknown-actor` error. Each such panel keeps `maya` in
    its cast, so that the error can name who is meant; a panel that is read keeps nobody more.
    """
    cast = front_matter.get("cast")
    if not isinstance(cast, dict):
        return {}
    known = {*cast}
    for draft in panels.values():
        own = draft.settings.get("cast")
        known |= {*own} if isinstance(own, dict) else set[str]()
    members: dict[str, set[str]] = {}
    for name in cast:
        members.setdefault(str(name).casefold(), set()).add(name)
    found: dict[str, frozenset[str]] = {}
    for panel, draft in panels.items():
        said = [event["say"] for event in draft.events if "say" in event]
        unknown = {str(say["by"]) for say in said if not say.get("off_panel")} - known
        meant = {name for by in unknown for name in members.get(by.casefold(), ())}
        if meant:
            found[panel] = frozenset(meant)
    return found


def _keeping(
    front_matter: dict[str, Any], drawn: frozenset[str]
) -> tuple[dict[str, Any], tuple[int, ...]]:
    """The front matter as one panel inherits it: its cast, only whom the panel draws.

    A staging relation that names a member the panel does not draw goes with them, without
    a note: nobody left them out, they were never in it. A figure stays: the panel's picture
    draws whom it draws, whoever speaks, and a figure it does not draw is left out there.

    With where each staging relation left stood in the front matter's.
    """
    cast = front_matter.get("cast")
    staging = front_matter.get("staging")
    relations: list[object] = staging if isinstance(staging, list) else []
    if not isinstance(cast, dict):
        return front_matter, tuple(range(len(relations)))
    absent = [
        actor
        for actor, member in cast.items()
        if actor not in drawn and not (isinstance(member, dict) and member.get("figure"))
    ]
    if not absent:
        return front_matter, tuple(range(len(relations)))
    kept = {**front_matter, "cast": {actor: cast[actor] for actor in cast if actor in drawn}}
    staged = tuple(
        index
        for index, relation in enumerate(relations)
        if not any(names(relation, actor) for actor in absent)
    )
    if isinstance(staging, list):
        kept["staging"] = [relations[index] for index in staged]
    return kept, staged


def _over_target(target: str, name: str, draft: _PanelDraft, names: Collection[str]) -> str:
    """The panel an `@over:` names, by the name the script gave it.

    A label is looked up on the same page first -- `@over: 1` on page two is panel `2-1`
    -- so it does not change meaning when another page's numbers start again; then as a
    whole name, `1-1`. A label is read as a heading's is, so `@over: 07` is panel `7`.
    """
    label = _number_label(target.strip())
    on_this_page = f"{draft.page}-{label}"
    found = on_this_page if draft.page is not None and on_this_page in names else label
    if found == name:
        raise CompositionError(
            f"panel '{name}' is over '{echo(target)}', which names its own panel; name the panel "
            "it changes",
            loc=("panels", name, OVER_KEY),
        )
    return found


def _composed(
    panels: dict[str, _PanelDraft], source: Path | None
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Every panel as a whole document, its `@over:` chain resolved -- and beneath it.

    The same merge YAML's `over:` gets (`compose.resolve_overrides`): a panel's own
    directives win, and lists are replaced, never joined. A script panel always has its
    own `script`, possibly empty, so dialogue is never inherited -- only what the panel
    over it set up. Beneath is the same with no `null` applied (`compose.resolve_beneath`).
    With both, each panel as it is written, its `over` the name of a panel.

    Raises:
        ScriptSyntaxError: Rule `composition`, at the `@over:` line, for a panel that does
            not exist, a cycle, or a panel over itself.
    """
    documents = {name: draft.as_document() for name, draft in panels.items()}
    try:
        for name, draft in panels.items():
            target = documents[name].get(OVER_KEY)
            if isinstance(target, str):
                documents[name][OVER_KEY] = _over_target(target, name, draft, documents)
        return resolve_overrides(documents), resolve_beneath(documents), documents
    except CompositionError as exc:
        name = str(exc.loc[1]) if len(exc.loc) > 1 else ""
        line = panels[name].directive_lines.get((OVER_KEY,)) if name in panels else None
        raise ScriptSyntaxError(
            f"line {line}: {exc.detail}" if line else exc.detail,
            source=source,
            line=line,
            rule="composition",
            loc=exc.loc,
        ) from exc


def _validate(
    panels: dict[str, _PanelDraft],
    declared: Lowered,
    source: Path | None,
    notes: list[ScriptNote],
    *,
    refused: dict[str, RefusedPanel] | None = None,
) -> tuple[dict[str, PanelIR], Origins]:
    """Validate each drafted panel over the front matter, reporting the first fault.

    `@over:` is resolved first, then the front matter merged under each panel, as a YAML
    scene's defaults are merged under each of its panels. Given `refused`, a panel that
    does not validate goes there, as composed, rather than raise. With the panels comes which
    of its values each one writes, which the merged panels no longer say.
    """
    front_matter = declared.document
    composed, standing, documents = _composed(panels, source)
    listed = {
        ("panels", name, *path): ("panels", name, *written)
        for name, draft in panels.items()
        for path, written in draft.listed.items()
    }
    origins = Origins(
        shared=front_matter,
        panels=composed,
        written=documents,
        as_written=Lowered({}, written={**declared.written, **listed}).where,
    )
    drawn = _drawn(panels)
    meant = _meant_by_case(panels, front_matter)
    result: dict[str, PanelIR] = {}
    for name, draft in panels.items():
        # The front matter's cast is who may be drawn; a panel draws only some of them.
        beneath, inherited = _keeping(front_matter, drawn[name] | meant.get(name, frozenset()))
        merged = merge(beneath, composed[name])
        settled, dropped = settle(merged, beneath=merge(beneath, standing[name]))
        # Where each relation stood in the staging as written, the panel's own or the front
        # matter's: a fault or a note is at that entry, not at its place in what is left once
        # those about somebody the panel does not draw are gone.
        staging = merged.get("staging")
        at = (
            inherited
            if composed[name].get("staging") is None
            else tuple(range(len(staging) if isinstance(staging, list) else 0))
        )
        gone = {item.index for item in dropped}
        written = tuple(entry for index, entry in enumerate(at) if index not in gone)
        line = draft.directive_lines.get(("cast",)) or draft.directive_lines.get((OVER_KEY,))
        line = line or draft.line
        notes.extend(
            ScriptNote(
                rule="dropped-relation",
                message=(
                    f"line {line}: '{echo(relation_text(item.relation))}' does not apply in PANEL "
                    f"{name}, which leaves {echo(item.actor)} out of it"
                ),
                line=line,
                path=("panels", name, "staging", at[item.index]),
            )
            for item in dropped
        )
        combined, written = _off_panel(settled, name, draft, notes, source, written=written)
        said_at = partial(line_written, panels, origins, name)
        try:
            result[name] = PanelIR.model_validate(normalise(combined))
        except PanelSyntaxError as exc:
            if refused is not None:
                refused[name] = RefusedPanel(combined, written)
                continue
            line, where = said_at(exc.loc)
            raise ScriptSyntaxError(
                f"line {line}: {where}: {exc.detail}",
                source=source,
                line=line,
                rule=exc.rule,
                loc=origins.where(("panels", name), as_staged(exc.loc, written)),
                panel=name,
            ) from exc
        except ValidationError as exc:
            if refused is not None:
                refused[name] = RefusedPanel(combined, written)
                continue
            raise _first_fault(
                exc,
                name,
                said_at,
                source,
                written,
                place=partial(origins.where, ("panels", name)),
            ) from exc
    return result, origins


class _HasLines(Protocol):
    """What says the line a path within one panel is written on: a draft, or its lines."""

    def line_of(self, loc: tuple[str | int, ...]) -> int: ...


def line_written(
    panels: Mapping[str, _HasLines], origins: Origins, name: str, loc: tuple[str | int, ...]
) -> tuple[int, str]:
    """The line of the script that writes the value the panel `name` has at `loc`, and whose.

    In the panel it is over, for a value that one writes; its own heading, for the front
    matter's. Then `in PANEL 2`, or `once in PANEL 2` where the line is of another panel, and
    the value is at fault when `PANEL 2` takes it.
    """
    writer = origins.writer(name, loc) or name
    return panels[writer].line_of(loc), f"{'' if writer == name else 'once '}in PANEL {name}"


def _first_fault(
    exc: ValidationError,
    name: str,
    said_at: Callable[[tuple[str | int, ...]], tuple[int, str]],
    source: Path | None,
    staged: Sequence[int],
    *,
    place: Callable[[tuple[str | int, ...]], tuple[str | int, ...]],
) -> ScriptSyntaxError:
    """The fault validation found that comes first in the script, with its rule and line.

    A panel is validated once it is assembled, so pydantic sees the whole panel and knows
    nothing of lines. Every fault it found used to be reported together, as
    `invalid-field`, at the PANEL heading -- an unknown speaker and a bad `@shot:` alike,
    wherever they were written. The rule is known (the frontend reads it exactly as
    `scenet check` reads a YAML document's), and so is the line each event and directive
    is on. One finding, the first in reading order, as the script frontend always gives:
    fixing it shows the next. `said_at` gives the line a path in the panel is written on and
    names the panel, and `place` makes it a path in the script.
    """
    faults: list[tuple[tuple[int, str], str, tuple[str | int, ...], str, dict[str, Any]]] = []
    for error in errors_of(exc, model=PanelIR, staged=staged):
        rule, loc = rule_for_pydantic(error)
        message = str(error["msg"]).removeprefix("Value error, ")
        faults.append((said_at(loc), rule, loc, message, said_by(error)))
    if not faults:  # pragma: no cover -- pydantic raises with at least one error
        return ScriptSyntaxError(f"in PANEL {name}: {summarise(exc, model=PanelIR)}", source=source)
    (line, where), rule, loc, message, said = min(faults, key=lambda fault: fault[0][0])
    refused = ScriptSyntaxError(
        f"line {line}: {where}, at {spelled_place(loc)}: {message}",
        source=source,
        line=line,
        rule=rule,
        loc=place(loc),
        panel=name,
    )
    refused.findings = tuple(replace(item, **said) for item in refused.findings)
    return refused


def load_script(path: Path) -> dict[str, PanelIR]:
    r"""Read and validate a comic script from disk.

    Args:
        path: A `*.script` file in the comic-script format writers already use.

    Returns:
        Panel name to scene graph, in the order the panels appear.

    Raises:
        FileReadError: The file cannot be read: a
            :exc:`MissingFileError <scenet.errors.MissingFileError>`, also a
            `FileNotFoundError`, when it is not there.
        ScriptSyntaxError: The script cannot be parsed, a panel does not validate, or the file
            is not UTF-8.

    Note:
        Only the script is read; files its front matter names are read when it is
        compiled.

    Example:
        >>> from pathlib import Path
        >>> from tempfile import TemporaryDirectory
        >>> from scenet import load_script
        >>> with TemporaryDirectory() as folder:
        ...     path = Path(folder) / "one.script"
        ...     _ = path.write_text(
        ...         "---\ncast: {ALICE: {reference: alice}}\n---\nPANEL 1\n\nALICE\nHi.\n",
        ...         encoding="utf-8",
        ...     )
        ...     panels = load_script(path)
        >>> len(panels)
        1

    See Also:
        :func:`parse_script <scenet.frontends.script_front.parse_script>`, for text.
    """
    return parse_script(read_document(path, error=ScriptSyntaxError), source=path)
