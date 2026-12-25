- **Print takes a PNG with more data than its header needs, as browsers do.** `check` passed
  such a picture and the SVG showed it, but `build --pdf` refused it when it had alpha or was
  interlaced. Print now stops inflating at the size the header gives, so what it holds is no
  more than before.
