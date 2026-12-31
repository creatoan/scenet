- **The default lettering is now Comic Neue, larger, and it stays inside its balloon**
  ([#458](https://github.com/creatoan/scenet/issues/458),
  [#389](https://github.com/creatoan/scenet/issues/389),
  [#387](https://github.com/creatoan/scenet/issues/387)). Every panel with a balloon or a caption,
  where you did not choose a font, is drawn differently.
  - *Font.* Speech uses Comic Neue, captions its italic, stressed words its bold italic. Sound
    effects stay in Bangers. To keep the old font, copy the Source Sans Pro files next to your
    document and name them:
    [Keep Source Sans Pro](https://creatoan.github.io/scenet/howto/letter_in_your_own_font.html#keep-source-sans-pro)
    shows how. Greek, Cyrillic and Vietnamese work without any change. 24 rare characters of Source
    Sans Pro, mostly phonetic ones, are not in Comic Neue and are refused as `missing-glyph`.
  - A Panel Core made by an earlier release still uses Source Sans Pro. Only its speech balloons
    have slightly squarer corners.
  - *Size.* Speech is 3.5% of the panel's height (or of the page row), between 6 and 10 points in
    print. A `lettering.size` you wrote is used as before.
  - *Fitting.* Thought and shout balloons are now big enough for their shape, and letters no longer
    touch the edge. Since balloons are bigger, Scenet may break lines differently, pack them closer,
    or use smaller type for the whole panel (never under 4.5 points). A `crowded-lettering` note
    tells you. A size you wrote yourself is never reduced.
  - Most panels that had no room before now work. A few, mostly with shouts, are refused as
    `balloon-placement`: use fewer words, a wider panel or a smaller size.
  - *Placement.* A balloon that would hide a character, or cross another balloon's words, moves to a
    free spot near its speaker when there is one.
  - *Accents.* An accented letter typed as two characters, as macOS does in file names, is now drawn
    as one letter.
