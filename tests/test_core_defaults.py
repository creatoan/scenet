"""Every default a Core's models declare, pinned: within a major, a default never changes.

A field at its default is left out of the JSON, and read back as the default (#433). So a
default is part of what every document already written means: change `Tail.width` from 14
and every balloon written without a `width` would be drawn with another, with nothing to say
so. A default may change only with the major, which ships the upgrade; this table is what
makes that a decision rather than an accident.
"""

from pydantic import TypeAdapter

import scenet.core as core_module
from scenet.core import CoreModel

#: `Model.field`: its default, as JSON writes it. `extras` and `extensions`, on every
#: model, default to an empty object and are held below.
DEFAULTS: dict[str, object] = {
    "CoreActor.expression": "neutral",
    "CoreActor.gaze_aim": None,
    "CoreActor.marks": [],
    "CoreActor.emanata_zones": [],
    "CoreActor.drawing": None,
    "CoreActor.depth": 0,
    "CoreActor.joints": {},
    "CoreActor.features": {},
    "CoreActor.looking_at": None,
    "CoreActor.body_plan": "human",
    "CoreAtmosphere.veil": None,
    "CoreAtmosphere.streaks": [],
    "CoreAtmosphere.flecks": [],
    "CoreAtmosphere.streak_width": 0.0,
    "CoreAtmosphere.fall_tone": "",
    "CoreAtmosphere.colour": "",
    "CoreAtmosphere.fall_colour": "",
    "CoreBackdrop.horizon": None,
    "CoreBackdrop.masses": [],
    "CoreBackdrop.atmosphere": None,
    "CoreBackdrop.image": None,
    "CoreBackdrop.place": None,
    "CoreBackdrop.time": None,
    "CoreBalloon.runs": [],
    "CoreBalloon.off_panel": None,
    "CoreBalloon.label": None,
    "CoreCamera.pullback": 1.0,
    "CoreCaption.fill": "#ffffff",
    "CoreCaption.ink": "#111111",
    "CoreCaption.speaker": None,
    "CoreCaption.runs": [],
    "CoreCaption.label": None,
    "CoreCaption.colour": "",
    "CoreDocument.format_version": "2.1",
    "CoreDocument.units": "0.1mm",
    "CoreDocument.extensions_required": [],
    "CoreFigure.actor": None,
    "CoreFigure.mouth": None,
    "CoreFigure.body": [],
    "CoreFrame.inset_of": None,
    "CoreFrame.clearance": None,
    "CoreFrame.outline": None,
    "CoreFrame.bleed": [],
    "CoreImage.keep_out": [],
    "CoreLine.glyph_ids": [],
    "CoreMannequin.kind": "mannequin",
    "CoreMannequin.capsules": [],
    "CoreMannequin.blobs": [],
    "CoreMannequin.face_marks": [],
    "CoreMannequin.emanata": [],
    "CoreMass.colour": "",
    "CoreParts.items": [],
    "CoreParts.face_marks": [],
    "CoreParts.emanata": [],
    "CoreSfx.source": None,
    "CoreSfx.hollow": False,
    "CoreSfx.label": None,
    "CoreVeil.colour": "",
    "FaceDisc.mark": "disc",
    "FaceDisc.filled": False,
    "FaceDisc.width": 0.0,
    "FaceStroke.mark": "stroke",
    "FaceStroke.closed": False,
    "BookCore.format_version": "2.1",
    "BookCore.units": "0.1mm",
    "BookCore.extensions_required": [],
    "BookCore.schema_url": "https://creatoan.github.io/scenet/schemas/core/2.1/book.schema.json",
    "BookCore.format": "scenet.book",
    "BookCore.pages": [],
    "BookCore.meta": {},
    "BookCore.language": None,
    "PageCore.format_version": "2.1",
    "PageCore.units": "0.1mm",
    "PageCore.extensions_required": [],
    "PageCore.schema_url": "https://creatoan.github.io/scenet/schemas/core/2.1/page.schema.json",
    "PageCore.format": "scenet.page",
    "PageCore.frames": [],
    "PageCore.direction": "ltr",
    "PageCore.bleed": 0.0,
    "PanelCore.format_version": "2.1",
    "PanelCore.units": "0.1mm",
    "PanelCore.extensions_required": [],
    "PanelCore.schema_url": "https://creatoan.github.io/scenet/schemas/core/2.1/panel.schema.json",
    "PanelCore.format": "scenet.panel",
    "PanelCore.actors": [],
    "PanelCore.balloons": [],
    "PanelCore.captions": [],
    "PanelCore.backdrop": None,
    "PanelCore.exclusions": [],
    "PanelCore.outline": None,
    "PanelCore.fonts": {},
    "PanelCore.sfx": [],
    "PanelCore.description": None,
    "PanelCore.figures": [],
    "PanelCore.language": None,
    "PanelCore.direction": "ltr",
    "PanelCore.camera": None,
    "PanelCore.palette": "mono",
    "PanelCore.open": [],
    "PanelCore.lettering": None,
    "PartCapsule.fill": "#e8e6e1",
    "PartCapsule.colour": "",
    "PartCapsule.line": 3.0,
    "PartDisc.fill": "#e8e6e1",
    "PartDisc.colour": "",
    "PartDisc.line": 3.0,
    "PartPolygon.fill": "#e8e6e1",
    "PartPolygon.colour": "",
    "PartPolygon.line": 3.0,
    "Tail.control": None,
    "Tail.width": 14.0,
}


def _defaults() -> dict[str, object]:
    found: dict[str, object] = {}
    for name in sorted(core_module.__all__):
        model = getattr(core_module, name)
        if not (isinstance(model, type) and issubclass(model, CoreModel)) or model is CoreModel:
            continue
        for field, info in model.model_fields.items():
            if info.is_required() or field in {"extras", "extensions"}:
                continue
            value = info.get_default(call_default_factory=True)
            found[f"{name}.{field}"] = (
                None if value is None else TypeAdapter(type(value)).dump_python(value, mode="json")
            )
    return found


def test_no_default_changed_within_this_major():
    assert _defaults() == DEFAULTS, (
        "a default is what every document that leaves the field out means: change one only "
        "with a new major of the format, and its upgrade"
    )


def test_what_tools_keep_is_empty_by_default_everywhere():
    for name in core_module.__all__:
        model = getattr(core_module, name)
        if isinstance(model, type) and issubclass(model, CoreModel):
            for field in ("extras", "extensions"):
                assert model.model_fields[field].get_default(call_default_factory=True) == {}
