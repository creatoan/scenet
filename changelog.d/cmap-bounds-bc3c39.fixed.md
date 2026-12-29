- **A font whose character map lists more than 500,000 entries is refused**, as `font-file`,
  too large to letter with, before the map is read: a file of a few hundred bytes could make a
  long-running process hold hundreds of megabytes. No font found that letters text is near the
  bound. Apple's LastResort, which draws only placeholder boxes, is past it and now refused.
