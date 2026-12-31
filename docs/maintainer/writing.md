# How we write

Write so that somebody who has never seen Scenet understands you the first time they read. This
applies to documentation, error messages, docstrings and comments.

1. **Say who does what.** "Scenet moves the balloon", "you write the file". A file or a page does
   not want, know or refuse anything.
2. **Put one idea in a sentence.** If you need a second colon or a dash, start a new sentence.
3. **Keep the small words.** A sentence that has been squeezed until words are missing has to be
   read twice.
4. **Repeat the noun** when "it", "one" or "that" could mean two things, or when the noun is far
   away.
5. **Give the example first**, then the general rule.
6. **Use the usual word.** Use a technical term only when the reader needs it, and explain it where
   it first appears. This includes our own words: Core, contract, normative, disjunction.
7. **Say what a thing is.** Say what it is not only when readers really make that mistake.
8. **State the fact instead of a comparison.** Never compare Scenet with music.

A rewrite never changes a fact, a rule, a number or a name. If the plain sentence is less exact than
the old one, it is not finished. Read it aloud: if you would not say it to a colleague, write it
again.

## Before and after

These sentences come from this repository.

| Before | After | Rules |
|---|---|---|
| "A sequence, a page or a comic script says the same of many panels." (`why.md`) | "You can describe many panels in one file: as a sequence, as pages, or as a comic script." | 1, 3 |
| "And this is what it compiles to: not an illustration of the idea, but the file `scenet build` writes for that document." (the home page) | "This is the picture `scenet build` makes from it." | 2, 7 |
| "Cassowary is linear, so the language must resolve disjunctions." (*Design decisions*) | "The solver cannot choose between 'A is left of B' and 'B is left of A', so Scenet settles the order before it calls the solver." | 5, 6 |
| "'yes' is text in Scenet YAML, which reads only true and false as a yes or a no: write true" (an error message) | "Scenet reads 'yes' as text. For a yes or a no, it accepts only true and false. Write true." | 2, 4 |
| "How the solver chooses among candidates: the cheapest by more than a quantum, earliest first." (a docstring) | "How the solver chooses between possible positions. It keeps the one with the lowest cost. When two costs are almost equal, it keeps the one it tried first." | 2, 3, 6 |
| "Every character one an SVG can hold: what any text written into it is." (a comment) | "Text made only of characters that an SVG file can contain." | 3, 4 |
