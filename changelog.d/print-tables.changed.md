- **Print embeds only the tables a PDF reader draws with.** The live-text PDF of a face with
  other tables, such as `COLR`, `MATH` or Apple's `bsln` and `prop`, has other bytes and the
  same picture, and a face with an `SVG ` table, or with tables print could not read, such as
  Apple's Cochin and Geneva, now prints. Every other output keeps its bytes.
