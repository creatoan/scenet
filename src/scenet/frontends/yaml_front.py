"""The YAML surface syntax: text in, validated IR out.

This is one frontend among several planned -- a comic-script frontend will target the
same IR. Keeping parsing separate from the IR is what makes that possible without
touching anything downstream.
"""

from collections.abc import Collection, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from scenet.compose import (
    DIRECTION_KEY,
    NOT_DEFAULTS,
    PANELS_SHAPE,
    FormFault,
    Loc,
    Lowered,
    kind_of,
    lowered,
    merge,
    own_direction,
    resolve_beneath,
    resolve_overrides,
    settle,
    staged_at,
    without_nulls,
)
from scenet.errors import CompositionError, PanelSyntaxError, RuleViolationError
from scenet.findings import Diagnostic
from scenet.frontends.common import (
    LAYOUT_KEYS,
    as_staged,
    check_defaults,
    findings_of,
    normalise,
    normalise_layout,
    summarise,
)
from scenet.frontends.positions import (
    DOCUMENT_START,
    KEY,
    Origins,
    Position,
    Region,
    locate,
    syntax_error_region,
)
from scenet.ir import IDENTIFIERS, DocumentIR, PageLayout, PanelIR, check_placements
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
from scenet.paths import read_document
from scenet.safe_yaml import ProfileError, carrier, describe, echo, is_json_file, load


def _load_document(text: str, source: Path | None) -> dict[str, Any]:
    """Read YAML text and check it is a mapping, or raise a language diagnostic.

    Every extension key is taken out of it, at every depth: nothing past here reads one.

    Args:
        text: The document source.
        source: Path it came from, used only to prefix error messages.

    Returns:
        The parsed top-level mapping.

    Raises:
        PanelSyntaxError: The text is not valid YAML, is empty, or is not a mapping.
    """
    size = len(text.encode("utf-8", "surrogatepass"))
    if size > LIMITS.document_bytes:
        raise PanelSyntaxError(
            past("document_bytes", size, LIMITS.document_bytes), source=source, rule=LIMIT_RULE
        )
    try:
        # A SafeLoader, never the full loader: panel sources are untrusted input and full
        # YAML can construct arbitrary Python objects. And one that refuses a key written
        # twice, which plain PyYAML would drop without a word.
        data = load(text, as_json=is_json_file(source))
    except ProfileError as exc:
        # Located at exactly the text at fault: for a repeated key, the second, which is the
        # one to delete or rename; the message names the line of the first.
        span = Region(
            start=Position(line=exc.line, column=exc.column),
            end=Position(line=exc.end_line, column=exc.end_column),
        )
        raise PanelSyntaxError(
            f"line {exc.line}: {exc.summary}",
            source=source,
            findings=[Diagnostic(rule=exc.rule, message=exc.summary, region=span)],
        ) from exc
    except yaml.YAMLError as exc:
        written = carrier(text, as_json=is_json_file(source))
        message = f"invalid {written}: {describe(exc)}"
        raise PanelSyntaxError(
            message,
            source=source,
            findings=[Diagnostic(rule="syntax", message=message, region=syntax_error_region(exc))],
        ) from exc

    if data is None:
        message = "panel source is empty"
        raise PanelSyntaxError(
            message,
            source=source,
            findings=[Diagnostic(rule="syntax", message=message, region=DOCUMENT_START)],
        )
    if not isinstance(data, dict):
        message = f"expected a mapping at the top level, found {kind_of(data)}"
        raise PanelSyntaxError(
            message,
            source=source,
            findings=[
                Diagnostic(
                    rule="not-a-mapping", message=message, region=locate(text, ()) or DOCUMENT_START
                )
            ],
        )
    return stripped(data)


def _read_document(
    text: str, source: Path | None
) -> tuple[dict[str, Any], Kind, Lowered, DocumentHead]:
    """A document without its own keys, checked, the kind its shape makes it, and those keys.

    Its keyed collections are lowered to the mapping form before anything is merged, and
    what comes back says where each member of a list form was written.

    Raises:
        PanelSyntaxError: The text is not a document, or its own keys are wrong: a later
            language, a key of the wrong shape, one kept for later, or a kind it is not; or
            an item of a list form is.
    """
    head, data = split_head(_load_document(text, source), DOCUMENT_KEYS)
    shape = Kind.SCENE if "panels" in data else Kind.PANEL
    # The language first and alone: a later one's document is not this one's to read.
    _refuse(language_fault(head), source)
    try:
        said = DocumentHead.model_validate(head)
    except ValidationError as exc:
        raise PanelSyntaxError(
            summarise(exc, what="document", model=DocumentHead),
            source=source,
            findings=findings_of(exc, model=DocumentHead),
        ) from exc
    _refuse(kind_fault(head, shape), source)
    found = lowered(data)
    if found.faults:
        raise _misformed(found, found.faults[0], source)
    return found.document, shape, found, said


def _refuse(fault: RuleViolationError | None, source: Path | None) -> None:
    """Raise a fault of the document's own keys, where there is one."""
    if fault is not None:
        raise PanelSyntaxError(str(fault), source=source, rule=fault.rule, loc=fault.loc)


def _misformed(found: Lowered, fault: FormFault, source: Path | None) -> PanelSyntaxError:
    """The error for an item of a list form written wrong."""
    finding = Diagnostic(
        rule=fault.rule,
        message=fault.message,
        path=fault.loc,
        panel=panels_written(found).get(fault.loc[:2]),
    )
    return PanelSyntaxError(fault.message, source=source, findings=[finding])


def panels_written(found: Lowered) -> dict[Loc, str]:
    """The name of each panel written in a list, by its place there: `("panels", 1)`.

    What a finding's path does not say, as it holds the index. An item whose `id` names no
    panel is not here: none, another panel's, or one that is not an identifier, which no
    panel compiles under. Made once for a document, however many faults look in it.
    """
    return {
        written: str(place[1])
        for place, written in found.written.items()
        if len(place) == 2 and place[0] == "panels" and IDENTIFIERS.problem(str(place[1])) is None
    }


def panel_at(item: Diagnostic, path: Loc, names: Mapping[Loc, str]) -> str | None:
    """The panel of a finding once its path is the one the document writes, `names` its lists'.

    The one it is in; or the one it was found in, where that is another that is over it.
    """
    if item.path[:1] == ("panels",) and item.panel not in (None, *item.path[1:2]):
        return item.panel
    return names.get(path[:2])


def _as_written(
    found: Lowered, exc: PanelSyntaxError | CompositionError
) -> PanelSyntaxError | CompositionError:
    """The same fault, pointed at the value as the document writes it.

    That is `cast[2].at`, in a list form, whose panel is named by the item it is in. A fault
    pointed there already is given back as it is.
    """
    names = panels_written(found)
    findings = [
        replace(item, path=path, panel=panel_at(item, path, names))
        for item in exc.findings
        for path in (found.where(item.path),)
    ]
    if findings == list(exc.findings) or type(exc) not in (PanelSyntaxError, CompositionError):
        return exc
    return type(exc)(exc.detail, source=exc.source, panel=exc.panel, findings=findings)


def _validate_panel(
    data: dict[str, Any],
    source: Path | None,
    *,
    beneath: dict[str, Any] | None = None,
    within: tuple[str | int, ...] = (),
    inherited: Collection[str] = (),
) -> PanelIR:
    """Normalise a parsed mapping and validate it into IR.

    Args:
        data: A parsed top-level panel mapping.
        source: Path it came from, used only to prefix error messages.
        beneath: The same panel with no removal written, for `settle`.
        within: Where the panel is in its document, for the keys it takes: `("panels", name)`
            in a scene.
        inherited: The keys it takes from what its scene writes beside `panels:`.

    Returns:
        The validated scene graph.

    Raises:
        PanelSyntaxError: The document is well-formed YAML but not a valid panel.
    """
    settled, dropped = settle(data, beneath=beneath)
    staged = staged_at(data, dropped)
    try:
        return PanelIR.model_validate(normalise(settled))
    except PanelSyntaxError as exc:
        # Kept along with the message: a fault the frontend found itself knows its rule
        # and where it is, and `build` reports both just as `check` does.
        raise PanelSyntaxError(
            exc.detail, source=source, rule=exc.rule, loc=as_staged(exc.loc, staged)
        ) from exc
    except ValidationError as exc:
        raise PanelSyntaxError(
            summarise(exc, model=PanelIR, within=within, inherited=inherited, staged=staged),
            source=source,
            findings=findings_of(
                exc, model=PanelIR, within=within, inherited=inherited, staged=staged
            ),
        ) from exc


def parse_panel(text: str, *, source: Path | None = None) -> PanelIR:
    """Parse panel source into validated IR, without compiling it.

    The YAML reading of a lone panel, alone: what :func:`compile_panel
    <scenet.pipeline.compile_panel>` reads a panel document as, through the scene reader that
    returns it as a document of one panel. Everything an author can get wrong in it is found
    here, and nothing is placed.

    Args:
        text: A single-panel document in the YAML surface syntax.
        source: Path the text came from, prefixed to every error message.

    Returns:
        The validated scene graph. No coordinates yet -- that is the solver's job.

    Raises:
        PanelSyntaxError: The document is malformed or invalid, with each fault's place.

    Note:
        A puppet the cast names is not looked up here, and a file the document names is
        not read: both are the compile's. A document with `panels:` is refused.

    Example:
        >>> from scenet import parse_panel
        >>> panel = parse_panel("cast: {a: {reference: alice, at: left_third}}")
        >>> panel.cast["a"].at
        <AnchorX.LEFT_THIRD: 'left_third'>

    See Also:
        :func:`compile_ir <scenet.pipeline.compile_ir>`, to compile what it returns.
        :func:`load_panel <scenet.frontends.yaml_front.load_panel>`, to read a file.
    """
    data, _, found, _ = _read_document(text, source)
    try:
        return _validate_panel(data, source)
    except PanelSyntaxError as exc:
        written = _as_written(found, exc)
        if written is exc:
            raise
        raise written from exc


def load_panel(path: Path) -> PanelIR:
    """Read and validate a single-panel document from disk.

    Args:
        path: A `*.panel.yaml` file.

    Returns:
        The validated scene graph. No coordinates yet -- that is the solver's job.

    Raises:
        FileReadError: The file cannot be read: a
            :exc:`MissingFileError <scenet.errors.MissingFileError>`, also a
            `FileNotFoundError`, when it is not there.
        PanelSyntaxError: The document is malformed, invalid, or not UTF-8. The path is in the
            message.

    Note:
        Only the document is read; files it names are read when it is compiled.

    Example:
        >>> from pathlib import Path
        >>> from tempfile import TemporaryDirectory
        >>> from scenet import load_panel
        >>> with TemporaryDirectory() as folder:
        ...     path = Path(folder) / "hello.panel.yaml"
        ...     _ = path.write_text("cast: {a: {reference: alice}}", encoding="utf-8")
        ...     panel = load_panel(path)
        >>> list(panel.cast)
        ['a']

    See Also:
        :func:`parse_panel <scenet.frontends.yaml_front.parse_panel>`, for text.
        :func:`compile_panel <scenet.pipeline.compile_panel>`, to compile the file.
    """
    return parse_panel(read_document(path), source=path)


def parse_scene(text: str, *, source: Path | None = None) -> dict[str, PanelIR]:
    """Parse a multi-panel document, resolving `over` inheritance.

    A document with a top-level `panels:` mapping holds a sequence; anything else is
    treated as a single panel named "panel", so the two forms share one entry point
    and a single-panel file needs no ceremony.

    Panel order follows declaration order, which is reading order. `page:` and `pages:`
    are read and checked, but only the panels come back: see
    :func:`parse_scene_document <scenet.frontends.yaml_front.parse_scene_document>`.

    Args:
        text: A `panels:` document.
        source: Path the text came from, prefixed to every error message.

    Returns:
        Panel name to scene graph, each with the chain of `over` it names already resolved.

    Raises:
        PanelSyntaxError: The document is malformed, or a panel does not validate.
        CompositionError: An `over:` names a panel that does not exist, or the chain is a
            cycle.

    Note:
        Pages are not read: :func:`parse_scene_document
        <scenet.frontends.yaml_front.parse_scene_document>` keeps them.

    Example:
        >>> from scenet import parse_scene
        >>> panels = parse_scene(
        ...     "panels: {wide: {cast: {a: {reference: alice}}}, close: {over: wide}}"
        ... )
        >>> list(panels), list(panels["close"].cast)
        (['wide', 'close'], ['a'])

    See Also:
        :func:`compile <scenet.pipeline.compile>`, to compile it.
    """
    return parse_scene_document(text, source=source).panels


def parse_scene_document(text: str, *, source: Path | None = None) -> DocumentIR:
    r"""Parse a scene and the pages it is laid out on.

    `page:` and `pages:` are not panel defaults, unlike every other key beside `panels:`,
    so they are taken out before the defaults are applied.

    Args:
        text: The document source.
        source: Path it came from, used only to prefix error messages.

    Returns:
        The panels and the layout.

    Raises:
        PanelSyntaxError: A panel or the layout is malformed. A placement naming a panel
            that does not exist, or one placed twice, is rule `page-layout`.
        CompositionError: An `over:` chain is unresolvable or cyclic.

    Note:
        Composition is resolved and pages validated against the panels, but nothing is
        laid out.

    Example:
        >>> from scenet import parse_scene_document
        >>> document = parse_scene_document(
        ...     "cast: {a: {reference: alice}}\n"
        ...     "panels: {one: {}}\n"
        ...     "pages: [{tiers: [{panels: [one]}]}]"
        ... )
        >>> list(document.panels), len(document.layout.pages)
        (['one'], 1)

    See Also:
        :func:`compile <scenet.pipeline.compile>`, to compile it.
    """
    data, shape, found, head = _read_document(text, source)
    try:
        document = _scene_document(data, shape, source, head)
    except (PanelSyntaxError, CompositionError) as exc:
        written = _as_written(found, exc)
        if written is exc:
            raise
        raise written from exc
    return replace(document, _origins=replace(document._origins, as_written=found.where))  # pyright: ignore[reportPrivateUsage]  # a frontend's to set


def _scene_document(
    data: dict[str, Any], shape: Kind, source: Path | None, head: DocumentHead
) -> DocumentIR:
    """`parse_scene_document`, once the document is read and its collections lowered."""
    if shape is Kind.PANEL:
        if any(key in data for key in LAYOUT_KEYS):
            raise PanelSyntaxError(
                "`page:` and `pages:` lay out the panels of a scene, so a document with them "
                "needs a `panels:` mapping",
                source=source,
                rule="page-layout",
                loc=(next(key for key in LAYOUT_KEYS if key in data),),
            )
        # A document with no `panels:` key is a single panel. Validated from the mapping
        # already in hand rather than by handing the text back to parse_panel, which
        # would run the YAML parser over it a second time.
        return DocumentIR(
            panels={"panel": _validate_panel(data, source)},
            meta=head.said(),
            language=head.language,
            form="panel",
        )

    layout = _validate_layout(data, source)
    panels, origins = _validate_panels(
        {k: v for k, v in data.items() if k not in LAYOUT_KEYS}, source
    )
    try:
        check_placements(layout, list(panels))
    except RuleViolationError as exc:
        raise PanelSyntaxError(exc.detail, source=source, rule=exc.rule, loc=exc.loc) from exc
    return DocumentIR(
        panels=panels,
        layout=layout,
        meta=head.said(),
        language=head.language,
        _origins=origins,
    )


def _layout_without_nulls(data: dict[str, Any]) -> dict[str, Any]:
    """A scene's `page:` and `pages:` with every key whose value is `null` taken away."""
    layout = {key: data[key] for key in LAYOUT_KEYS if key in data}
    rest = {key: value for key, value in data.items() if key not in LAYOUT_KEYS}
    return {**rest, **without_nulls(layout, PageLayout)}


def _validate_layout(data: dict[str, Any], source: Path | None) -> PageLayout:
    """Validate `page:` and `pages:`, keeping a broken rule's name when there is one."""
    try:
        return PageLayout.model_validate(normalise_layout(_layout_without_nulls(data)))
    except ValidationError as exc:
        raise PanelSyntaxError(
            summarise(exc, model=PageLayout),
            source=source,
            findings=findings_of(exc, model=PageLayout),
        ) from exc


def _refuse_too_many(panels: dict[str, Any], source: Path | None) -> None:
    """Refuse more panels than the language's limit, before any is read.

    Reading each of a million first would be the cost the limit is there to stop.
    """
    if len(panels) > LIMITS.panels_per_document:
        raise PanelSyntaxError(
            past("panels_per_document", len(panels), LIMITS.panels_per_document),
            source=source,
            rule=LIMIT_RULE,
            loc=("panels",),
        )


def _validate_panels(
    data: dict[str, Any], source: Path | None
) -> tuple[dict[str, PanelIR], Origins]:
    """The panels of a scene, with `over:` resolved and the defaults applied.

    And which of its values each panel writes, which the merged panels no longer say.
    """
    panels = data["panels"]
    if not isinstance(panels, dict):
        raise PanelSyntaxError(PANELS_SHAPE, source=source, loc=("panels",))
    _refuse_too_many(panels, source)
    for name, document in panels.items():
        if not isinstance(document, dict):
            raise PanelSyntaxError(
                f"panel '{echo(str(name))}' must be a mapping",
                source=source,
                loc=("panels", name),
            )
        problem = IDENTIFIERS.problem(str(name))
        if problem is not None:
            # Refused here, where `scenet check` refuses it, rather than when its file is
            # named: a name that climbs out of the folder, `../../evil`, never gets that far.
            raise PanelSyntaxError(
                problem, source=source, rule="invalid-identifier", loc=("panels", name, KEY)
            )
        if DIRECTION_KEY in document:
            # Looked for before `over:` is resolved, so it is found in the panel that wrote
            # it, `null` included: no panel can write one, so no panel can pass one on.
            raise PanelSyntaxError(
                own_direction("beside `panels:`"),
                source=source,
                rule="panel-direction",
                loc=("panels", name, DIRECTION_KEY),
            )
        # The document's own keys, its language and the rest, are no panel's either.
        for key in DOCUMENT_KEYS:
            if key in document:
                raise PanelSyntaxError(
                    own_document_key(key, "at the top of the document"),
                    source=source,
                    rule="unknown-key",
                    loc=("panels", name, key),
                )

    # Anything alongside `panels` is a default every panel inherits, which saves
    # restating the panel size and camera on each one -- except a description, which
    # says what one picture shows, and a script, which is what one panel says.
    for key, why in NOT_DEFAULTS.items():
        if key in data:
            raise PanelSyntaxError(why, source=source, rule="unknown-key", loc=(key,))
    defaults = {key: value for key, value in data.items() if key != "panels"}

    try:
        composed = resolve_overrides(panels)
    except CompositionError as exc:
        # Re-raised rather than converted: a caller that wants to distinguish an
        # unresolvable `over:` chain from a syntax error can only do so if the type
        # survives. Both are SourceError, so a caller that does not care is unaffected.
        raise CompositionError(exc.detail, source=source, loc=exc.loc) from exc
    standing = resolve_beneath(panels)
    origins = Origins(shared=defaults, panels=composed, written=panels)

    result: dict[str, PanelIR] = {}
    for name, document in composed.items():
        merged = merge(defaults, document) if defaults else document
        beneath = merge(defaults, standing[name]) if defaults else standing[name]
        try:
            result[name] = _validate_panel(
                merged,
                None,
                beneath=beneath,
                within=("panels", name),
                # What the panel does not write itself, it takes from what is beside `panels:`.
                inherited=defaults.keys() - document.keys(),
            )
        except PanelSyntaxError as exc:
            # Located from the top of the document, as every other fault in a scene is.
            # Each fault keeps its own message and is named by its panel apart, as `check`
            # reports it.
            raise PanelSyntaxError(
                f"in panel '{echo(str(name))}': {exc.detail}",
                source=source,
                rule=exc.rule,
                panel=name,
                findings=[_in_the_scene(item, name, origins, source) for item in exc.findings],
            ) from exc
    # A default every panel overrides was read by none of them, and is written all the same.
    check_defaults(defaults, source)
    return result, origins


def _in_the_scene(
    finding: Diagnostic,
    name: str,
    origins: Origins,
    source: Path | None,
) -> Diagnostic:
    """A fault in one panel of a scene, at its place in the scene, as `check` places it.

    That is inside the panel, or the one it is `over:` that writes the value; or, for a default
    the panel inherits and does not write, where the default is written, once for every panel
    that reads it.
    """
    path = origins.where(("panels", name), finding.path)
    return replace(
        finding, path=path, source=source, panel=name if path[:1] == ("panels",) else None
    )


def load_scene(path: Path) -> dict[str, PanelIR]:
    r"""Read and validate a multi-panel document from disk.

    Args:
        path: A `*.scene.yaml` file. A single-panel document also works and comes back
            as one entry named `panel`.

    Returns:
        Panel name to scene graph, in declaration order -- which is reading order.

    Raises:
        FileReadError: The file cannot be read: a
            :exc:`MissingFileError <scenet.errors.MissingFileError>`, also a
            `FileNotFoundError`, when it is not there.
        PanelSyntaxError: The document is malformed, invalid, or not UTF-8.
        CompositionError: An `over:` names a panel that does not exist, or the chain is a
            cycle.

    Note:
        Pages are not read: :func:`load_scene_document
        <scenet.frontends.yaml_front.load_scene_document>` keeps them.

    Example:
        >>> from pathlib import Path
        >>> from tempfile import TemporaryDirectory
        >>> from scenet import load_scene
        >>> with TemporaryDirectory() as folder:
        ...     path = Path(folder) / "two.scene.yaml"
        ...     _ = path.write_text(
        ...         "cast: {a: {reference: alice}}\npanels: {one: {}, two: {}}", encoding="utf-8"
        ...     )
        ...     panels = load_scene(path)
        >>> list(panels)
        ['one', 'two']

    See Also:
        :func:`parse_scene <scenet.frontends.yaml_front.parse_scene>`, for text.
    """
    return parse_scene(read_document(path), source=path)


def load_scene_document(path: Path) -> DocumentIR:
    r"""Read a scene and the pages it is laid out on, from disk.

    Args:
        path: A `*.scene.yaml` file, or any YAML document the frontend reads.

    Returns:
        The panels and the layout.

    Raises:
        FileReadError: The file cannot be read: a
            :exc:`MissingFileError <scenet.errors.MissingFileError>`, also a
            `FileNotFoundError`, when it is not there.
        PanelSyntaxError: The document is malformed, invalid, or not UTF-8.
        CompositionError: An `over:` names a panel that does not exist, or the chain is a
            cycle.

    Note:
        Nothing is laid out; the pages are validated against the panels only.

    Example:
        >>> from pathlib import Path
        >>> from tempfile import TemporaryDirectory
        >>> from scenet import load_scene_document
        >>> with TemporaryDirectory() as folder:
        ...     path = Path(folder) / "page.scene.yaml"
        ...     _ = path.write_text(
        ...         "cast: {a: {reference: alice}}\n"
        ...         "panels: {one: {}}\npages: [{tiers: [{panels: [one]}]}]",
        ...         encoding="utf-8",
        ...     )
        ...     document = load_scene_document(path)
        >>> len(document.layout.pages)
        1

    See Also:
        :func:`parse_scene_document <scenet.frontends.yaml_front.parse_scene_document>`, for text.
    """
    return parse_scene_document(read_document(path), source=path)
