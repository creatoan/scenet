- **Every number and every list in a puppet file or an artwork contract has a limit.** A huge or a
  tiny number could end a build in an internal error or stop the process, and a long chain of
  joints in one small file could keep a check busy for many minutes. In a puppet file a length is
  now at most 100,000 of the puppet's units either way, and at least 0.001 where it must be more
  than nothing. A pose turns a joint by at most 360 degrees either way: an angle past a full turn,
  accepted until now, is refused, so write 90 for 450. A puppet has at most 200 joints, anchors,
  poses and expressions. In an artwork contract a side of the picture and a face's radius are at
  most 200,000,000 pixels, the radius is at least 0.001, and there are at most 200 figures, 200
  `keep_out` regions and 200 corners to an outline. Anything past a limit is a `puppet-file` or an
  `artwork-contract` finding that says the limit, and the JSON Schemas say the same.
