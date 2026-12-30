"""Scenet -- a semantic DSL for comic panels, compiled to SVG.

You describe *what is in the panel* -- who is present, how they are framed, who says
what -- and the compiler works out the rest: how large each figure must be for the
requested shot, where each stands, how big each balloon needs to be for its text, where
a balloon can sit without covering a face, and how its tail reaches the speaker's mouth.

**No generative image model is involved at any stage.** This is a deterministic
compiler built from constraint solving and computational geometry: the same source
always produces byte-identical output, which is what makes golden-file testing
meaningful and what lets you diff two versions of a page.

Compiling one panel, end to end:

    >>> import scenet
    >>> source = '''
    ... panel:
    ...   size: [1000, 800]
    ... camera:
    ...   shot: medium_shot
    ... cast:
    ...   alice: {reference: alice, at: left_third}
    ...   bob:   {reference: bob,   at: right_third, facing: left}
    ... staging:
    ...   - alice left_of bob
    ... script:
    ...   - say: {by: alice, text: "You forgot your umbrella!"}
    ... '''
    >>> result = scenet.compile_panel(source)
    >>> len(result.core.actors), len(result.core.balloons)
    (2, 1)
    >>> svg = scenet.render(result.core)
    >>> svg.splitlines()[1][:4]
    '<svg'

Three tiers, and all three are yours to use:

+------------+--------------------------------------------+----------------------------------------+
| Tier       | Type                                       | What it is                             |
+============+============================================+========================================+
| Source     | `str` / file                               | What an author writes -- YAML or comic |
|            |                                            | script                                 |
+------------+--------------------------------------------+----------------------------------------+
| IR         | :class:`PanelIR <scenet.ir.PanelIR>`       | Validated scene graph. No coordinates  |
|            |                                            | yet                                    |
+------------+--------------------------------------------+----------------------------------------+
| Panel Core | :class:`PanelCore <scenet.core.PanelCore>` | Resolved, numeric, still named         |
+------------+--------------------------------------------+----------------------------------------+

Panel Core is a real, writable format rather than a hidden data structure, so a layout
can be inspected, hand-adjusted and diffed independently of how it is drawn. Reach for
:func:`compile <scenet.pipeline.compile>` when you want a picture, and for
:class:`PanelCore <scenet.core.PanelCore>` when you want to know *why* the picture looks like
that.

`scenet.compile` is called qualified, as `re.compile` is: imported bare, it would hide
Python's own `compile`.

Names not listed in `__all__` are internal and may change without notice.
"""

import typing as _typing
from importlib import import_module as _import_module
from importlib.metadata import PackageNotFoundError, version

from scenet.assets.contract import (
    Landmark,
    PuppetLibrary,
    PuppetSpec,
    default_library,
    load_puppet,
)
from scenet.core import BookCore, BookPanel, PageCore, PanelCore
from scenet.emit.debug_svg import render_debug
from scenet.emit.page import render_page, render_pages
from scenet.emit.strip import render_strip
from scenet.emit.svg import render
from scenet.errors import (
    AssetError,
    BalloonPlacementError,
    CompositionError,
    CoreSyntaxError,
    FileReadError,
    LayoutError,
    LimitsError,
    MalformedAssetError,
    MissingFileError,
    PanelSyntaxError,
    RenderError,
    RuleViolationError,
    ScenetError,
    ScriptSyntaxError,
    SfxPlacementError,
    SolverError,
    SourceError,
    UnknownActorError,
    UnknownExpressionError,
    UnknownPoseError,
    UnknownPuppetError,
)
from scenet.findings import Diagnostic
from scenet.frontends.positions import Position, Region
from scenet.frontends.script_front import load_script, parse_script
from scenet.frontends.yaml_front import (
    load_panel,
    load_scene,
    load_scene_document,
    parse_panel,
    parse_scene,
    parse_scene_document,
)
from scenet.ir import (
    AnchorX,
    BalloonKind,
    CameraAngle,
    CameraSpec,
    CaptionEvent,
    CaptionKind,
    CaptionTone,
    CastMember,
    Column,
    Corner,
    Direction,
    DocumentIR,
    Facing,
    Fit,
    FontSpec,
    Horizon,
    Inset,
    InsetOrder,
    LetteringSpec,
    Mark,
    Mass,
    MassKind,
    PageFormat,
    PageLayout,
    PageSpec,
    Palette,
    PanelIR,
    PanelPlacement,
    PanelSpec,
    PlacementZone,
    Plane,
    Predicate,
    Relation,
    SayEvent,
    SettingSpec,
    SfxEvent,
    SfxSize,
    ShotType,
    Side,
    Spans,
    StackedPanel,
    Tier,
    TimeOfDay,
    TypeSize,
    Weather,
)
from scenet.lettering import Font
from scenet.limits import Limits
from scenet.pipeline import (
    Book,
    CompileResult,
    compile,  # noqa: A004 -- `scenet.compile`, read qualified, as `re.compile` is
    compile_ir,
    compile_panel,
)
from scenet.places import PLACES, Place

if _typing.TYPE_CHECKING:
    # What `__getattr__` below loads on first use, spelled out for type checkers and for
    # autodoc, which read this file and not its run time.
    from scenet.checks import check
    from scenet.emit.export import Conditioning, render_conditioning
    from scenet.emit.pdf import render_pdf

#: The public names whose module is only loaded when one is asked for, by module: printing,
#: the exports for image models and the checks are heavy, and most commands never touch them. A name
#: not in this map is not this module's to answer for (see `__getattr__`).
_LAZY: dict[str, str] = {
    "Conditioning": "scenet.emit.export",
    "check": "scenet.checks",
    "render_conditioning": "scenet.emit.export",
    "render_pdf": "scenet.emit.pdf",
}


# Hidden from type checkers: a module `__getattr__` tells them that every name exists, so
# `from scenet import render_pfd` would pass. They read the `TYPE_CHECKING` imports above.
if not _typing.TYPE_CHECKING:

    def __getattr__(name: str) -> object:
        """Load a public name that is imported on first use.

        Raises:
            AttributeError: For any other name -- which is also how `from scenet import schema`
                falls back to importing the submodule, so answering everything here would load
                every lazy module on the way.
        """
        module = _LAZY.get(name)
        if module is None:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        value = getattr(_import_module(module), name)
        globals()[name] = value
        return value

    def __dir__() -> list[str]:
        """The module's names with the lazy ones, so that `dir(scenet)` lists `__all__`."""
        return sorted({*globals(), *_LAZY})


try:
    #: This package's version, as its installed metadata gives it: `"0.12.0"`, say.
    __version__: str = version("scenet")
except PackageNotFoundError:  # pragma: no cover -- only when running from a source tree
    __version__ = "0.0.0+unknown"

__all__ = [
    # -- compiling -----------------------------------------------------------
    "Book",
    "CompileResult",
    "Diagnostic",
    "Limits",
    "Position",
    "Region",
    "check",
    "compile",
    "compile_ir",
    "compile_panel",
    # -- parsing, without compiling ------------------------------------------
    "load_panel",
    "load_scene",
    "load_scene_document",
    "load_script",
    "parse_panel",
    "parse_scene",
    "parse_scene_document",
    "parse_script",
    # -- rendering -----------------------------------------------------------
    "render",
    "render_conditioning",
    "Conditioning",
    "render_debug",
    "render_page",
    "render_pages",
    "render_pdf",
    "render_strip",
    # -- lettering in a font of your own -------------------------------------
    "Font",
    # -- the intermediate tiers ----------------------------------------------
    "BookCore",
    "BookPanel",
    "DocumentIR",
    "PageCore",
    "PanelCore",
    "PanelIR",
    # -- describing a panel --------------------------------------------------
    "AnchorX",
    "BalloonKind",
    "CameraAngle",
    "CameraSpec",
    "CaptionEvent",
    "CaptionKind",
    "CaptionTone",
    "CastMember",
    "Direction",
    "Facing",
    "FontSpec",
    "LetteringSpec",
    "Mark",
    "Palette",
    "PanelSpec",
    "PlacementZone",
    "Predicate",
    "Relation",
    "SayEvent",
    "SfxEvent",
    "SfxSize",
    "ShotType",
    "Side",
    # -- laying panels out on pages ------------------------------------------
    "PageFormat",
    "PageLayout",
    "PageSpec",
    "PanelPlacement",
    "Tier",
    "Column",
    "StackedPanel",
    "Inset",
    "Corner",
    "InsetOrder",
    # -- describing where and when it happens --------------------------------
    "PLACES",
    "Fit",
    "Horizon",
    "Mass",
    "MassKind",
    "Place",
    "Plane",
    "SettingSpec",
    "Spans",
    "TimeOfDay",
    "TypeSize",
    "Weather",
    # -- puppets -------------------------------------------------------------
    "Landmark",
    "PuppetLibrary",
    "PuppetSpec",
    "default_library",
    "load_puppet",
    # -- errors --------------------------------------------------------------
    "AssetError",
    "BalloonPlacementError",
    "CompositionError",
    "CoreSyntaxError",
    "FileReadError",
    "LayoutError",
    "MalformedAssetError",
    "MissingFileError",
    "PanelSyntaxError",
    "LimitsError",
    "RenderError",
    "RuleViolationError",
    "ScenetError",
    "ScriptSyntaxError",
    "SfxPlacementError",
    "SolverError",
    "SourceError",
    "UnknownActorError",
    "UnknownExpressionError",
    "UnknownPoseError",
    "UnknownPuppetError",
    # -- metadata ------------------------------------------------------------
    "__version__",
]
