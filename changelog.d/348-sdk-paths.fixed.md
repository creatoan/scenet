- **A file name no system can hold is a Scenet error, where it was Python's own**
  ([#348](https://github.com/creatoan/scenet/issues/348)). A path with a NUL or with half of a
  surrogate pair was a `ValueError` or a `UnicodeEncodeError` from `compile`, `check`, every
  `load_*` function and `PuppetLibrary.from_directory`, as `base=` too; it is now a
  `FileReadError`, or a `PanelSyntaxError` where a document names a file in such a folder.
  Half of a pair written as an escape in a path a document writes is a `PanelSyntaxError` that
  names the character.
