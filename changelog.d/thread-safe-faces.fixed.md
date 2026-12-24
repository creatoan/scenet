- **Compiling in several threads no longer fails, or measures lines wrongly, while a font is first
  being read.** The threads share the parsed faces, and fontTools reads a face as it is asked: two
  threads reading at once raised `MalformedAssetError` saying a shipped face could not be drawn,
  or, with no error, measured lines wrongly for the rest of the process. What a face reads after it
  is opened is now read by one thread at a time, each face on its own; no output moves.
