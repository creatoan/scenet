- **A small font can no longer make Scenet draw for ever.** A glyph of a few hundred bytes
  could name millions of parts, through composite glyphs, CFF subroutines or variable
  composites, and compiling, checking, drawing or printing with the font did not end. A glyph
  that expands to more than 16,384 points, parts, or charstring numbers and operators, or
  nests more than 64 deep, is now refused as an unreadable font is (`font-file`). Print also
  no longer puts a face's colour layers into the PDF, which it never drew from. No output
  moves.
