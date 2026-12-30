"""The published surface of the package.

Everything a user is allowed to depend on is named in `scenet.__all__`. These tests
exist so that surface cannot change by accident -- a name silently dropped, an error
that stops being catchable, or the PEP 561 marker going missing from the wheel.
"""

import dataclasses
import importlib
import inspect
import pickle
import pkgutil
import re
import sys
import typing
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

import scenet
from scenet import core, diagnostics, errors, places


class TestPublicNames:
    def test_every_exported_name_exists(self):
        missing = [name for name in scenet.__all__ if not hasattr(scenet, name)]
        assert missing == []

    def test_no_duplicates(self):
        assert len(scenet.__all__) == len(set(scenet.__all__))

    def test_version_is_a_string(self):
        assert isinstance(scenet.__version__, str)
        assert scenet.__version__

    def test_every_exported_name_is_in_its_own_module_s_all(self):
        """Autodoc documents what a module's `__all__` names, where it has one. A public
        name left out of it is documented on no page of the API reference."""
        left_out: list[str] = []
        for name in scenet.__all__:
            module = sys.modules.get(getattr(getattr(scenet, name), "__module__", None) or "")
            if module is not None and name not in getattr(module, "__all__", (name,)):
                left_out.append(f"{module.__name__}.{name}")
        assert left_out == []

    def test_every_exported_name_is_documented(self):
        """A name a user can reach must explain itself. No exceptions."""
        undocumented = [
            name
            for name in scenet.__all__
            if not name.startswith("__")
            and callable(getattr(scenet, name))
            and not (getattr(scenet, name).__doc__ or "").strip()
        ]
        assert undocumented == []

    def test_a_table_is_documented_by_the_comment_above_it(self):
        """A value's `__doc__` is its type's, or none: what explains a table is the `#:`
        comment autodoc reads."""
        tables = [
            name
            for name in scenet.__all__
            if not name.startswith("__") and not callable(getattr(scenet, name))
        ]
        assert tables == ["PLACES"]
        source = Path(places.__file__).read_text(encoding="utf-8")
        assert re.search(r"^#: .*\S\nPLACES: ", source, re.MULTILINE)


class TestTypeMarker:
    def test_py_typed_marker_is_present(self):
        """Without this file, PEP 561 says downstream type checkers must ignore our
        annotations -- so the entire typing effort would be invisible to users."""
        marker = Path(scenet.__file__).parent / "py.typed"
        assert marker.is_file()


class TestErrorHierarchy:
    CONCRETE = [
        errors.BalloonPlacementError,
        errors.CompositionError,
        errors.LayoutError,
        errors.PanelSyntaxError,
        errors.ScriptSyntaxError,
        errors.UnknownPuppetError,
        errors.RenderError,
        errors.UnknownActorError,
        errors.FileReadError,
        errors.MissingFileError,
        errors.MalformedAssetError,
        errors.CoreSyntaxError,
    ]

    @pytest.mark.parametrize("error", CONCRETE)
    def test_everything_is_a_scenet_error(self, error: type[Exception]):
        assert issubclass(error, errors.ScenetError)

    @pytest.mark.parametrize(
        ("error", "builtin"),
        [
            (errors.PanelSyntaxError, ValueError),
            (errors.ScriptSyntaxError, ValueError),
            (errors.CompositionError, ValueError),
            (errors.LayoutError, ValueError),
            (errors.BalloonPlacementError, ValueError),
            (errors.UnknownPuppetError, KeyError),
            (errors.RenderError, ValueError),
            (errors.UnknownActorError, KeyError),
            (errors.FileReadError, OSError),
            (errors.MissingFileError, FileNotFoundError),
            (errors.MalformedAssetError, ValueError),
            (errors.CoreSyntaxError, ValueError),
        ],
    )
    def test_builtin_bases_are_preserved(self, error: type[Exception], builtin: type[Exception]):
        """Code written before `ScenetError` existed caught these built-ins. It must
        keep working."""
        assert issubclass(error, builtin)

    def test_source_and_solver_errors_are_disjoint(self):
        assert not issubclass(errors.SourceError, errors.SolverError)
        assert not issubclass(errors.SolverError, errors.SourceError)

    def test_a_bad_document_raises_a_source_error(self):
        with pytest.raises(errors.SourceError):
            scenet.compile("panel: {size: [0, 100]}")

    def test_a_missing_file_is_one_that_cannot_be_read(self):
        assert issubclass(errors.MissingFileError, errors.FileReadError)

    def test_a_malformed_asset_is_an_asset_error(self):
        assert issubclass(errors.MalformedAssetError, errors.AssetError)

    def test_an_unknown_puppet_is_still_no_value_error(self):
        """`AssetError` stays off `ValueError`, or `except ValueError` would catch a miss."""
        assert not issubclass(errors.AssetError, ValueError)
        assert not issubclass(errors.UnknownPuppetError, ValueError)

    def test_every_public_error_is_public(self):
        """Each error a caller can catch is named in `scenet.__all__`, so it imports from
        `scenet` like the rest."""
        public = {
            name for name in errors.__all__ if issubclass(getattr(errors, name), errors.ScenetError)
        }
        assert sorted(public - set(scenet.__all__)) == []

    def test_errors_module_exports_match_its_contents(self):
        for name in errors.__all__:
            assert hasattr(errors, name), name


class TestNothingLeaksAtImport:
    def test_importing_the_package_imports_no_optional_extras(self):
        """`import scenet` must stay cheap enough for a CLI to feel instant."""
        module = importlib.import_module("scenet")
        assert module is scenet

    def test_every_submodule_imports_cleanly(self):
        """A module that only ever gets imported by one code path can rot unnoticed."""
        package = Path(scenet.__file__).parent
        for info in pkgutil.walk_packages([str(package)], prefix="scenet."):
            importlib.import_module(info.name)


#: The whole public surface: a name added to `scenet.__all__`, or dropped from it, has to be
#: added here or dropped from here too, which is the point. Grouped as `__all__` is.
PUBLIC = frozenset(
    {
        # compiling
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
        # parsing, without compiling
        "load_panel",
        "load_scene",
        "load_scene_document",
        "load_script",
        "parse_panel",
        "parse_scene",
        "parse_scene_document",
        "parse_script",
        # rendering
        "Conditioning",
        "render",
        "render_conditioning",
        "render_debug",
        "render_page",
        "render_pages",
        "render_pdf",
        "render_strip",
        # lettering in a font of your own
        "Font",
        # the intermediate tiers
        "BookCore",
        "BookPanel",
        "DocumentIR",
        "PageCore",
        "PanelCore",
        "PanelIR",
        # describing a panel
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
        # laying panels out on pages
        "Column",
        "Corner",
        "Inset",
        "InsetOrder",
        "PageFormat",
        "PageLayout",
        "PageSpec",
        "PanelPlacement",
        "StackedPanel",
        "Tier",
        # describing where and when it happens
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
        # puppets
        "Landmark",
        "PuppetLibrary",
        "PuppetSpec",
        "default_library",
        "load_puppet",
        # errors
        "AssetError",
        "BalloonPlacementError",
        "CompositionError",
        "CoreSyntaxError",
        "FileReadError",
        "LayoutError",
        "LimitsError",
        "MalformedAssetError",
        "MissingFileError",
        "PanelSyntaxError",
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
        # metadata
        "__version__",
    }
)

#: The compile functions 0.16 replaced by `compile` and `compile_panel`: none may come back.
REMOVED = (
    "compile_book",
    "compile_book_file",
    "compile_document",
    "compile_file",
    "compile_scene",
    "compile_scene_file",
    "compile_script",
    "compile_source",
)

#: Exported names that were removed, each with what replaced it: none may come back.
#: `FontMetrics`, the solver's measuring class, became the opaque `Font` (#437).
#: `CompileNote`, a second type for a note, became `Diagnostic` (#348).
REMOVED_CLASSES = ("CompileNote", "FontMetrics")

#: Public dataclasses that stay positional, on purpose: a place in a document is written
#: `Position(3, 7)` as a line and a column are said, and a region from two of them.
POSITIONAL = frozenset({"Position", "Region"})

#: Public attributes documented as unstable, whose types are internal on purpose.
UNSTABLE = frozenset({("CompileResult", "trace")})

#: The classes a public name shows that neither `scenet.__all__` nor `scenet.core.__all__`
#: has, on purpose. `Face` and `BodyPlan` are words, read and written as plain text. The others
#: are the parts of a puppet, read as attributes of a `PuppetSpec`, whose names are the puppet
#: file's own keys: nobody has to name their classes. A new one fails until it is decided.
SHOWN = frozenset(
    {
        "scenet.assets.contract.AnchorSpec",
        "scenet.assets.contract.BlobPart",
        "scenet.assets.contract.BodyPlan",
        "scenet.assets.contract.BonePart",
        "scenet.assets.contract.ExpressionSpec",
        "scenet.assets.contract.FaceSpec",
        "scenet.assets.contract.GazeSpec",
        "scenet.assets.contract.JointSpec",
        "scenet.assets.contract.ShapePart",
        "scenet.ir.Face",
    }
)


def _classes_in(annotation: object) -> Iterator[type]:
    """Every class an annotation names, however deeply: `dict[str, tuple[X, ...]]` names X."""
    if isinstance(annotation, type) and not typing.get_args(annotation):
        yield annotation
        return
    origin = typing.get_origin(annotation)
    if isinstance(origin, type):
        yield origin
    if isinstance(annotation, typing.TypeAliasType):
        yield from _classes_in(annotation.__value__)
    for argument in typing.get_args(annotation):
        yield from _classes_in(argument)


def _internal(annotation: object) -> set[str]:
    """The classes of this package an annotation names that no public list exports."""
    public = {id(getattr(module, name)) for module in (scenet, core) for name in module.__all__}
    return {
        f"{cls.__module__}.{cls.__qualname__}"
        for cls in _classes_in(annotation)
        if cls.__module__.startswith("scenet.") and id(cls) not in public
    }


def _annotations(name: str, value: object) -> Iterator[tuple[str, object]]:
    """Each annotation a public name shows a caller: a signature's, or a class's fields' and
    its own public methods' and properties'."""
    if inspect.isfunction(value):
        for parameter, hint in typing.get_type_hints(value).items():
            yield f"{name}({parameter})", hint
        return
    if not isinstance(value, type) or issubclass(value, BaseException):
        return
    for field_name, hint in typing.get_type_hints(value).items():
        if not field_name.startswith("_") and (name, field_name) not in UNSTABLE:
            yield f"{name}.{field_name}", hint
    for member_name, member in vars(value).items():
        # mutmut's copies of a method, in the mutants tree, are named with `ǁ`: none is API.
        if member_name.startswith("_") or "ǁ" in member_name:
            continue
        function = member.fget if isinstance(member, property) else member
        if isinstance(function, (staticmethod, classmethod)):
            function = function.__func__
        # `model_post_init` is pydantic's own, which it writes on a model with a private field.
        if inspect.isfunction(function) and not function.__module__.startswith("pydantic."):
            for parameter, hint in typing.get_type_hints(function).items():
                yield f"{name}.{member_name}({parameter})", hint


class TestTheSurfaceIsFrozen:
    def test_all_is_exactly_the_public_surface(self):
        """#437: a name cannot join or leave the surface without this test saying so."""
        assert set(scenet.__all__) - PUBLIC == set()
        assert PUBLIC - set(scenet.__all__) == set()

    @pytest.mark.parametrize("name", REMOVED)
    def test_a_removed_compile_function_is_gone(self, name: str):
        assert not hasattr(scenet, name)

    @pytest.mark.parametrize("name", REMOVED_CLASSES)
    def test_a_removed_class_is_gone(self, name: str):
        assert not hasattr(scenet, name)

    def test_no_public_annotation_names_an_internal_class(self):
        """No signature or field a caller sees, of a public name or of a Core's own type, names a
        class of this package that neither list exports, but the ones listed."""
        shown = {
            named: where
            for module in (scenet, core)
            for name in module.__all__
            for where, hint in _annotations(name, getattr(module, name))
            for named in _internal(hint)
        }
        assert {named: where for named, where in shown.items() if named not in SHOWN} == {}
        assert SHOWN - set(shown) == set()

    def test_the_test_sees_an_internal_class(self):
        """The test above inspects what it should: the trace it leaves out names some."""
        hints = typing.get_type_hints(scenet.CompileResult)
        assert _internal(typing.get_type_hints(hints["trace"])["camera"])

    def test_the_bounds_of_a_core_are_boxes_of_a_core(self):
        """#366: `BBox`, which the solver computes with, is not what a caller is handed."""
        drawn = scenet.compile_panel("cast: {a: {reference: alice}}").core
        assert drawn.bounds == core.Box(x=0.0, y=0.0, width=drawn.width, height=drawn.height)
        (actor,) = drawn.actors
        across, down = zip(*actor.hull, strict=True)
        bounds = actor.bounds
        assert isinstance(bounds, core.Box)
        assert (bounds.x, bounds.y) == (min(across), min(down))
        assert (bounds.right, bounds.bottom) == pytest.approx((max(across), max(down)))
        assert (bounds.width, bounds.height) == (round(bounds.width, 2), round(bounds.height, 2))

    def test_the_types_of_a_core_have_no_way_into_the_solver_s(self):
        for name in ("of", "as_bbox", "as_circle"):
            assert not hasattr(core.Box, name)
            assert not hasattr(core.Disc, name)

    def test_the_module_of_the_core_s_types_offers_no_helper(self):
        """`scenet.core` is a module people import types from; what the compiler builds one
        with is not theirs."""
        helpers = {"CoreModel", "PRECISION", "lettered_faces"}
        helpers |= {"point_pair", "round_pairs", "vector_pair"}
        assert helpers & set(core.__all__) == set()
        assert [name for name in core.__all__ if inspect.isfunction(getattr(core, name))] == []

    def test_public_dataclasses_are_keyword_only(self):
        """Every public dataclass takes keywords only, but those positional on purpose."""
        dataclass_names = {
            name
            for name in scenet.__all__
            if isinstance(getattr(scenet, name), type)
            and dataclasses.is_dataclass(getattr(scenet, name))
        }
        assert dataclass_names >= POSITIONAL
        assert dataclass_names >= {"Book", "CompileResult", "Font", "Limits"}
        positional = sorted(
            name
            for name in dataclass_names - POSITIONAL
            if not all(item.kw_only for item in dataclasses.fields(getattr(scenet, name)))
        )
        assert positional == []

    def test_a_note_is_built_by_keyword(self):
        with pytest.raises(TypeError):
            # The point of the test: a positional note is refused.
            scenet.Diagnostic("a", "b")  # ty: ignore[missing-argument, too-many-positional-arguments]  # pyright: ignore[reportCallIssue]
        assert scenet.Diagnostic(rule="a", message="b").rule == "a"

    def test_compile_ir_takes_no_argument_of_the_page_layout(self):
        """#348: what laying out a page passes a panel is private, and can change shape."""
        assert list(inspect.signature(scenet.compile_ir).parameters) == [
            "panel",
            "library",
            "font",
            "base",
            "root",
        ]

    @pytest.mark.parametrize("name", ["compile_notes", "lettering_notes"])
    def test_a_result_has_its_notes_in_one_place(self, name: str):
        """#348: `CompileResult.notes`, and no second or partial list beside it."""
        assert not hasattr(scenet.compile_panel("cast: {a: {reference: alice}}"), name)


class TestSharedTablesAreReadOnly:
    """#348: a table every compile of the process reads is a constant. A write to `PLACES`
    used to change what every later `place: alley` drew."""

    TABLES: typing.ClassVar[dict[str, Mapping[typing.Any, object]]] = {
        "PLACES": scenet.PLACES,
        "RULES": diagnostics.RULES,
        "COMPILE_NOTES": diagnostics.COMPILE_NOTES,
    }

    @pytest.mark.parametrize("name", sorted(TABLES))
    def test_a_write_is_refused(self, name: str):
        table = typing.cast("dict[object, object]", self.TABLES[name])
        key, value = next(iter(table.items()))
        with pytest.raises(TypeError):
            table[key] = value
        with pytest.raises(TypeError):
            del table[key]

    def test_no_public_name_is_a_table_that_can_be_written(self):
        written = [
            name
            for name in scenet.__all__
            if isinstance(getattr(scenet, name), (dict, list, set, bytearray))
        ]
        assert written == []

    @pytest.mark.parametrize(
        ("holder", "name"),
        [
            (scenet.Book, "panels"),
            (scenet.Book, "resources"),
            (scenet.CompileResult, "resources"),
        ],
    )
    def test_a_result_s_mapping_is_typed_read_only(self, holder: type, name: str):
        hints = dict(_annotations(holder.__name__, holder))
        where = f"{holder.__name__}.{name}"
        hint = hints.get(where, hints.get(f"{where}(return)"))
        assert typing.get_origin(hint) is Mapping

    def test_a_result_s_mapping_stays_a_dict_and_pickles(self):
        """The type is what is promised; at run time it is what it was."""
        book = scenet.compile("cast: {a: {reference: alice}}\npanels: {one: {}, two: {}}")
        assert list(book.panels) == ["one", "two"]
        one = book.panels["one"]
        assert [type(held) for held in (book.panels, book.resources, one.resources)] == [dict] * 3
        copy = pickle.loads(pickle.dumps(book))  # noqa: S301 -- what this test just wrote
        assert copy.core.to_json() == book.core.to_json()
