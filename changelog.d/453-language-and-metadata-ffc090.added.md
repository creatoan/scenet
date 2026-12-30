- **A comic says its language and whose it is**
  ([#453](https://github.com/creatoan/scenet/issues/453)). `language: fr`, at the top of a panel, a
  scene or a comic script's front matter, is on the root of the SVG of a panel, a page or a strip, and in
  the PDF, so a screen reader pronounces the words in French. The `title`, `creators`, `rights`, `identifier` and `date`
  of `meta:` are written into the SVG of each page and into the PDF, whose reader shows the title in
  place of the file's name. `Book` has `language` and `meta`, a Core has `language` since format 2.1,
  and no date is ever taken from the clock. A Book Core written by 0.17 whose `meta` you filled
  yourself with one of those five keys now has it in its pages and its PDF too.
