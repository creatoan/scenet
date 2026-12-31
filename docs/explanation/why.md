# Why Scenet

Scenet is a program that turns a written description of a comic into finished pictures. You write
who is in each panel, what they are doing and what they say. Scenet decides where everybody
stands, how large they are and where the speech balloons go, and draws the result.

## A small example

This is a complete panel, as you would type it in a text file:

```yaml
panel:
  size: [1000, 800]

camera:
  shot: medium_shot

cast:
  alice: {reference: alice, pose: pointing,     at: left_third}
  bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice looking_at bob
  - alice ground_shared_with bob

script:
  - say: {by: alice, text: "You forgot your umbrella!", prefer: top_left}
  - say: {by: bob,   text: "I know."}
```

And this is the picture Scenet makes from it:

![Alice points at Bob, saying "You forgot your umbrella!"; Bob, arms crossed, answers "I know."](../images/gallery/01-two-characters.svg)

The file says that Alice is on the left, that she points, and that she speaks first. It does not
say how far she stands from Bob, how large her balloon is, or where her words break into two lines. Scenet worked those out. It made each balloon large enough for its words, kept
the balloons off the faces, and placed them so that Alice's is read before Bob's.

## What you write, and what you get

You write a text file, in one of two ways:

- **As a list of settings**, like the one above. The format is called YAML. JSON works too, which
  is convenient when a program writes the file.
- **As a comic script**, with `PANEL 1`, a character's name and their dialogue under it, the way
  comic writers already work. A few lines at the top say which drawn character plays each role.
  See [Write a panel as a comic script](../howto/write_a_comic_script.md).

One file can describe a single panel, a series of panels, or whole pages.

You get pictures in SVG, a format that web browsers and drawing programs open and that stays sharp
at any size. You can also get a [PDF for a printer](../howto/print_a_comic.md).

## Who it is for

- **People who write comics and do not draw.** You can see your script as panels and pages, with
  the dialogue in place, before an artist starts.
- **People who already have the pictures.** Scenet can
  [put the balloons on your own art](../howto/letter_the_figures_in_your_art.md). You tell it where
  the faces and mouths are.
- **People who write programs.** A script, a website or a language model can write the text file,
  and Scenet turns it into a comic. It runs from the command line or
  [from Python](../tutorial/python/index.md).

## Why not do it another way?

**Why not draw it by hand, or in a drawing program?** If you want full control of every line, do.
Scenet helps when you have many panels, or when the text keeps changing. Correct a line of
dialogue in the file, and Scenet resizes the balloon and places everything again. The file is
plain text, so you can also compare two versions of it and see exactly what changed.

**Why not ask an image model?** An image model can paint in many styles, which Scenet cannot. But
it guesses, and asking twice usually gives two different pictures. Scenet uses no image model.
It calculates the picture by fixed rules:

- **The same file gives the same picture.** With the same release of Scenet, the result is
  identical, byte for byte, on every machine.
  [Determinism](../reference/api/guarantees.md#determinism) gives the exact conditions. A newer
  release may place things slightly better. From version 1.0 on, newer releases will still accept
  the files you have.
- **You can find out why the picture looks as it does.** When Scenet has to depart from what you
  asked, it [tells you](../reference/diagnostics.md). It can also
  [draw the outlines and distances it worked with](../howto/debug_a_layout.md) over the panel.
- **Mistakes are reported.** If you misspell the name of a pose, Scenet names the line and lists
  the poses that exist.

(the-style-can-be-someone-elses)=
## What Scenet does not do

- **It does not draw in an artist's style.** Its characters are simple figures with plain
  outlines, as in the picture above. For another look, put
  [your own picture behind the characters](../howto/letter_over_your_own_art.md), letter pictures
  that are already drawn, or
  [describe characters of your own](../howto/add_your_own_character.md).
- **It does not generate images.** If you want an image model to paint your panels, Scenet can
  [export files that such models read](../howto/export_for_image_models.md): among them the
  poses, the position of each character and the depth of the scene. You run the model yourself,
  outside Scenet.
- **It does not interpret descriptions.** If a script says "a rainy street corner", Scenet keeps
  the sentence but draws no street from it. To get rain, write `weather: rain` in the panel's
  [setting](../reference/language/setting.md).
- **It does not look at your pictures.** It cannot find the faces in them, so you have to say where
  they are.

[What Scenet does today](status.md) lists every feature.

## Free to implement

Scenet is free, and so is the language its files are written in. Anyone may write another program
that reads these files, sell it, or use it at work, without asking and without giving credit. The
[licence](https://github.com/creatoan/scenet/blob/main/LICENSE) is 0BSD, which sets no conditions.

## Where to go next

To try it, open the [playground](https://creatoan.github.io/scenet/playground/), which runs in your
browser, or follow [Your first panel](../tutorial/first_panel.md). To know why Scenet is built the
way it is, read [Design decisions](design_decisions.md) and [Prior art](prior_art.md).
