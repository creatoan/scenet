# Your first panel

In this chapter you write a panel in which two characters talk, turn it into a picture, and look at
what Scenet decided for you. It takes about fifteen minutes. You only need to know how to edit a text
file and run a command.

## Before you start

You can follow the whole tour in your browser, with nothing to install. Open the
[playground](https://creatoan.github.io/scenet/playground/) and paste an example into its editor: the
picture appears beside it.

Or you can install the `scenet` command. It needs Python 3.12 or newer. This is one way to install
it, and [Install Scenet](../howto/install.md) lists the others:

```bash
uv tool install scenet
```

Check that it worked:

```bash
scenet --version
```

Make a new folder for this tour. Save each example there, under the name written above it, and run
every command from that folder.

## What you will make

![Medium shot. Alice, left, pointing, looking at Bob; Bob, right, arms crossed. Alice: You forgot your umbrella! Bob: I know.](../images/gallery/01-two-characters.svg)

Alice points at Bob, who stands with his arms crossed. She tells him that he forgot his umbrella,
and he answers that he knows. To get this picture, you do not have to work out where they stand, how
large they are or where the balloons go. Scenet does that.

## The smallest panel

A panel needs a [`cast`](../reference/language/cast.md): the people in it. You can leave out
everything else, and Scenet uses its usual values.

```{code-block} yaml
:caption: hello.panel.yaml

cast:
  alice: {reference: alice}
```

Build it:

```bash
scenet build hello.panel.yaml
```

```text
wrote hello.svg
```

Open `hello.svg` in a browser. You see one character, in the middle of a panel of 1000 by 1000,
drawn from the waist up. You did not ask for any of that: these are the usual values.

The word `alice` appears twice in that line, with two meanings:

- The first, `alice:`, is the name you give this person in your panel. Scenet calls the person an
  {term}`actor`, and the name is the actor's id. You can choose any name.
- The second, `reference: alice`, says which character to draw. Scenet calls a character it can draw
  a {term}`puppet`. It comes with two puppets, `alice` and `bob`.

The two names do not have to be the same. You could have two actors called `guard_left` and
`guard_right`, and draw both with the puppet `bob`.

## The whole panel

Now write the panel shown at the top of this page. Replace everything in `hello.panel.yaml` with
this:

```{code-block} yaml
:caption: hello.panel.yaml

# The umbrella panel, the example every page of the documentation starts from. Two
# actors, an ordering constraint, a gaze, a shared ground line, and two lines of dialogue.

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

The file has five parts. Each has its own page in the [language
reference](../reference/language/index.md):

- [`panel`](../reference/language/panel.md) is the frame. Its
  [`size`](../reference/language/panel.md#panelsize) is its width, then its height.
- [`camera`](../reference/language/camera.md) says how much of the characters you
  see. The [`shot`](../reference/language/camera.md#camerashot) tells Scenet where the bottom of the
  frame cuts the body: `medium_shot` cuts it at the waist.
- [`cast`](../reference/language/cast.md) says who is there. For each person,
  [`reference`](../reference/language/cast.md#castidreference) is the puppet to draw,
  [`pose`](../reference/language/cast.md#castidpose) is one of that puppet's poses, and
  [`at`](../reference/language/cast.md#castidat) is where you would like the person to stand, from
  left to right. People face right unless
  [`facing`](../reference/language/cast.md#castidfacing) says otherwise.
- [`staging`](../reference/language/staging.md) says how the people are placed in relation
  to each other. Each line is a short sentence.
- [`script`](../reference/language/script.md) is the dialogue, in the order it is read. Each
  [`say`](../reference/language/script.md#say) is one balloon:
  [`by`](../reference/language/script.md#sayby) is who speaks,
  [`text`](../reference/language/script.md#saytext) is what they say, and
  [`prefer`](../reference/language/script.md#sayprefer) is where you would like the balloon.

Build it again:

```bash
scenet build hello.panel.yaml
```

```text
wrote hello.svg
hello.panel.yaml: note: camera-retreated: camera retreated to 93% of the requested 'medium_shot' framing so the cast would fit across the panel
```

## What the compiler decided

Scenet is a compiler: it translates the file you wrote into a picture. On the way, it writes down
every position it chose, as numbers, next to the names you used. This list is called **Panel Core**.
You can ask for it with `--core`. With `--debug`, you also get a picture that shows how Scenet
placed things:

```bash
scenet build hello.panel.yaml --core --debug
```

```text
wrote hello.svg
wrote hello.core.json
wrote hello.debug.svg
hello.panel.yaml: note: camera-retreated: camera retreated to 93% of the requested 'medium_shot' framing so the cast would fit across the panel
```

`hello.core.json` is a text file that you can read. `hello.debug.svg` is your panel with lines drawn
over it. They show the outline of each character, a circle around each face that no balloon may
cover, the direction each person looks, and the tail of each balloon. When a panel looks wrong, this
picture usually shows why.

Here is what Scenet decided for your panel.

**The camera stepped back.** At the size of a medium shot, two people side by side do not fit in a
panel 1000 wide. So Scenet drew both of them smaller, and you see a little more of each body. Scenet
may step back from the shot you ask for, but it never moves closer. The note in the output tells you
that this happened, and [`camera-retreated`](../reference/diagnostics.md#camera-retreated) explains
it.

**Everybody is drawn at the same scale.** Bob is taller than Alice, and he stays taller in the
picture.

**The order is a rule, and the place is a wish.** `alice left_of bob` is always respected. `at:
left_third` is what you would like. If the two disagree, Scenet keeps the order and changes the
place.

**Looking at somebody moves nobody.** `alice looking_at bob` turns Alice's eyes toward Bob. Scenet
also tries to keep balloons out of the space between them, because a balloon there would seem to
block her view.

**They stand on the same ground.** `alice ground_shared_with bob` puts their *feet* on the same
line. Their heads are not on the same line, because they are not the same height.

**Scenet broke the text into lines.** You wrote each piece of dialogue on one line. Scenet measured
the words in the font it draws them in, and chose where to break them. "I know." is short, so it
stays on one line.

**The balloons are read in the order you wrote them.** This is a rule. A balloon is never both above
and to the left of a balloon that comes before it in the script. If you swap the two `say` lines, Bob
speaks first, and the balloons are placed to be read in that order.

This table sorts these rules and wishes. When two of them disagree, Scenet gives up the one lower in
the table:

| Strength | What | Example |
|---|---|---|
| Required | Actors never overlap; a declared order holds | `alice left_of bob` |
| Required | A balloon never covers a face; reading order holds | |
| Strong | Actors stay inside the panel | |
| Weak | An actor stands at the place it asked for | `at: left_third` |
| Weakest | A balloon sits in the zone it prefers | `prefer: top_left` |

## Try it

Open each example in the playground, change something, and see what moves.

- [An umbrella for two](https://creatoan.github.io/scenet/playground/#example=umbrella-for-two)
  is a whole story on one page, with no picture file. The playground opens on it. Change what
  Alice thinks in `mine`.
- [Two characters](https://creatoan.github.io/scenet/playground/#example=two-characters)
  is the panel you just wrote. Change `shot: medium_shot` to `shot: full_shot`. The camera
  no longer needs to step back, and the note goes away.
- [A complete panel](https://creatoan.github.io/scenet/playground/#example=a-complete-panel)
  adds a part that this chapter left out, the
  [`setting`](../reference/language/setting.md): the docks, at night, in the rain. Try
  `time: day`.
- [A tour](https://creatoan.github.io/scenet/playground/#example=tour) is a
  whole page. It uses many of the things that the next chapters teach.

## Check it

`scenet check` reads your file and lists all its mistakes, without drawing anything. It is quick, so
you can run it after every change:

```bash
scenet check hello.panel.yaml
```

```text
hello.panel.yaml: ok
```

The result is `ok`, although the camera stepped back: a note tells you about a decision, and is not
a mistake. Now try a file with a mistake. Save this in the same folder:

```{scenet-example}
:file: typo.panel.yaml
:gives: unknown-pose

cast:
  alice: {reference: alice, pose: pointng}
```

```bash
scenet check typo.panel.yaml  # exits 1
```

```text
typo.panel.yaml:2:35: unknown-pose: puppet 'alice' has no pose 'pointng'; available: ['arms_crossed', 'hands_on_hips', 'pointing', 'running', 'shrugging', 'sitting', 'standing_neutral', 'thinking', 'walking', 'waving']
```

The message gives the file, the line and the column, then the name of the rule that was broken, then
what is wrong. Here the rule is [`unknown-pose`](../reference/diagnostics.md#unknown-pose). The
[list of messages](../reference/diagnostics.md) has an entry for every rule, which says why it happens
and how to fix it.

## What you learned

- The parts of a panel you met are `panel`, `camera`, `cast`, `staging` and `script`. Only the cast is
  required.
- You choose the name of each actor. `reference` says which puppet to draw.
- You say who stands to the left of whom, and who looks at whom. Scenet works out the positions.
- Some of what you write is a rule and some is a wish. When two disagree, Scenet gives up the
  weaker one.
- `scenet build` draws the picture. `--core` and `--debug` show what Scenet decided. `scenet check`
  lists the mistakes in a file.

## Where to go next

- The next chapter, [Camera and staging](camera_and_staging.md), explains the camera and
  the staging in detail.
- [The language reference](../reference/language/index.md), describes each part of a file, and
  [All keys, A to Z](../reference/language/keys.md) lists every word you can use.
- [Install Scenet](../howto/install.md), explains the other ways to install it.
- [Debug a layout](../howto/debug_a_layout.md), explains the picture that `--debug` makes.
