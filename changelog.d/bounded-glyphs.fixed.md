- **A small font built to make Scenet expand its glyphs without end is refused.** A glyph of a
  few hundred bytes could name millions of parts, through composite glyphs, CFF subroutines,
  `seac` accents or variable composites, and loading, drawing or printing with the font did not
  end. A glyph may now expand to 16,384 points and parts, nested 64 deep, a contour may hold
  3,000 points, and the letters a face is read with, or print embeds from it, may add up to
  8,000,000; past any of them the face is refused (`font-file`) as too large to letter with.
  Each glyph is bounded, not the number of them a document writes, and kerning tables are not
  bounded by this.
