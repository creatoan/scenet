- **You can say what language your comic is in, and who made it**
  ([#453](https://github.com/creatoan/scenet/issues/453)).
  - Write `language: fr` at the top of a panel, a scene or a script. A screen reader then pronounces
    the words in French.
  - `title`, `creators`, `rights`, `identifier` and `date` under `meta:` are saved in the SVG and
    the PDF. A PDF reader shows the title instead of the file name. No date is ever taken from your
    computer's clock.
  - In Python, `Book` has `language` and `meta`, and a Core has `language` since format 2.1. A Book
    Core from 0.17 that already had one of these five keys now shows it too.
