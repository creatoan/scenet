- **A font with both `glyf` and the newer `GLYF` outline tables is no longer refused** where
  fontTools is older than 4.68, which Scenet's range allows and the playground runs: it was
  turned away as unreadable, and is now drawn from `glyf`.
