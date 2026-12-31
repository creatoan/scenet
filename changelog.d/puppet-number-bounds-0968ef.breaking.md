- **Numbers and lists in puppet files and picture contracts now have limits.** Huge values could
  crash Scenet or keep it busy for minutes. These are now refused:
  - in a puppet file: a length above 100,000 units, or one below 0.001 that must be more than zero;
    a pose that turns a joint by more than 360 degrees (write 90 instead of 450); more than 200
    joints, anchors, poses, expressions, or joints turned by one pose; and a joint without a
    `parent` that is not the root;
  - in a picture contract: a side or a face radius above 200,000,000 pixels, a radius below 0.001,
    more than 200 figures or `keep_out` regions, an outline of more than 2,000 corners, or more than
    100,000 corners in total.

  Each message tells you the limit.
