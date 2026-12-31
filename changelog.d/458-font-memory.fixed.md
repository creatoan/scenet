- **A small font can no longer take the machine's memory as it is read.** A font of 456 bytes
  that says it holds four thousand million subroutines asked for 31 GiB as it was read, and a web
  font of 261 KB unpacked to far more. What a font says it holds is now counted before room is made
  for it: what a `WOFF` or `WOFF2` unpacks to, the lists and the repeated names of a `CFF ` or
  `CFF2` table, the names of a `name` table, the places of a `loca` table, those a variable font
  names along its axes, and the length of a composite glyph. One past a bound is refused as
  `font-file`, at the face that names it, saying which. A `WOFF2` whose outlines are too many to
  rebuild is refused too, and the same face as a TTF or an OTF file is read; one near its bounds
  can still take a minute or two to open. The bounds are under
  [limits](https://creatoan.github.io/scenet/reference/language/limits.html).
