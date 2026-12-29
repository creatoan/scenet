- **One type for every note, a shorter `compile_ir`, and read-only tables**
  ([#348](https://github.com/creatoan/scenet/issues/348)), for a program that calls Scenet from
  Python. No output changes.
  - `CompileResult.notes` holds `Diagnostic`s, as `Book.notes` does, and no longer sentences:
    write `note.message` where you used the note itself. `CompileResult.compile_notes` and
    `CompileNote` are gone: read `notes`, whose items have the same `rule` and `message`, and
    name the type `Diagnostic`. `CompileResult.lettering_notes` is gone too: its notes are in
    `notes`, under the rules `italic-stand-in` and `bold-italic-stand-in`. `Diagnostic.level`
    and `to_sarif` now know the rules of these notes. Each note says which panel and which file
    it is from, in `panel`, `path` and `source`, so the same note in two panels is two notes.
    The path goes on to the balloon, the face or the mark the note is about, so two of them in
    one panel are two notes as well.
  - `compile_ir` takes `library`, `font`, `base` and `root` only. `lettering_height`,
    `exclusions`, `outline`, `staged_in`, `lettering_box` and `open_sides` were what the page
    layout passes in: write a document with `pages:` and compile it with `scenet.compile`
    instead.
  - `PLACES` is a read-only mapping: a write to it is a `TypeError`. Copy it with
    `dict(scenet.PLACES)` to change it; to draw a place of your own, list its `masses:` under
    `setting:`. `Book.panels`, `Book.resources` and `CompileResult.resources` are annotated
    `Mapping`, and are still dictionaries. `PLACES`, and `RULES` and `COMPILE_NOTES` in
    `scenet.diagnostics`, can no longer be copied with `copy` or pickled: `dict(...)` gives a
    copy that can.
