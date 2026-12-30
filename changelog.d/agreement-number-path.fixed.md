- **A font file whose name reads as a number is named alone too**: `font: 1000`, `font: 1.50` and
  `font: true` mean what `font: {regular: 1000}` means, the file of that name. They were refused
  with "'font' takes a mapping", in `lettering` and in the published schemas.
