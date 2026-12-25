- **A picture handed to a renderer must be the one the Panel Core names.** `render` with
  `embed_images=True`, strips, pages and print took whatever bytes `resources` held under the
  picture's digest, so another file was drawn without a word. They now raise `RenderError`, as
  for a font. A linked SVG reads no picture and is unaffected.
