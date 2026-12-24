- **A JPEG cut short is refused by `check`, `build` and print.** A file that lost its end was
  accepted: Chromium paints only the part that is there, and print carried it into a PDF with
  the rest of the picture missing. A JPEG with no end marker is now a finding under
  `image-file`, at the line that names the picture. A JPEG that lacks only the marker is refused
  too: some readers draw it whole, but Chromium leaves the last rows of a baseline one unpainted
  and Pillow refuses most. Save it again. Only the marker is looked for: the picture is not
  decoded, so one damaged or missing data that still ends with the marker is accepted.
