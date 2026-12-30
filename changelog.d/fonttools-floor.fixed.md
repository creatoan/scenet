- **A font with both `glyf` and the newer `GLYF` outline tables is no longer refused** where
  fontTools is older than 4.68, which Scenet's range allows and the playground runs: it was
  turned away as unreadable, and is now drawn from `glyf`. A font with only `GLYF` is still
  refused there, and the message now says that it needs fontTools 4.68 or later. The Panel Core
  reference also says the rule for an extension's name in words, in place of pydantic's
  notation.
