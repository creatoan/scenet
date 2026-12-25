- **A font that draws letters from variable composites is refused.** A face with a `VARC`
  table is now the finding `font-file`, which says so; 0.16 drew it in the SVG but printed
  its composite letters blank in a PDF with live text. Use a version of the font without
  the table.
