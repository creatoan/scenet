# Tutorial

There are two courses here. **The author's tour** is for people who write comics. It teaches the
language that Scenet's files are written in. **[Learn Scenet from Python](python/index.md)** is
for people who write programs. It teaches the Python library.

## The author's tour

The tour has twelve chapters. The first one makes a single panel, and by the last one you can make
a printed comic. Each chapter teaches one part of the language and builds on the chapters before
it, so read them in order. At the end, you will be able to write any example in the
[gallery](../gallery.md). The gallery is sorted in the same way as the tour: each chapter has its
own group of examples there.

Every chapter has the same parts:

- **What you will make** shows the finished picture.
- Then come the **complete files**, which you save and build.
- **What the compiler decided** explains what Scenet worked out for you, and why.
- **Try it** opens the chapter's examples in the playground, with something to change in each.
- **Check it** looks for mistakes in your files with `scenet check`.
- **What you learned** sums up the chapter, and **Where to go next** gives links to read further.

You only need to know how to edit a text file and run a command. If you prefer not to install
anything, you can use the [playground](https://creatoan.github.io/scenet/playground/) in your
browser.

```{toctree}
:maxdepth: 1

first_panel
camera_and_staging
balloons_and_captions
lettering_and_sound
faces_and_marks
setting_and_colour
sequences
pages_and_print
comic_scripts
your_own_art
right_to_left
what_scenet_tells_you
```

## Learn Scenet from Python

This course has five chapters. It starts with `pip install scenet` and ends with Scenet running
inside your own program. You learn to compile and draw a panel, to read what the compiler decided,
and to handle errors and notes. Then you use your own characters, fonts and pictures. The last
chapter covers building many files at once, golden files (saved results that a test compares with
new ones), automatic checks in CI, and the MCP server.

```{toctree}
:maxdepth: 2

python/index
```
