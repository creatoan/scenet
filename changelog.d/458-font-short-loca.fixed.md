- **A damaged font no longer loses a letter in silence.** A font whose table of outlines stops
  short of its glyphs (`loca`, or the outlines of `CFF2`) was read, and a letter past the end took
  its room in the balloon and was drawn as nothing. It is now refused as `font-file`, at the face
  that names it, saying which table is wrong and by how much; one whose `loca` runs backwards or
  past the outlines, refused before as no font at all, now says so too.
