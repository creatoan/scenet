- **Paths and escapes that name nothing get Scenet's own errors, at their lines**
  ([#348](https://github.com/creatoan/scenet/issues/348)). A path with a NUL or with half of a
  surrogate pair was a `ValueError` or a `UnicodeEncodeError` from `compile`, `check`, every
  `load_*` function and `PuppetLibrary.from_directory`, as `base=` too; it is now a
  `FileReadError`, or a `PanelSyntaxError` where a document names a file in such a folder.
  Half of a pair written as an escape in a path a document writes is a `PanelSyntaxError` that
  names the character. A YAML document with such an escape in a value has its faults reported
  where they are written, where every one was at line 1. An escape past the last character,
  `\U00110000`, is a syntax error, where it was a Python error.
