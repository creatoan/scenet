- **Lettering nobody set is Comic Neue, at a size that prints, inside its outline**
  ([#458](https://github.com/creatoan/scenet/issues/458),
  [#389](https://github.com/creatoan/scenet/issues/389),
  [#387](https://github.com/creatoan/scenet/issues/387)). Every panel with a balloon or a caption
  that names no font is drawn anew.
  - *The face.* Dialogue is set in Comic Neue, captions in its italic, a stressed word in its bold
    italic; sound effects stay in Bangers. To keep Source Sans Pro, copy its files beside the
    document and name them:
    `lettering: {font: {regular: fonts/SourceSansPro-Regular.ttf, italic: fonts/SourceSansPro-It.ttf, bold_italic: fonts/SourceSansPro-BoldIt.ttf}}`;
    [Keep Source Sans Pro](https://creatoan.github.io/scenet/howto/letter_in_your_own_font.html#keep-source-sans-pro)
    has the command that copies them. Comic Neue is completed, so a document in Greek, Cyrillic or
    Vietnamese needs nothing changed; of the characters Source Sans Pro's regular has, 24 are not in
    it, most of them phonetic letters with a hook or a curl, and are refused as `missing-glyph`. A
    Panel Core compiled by an earlier release still renders, in Source Sans Pro, its speech
    balloons' corners squarer than before.
  - *Accents.* A letter and an accent written as two characters, as macOS writes file names, are
    lettered as the one letter they make when the face has it. The accent used to be set beside
    its letter, or refused as `missing-glyph` in a face that has the letter and not the accent.
  - *The size.* Dialogue is 3.5% of the panel's height, or of the page's tier, held between 21 and 35
    units: 6 to 10 points in print. A `lettering.size` is taken as written, as before.
  - *The outline.* The balloon of a thought or a shout is large enough for the ellipse or the burst
    drawn in it, and the corners of a speech balloon no longer reach its letters. These balloons
    are larger, so when they do not fit, or a tail would run over words, the lettering gives way:
    other line breaks, boxes packed together, less margin, then smaller type for the whole panel,
    never under 4.5 points. A note, `crowded-lettering`, says what was given up. A
    `lettering.size` you wrote is not made smaller.
    Most panels that were refused for want of room now compile. A few that were drawn with letters
    across the line, most of them shouts, have no room even so and are refused as
    `balloon-placement`: use fewer words, a wider panel or a smaller `lettering.size`.
  - *The place.* A balloon that would cover a figure, or whose tail or spikes would run over another
    balloon's words, is moved to a free place near its speaker when there is one; so is one so
    close to its speaker that its tail cannot be seen. A tail that bends round a face stays
    inside the panel. Where words are drawn over even so, `crowded-lettering` says it. In the
    gallery, half as many balloons lie over a figure. One with no free place of its size still
    does, and can cover more of it than it did, since balloons are larger.
