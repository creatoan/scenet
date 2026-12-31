- **A very small font file can no longer use up your computer's memory.** A 456-byte file could ask
  for 31 GiB. Scenet now checks how much a font says it contains before loading it, and refuses one
  that goes over the [limits](https://creatoan.github.io/scenet/reference/language/limits.html), as
  `font-file`. A large WOFF2 font that is refused can still be used as TTF or OTF.
