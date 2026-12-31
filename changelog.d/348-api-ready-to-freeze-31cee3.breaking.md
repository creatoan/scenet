- **Changes to the Python API** ([#348](https://github.com/creatoan/scenet/issues/348)). Your
  drawings do not change.
  - `CompileResult.notes` used to be a list of sentences. It is now a list of `Diagnostic` objects.
    If you used a note as text, write `note.message`.
  - `CompileResult.compile_notes`, `CompileResult.lettering_notes` and `CompileNote` are gone. Read
    `notes` instead. Each note has a `rule` and a `message`, and also says which panel and which
    file it comes from (`panel`, `path`, `source`). So the same note in two panels now counts as two
    notes.
  - `compile_ir` now takes only `library`, `font`, `base` and `root`. The other arguments were for
    laying out pages. To lay out a page, write a document with `pages:` and call `scenet.compile`.
  - You can no longer change `scenet.PLACES`: writing to it raises `TypeError`. Make your own copy
    with `dict(scenet.PLACES)`, or describe your own place under `setting:` with `masses:`. The same
    copy trick is needed to pickle or copy `PLACES`, `RULES` or `COMPILE_NOTES`.
