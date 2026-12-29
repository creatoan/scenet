- **Every number and every list in a puppet file or an artwork contract has a limit.** A huge or a
  tiny number could end a build in an internal error or stop the process, and a long chain of
  joints in one small file could keep a check busy for many minutes. Each of these was accepted
  until now, and is refused:
  - in a puppet file, a length past 100,000 of the puppet's units either way, or under 0.001 where
    it must be more than nothing;
  - a pose that turns a joint by more than 360 degrees either way: write 90 for 450;
  - a puppet of more than 200 joints, 200 anchors, 200 poses or 200 expressions, and a pose that
    turns more than 200 joints;
  - a joint with no `parent` that is not the root: give it one, or remove it. One that something
    was drawn on ended the build in an internal error;
  - in an artwork contract, a side of the picture or a face's radius past 200,000,000 pixels, or a
    radius under 0.001;
  - a contract of more than 200 figures or 200 `keep_out` regions, an outline of more than 2,000
    corners, and outlines of more than 100,000 corners in all.

  Each is a `puppet-file` or an `artwork-contract` finding that says the limit. The JSON Schemas say
  the same, but for the joint with no parent and the 100,000 corners, which no schema can say.
