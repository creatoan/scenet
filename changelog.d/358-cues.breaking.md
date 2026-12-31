- **Comic scripts now read more lines as you meant them**
  ([#358](https://github.com/creatoan/scenet/issues/358)). Before, these lines were silently taken
  as description or lettered in a balloon. **Some scripts you already have will be drawn
  differently.**
  - `NARRATION: Midnight.` is a caption. `FX: BLAM` and `Sound: a bell` are sound effects. This does
    not apply if your cast has a member with that name.
  - `(whispering)` under a cue, or at the start of the speech, as in
    `MAYA: (whispering) Come closer.`, sets how the line is said. It is no longer lettered.
    `(wearily)` is left to the artist, and `(beat)`, `(pause)` or `(un temps)` is never lettered.
  - `NO COPY`, `SILENT` or `MUETTE` marks a panel that has no words on purpose.
  - When Scenet still cannot read something, a note points at the line, for example for
    `MAYA (angrily)`, `I *told* you.` or `MAYA & THEO`.
  - A few scripts that were accepted are now refused, because a line that was description is now
    read as a line of speech.
