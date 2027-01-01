# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

While the version is below `1.0.0`, minor releases may break things. That is what being
below 1.0 means.

## [Unreleased]

Entries not yet released are in [`changelog.d/`](https://github.com/creatoan/scenet/tree/main/changelog.d), and gathered in the development site's [What's new](https://creatoan.github.io/scenet/dev/explanation/whats_new.html).

## [0.18.0] - 2027-01-01

**Scenet 0.18.0 draws your comics differently.** If you did not choose a font, the lettering is now
larger and in Comic Neue. The camera now frames characters in the pose they take. Some documents and
comic scripts that 0.17 accepted are now read differently, or refused.

Before you replace a finished page, run `scenet check --deep` on your documents and compare the new
drawings with your old ones. If you need a drawing to stay exactly as it is, keep its SVG file, or
stay on 0.17.

**What you can now do**

- **Give a character ten poses.** `walking`, `running`, `sitting`, `waving`, `shrugging` and
  `thinking` are new.
- **Say what language your comic is in, and who made it.** A screen reader then pronounces the words
  correctly, and a PDF reader shows the title.
- **Find your mistakes faster.** Error messages say what to write instead, and more of them, from
  `scenet build` too, point at the line to fix. A program can read them with `scenet check --format json`.
- **Draw your own puppets in more detail,** with hair, ears or clothes as shapes, each with its own
  colour and outline.
- **Learn it more easily.** The first pages and the guides are rewritten in plain words, and the
  gallery pictures are clearer. The playground now opens on
  [An umbrella for two](https://creatoan.github.io/scenet/playground/#example=umbrella-for-two), a
  story of four panels that Scenet draws with no picture file.

**Coming from 0.17**

**Your own puppet of a person is now refused until it has all ten poses.** Add the six new ones under
`poses:`. [Add your own character](https://creatoan.github.io/scenet/howto/add_your_own_character.html)
shows how. Animal puppets need no change. Puppets also have new size limits: for example, at most
200 parts.

**Lettering.** Balloons are bigger, so some move, and some use smaller type. A note tells you when
this happens. A few very full panels are now refused: write fewer words, or make the panel wider.
The new font still has the Greek, Cyrillic and Vietnamese letters. To keep the
old font, see
[Keep Source Sans Pro](https://creatoan.github.io/scenet/howto/letter_in_your_own_font.html#keep-source-sans-pro).

**Framing.** A character who sits, bows or lies down is drawn at another size or height. The arms of
`arms_crossed` and `hands_on_hips` are redrawn.

**Documents.** `meta:` now accepts only `title`, `rights`, `identifier`, `creators` and `date`. If
you keep your own information there, start its name with `x-`, for example `x-tool: draft`.

**Comic scripts.** More lines are now understood. For example, `NARRATION:` makes a caption, `FX:`
makes a sound effect, and `PAGE 1, PANEL 2` starts a new panel. Some scripts that used to work are
now refused, and each message names the line to fix.

**Command line.** The notes of `scenet build` are now printed on the error output (stderr).

**AI assistants (MCP).** For its longest parts, `get_spec` now returns a list of headings. Ask again
with a `heading` to read one.

**Python programs.**

| In 0.17 you wrote | Now write |
|---|---|
| a note from `CompileResult.notes` as text | `note.message` |
| `compile_notes`, `lettering_notes`, `CompileNote` | `notes`, `Diagnostic` |
| `compile_ir(..., lettering_height=...)` and other page arguments | a document with `pages:`, then `scenet.compile` |
| `PuppetSpec.crop_landmark`, `PuppetSpec.crop_line` | removed; see `PuppetSpec.landmarks` |
| `bounds.centre.x` | `bounds.x + bounds.width / 2` |
| `Box.of(...)`, `Disc.of(...)` | `Box(...)`, `Disc(...)` with numbers |
| `scenet.PLACES[...] = ...` | `places = dict(scenet.PLACES)`, then change `places` |

**If you open files other people send**

Some files could make Scenet use all of your computer's memory, or run for hours. Scenet now stops
at a limit and says which one: for fonts that are too big or damaged, and for puppet files and
picture contracts with values that are too large. Error messages no longer repeat what is inside a
file your document names. If you use Scenet on files from other people, upgrade.

### Added

- **What is wrong with a document, as data**
  ([#372](https://github.com/creatoan/scenet/issues/372)), for a program, an agent or a model
  that wants findings without reading prose or SARIF.
  - `scenet check --format json` writes a list with one flat object a finding: `rule`, `level`,
    `message`, `panel`, `path`, `file`, `line`, `column`, `end_line`, `end_column`, `allowed`
    and `suggestion`. `scenet schema --findings` writes its JSON Schema, which
    [the site serves too](https://creatoan.github.io/scenet/schemas/findings.schema.json). A
    later release may add a key: ignore one you do not know.
  - `scenet.check(source)` returns the same findings in Python, from a text or a `Path`, as
    `Diagnostic`s. A fault in the document is returned, never raised. It takes the arguments of
    `scenet.compile`, `font` and `limits` included: what passes compiles with the same ones.
  - `-` as a file name reads the document from standard input, for `scenet check` and
    `scenet build`. `--stdin-kind script` says it is a comic script. The files it names are
    read from the current directory, and `build` needs `-o`, to say where to write.
  - `scenet check --deep` also reports what the compiler decided -- a camera that retreated, a
    tail that bent -- as notes, as the MCP tool `validate` does with `deep`. Notes never fail a
    check, so no exit status changes; a SARIF report made with `--deep` can hold more results.
  - A document that `scenet check` cannot read, or that is too large, is a `file-read` finding,
    in every format, and no longer hides the findings of the other documents.
- **You can say what language your comic is in, and who made it**
  ([#453](https://github.com/creatoan/scenet/issues/453)).
  - Write `language: fr` at the top of a panel, a scene or a script. A screen reader then pronounces
    the words in French.
  - `title`, `creators`, `rights`, `identifier` and `date` under `meta:` are saved in the SVG and
    the PDF. A PDF reader shows the title instead of the file name. No date is ever taken from your
    computer's clock.
  - In Python, `Book` has `language` and `meta`, and a Core has `language` since format 2.1. A Book
    Core from 0.17 that already had one of these five keys now shows it too.
- **Panel Core is now format 2.1** (#462). It can describe a figure made of shapes: capsules, discs
  and polygons, each with a fill, a colour and a line width. It can also say that a character is an
  animal (`body_plan`), and the OpenPose export then leaves all its points empty. Only a puppet that
  draws its own shapes, fills or lines uses the new drawing, and only an animal puppet has
  `body_plan`. A 2.0 Core can still be read and is saved as 2.1. An older Scenet can read a 2.1
  Core, ignores the new parts and says so. The 2.0 schemas stay online. New Python types in
  `scenet.core`: `CoreParts`, `PartCapsule`, `PartDisc`, `PartPolygon`.
- **You can draw your own puppets in more detail** (#462). In a `*.puppet.yaml` file, a part can now
  be a closed shape at a joint, such as hair, an ear or the hem of a coat: give its `points`, and
  `smooth: true` to round it.
  - Each part can have a `fill` (from `paper` to `ink`) and a `line` (from `none` to `bold`). In a
    tinted panel, a `hue` such as `red` or `blue` colours the fill. These change the look only,
    never where things are placed.
  - A puppet can have at most 200 parts, a shape at most 200 points, and all the shapes of a puppet
    2,000 points together. **A puppet with more than 200 parts, which loaded before, is now
    refused.**
  - A Scenet older than 0.18 does not draw the new shapes.
  - **An animal puppet's Core now says it is an animal, and its OpenPose export, which used to show
    a human skeleton, is empty.**
- **The copy of Comic Neue that comes with Scenet has been completed** (#389), in regular, italic and
  bold italic. The published font lacks many letters. Ours writes 66 alphabets: 58 that use Latin
  letters, Greek, and the Cyrillic of Russian, Ukrainian, Bulgarian, Serbian, Belarusian, Macedonian
  and Montenegrin. It also has fractions, currencies, arrows, hearts and the ♪ sign. Three wrong
  characters are fixed: `ţ`, `ð` and `¾`. The added letters come from Comic Neue itself and from
  Playpen Sans, Shantell Sans and Comic Relief, all under the SIL Open Font License 1.1. The download
  is about 0.4 MB larger.
- **Two new examples in the gallery, with dressed characters** (#391).
  [An umbrella for two](https://creatoan.github.io/scenet/playground/#example=umbrella-for-two) is a
  story of four panels that Scenet draws with no picture file. It is now the first picture on the
  README and on the home page, and it stays sharp at any size.
  [Two dressed puppets](https://creatoan.github.io/scenet/playground/#example=dressed-puppets) shows
  its Alice and Bob in every pose and expression. You can copy their two puppet files to start a
  character of your own.

### Changed (breaking)

- **Changes to the Python API** ([#348](https://github.com/creatoan/scenet/issues/348)). Your
  drawings do not change.
  - `CompileResult.notes` used to be a list of sentences. It is now a list of `Diagnostic` objects.
    If you used a note as text, write `note.message`.
  - `CompileResult.compile_notes`, `CompileResult.lettering_notes` and `CompileNote` are gone. Read
    `notes` instead. Each note has a `rule` and a `message`, and also says which panel and which
    file it comes from (`panel`, `path`, `source`). So the same note in two panels now counts as two
    notes.
  - `compile_ir` now takes only `library`, `font`, `base` and `root`. The other arguments were for
    laying out pages. To lay out a page, write a document with `pages:` and call `scenet.compile`.
  - You can no longer change `scenet.PLACES`: writing to it raises `TypeError`. Make your own copy
    with `dict(scenet.PLACES)`, or describe your own place under `setting:` with `masses:`. The same
    copy trick is needed to pickle or copy `PLACES`, `RULES` or `COMPILE_NOTES`.
- **Some mistakes made through the Python API now raise a clear error.** Before, they passed without
  a word or ended in a Python error. A few calls behave differently:
  - `scenet mcp` without the `mcp` extra tells you how to install it.
  - A broken character (half of a surrogate pair) in a document raises `PanelSyntaxError` and says
    where it is.
  - `Limits` refuses a value that is not a number, such as `float("nan")`, which used to switch the
    limit off. It also refuses a count that is not a whole number, such as `1.5`.
  - `PuppetLibrary.from_directory` raises `MissingFileError` for a folder that does not exist, and
    `FileReadError` for one it cannot read. Before, you got an empty library.
  - `PuppetLibrary` keeps its own copy of what you give it, so changing your dictionary later
    changes nothing. It refuses a value that is not a `PuppetSpec`.
  - `render_strip` refuses two panels with the same name.
- **Comic scripts now read more lines as you meant them**
  ([#358](https://github.com/creatoan/scenet/issues/358)). Before, these lines were silently taken
  as description or lettered in a balloon. **Some scripts you already have will be drawn
  differently.**
  - `NARRATION: Midnight.` is a caption. `FX: BLAM` and `Sound: a bell` are sound effects. This does
    not apply if your cast has a member with that name.
  - `(whispering)` under a cue, or at the start of the speech, as in
    `MAYA: (whispering) Come closer.`, sets how the line is said. It is no longer lettered.
    `(wearily)` is left to the artist, and `(beat)`, `(pause)` or `(un temps)` is never lettered.
  - `NO COPY`, `SILENT` or `MUETTE` marks a panel that has no words on purpose.
  - When Scenet still cannot read something, a note points at the line, for example for
    `MAYA (angrily)`, `I *told* you.` or `MAYA & THEO`.
  - A few scripts that were accepted are now refused, because a line that was description is now
    read as a line of speech.
- **Comic scripts now read more headings** ([#358](https://github.com/creatoan/scenet/issues/358)).
  Before, a heading Scenet did not know was silently taken as description, and its panel was mixed
  with the one before. **Some scripts you already have will be drawn differently, and some are now
  refused.** Run `scenet check` on your scripts: each message names the line to fix.
  - `PAGE 1, PANEL 2` opens the page and the panel. `PANEL 1 (wide)` and `PANEL TWENTY ONE` are
    panel headings. `PAGES 2-3` or `PLANCHES 2-3` opens a new page, drawn as one page for now.
  - The most common errors are a panel number used twice (give the second its own number), a line
    between `PAGES 2-3` and its first `PANEL` heading (write the heading above it), a speaker who is
    not in the cast (add them to `cast:`, or write `(OP)` if they are off panel), and an `@tiers:`
    that no longer matches the number of panels.
  - A heading in lower case, such as `panel two.`, needs a blank line above it. Without one it is
    now treated as text, and a note tells you.
  - `Page turn.` and `Panel borders.` stay ordinary text. A panel or page name made of a word must
    be in capitals, as in `PAGE ALPHA`.
  - `PAGE TWO-THREE` is now page `2-3`, so its first panel is `2-3-1`. Update any command that used
    the old name. `PAGE 4-9` is one page: if you mean six pages, give each one a heading.
  - A line that only looks like a heading or a direction, such as `PANEL 2 Maya climbs.`, stays
    text, and a note names it.
  - English shot and angle names can be written in any way, such as `Close Up` or `close-up`.
- **The Python types that describe a Core have changed**
  ([#366](https://github.com/creatoan/scenet/issues/366)). Your drawings do not change.
  - `bounds` is now a `scenet.core.Box` with `x`, `y`, `width`, `height`, `right` and `bottom`. For
    the old `bounds.centre.x`, write `bounds.x + bounds.width / 2`. The other geometry methods are
    gone.
  - `Box.of`, `Box.as_bbox`, `Disc.of` and `Disc.as_circle` are gone. Build a `Box` or a `Disc` from
    its numbers.
  - `scenet.core.__all__` no longer lists the internal names `CoreModel`, `PRECISION`,
    `lettered_faces`, `point_pair`, `round_pairs` and `vector_pair`.
  - You can now write `from scenet import DocumentIR`, the type that `parse_scene_document` returns.
- **The camera frames a character in the pose they take**
  ([#388](https://github.com/creatoan/scenet/issues/388)). Before, it framed everyone as if they
  were standing: a seated person floated above the bottom of the panel, and someone bowing had empty
  space above their head.
  - A pose of your own that moves the head or the feet is now drawn at another size or height. A
    pose that moves only the arms looks as before, apart from the two cases below. The ten core
    poses also redraw two poses of the built-in characters and keep raised hands inside the frame.
  - When characters of different heights share the ground, the shorter ones are now shown at least
    to the chest, not only to the chin. A `medium_shot` of an adult and a child or a dog is a little
    wider.
  - When the camera has to step far back to fit everyone, the characters now stand at the bottom of
    the panel.
  - If both feet should touch the floor, draw them at the same height in the pose.
  - For a seated person, `medium_full_shot` and `full_shot` now give the same picture.
    [A figure in a pose](https://creatoan.github.io/scenet/reference/shot_types.html#a-figure-in-a-pose)
    explains the rules.
- **A person now has ten poses.** `alice` and `bob` can be `walking`, `running`, `sitting`,
  `waving`, `shrugging` and `thinking`, as well as `standing_neutral`, `arms_crossed`,
  `hands_on_hips` and `pointing`. This list will not change.
  - **If you wrote your own person puppet, Scenet now refuses it until it has all ten poses.** Add
    the six new ones under `poses:`, as shown in
    [Add your own character](https://creatoan.github.io/scenet/howto/add_your_own_character.html).
    If your puppet has the same joints as `alice`, you can copy her angles. An animal puppet
    (`body_plan: quadruped`) needs no change.
  - `arms_crossed` and `hands_on_hips` are redrawn so that they read at a glance. Panels that use
    them look different.
  - Raised hands and the ends of legs now stay a little inside the frame, so a few characters are
    drawn slightly smaller or higher.
  - Two characters who are both seated, walking or running are now drawn as large as two who stand.
- **`scenet build` prints its notes on stderr, and all of them.** It says every note
  `scenet check --deep` does, a balloon over the word limit among them, in the same words:
  `FILE:LINE:COLUMN: note: RULE: MESSAGE`, without the line and column where a note has no one
  place. Before, it printed `note: MESSAGE` on stdout, for the compiler's notes and a comic
  script's alone. What it says of the files it wrote, a picture
  copied beside the SVG say, is still `note: MESSAGE`, on stderr too. A script that read the
  notes from stdout reads stderr, or takes them as data from
  `scenet check --deep --format json`. Exit statuses and `--quiet` do not change.
- **The default lettering is now Comic Neue, larger, and it stays inside its balloon**
  ([#458](https://github.com/creatoan/scenet/issues/458),
  [#389](https://github.com/creatoan/scenet/issues/389),
  [#387](https://github.com/creatoan/scenet/issues/387)). Every panel with a balloon or a caption,
  where you did not choose a font, is drawn differently.
  - *Font.* Speech uses Comic Neue, captions its italic, stressed words its bold italic. Sound
    effects stay in Bangers. To keep the old font, copy the Source Sans Pro files next to your
    document and name them:
    [Keep Source Sans Pro](https://creatoan.github.io/scenet/howto/letter_in_your_own_font.html#keep-source-sans-pro)
    shows how. Greek, Cyrillic and Vietnamese still work. 24 rare characters of Source
    Sans Pro, mostly phonetic ones, are not in Comic Neue and are refused as `missing-glyph`.
  - A Panel Core made by an earlier release still uses Source Sans Pro. Only its speech balloons
    have slightly squarer corners.
  - *Size.* Speech is 3.5% of the panel's height (or of the page row), between 6 and 10 points in
    print. A `lettering.size` you wrote is used as before.
  - *Fitting.* Thought and shout balloons are now big enough for their shape, and letters no longer
    touch the edge. Since balloons are bigger, Scenet may break lines differently, pack them closer,
    or use smaller type for the whole panel (never under 4.5 points). A `crowded-lettering` note
    tells you. A size you wrote yourself is never reduced.
  - Most panels that had no room before now work. A few, mostly with shouts, are refused as
    `balloon-placement`: use fewer words, a wider panel or a smaller size.
  - *Placement.* A balloon that would hide a character, or cross another balloon's words, moves to a
    free spot near its speaker when there is one.
  - *Accents.* An accented letter typed as two characters, as macOS does in file names, is now drawn
    as one letter.
- **`meta:` takes five keys and no other** ([#453](https://github.com/creatoan/scenet/issues/453)):
  `title`, `rights`, `identifier`, `creators` (a list of `{name, role}`) and `date` (`2024`,
  `2024-05` or `2024-05-31`). Until now it took anything, so a document that keeps keys of its
  own there is now refused as `unknown-key`; start each such key with `x-`, as in
  `meta: {x-tool: draft}`, and Scenet ignores it as before. Puppet files and artwork contracts
  too.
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
- **Over MCP, `get_spec` answers a long part of the spec with its contents, not its text.**
  `language`, `gallery` and `diagnostics` no longer come in one answer: each lists its headings,
  and `heading` reads one. The language part had grown to where one more addition would have had
  `get_spec` refuse it. From Python, `scenet.spec_pack.part("language")` is still the whole text. An
  answer of the MCP tool `get_spec` that is contents begins with `**Contents only, not the text
  of`, and no other does. A `heading` that is not there is answered with the headings that hold
  the word, or mention it most, instead of every heading of the part.

### Changed

- **A value the language does not take is said in Scenet's words.** Messages such as
  `Field required`, `Input should be a valid tuple` or a list of enum values in quotes are
  gone: each now names the key, says what to write (`'size' takes a list, as in
  'size: [1000, 800]'`), and for a value from a closed set lists the set and suggests the
  nearest (`did you mean 'close_up'?`), which a finding also carries as `allowed` and
  `suggestion` in SARIF and over MCP. Rules, paths, fingerprints and exit codes do not
  change.
- **`scenet build` says the line of every fault `scenet check` can place**
  ([#372](https://github.com/creatoan/scenet/issues/372)). For a pose, an expression or a puppet
  that does not exist, a balloon with no legal place, and a font, picture, puppet or contract that
  a comic script names, it gave the message alone. It now prints what `check` prints of the same
  fault, `scenet: duel.panel.yaml:3:31: unknown-pose: ...`, and so does the editor's preview. A
  build that fails reads the document again to find the line; one that succeeds is as fast as
  before.
- **A fault inside a puppet file or an artwork contract is the same finding from
  `scenet.compile` as from `scenet check`**
  ([#372](https://github.com/creatoan/scenet/issues/372)). For a document on disk, the `findings`
  of the error now name the puppet or the contract as `source`, and the place in it as `region`.
  The error's own `loc` and `source` still say where the document names the file. Such a finding
  has an empty `path`, where `scenet.check` used to give the keys of that file: its line is still
  there, and the error `scenet.compile` raises keeps those keys as `inner`. No fingerprint changes.
- **One mistake in a value that panels share is reported once**
  ([#372](https://github.com/creatoan/scenet/issues/372)). This is about a value a panel takes from
  another panel through `over:`. Before, `scenet check` repeated it for every panel. Now it reports
  it once, on the line where you wrote the value, and names the panels it affects. If you keep a
  list of known findings, this one will appear as new.
- **An error points at the line where you wrote the wrong value**
  ([#372](https://github.com/creatoan/scenet/issues/372)). For example, if every panel uses a pose
  written once at the top of the scene, `scenet.compile` now points at `cast.a.pose`, not at the
  first panel. In a list, it points at the item, as `cast.0.pose`. A program that reads the error's
  `loc` or `findings[0].path` will see new values, and `findings[0].panel` is `None` for a value
  every panel uses.
- **A finding links to the documentation of the Scenet that wrote it**
  ([#372](https://github.com/creatoan/scenet/issues/372)). SARIF's `helpUri`, `help_uri` over MCP
  and `scenet.diagnostics.help_uri` give
  `https://creatoan.github.io/scenet/v0.18/reference/diagnostics.html#unknown-key`, and no longer
  the page of the latest release, which may have moved on. A release candidate still links that
  one.
- **The front pages say the same thing everywhere.** The README, the documentation, PyPI and the
  playground open with the same two lines, "The comic compiler. Script in, lettered pages out." and
  "Write what is in a comic panel. Scenet works out where everything goes, and draws it." The note
  that the project is AI-generated uses the same words everywhere.
- **A panel full of words compiles, or is refused, sooner**: its texts are broken into lines once
  for each type size, however many ways of setting them are tried. The slowest panels gain most,
  a hundred long captions with the same words going from 31 seconds to 1.3. No output changes.
- **Clearer pictures in the gallery** (#391). Many examples now have a setting, colours and
  poses that show what the example is about, and the strips of shots, angles and places name
  each panel in a caption. The supplied pictures are drawn again at a higher resolution, so they
  stay sharp. Their summaries say that somebody drew them outside Scenet, which adds the people or
  the lettering.
- **A message about a panel with an invalid name no longer shows that name in brackets**, as in
  `[bad name]` ([#617](https://github.com/creatoan/scenet/issues/617)). This now works the same way
  for both ways of writing a scene.
- **The playground opens on [An umbrella for two](https://creatoan.github.io/scenet/playground/#example=umbrella-for-two)** (#391),
  the page the README shows, instead of the tour. The example menu and the gallery page list
  it first, under "Your first panel".
- **Error messages no longer repeat what is inside a file your document names.** If a puppet file or
  picture contract has no such pose, expression or figure, the message tells you where to look. For
  the built-in puppets, and files you send with a document, the message still lists the names.
- **A SARIF report of many findings is written far faster.** Each file is now looked up once, and
  no longer twice for every finding in it, which asked the system about every folder above the
  file each time. The report is the same to the byte, fingerprints included.
- **A message about a panel in a comic script now names the panel**, for example `[panel 1]`
  ([#617](https://github.com/creatoan/scenet/issues/617)). This applies to text output, SARIF and
  MCP. Errors also give their position more precisely. If you keep a list of known findings, those
  in script panels will appear as new once.

### Removed

- **`PuppetSpec.crop_landmark` and `PuppetSpec.crop_line` are gone**
  ([#388](https://github.com/creatoan/scenet/issues/388)): where a shot cuts a figure now depends
  on its pose, which a puppet alone does not say. `PuppetSpec.landmarks` still holds the lines a
  puppet declares, which are those of `standing_neutral`.
- **The gallery no longer has "A tour of Scenet"** (#391). An old `#example=tour` link to the
  playground opens the first example and says that the tour is not there.

### Fixed

- **Paths and escapes that name nothing get Scenet's own errors, at their lines**
  ([#348](https://github.com/creatoan/scenet/issues/348)). A path with a NUL or with half of a
  surrogate pair was a `ValueError` or a `UnicodeEncodeError` from `compile`, `check`, every
  `load_*` function and `PuppetLibrary.from_directory`, as `base=` too; it is now a
  `FileReadError`, or a `PanelSyntaxError` where a document names a file in such a folder.
  Half of a pair written as an escape in a path a document writes is a `PanelSyntaxError` that
  names the character. A YAML document with such an escape in a value has its faults reported
  where they are written, where every one was at line 1. An escape past the last character,
  `\U00110000`, is a syntax error, where it was a Python error.
- **A fault in a font written as one file, `font: comic.ttf`, is at `lettering.font` in the error
  `scenet.compile` raises**, where `scenet check` reports it, and no longer at
  `lettering.font.regular`, a key the document does not have
  ([#372](https://github.com/creatoan/scenet/issues/372)).
- **`scenet check --deep` no longer says one fault of a paged scene twice** when it is in a `cast`
  or another collection written as a list, or in one of the document's own keys such as `meta:`
  ([#372](https://github.com/creatoan/scenet/issues/372)).
- **`scenet check` places a font of a script's `@lettering:` at the face that names it**,
  `lettering.font.regular`, and no longer at `lettering.font`
  ([#372](https://github.com/creatoan/scenet/issues/372)).
- **A very small font file can no longer use up your computer's memory.** A 456-byte file could ask
  for 31 GiB. Scenet now checks how much a font says it contains before loading it, and refuses one
  that goes over the [limits](https://creatoan.github.io/scenet/reference/language/limits.html), as
  `font-file`. A large WOFF2 font that is refused can still be used as TTF or OTF.
- **A damaged font no longer loses a letter in silence.** A font whose table of outlines stops
  short of its glyphs (`loca`, or the outlines of `CFF2`) was read, and a letter past the end took
  its room in the balloon and was drawn as nothing. It is now refused as `font-file`, at the face
  that names it, saying which table is wrong and by how much; one whose `loca` runs backwards or
  past the outlines, refused before as no font at all, now says so too.
- **A key literally called `[key]` is now reported on the line where you wrote it.**
- **A font file whose name reads as a number is named alone too**: `font: 1000`, `font: 1.50` and
  `font: true` mean what `font: {regular: 1000}` means, the file of that name. They were refused
  with "'font' takes a mapping", in `lettering` and in the published schemas.
- **`scenet check` is no longer slow on a document with a fault in many of its panels**: its time
  grew with the square of their number, in a list, a mapping or a comic script, and now grows with
  the document. What it reports does not change.
- **`scenet check` no longer reports problems that are not in your document.** With some fonts, it
  reported a missing letter from a placeholder caption of its own. It also now counts every
  character in your cast, even when one of them has a mistake.
- **A font whose character map lists more than 500,000 entries is refused**, as `font-file`,
  too large to letter with, before the map is read: a file of a few hundred bytes could make a
  long-running process hold hundreds of megabytes. No font found that letters text is near the
  bound. Apple's LastResort, which draws only placeholder boxes, is past it and now refused.
- **A long-running process no longer grows with every new character and pair of letters it
  sets**: watch mode and the MCP server keep a font between documents, and what a font
  remembers of them is now bounded. No output changes.
- **Fonts that carry both kinds of outline tables (`glyf` and `GLYF`) work again** with fontTools
  older than 4.68, which the playground uses. A font with only `GLYF` still needs fontTools 4.68 or
  later, and the message now says so.
- **A font's kerning can no longer hang a compile.** A kerning table of a few kilobytes could
  name the same pairs, classes or glyphs millions of times, and reading the font then ran for
  hours. A face whose kerning tables expand to more than 2,000,000 entries is now refused, as
  `font-file`, before they are read. The heaviest real face tried counts about 470,000.
- **A finding in a list of panels names the panel by its `id`**
  ([#370](https://github.com/creatoan/scenet/issues/370)): `[panel two]`, where `scenet check`,
  SARIF and MCP said `[panel 1]`, the panel's place in the list. An item whose `id` is missing,
  already used by another panel, or not an identifier names no panel. `Diagnostic.panel` can be
  given when a finding is built, and is no part of what two findings are compared by. Paths, lines
  and fingerprints do not change.
- **The playground's Print tab no longer shows the PDF of an earlier document** for a moment when
  you open it again.
- **A long-running process keeps less of the documents it has checked**: to say where a fault is
  written, Scenet kept what it had read of the last eight documents or files, up to about 2 GiB for
  one of 8 MiB. It now keeps two. A document is still read once however many findings it has, and no
  message changes.
- **The VS Code preview of a document that cannot be built shows what Scenet said**, with the line
  and column where it gives them, and no longer the whole command that was run, temporary file
  names and all.
- **Checking a scene drawn over a picture is several times faster** when many panels share a large
  picture contract. Three mistakes in a puppet file now get a clear message (a joint without a
  `parent`, a root joint with one, and a `head_top` that is not 0). A mistake in a puppet file or
  picture contract is reported at its own line, not at line 1.
- **Error messages use everyday words for the kind of a value**, such as `text`, `a number` or
  `a list`, and no longer Python's names, such as `str`.
- **A letter Scenet cannot draw is now found by `scenet check`.** Before, a damaged or oversized
  letter passed the check and then crashed the build. It is now reported as `font-file`, at the line
  that names the font. Two things that used to work are refused: an SVG with `--live-text` for a
  document with such a letter, and a panel whose letters are together too large for the font's
  limit.
- **`scenet schema --scene --strict` gives a panel on a page as its mapping only**: `{use: name}`,
  in a tier and in a stacked column. It still offered the bare name beside the mapping, so a model
  could answer in either form.

## [0.17.0] - 2026-12-26

**Upgrading from 0.16.0.** The language, the Python names in `scenet.__all__` and the Core format
(2.0) stay as they were. Three things can show:

- **Layouts move** where figures share a ground line: see the first entry under Fixed.
- **Some files are now refused**: a JPEG with no end marker; a PNG with image data missing or
  unreadable, or with a colour type and bit depth PNG does not define; a font with a `VARC`
  table, with glyphs past the new size limits, or with damaged class kerning; and, from
  Python, bytes in `resources` that are not the picture the Core names.
- **Some finding fingerprints change once**: of findings in files outside the folder
  `scenet check` ran in, and of those about a relation that follows a dropped one.

### Added

- **`scenet build` takes several sources, as `scenet check` does**: `scenet build a.panel.yaml b.scene.yaml -o out/` builds each in one process, in the order given, each as it would be built alone, so the fonts, their kerning and the puppet library load once; the gallery's 74 documents build in 1.4 s against 24.6 s one process at a time. With several sources `-o` names a folder, two documents that would write the same file, however its path is spelled, or one that would write over a file another reads, are refused before anything is written, a document that fails does not stop the others (the status is the highest of theirs), and each message and note names its document. One source builds as it did, byte for byte.
- **A long or full shot that cuts a figure at the feet now says so**, with a `cropped-feet` note: a
  figure that shares no ground is framed alone, so one much taller than the first of the cast ran
  off the bottom with nothing said. No layout moves.

### Changed

- **A font that draws letters from variable composites is refused.** A face with a `VARC`
  table is now the finding `font-file`, which says so; 0.16 drew it in the SVG but printed
  its composite letters blank in a PDF with live text. Use a version of the font without
  the table.
- **Print embeds only the tables a PDF reader draws with.** The live-text PDF of a face with
  other tables, such as `COLR`, `MATH` or Apple's `bsln` and `prop`, has other bytes and the
  same picture, and a face with an `SVG ` table, or with tables print could not read, such as
  Apple's Cochin and Geneva, now prints. Every other output keeps its bytes.
- **`scenet --version`, `check` and `build` start faster** (about 45, 25 and 28 ms of about 240, 240 and 290): printing, the exports for image models, the diagnostics and the schema are loaded by the command that uses them, and `scenet.render_pdf`, `scenet.render_conditioning` and `scenet.Conditioning` by the first use of the name. `scenet.__all__` and every name in it are unchanged, and no output moves.
- **A glyph's outline is drawn once per face, then looked up**: each face keeps the outlines it has drawn, for SVG and for print, by glyph, so never more than the face has glyphs however many characters its character map sends to one; every letter set used to draw its glyphs again (8,720 draws for 479 glyphs over the gallery). A build of a 600-panel book takes half the time, the gallery in one process about a quarter less. A glyph fontTools could not draw is now refused each time it is asked for, where a second request was handed whatever fontTools had read of it. No output moves.
- **Kerning reads a class row when a pair first needs it**: the first measurement of a face no longer reads every row of its class kerning (246 rows of Source Sans Regular, some 25 ms in every process that letters text and 5 MiB held), only the rows the text needs; the probe of an author's face still reads them all, and now also refuses a damaged one that puts a glyph in a class it has no row for, which passed it and then failed with Python's own `IndexError`; a font damaged that way, which compiled before when the text avoided the bad glyph, is now refused for every document naming it. No output moves.
- **A golden that frames a face wrongly now fails the test suite**: every Panel Core golden is checked to have each face's centre in its panel, and each drawn face inside the margins, or centred where it is wider than them. Ten goldens once held a wrong framing (#651). The package is unchanged and no output moves.
- **For contributors: fuzzing fails on a wrong answer, not only on a crash or a blown budget**
  (#378): a finding placed outside its document, a message longer than sixteen echo lengths, two
  findings with one fingerprint, and a PNG whose pixels or mask in the PDF differ from what
  Pillow decodes each fail the oracle. The run on every pull request also draws whole PNGs of
  every shape.

### Fixed

- **Figures sharing a ground line are all framed** (layout moves). A short figure beside a tall one no longer drops below a close shot's panel, face and all, with nothing said, and a taller one is no longer cut off at the top. The ground line now hangs from the group's first member in cast order, as the first member is the one the camera frames, where it hung from the first id alphabetically, so what an actor is called no longer decides where the ground is. The camera steps back where a shorter figure's chin would be below the panel, or, at a long or full shot, where anybody's feet would be lower than the footroom, and the `camera-retreated` note says which. Two gallery panels, `12-sequence.closer` and `31-dark-horse.3`, move down until the taller head is in.
- **A small font built to make Scenet expand its glyphs without end is refused.** A glyph of a
  few hundred bytes could name millions of parts, through composite glyphs, CFF subroutines
  or `seac` accents, and loading, drawing or printing with the font did not
  end. A glyph may now expand to 16,384 points and parts, nested 64 deep, a contour may hold
  3,000 points, and the letters a face is read with, or print embeds from it, may add up to
  8,000,000; past any of them the face is refused (`font-file`) as too large to letter with.
  Each glyph is bounded, not the number of them a document writes, and kerning tables are not
  bounded by this.
- **A JPEG cut short is refused by `check`, `build` and print.** A file that lost its end was
  accepted: Chromium paints only the part that is there, and print carried it into a PDF with
  the rest of the picture missing. A JPEG with no end marker is now a finding under
  `image-file`, at the line that names the picture. A JPEG that lacks only the marker is refused
  too: some readers draw it whole, but Chromium leaves the last rows of a baseline one unpainted
  and Pillow refuses most. Save it again. Only the marker is looked for: the picture is not
  decoded, so one damaged or missing data that still ends with the marker is accepted.
- **A PNG whose image data is not all there is refused by `check`, `build` and print.** A picture with fewer rows than its header gives, or with no image data, was accepted, and print carried it into a PDF no reader can decode. It is now a finding under `image-file`, at the line that names the picture, and so is image data zlib cannot read or a row filtered by anything PNG does not define. The data is inflated a piece at a time, counted and dropped, once for each picture, no further than 160 MiB: for the largest picture that far reaches (91 MiB of file) `check` and `build --pdf` take about 0.4 s more CPU time, for a page of A4 at 300 dpi some tens of milliseconds, and for a small picture nothing that shows. Data longer than the picture needs is still accepted, and so is a picture with all its data whose zlib check value (Adler-32) or chunk CRC is wrong.
- **A PNG of a colour type and bit depth that PNG does not define is refused by `check` and
  `build`.** Only print refused it, so `check` passed and the SVG showed the viewer's
  broken-picture sign over the whole panel. It is now a finding under `image-file`, at the line
  that names the picture, in the words print uses.
- **A picture handed to a renderer must be the one the Panel Core names.** `render` with
  `embed_images=True`, strips, pages and print took whatever bytes `resources` held under the
  picture's digest, so another file was drawn without a word. They now raise `RenderError`, as
  for a font. A linked SVG reads no picture and is unaffected.
- **Print checks the bytes of every picture, also of two whose digests begin alike.** A PDF names
  a picture by the first 16 digits of its digest, and of two panels sharing them only the last
  was checked, so the other was drawn with its picture. It takes a Core edited by hand or in
  Python.
- **Print refuses two pictures it would name alike.** A PDF names a picture by the first 16
  digits of its digest, so of two different pictures sharing them one was carried and drawn in
  both places. It is now a `RenderError`. No two files do so by chance.
- **Print takes a PNG with more data than its header needs, as browsers do.** `check` passed
  such a picture and the SVG showed it, but `build --pdf` refused it when it had alpha or was
  interlaced. Print now stops inflating at the size the header gives, so what it holds is no
  more than before.
- **Compiling in several threads no longer fails, or measures lines wrongly, while a font is first
  being read.** The threads share the parsed faces, and fontTools reads a face as it is asked: two
  threads reading at once raised `MalformedAssetError` saying a shipped face could not be drawn,
  or, with no error, measured lines wrongly for the rest of the process. What a face reads after it
  is opened is now read by one thread at a time, each face on its own; no output moves.
- **A SARIF report names each file as itself** ([#625](https://github.com/creatoan/scenet/issues/625)):
  two files of one name outside the folder `scenet check` ran in had one `uri` and one
  fingerprint, and a fault in `../puppets/pip.puppet.yaml` was reported in `pip.puppet.yaml`,
  even when the folder held its own. Such a file is now `outside/<digest>/<name>`, where the
  digest tells folders apart without naming them. Every `uri` is percent-encoded, as SARIF asks,
  so a space, a `#` or an accent in a file's name no longer breaks it; `to_sarif` without `root`
  reports paths from the working directory and never an absolute `uri`; a folder typed in another
  case on macOS is still that folder; and a file name that is not Unicode no longer ends the
  report in an error. The fingerprints of findings in files outside that folder change once;
  those of files inside it do not.
  The VS Code extension shows a finding in a file outside on the first line of the document
  checked, with the file's name and line: it was put on a file that did not exist.
- **A finding about a line of a script names the entry the author wrote.** When `scenet check`
  left out a faulty entry to go on with the rest, a later finding counted without it:
  `script entry 1` for the third, though its line and path were right. A script over the limit
  of 100 entries now says so in the same run as a fault in one of them. The rules, paths and
  regions of the other findings do not change.
- **A staging fault is at the relation the author wrote, whatever was dropped before it.** A
  panel that leaves somebody out, by `null`, by having them speak from off panel or, in a comic
  script, by not drawing them, drops the relations that name them; the relations left were then
  counted from the first, so a fault in one was said at an earlier one: its path was wrong, and
  in YAML its line, in `scenet check`, `scenet build`, SARIF and MCP. One fault in a scene's
  default staging could also be two findings. The fingerprints of those findings change, since
  they named another relation's place, and so do those of a comic script's `dropped-relation`
  notes that follow a relation about somebody the panel does not draw. An unknown key after a
  relation dropped or an entry `check` left out is now shown at the key, as anywhere else, and
  no longer at its value.
- **`scenet check` puts a comic script's `missing-glyph` finding at its own line again.** In a panel where another fault made the check leave out an earlier cue, the finding named a cue above the one with the letter, on the command line and in SARIF.
- **A finding's region no longer ends on a line the file does not have.** In a YAML document with no final newline, a finding about a block that ends the file -- an unknown verb, an item with no `id` -- ended on the line after the last; it now ends where the file does, in SARIF, in MCP and in Python. A file that ends with a newline keeps its regions.
- **No message grows with the text, the names or the panels it reports on.** A place, a pose, a cast id, a path, a staging sentence, a script's directive or any other piece of a document that a message repeats is cut at 80 characters, with its control characters written out, as an unknown key already was; a list of names stops at twenty, or at 400 characters of them, and says how many more there are; and a fault in a scene's default names the first panels that differ on it, five at most, then how many others. A number in another base with thousands of digits, `0xfff...` where a number goes, is an ordinary finding, no longer an internal error. What reading a Core refuses or notes, and what drawing or printing one does, is cut the same way. Rules, paths, regions and fingerprints do not change, nor does a message of an ordinary length.
- **A number of thousands of digits in a comic script no longer stops Scenet with an internal error.** `PANEL`, `PAGE`, `(N panels)`, `@over:` and `@tiers:` read a number of any length: a label that long is refused as any long name is (`invalid-identifier`), at its heading, and a tier of ten digits or more as `page-layout`, at its line.
- **The scene schema takes `over: null` in a panel**, which `scenet check` and `scenet build` already
  read as no `over` at all: `null` takes a key away. An editor that validates against the schema
  no longer marks it.
- **On Windows, a refusal over two outputs whose names differ only in case names both** (panels `One` and `one`): the message ends "(and ...)" with the other spelling, as it already did on Linux and macOS, where the message does not change.

### Security

- **From 0.17.0, nothing a document says makes the playground request anything from another site.** The playgrounds of earlier releases, which the site still serves under `/vX.Y/`, are as they were built. Its editor has the two schemas the playground ships and requests no other. A document whose first line names the published panel or scene schema is answered with them; one naming any other address, a release's `/vX.Y/` schema included, is told that it could not be loaded, and gets no hover or completion.
- **The playground now really ships DOMPurify 3.5.2.** 0.16.0's entry said so and was wrong: the override moved only the lock file, and the built playground still held 3.1.7, the copy `monaco-editor` vendors among its own files. The build now uses the locked package in its place. The two advisories that entry named (Dependabot alerts #21 and #22) concern an option Monaco never sets. The playground only; the package is unchanged, and the playgrounds of releases already published stay as they were built.
- **The documentation is built with docutils 0.23.2**, which fixes TeX injection through image URIs and XSS through image alt text (Dependabot alerts #26 and #27). A development dependency only; the package is unchanged.

## [0.16.0] - 2026-12-22

- **The playground's DOMPurify is 3.5.2, its override floor `^3.5.0`**, which closes the two `SAFE_FOR_TEMPLATES` bypasses (Dependabot alerts #21 and #22) that affected 3.4.17. The playground only; the package is unchanged.
- **CI pins `uv` to one release and checks the lockfile** (#400): every workflow installs `uv` 0.13.10, `pyproject.toml` asks for 0.13 or later, a lockfile that is out of date with `pyproject.toml` fails CI (`uv lock --check`), and so does a changed `revision` line in `uv.lock`, the change a different `uv` once made unnoticed. Nothing the package ships changes.
- **Instructions for coding agents now live in `AGENTS.md`**, which most agents read; `CLAUDE.md` imports it for Claude Code, and the source distribution ships both. The rules are unchanged.
- **A tutorial example sits beside its picture from 1,200 px** (#393): the document on the left, the picture it compiles to and the playground link on the right; below that they stack as before. The documentation's style sheet only; no output moves.
- **A pre-commit configuration, and a check that the sdist and the wheel are the same bytes wherever they are built** (#400): `scripts/check_reproducible.py` builds both twice, from copies of the tree in two directories made at different times, with `SOURCE_DATE_EPOCH` set from the last commit, and compares them; CI's *Package* job, `scripts/prepush.py` and the test suite run it. Nothing the package ships changes.
- **Print no longer draws two PNG kinds wrongly without saying so** (#624). An interlaced grey picture below 8 bits with a transparent colour was widened to 8 bits but masked at its own depth, so nothing was transparent; the mask is now written at the 8 bits the picture is. A palette PNG whose `PLTE` chunk is not a whole number of colours, or holds more than 256 of them, which became a broken colour space, is refused with a `RenderError` naming the picture. A transparent colour is now kept to the bits its picture's depth has, as PNG says, where a stray high bit wrote a mask PDF cannot hold.
- **Print decodes a picture it must expand a row of bytes at a time** (#627). A PNG that is interlaced, or has a palette with transparency, was decoded sample by sample in pure Python, which took about half a second for a picture of a million pixels and several seconds for one of nine million, however small its file. It is now decoded a row at a time as bytes, and writes the same bytes as before: seconds become a fraction of a second for a flat picture (rows with no filter, or filtered by Up), and a photograph, whose rows are filtered by Average or Paeth, is decoded two to three times faster.
- **A picture print has to inflate is refused past a size, and one with alpha is no longer decoded** (#627). A PNG whose header says its image data inflates to more than 160 MiB is refused with a `RenderError` before anything is inflated, and so is one that print decodes itself (an interlaced one, or a palette with transparency) whose decoded colour and alpha would pass 16 MiB: a palette picture of one bit a pixel with transparency decodes to four bytes a pixel, so it reaches that with image data a thirty-second as large. The message names how to save it instead; a few kilobytes of zeros could stand for either. A PNG with an alpha channel that is not interlaced is no longer decoded at all: its filtered rows are cut into a colour stream and an alpha stream that the PDF reads with the same predictors. **The PDF bytes for such a picture change** (the colour and the mask are now `FlateDecode` streams of stored blocks, as large as the raw samples were), though what it draws does not. In a picture print inflates (one with alpha, an interlaced one, a palette with transparency), a row whose filter byte is not 0 to 4, which print read as no filter, is refused, as PNG says; a picture passed through as it is stays for its reader to judge. A PNG with more than one `IHDR` chunk, or one that is not first, which PNG does not allow, is refused by the loader and by print alike: the loader read the size from the first and print drew at the last, so a picture could be checked at one size and printed at another. A picture one pixel wide and thirty million high is cut in four steps, not one for each row.
- **A picture print decodes row by row is weighed by its rows too, and the advice no longer sends a picture to a size that is refused** (#627). An interlaced grey picture one pixel wide and 16 million rows high decoded to exactly 16 MiB and so was accepted, yet took some eight seconds, a row being a step of Python; each row of a picture print decodes now counts as six bytes against the 16 MiB (measured at the ceiling, from 0.7 to 2.0 s, the slowest being one pixel wide with RGBA at 16 bits and Paeth rows), and one past it is refused with a `RenderError` that says the rows. A palette with transparency whose RGBA picture would itself pass 160 MiB is told to save at fewer pixels, not as RGBA. The loader reads a PNG's chunks once, not twice. No output moves.
- **`Diagnostic` can carry `allowed` and `suggestion`** (#368): the values that would have been taken where a fault is, and the one nearest what was written. SARIF says them under a result's `properties`, and MCP in a finding, only when set; nothing sets them yet, so no output moves.
- **An unknown key is said in Scenet's own words, with the keys the mapping takes and the nearest, and is pointed at where it is written** (#368): `pos: pointing` on a cast member says `unknown key 'pos'; did you mean 'pose'?` instead of "Extra inputs are not permitted", and `x`, `y`, `position`, `width` or `height` on a cast member or a script entry says Scenet takes no coordinates and to use `at:` or `prefer:`, a `width` or `height` under `panel:` or `page:` says to write `size: [width, height]`. `scenet check`, `scenet build`, a comic script's front matter and MCP say the same, and an unknown key's line and column are now those of the key, not of its value. A finding's `allowed` and `suggestion` are set for it, in SARIF's `properties` and in MCP's findings, each cut to 80 characters. Fingerprints do not change.
- **A message that repeats your text writes control characters out** (#368): in every message that repeats a piece of your document -- an unknown key, a line of a YAML syntax error -- a tab shows as `\t`, a line break as `\n`, and a character that reorders how a line reads (U+202E and the other bidirectional controls) as its `\u` escape, so what you wrote can no longer forge another finding's line or hide in a terminal. The cut at 80 characters never falls inside an escape.

**Upgrading from 0.15.0: the Python API has one way in** (#437). Eight compile functions with
three return types are replaced by two. Where you compiled a whole document -- a scene, a comic
script, a file of any kind -- call `scenet.compile(...)`, which returns a `Book` (its `.panels`
are what `compile_scene` and `compile_document` returned). Where you compiled one panel, call
`scenet.compile_panel(...)`, which returns its `CompileResult` as before. Both take a `str` as
the document's text and a `pathlib.Path` as its file, and guess the syntax from the file's
name; for text from a file, pass `path=` where you passed `source=`, and for a comic script
written as text, pass `syntax="script"`. Call `compile` qualified, `scenet.compile`, as you
would `re.compile`. A result's `camera`, `placements` and `posed` are now under `result.trace`,
which is unstable; and the public dataclasses take keywords only, so write
`CompileNote(rule=..., message=...)`. Fonts and pictures travel as one mapping: a result's
`fonts` and `images` are now its `resources`, the bytes of every file its Core names, by digest;
every renderer takes them back as `resources=` in place of `fonts=`, `embed=` and `images=`, and
`embed=result.images` becomes `embed_images=True`. A font given in Python is a `Font`, read with
`Font.from_bytes(data)` and passed as `font=` to the compile, where `metrics=FontMetrics(path)`
was passed to the compile and to the renderer; the renderer now finds it in `resources`. The page
renderers take the whole document as one Book Core (#436): `render_pages(book.pages, cores)`
becomes `render_pages(book.core)`, `render_pdf(book.pages, cores)` becomes
`render_pdf(book.core)`, and `render_page(book.pages[i], cores)` becomes
`render_page(book.core, i)`, the page counted from 0; the other arguments are unchanged. Cores
you changed yourself go in a `BookCore(panels=(BookPanel(id=..., core=...), ...), pages=...)`,
which refuses two panels of one id.
Nothing about documents or Core changes, and the same calls draw the same bytes.

### Added

- **Puppets that are not people seen from the front** (#462). A puppet file may say
  `body_plan: quadruped`: it then declares the landmarks `head_top`, `eyes`, `chin` and `feet`,
  and others if it likes, and the core poses `standing_neutral`, `sitting`, `lying` and
  `running`. A shot that names a landmark a puppet leaves out crops at the next one it declares
  below, so it shows more, never less, and takes the headroom and footroom of the tightest shot
  that crops where it lands: a `medium_shot` of a dog cropped at its feet is framed as a
  `full_shot`, which keeps its paws in the panel. A quadruped's face is kept inside the panel at a
  close shot. A face may say `view: profile`: it may then declare one eye and one brow, and a brow's
  inner end turns the way the figure faces. A puppet file with neither key means what it meant.
  `scenet schema --puppet` states each plan's landmarks and poses, and the pair rule for a front
  face.
- **`scenet.compile` and `scenet.compile_panel`** (#437): `scenet.compile(source, *, syntax=,
  path=, base=, root=, library=, font=, limits=, dependencies=)` compiles any document,
  written in any syntax, from text or from a file, and returns a `Book`; `compile_panel` takes the
  same arguments for a document of one panel, returns its `CompileResult`, and refuses a scene or
  a script with a `document-kind` error that says to call `compile`. `path=` takes a `str` or
  any path-like, and so does the source when it is a file: only a `str` source is text. The syntax is guessed from the
  file's suffix in any case (`.yaml`, `.yml`, `.json`, `.script`); text with no path is YAML;
  any other suffix is a `SourceError`. A file name passed as a `str` is refused with a note saying
  to pass a `Path`. `limits=` holds one call to a `Limits` tighter than the language's, and a
  value past it is a `limit` error at its place (in a comic script, at its start, as
  `scenet check` places it); `dependencies=` is filled for text and files alike.
- **A Book Core: a whole document's panels and pages in one Core document** (#436). A third
  kind of Core under format 2.0, beside the Panel Core and the Page Core, whose format does not
  move: `format: "scenet.book"`, the panels in reading order, each a whole Panel Core under its
  id, and the Page Cores, each written exactly as its own file is. `Book.core` builds one from
  `Book.panels` and `Book.pages`; `BookCore.from_json` reads one back and refuses, saying where,
  a frame or an inset naming a panel the book does not hold, an id held twice, a document in it
  that is not of the book's version, and an extension any of them requires that this Scenet does
  not implement. A panel's id may be ids joined by `/` (#432). `BookCore.digests()` lists every
  file the book names, `BookCore.cores()` each panel's Core by its id, and
  `scenet.schema.book_core_schema()` is its schema.
- **`Diagnostic`, `Region`, `Position` and `Limits` are public** (#437): `Book.notes` and
  `ScenetError.findings` hold `Diagnostic`s, each placed by a `Region` from one `Position` (a
  line and a column) to another, and `Limits` is what `limits=` takes. Import them from
  `scenet`.

### Changed (breaking)

- **`get_spec`'s `section` value `preamble` is now `core`, and the part is an agent core: one
  document under 6,000 tokens that is enough to write a first valid panel** (#374). A client
  sending `preamble` is refused; send `core`, or nothing, which returns it. It holds the loop,
  the finding format, every enumeration and every key of the schemas, one panel, one scene, one
  comic script, the shipped puppets and a table of what cannot be drawn. It is generated from
  the schemas, the puppet library and the finding model, so it cannot name a value the compiler
  refuses or leave one out; a test fails when it passes its budget (UTF-8 bytes over three),
  omits a value or key of the schemas, or holds an example that does not compile. It is also the
  skill's `references/core.md` and the documentation page Agent core. The first link of
  `llms.txt` is `scenet-core.md`, and `llms.txt` now describes the spec pack as a reference to
  search rather than to read. What it says of `scenet check` is corrected: a finding in text is
  `FILE:LINE:COLUMN: RULE: MESSAGE`, with `note:` before the rule for a note and the rule's id
  bare, and one run does not promise every fault, since a later stage runs only once the earlier
  ones pass. A heading looked up with no section is searched in the core last.
- **`render_page`, `render_pages` and `render_pdf` take a Book Core** (#436), in place of the
  pages and a mapping of panel Cores: `render_pages(book.core)`, `render_pdf(book.core)` and
  `render_page(book.core, index)`, the page counted from 0, with the same keyword arguments. An
  index with no page is a `RenderError` that says how many pages there are. The bytes drawn do
  not change. Pages are counted from 0 by these renderers, and from 1 in file names and by the
  MCP tools, so `render_page(book, 0)` draws `stem.page-1.svg`. `BookCore(...)` built in Python
  refuses two panels of one id, as reading one back does. `scenet build --core` writes that Book
  Core for a document with pages or of more than one panel, as `stem.book.core.json` beside each
  panel's and page's Core, so a book read back draws exactly what the build drew; a panel named
  `book` clashes with it and is refused, as any clash is. Every such build so writes one more
  `*.core.json`, and a tool that reads each `*.core.json` in a folder as one panel or one page
  will meet it: skip `*.book.core.json`, or read it with `BookCore.from_json`. `scenet schema
  --book-core` writes its schema, which the editor ships and the site serves at the address a
  book names.
- **`CompileResult.camera`, `.placements` and `.posed` are under `CompileResult.trace`** (#437):
  `result.trace.camera`, `result.trace.placements`, `result.trace.posed`. What they hold is the
  solver's own working, documented unstable: any release may change it. Read the Core instead
  where you can.
- **`CompileNote.rule` is a `str`** (#437), one of the names the diagnostics reference lists
  under compile notes; it was a closed `Literal`, which a new note would have broken.
- **One opaque `Font`, and one `resources` mapping every renderer takes** (#437). A font given
  in Python is a `Font`: `Font.from_bytes(data)` reads a TrueType or OpenType file, says its
  `family`, `style` and `sha256`, and refuses bytes that are no font with a `MalformedAssetError`
  of rule `font-file`. Pass it as `font=` to `scenet.compile`, `compile_panel` or `compile_ir`
  where you passed `metrics=FontMetrics(path)`: `FontMetrics` is no longer public, and measuring
  a string (`FontMetrics.measure`, which the Python tutorial showed) is no longer public
  anywhere, with nothing in its place. `CompileResult.fonts` and `.images`, and `Book.fonts` and
  `.images`, are replaced by `CompileResult.resources` and `Book.resources`: each file's bytes,
  by the digest its Core names it by -- the fonts it was lettered in (other than the shipped
  faces), the one given as `font=` included, and the pictures it was drawn over. `render`,
  `render_page`, `render_pages`, `render_strip` and `render_pdf` take that mapping as
  `resources=`, in place of `fonts=`, `metrics=`, and `embed=` or `images=`. To write a picture
  into an SVG, where you passed `embed=book.images`, pass `embed_images=True`; print always
  carries its pictures. A font or a picture missing from `resources=`, or another file's bytes
  under its digest, is a `RenderError` (`render-input`) that names `resources=`, and the order
  of the mapping changes nothing.
- **The public dataclasses take keywords only** (#437): `Book`, `CompileNote`, `CompileResult`,
  `Conditioning`, `Diagnostic`, `Font` and `Limits`. `CompileNote("camera-retreated", "...")` is a
  `TypeError`; write `CompileNote(rule="camera-retreated", message="...")`.

### Changed

- **A lone figure that a shot frames whole is fitted across the panel** (#462): at `full_shot`
  or `long_shot`, a figure wider than the panel -- a person pointing in a narrow panel, say --
  now makes the camera retreat until it fits, with the note that it retreated, where it used to
  run off both sides. A shot that crops a figure above its feet still lets it bleed, as a close-up
  should. No gallery panel moves.
- **A finding's SARIF fingerprint no longer hashes its message** (#366): it is made of the rule,
  the path and the file, under the new key `scenetDiagnostic/v2`, so rewording a message keeps
  its code-scanning alert. Every existing alert is raised again once, under the new key. A fault
  in a comic script's panel now has a path that names its panel, as other findings in a panel do,
  so a line added above it no longer moves its fingerprint.
- **`scenet check` reports every fault of a YAML panel in one run** (#369): a fault in one stage
  no longer hides the faults of the stages after it. A bad staging sentence or script entry, a
  field of the wrong type, a puppet, pose or place that does not exist and a letter the face does
  not draw are each reported where they are written, and a fault in a later entry of a list keeps
  its own index. Each fault is reported once, and nothing is said about what removing it would
  change. A document that names a picture which is not there now hears about it beside its other
  faults.
- **`scenet check` reports every unknown actor, ordering cycle and off-panel speaker of a YAML
  panel, beside its other faults** (#369, #349): a field of the wrong type no longer hides them,
  and the first unknown actor no longer hides the next. A staging relation naming two actors
  nobody casts is one finding naming both. A member reported for a fault of its own is still
  somebody: a line it speaks is not also an unknown actor's. The library still refuses the first,
  with the message it gave before.
- **`scenet check` reports every fault of a comic script's panels in one run** (#369, #368): a
  panel that does not validate no longer hides its own other faults, the next panel's, or the
  names left in it -- a puppet, pose or figure that does not exist. Each fault is said as `build`
  says one, at its line, and a fault in the front matter is said once, however many panels
  inherit it. `speaker:` written for `by:` is one finding naming both. What stops a script being
  read at all, a bad heading or `@shot:`, still stops the check; `build` still refuses the first
  fault it meets, and its error is one of the findings, word for word.
- **Pictures in the documentation are larger, open at full size and keep their colours** (#393): a click opens any picture at its own size; wide strips keep a readable height and scroll sideways; pages are shown at the column's width, and so is the home page's picture; in dark mode a picture sits on white paper with a thin border instead of being dimmed; masks and depth maps say they are exact exports; the article column is wider; and on a narrow screen the version switcher moves into the menu, clear of the search button.
- **The documentation's Gallery is a grid of thumbnails** (#394): each chapter shows its examples side by side, and an example opens on a page of its own with the whole picture, its source and the link that opens it in the playground. The page's sidebar is gone and its introduction is two sentences for authors.
- **Gallery examples have stable ids.** `#example=` links in the playground, and the drafts it
  saves, name an example by an id such as `#example=two-characters` rather than by its file or its
  place in the gallery, so the gallery can be reordered without breaking a link or a saved draft.
  Links and drafts made before still open. The letterer's script example now writes its
  off-panel lines on one line, as the language now allows (#265, #408).
- **The pages you build are yours, said in plain words, and the wheel names every licence it ships.**
  A new page, "Who owns what you build", says they are yours to sell or print with no credit owed
  and lists each licence the package carries. The wheel metadata names the licence of each bundled
  font and the colour profile, and a test checks each font and profile in the wheel has its licence
  inside too (#454).
- **The identifier table says it is under the Unicode License as well as 0BSD, and the notice travels
  with the wheel.** `identifier_tables.py` is read from Unicode's data, so it now carries
  `SPDX-License-Identifier: 0BSD AND Unicode-3.0` and the Unicode copyright and permission notice
  is in `THIRD_PARTY_NOTICES.md`, which the wheel ships as a licence file (#454).
- **A finding names its panel beside its message, and `build` says a broken file as `check` does.**
  `scenet check` prints `rule: [panel three] message` and SARIF gives the panel as a logical
  location, so fingerprints do not move; `scenet build` reports a broken puppet or contract file,
  and a panel that sets a place and masses (`conflicting-setting`), as `check` does (#441, #370).
- **Finding where a line may break no longer takes seconds on a long text.**
  `candidate_measures` measured every run of words glyph by glyph, which is cubic in the words:
  120 words took 1 s and 400 words 20 s. It now carries each run on from the one before it,
  quadratic by nature since there is a run for every pair of words: 5 ms and 32 ms.
  `wrap_styled` and `wrap_to_width` now wrap in time linear in the text, where they measured
  each line again for every word tried on it. The lines and widths they give are the same, to
  the bit. A benchmark test counts the work `scenet build` and `check --deep` do on a 400-word
  balloon, a 4,000-word one and a nine-panel script (#371).
- **A YAML syntax error now says what to write** (#368): a `:` inside unquoted text (`text: Wait: what?`) says to quote the value and shows the line quoted, a bracket or quote never closed says where it was opened, and a stray character or a misplaced line says so, instead of PyYAML's text with its `<unicode string>` and stack-style dump.
- **YAML syntax errors no longer give the wrong advice for text that holds ` #`, a comma-and-colon (`title: Staging, spelled: out`) or a line that starts with a quote, and no message repeats more than a short piece of your document** (#368): a key, tag or anchor of any length is cut in the message, and a cut never splits an accent or an emoji. A puppet file's syntax error is worded the same way as a panel's, and a JSON syntax error no longer prints a dump of the line with a caret. A file saved with Windows or old-Mac line ends gets the same advice, pointing at the same place, as one with Unix line ends.

### Removed

- **The eight compile functions `scenet.compile` and `scenet.compile_panel` replace** (#437):
  - `compile_source(text, source=...)`: use `scenet.compile_panel(text, path=...)`.
  - `compile_file(path)`: use `scenet.compile_panel(path)`.
  - `compile_scene(text, source=...)`: use `scenet.compile(text, path=...).panels`.
  - `compile_scene_file(path)`: use `scenet.compile(path).panels`.
  - `compile_document(path)`: use `scenet.compile(path).panels`.
  - `compile_book(text, source=...)`: use `scenet.compile(text, path=...)`.
  - `compile_book_file(path, dependencies=...)`: use `scenet.compile(path, dependencies=...)`.
  - `compile_script(text, source=...)`: use `scenet.compile(text, syntax="script", path=...)`, or
    `scenet.compile(Path("story.script"))` for a file.

  `compile_ir`, for a panel built in Python, stays.

### Fixed

- **A close shot keeps the face in the panel** (#651). A lone figure wider than its panel, such
  as Alice pointing at a close-up, was placed by its whole silhouette, so the outstretched arm
  dragged the face off the frame: in the shot ladder it was past the left edge from
  `medium_close_up` down. The face as drawn is now held inside the panel, for every body plan,
  and centred where it is wider than the panel; the arm runs off the edge instead. A figure
  that fits its panel is placed as before. In the gallery, `02-shot-ladder` from `medium_shot`
  to `extreme_close_up`, `66-french-shots-in-full` panels 5 to 8, and the answer panel of
  `74-a-panel-with-nobody-in-it` move.
- **A JSON syntax error is placed by one rule for line ends** (#368). A line ends at LF, CRLF or
  CR, as an editor counts it; a raw NEL, LS or PS inside a string is a character. A file with CR
  line ends no longer reads as one line, and an error at the end of a document never points past
  its last line.
- **A fault in a default is one code-scanning alert, whatever the panels say** (#366). A fault in
  what every panel inherits -- a scene's top-level `cast` or `staging`, a comic script's front
  matter, a picture's contract -- is found once per panel and was reported once, at the default,
  but only when the panels' messages were equal: an actor one panel does not cast, a reference
  another changes, a pose neither puppet has, a figure played twice, gave two findings with one
  path and one fingerprint. It is now one finding at the default's own path, which says each
  distinct message with its panel, `in panel p1: ...; in panel p2: ...` (a message every panel
  agrees on is unchanged), so its fingerprint never depends on what the panels hold. A fault in
  a picture's contract is also one finding when a default relation is faulty: it was read back
  at each panel's own path, as many alerts as panels; and a fault in a puppet file that a default
  cast member reads is no longer dropped when a reduction runs (it gave no finding at all), but
  reported once. A property test draws scenes and scripts
  with such defaults, files they name, pages, loose cues and dropped relations, and asks that no
  two findings of a document share a fingerprint.
- **A damaged PNG or JPEG is refused in print, not an internal error** (#615). A PNG whose `tRNS`
  chunk is an odd size, or whose header chunk is under 13 bytes, and a JPEG whose frame header is
  cut short each made `render_pdf` fail inside `struct` or an index; they now raise a
  `RenderError` naming the picture. A `tRNS` chunk of the wrong even size, taken silently until now,
  is refused too, and so is a header of more pixels than print can read, for a library caller who hands `render_pdf` its own `resources=`. A palette PNG print decodes (interlaced, or with transparency) takes the last
  palette entry for a pixel past the palette, as PDF readers do for one it passes through.
- **Two relations a comic-script panel drops are two code-scanning alerts** (#366). A relation the
  panel's `@cast:` leaves out was noted at its place in the staging as inherited, but one dropped
  because its speaker is heard from off panel was numbered in what was left, so with
  `CAROL left_of BOB, ALICE left_of BOB` both notes had the path `("1", "staging", 0)` and one
  fingerprint. Each is now noted at its own entry in the staging as inherited, counted after relations
  about cast members the panel does not draw were removed.
- **Two relations dropped with one actor are two code-scanning alerts** (#366). A scene's
  `dropped-relation` note had the path `(..., "cast", ACTOR)`, so two relations naming one
  left-out actor shared a path and a fingerprint. Its path is now `(..., "staging", k)`, the
  relation's place in the panel's `staging`, and its region is that relation's. Where the `null` and the relation are both defaults, the note is no longer one for the
  document but one per panel that drops it, on the same line and told apart by their `[panel p]`.
- **Two notes of one rule in a comic script are two code-scanning alerts** (#366). A note on a
  speaker's cue written outside any panel had the path `("outside", NAME)`, and a page's
  `panel-count` note `("page", LABEL)`, so two cues of one name, or two pages of one label --
  `PAGE ONE` and `PAGE 1` among them -- shared one fingerprint. A page's path is now
  `("page", LABEL, k)`, k counting the pages of that label before it, and a loose cue's is its
  page's, if any, then `("outside", NAME, k)`, k counting that name's cues there before it. A
  page or a cue of the same label or name added earlier shifts those after it.
- **A character the face has no glyph for is an error, where it was dropped in silence** (#457).
  A kanji or an emoji in a balloon was measured as a blank and drawn as nothing, and `check`
  said "ok". Now every balloon, caption and sound effect is read in the face that letters each
  of its characters -- the quotation marks Scenet adds to a spoken caption included -- and a
  character with no glyph is one `missing-glyph` error at the text, naming it, its code point and
  the face; `check` reports it and `build` refuses the document before anything is solved, with
  `--live-text` or without. A document that built under 0.15 may now be refused: it was missing
  letters. A space a face lacks is not missing, and is now set as wide as its word space rather
  than its `.notdef`; a zero-width joiner, a variation selector or another default-ignorable
  character it lacks is not missing either, and now takes no room, as it draws nothing.
- **`scenet check` no longer stops at one fault in a scene and misses the one `scenet build`
  stops on** (#369). When `panels:` was `null` or a single value rather than panels, held
  more panels than the limit, held a panel that is not a mapping, or had an `over:` that does
  not resolve, `check` reported that fault alone: it never looked at `pages:`, nor at a bad panel
  name, a panel's own `direction:` or a `description:` beside `panels:`, which `build` refuses
  first. And a document with `pages:` but no `panels:` got the page-layout finding without its
  panel being checked. `check` now reports all of them in the same run.
- **The MCP server's `validate` with `deep`, and a failed `render` or `compile`, report what
  `scenet check --deep` reports** (#369, #383). For a document with a fault the cheap check
  finds, a fault in `pages:` say, they gave that fault alone, while `check --deep` also compiled
  each panel that passed its own checks and reported a balloon that cannot be placed in it. They
  now compile those panels too, so one call gives every finding the command line gives. A server
  built with tighter limits still compiles nothing for a document it refuses.

- **A scene's error names its panel when it is in a collection written as a list**, such as `cast: [...]` or `panels: [...]`: it was reported without one.
- **`scenet build` says a fault in a YAML or JSON document as `scenet check` says it** (#369,
  #383): `file:line:column: rule: message`, with `[panel one]` for a panel of a scene, where it
  said `invalid panel:` and a path, with no line and no rule. A fault in a default beside
  `panels:` is placed where the default is written, as `check` places it, and its error's `loc`
  is that place (it was the first panel that inherits it); and an error in a scene's panel now
  carries every fault validation found in it as `findings`, not one summary.

## [0.15.0] - 2026-12-07

A small release of clearer errors. Nothing here breaks a document that built before.

### Changed

- **`scenet build` says where it failed.** A fault in the document itself that has a line is
  reported as `file:line:column: rule: message`, the way `scenet check` does (#441).
- **A server refused for its options has a rule.** Starting the server on HTTP with `--root` or
  `--output` is refused under its own rule, `server-options` (new in 0.15) (#441).
- **`conflicting-setting` points at the panel.** When a scene's `place` meets masses written in a
  panel, the finding is now reported at that panel's own `masses`, once for each panel that writes
  them (it was one finding at the scene's `place`), and it says to write the inherited key as
  `null` to clear it (#370).
- **For contributors:** an on-demand macOS run of the test suite (`macos.yml`, Apple Silicon or
  Intel) and an on-demand Windows ARM64 run, neither a required check; the agents' guard hook is tested under Git Bash on
  Windows, and `done_check.py` judges each check by its latest run. Dependencies are bumped
  (`ty` 1.0.0, `pip-licenses` 6.0.0, `mutmut` 3.10.0, `cryptography` 51.0.0, GitHub Actions and
  the editor and playground toolchains).

## [0.14.0] - 2026-12-04

**Upgrading from 0.13.0.** This release makes the language and the formats strict, so that 1.0 can
freeze them; most of it breaks something. Run `scenet check` on your documents first: every
construct that changed is named where it is written, with what to write instead. In short:

- Every document is read as [Scenet YAML](https://creatoan.github.io/scenet/reference/language/yaml_profile.html)
  (#352), a strict profile with JSON's data model: no tags, anchors or merge keys, and `yes`,
  `~` or `0x400` are text, not a boolean, a null or a number.
- Files a document names (fonts, puppets, pictures) must lie inside its root. A project that keeps
  them above its documents adds an empty `scenet.toml` at its top, or passes `--root`.
- `scenet build -o out` writes into a folder `out`, and `-o out.pdf` is a usage error.
- `shot: wide`, `medium_full`, `cowboy` and an inset's `size` are renamed (`long_shot`,
  `medium_full_shot`, `cowboy_shot`, `scale`).
- Panel Core is format 2: tools that read Core JSON should read `format_version` `"2.0"`; format 1
  still reads, and is upgraded.
- MCP tools return different shapes (a summary from `compile`, findings for every failure), and
  `scenet mcp --host` beyond this machine needs `--allow-remote`.
- Python: `SceneDocument` is gone (frontends return `scenet.ir.DocumentIR`), and an actor's
  `capsules`, `blobs`, `face_marks` and `emanata` are under `actor.drawing`.
- In editor schema directives, replace `azias.github.io` with `creatoan.github.io`.

The headings below list each change; **Changed (breaking)** and **Removed** say what to write
instead.

**Highlights.**

- **For comic authors:** JSON is a second way to write any document, `panels` and `cast` may be
  lists, a panel may have no cast, and a script panel draws only who is in it.
- **For comic authors:** the language is stricter and says so precisely: one grammar for names,
  limits on sizes, a language version, and extension keys with an `x-` prefix.
- **For comic authors:** long captions and balloons are lettered in a fraction of a second, and
  rain and snow now fall behind the lettering in SVG and PDF.
- **For SDK users:** Panel Core is format 2: a JSON Schema, every face named by digest (the fonts
  ship in the wheel), lettering placed in the Core, and `extras` and `extensions` on every object.
- **For SDK users:** every error carries its rule, location, file and panel, and every frontend
  returns one `DocumentIR`.
- **For MCP users:** results are sized for a model, every failure is a list of findings, every
  call is bounded in time, and a local server can read pictures from a folder and write the comic
  to another with `--root` and `--output`.
- **For everyone:** the same input draws the same bytes across platforms, dependency ranges are
  tested at both ends, and `scripts/prepush.py` replays CI before you push.

### Added

- **Every error says which rule it broke, where, in which file and which panel** (#441): every `ScenetError` carries `rule`, `loc`, `source`, `panel` and `findings` (the `Diagnostic`s `scenet check` reports), all set when it is built; an unknown pose, puppet or expression, and a balloon or sound effect with no room, now name the key or the script entry at fault; `RuleViolationError` is a `ScenetError`; errors about a call have rules too (`file-read`, `core-document`, `render-input`, `host-limits`); and `scenet check --deep` points an error in one panel of a scene at that panel rather than at `pages`.

- **One command replays CI before a push**: `uv run python scripts/prepush.py`, with `--fast`
  for the quick gates and the changed tests, and `--full` for the four mutation shards too. It
  runs the workflows' own commands in parallel and ends with a table of each step's result,
  time and memory. It adds what CI only showed after a push: tests that break in mutmut's
  tree, tests that leave a thread or a process running, and code that breaks only on Windows.
  `--windows` asks the required *Tests on Windows* of a branch with no pull request, through
  a new workflow run by hand, `windows.yml`. `CONTRIBUTING.md` says how, under "Before you push".

- **`extras` and `extensions` on every Core object** (#433): `extras` holds anything a tool
  wants to keep, `extensions` holds data under a renderer's reverse-DNS name, and both are read
  back and written as they were. A document may list `extensions_required`; a reader that does
  not implement one refuses the document, naming it. `docs/reference/panel_core.md` now states the
  format normatively: units (`0.1mm`), y down, origin top left, angles in degrees clockwise,
  polygon winding and rounding.

- **A schema for a Panel Core and a Page Core** (#365): `scenet schema --core` and
  `scenet schema --page-core` write them, `core.schema.json` and `page-core.schema.json` ship
  with the editor and are published on the site beside the others, and every Core the gallery
  compiles to validates against them. Each published schema now names the address it is served
  at as its `$id`, `/dev/` or `/vX.Y/`, so a tool that resolves one reaches the file it read.

- **A local MCP server can read pictures from a folder and write the comic to another, without
  bytes through the model** (#444). `scenet mcp --root DIR` reads the files a document names
  from a folder, through a new `folder` argument, under the containment of every other entry
  point; `scenet mcp --output DIR` lists a sixth tool, `build`, that writes the SVG, the print PDF
  and the exports there, byte for byte what `scenet build` writes, and returns each file's path,
  `file://` URI, media type, size and SHA-256, never its contents. `build` never replaces a file
  with other contents (`output-exists`), and a second identical call changes nothing. Both
  options are for stdio: each needs an existing folder, and `--transport streamable-http`
  refuses both. Without them the server is what it was.

- **A security model page** (#381), "Security model" under About: what is worth protecting,
  who the attacker is on the command line, through the API, over MCP and in a shared playground
  link, what Scenet guarantees, each guarantee beside the test that holds it, and what the host
  must add. `SECURITY.md` links it, and says that Scenet makes no commitment about
  security: no time to answer a report in, no fix, and no supported version, so its table of
  supported versions is gone, and so is the release step that kept it current.

- **Fuzzing** (#378): one oracle, `tests/fuzzing.py`, says that for any bytes every entry
  point -- a panel or scene, a comic script, a puppet file, an artwork contract, a Panel Core,
  a PNG or JPEG picture and a font -- answers with findings or a `ScenetError`, within a time
  and a memory budget, with no traceback. A short Hypothesis run checks it on every pull
  request, Atheris every week with its corpus kept between runs, and every input either found
  is replayed by the ordinary suite. `docs/maintainer/testing.md` says how to reproduce one.

- **`scenet mcp` bounds every tool call** (#380): each runs in a worker process, stopped once it
  has run for `--timeout` seconds (60 by default) or its client cancels it, so a 400-word
  balloon no longer occupies the server for minutes after its client gave up. A failed compile
  is explained within the same time, by the cheap check first. Over HTTP, a request body over
  16 MiB is refused with 413, an `Origin` other than the server's own at its own port with 403
  (`--allow-origin` adds one), and no session is kept. `--allow-remote` is needed to listen
  beyond this machine; `SECURITY.md` says what an operator must add in front of it.
  `scenet.mcp.build_server(timeout=...)` bounds the calls of a server a host runs itself, and
  returns a `scenet.mcp.Server`, whose `close()` stops its workers.

- **`scenet schema --strict`** (#375), with `--scene` for a scene: the language in the subset of
  JSON Schema that OpenAI's, Anthropic's and Gemini's structured-output modes all take, as their
  pages said on 2026-11-24 (recorded in "Prior art", and held by a test). `cast` and `panels` are
  lists, every key is written, `null` where nothing is meant, relations, fonts and placements
  are mappings, and a scene's panels are each written whole. Every gallery document, written in
  that shape, builds the same Core. `scenet.schema.strict_schema` gives the same.
- **The MCP tools refuse an argument they do not take** (#375): a misspelt `sytnax:` was
  dropped, and the document read as YAML. Every tool's input schema says
  `additionalProperties: false`.
- **A panel may have no cast** (#364): an establishing shot, an insert. `cast` left out or
  empty compiled to "panel has no cast; there is nothing to place", with no file or line; now
  the setting is drawn, captions, sounds and lines from off panel are lettered, Panel Core
  records no camera, and the description says what is shown, `Long shot. A street at night, in
  the rain.` The gallery's new "A panel with nobody in it" shows one.
- **JSON is a second carrier for every document** (#354). A panel, a scene, a puppet file or an
  artwork contract may be written in JSON, Scenet JSON, the same data model as Scenet YAML: a
  file that ends in `.json` (`*.panel.json`, `*.scene.json`, `*.puppet.json`, `*.art.json`), or
  text that opens a JSON object with a quoted key. Tab-indented JSON, an emoji escaped as
  surrogates and a key of any length are read, every finding is located by line and column, a
  key written twice is `duplicate-key`, and `"text": 1.50` letters `1.50`. `scenet build`,
  `check` and the MCP tools take it (`syntax: json`). A cast member's `reference` may name a
  `.puppet.json`, and a picture's contract may be a `.art.json` when there is no `.art.yaml`.
- **`scenet convert FILE --to json|yaml`** (#354) writes a document in the other carrier, keys
  in the order written, numbers as written and extension keys kept; `--lists` writes `panels`
  and every `cast` as lists.
- **`panels` and `cast` may be written as lists** (#356), so that no tool that sorts keys can
  reorder a comic: `panels: [{id: street, ...}, {id: close, over: street}]` and
  `cast: [{id: alice, reference: alice}]`, in a scene, a panel, a comic script's front matter
  and its `@cast:`. Both lists name their items by `id`, and `{id: bob, remove: true}` leaves a
  member out as `bob: null` does. A list is lowered to the mapping it stands for before `over:`
  and a scene's defaults are merged, one value at a time, so the two forms build the same Core
  and a list in one panel merges per actor with a mapping in the panel beneath it; one font file,
  a place and a staging sentence still stand for their whole value, as before (#432). A finding
  in a list names the item as written, `cast[2].at`. Two items of one `id` are `duplicate-key`,
  at the second; a mapping's entry written as an item, `- bob: {...}`, is `missing-field` with
  the item as it should be. The JSON Schemas take both forms. The language reference now says
  what was always true: the order of `panels` is the reading order, and the first of the cast is
  the one the camera frames.
- **A failed scheduled run opens an issue** (#346). The mutation run, CodeQL and the link check
  each end in a job that calls `.github/workflows/scheduled-report.yml`: a failure opens an issue
  titled `Scheduled run failed: <workflow>`, a further one comments on it, and the next success
  closes it. It holds `issues: write` alone, and is shell over the `gh` CLI with no action. A
  test lists every workflow with a `schedule:` trigger and fails if one does not end in it; the
  link check can be dispatched with `force-failure` and `report` to watch it work.
- **A document says which language it is written in** (#357): `scenet: 1`, at the top of a
  panel, a scene, a puppet file or an artwork contract, or in a comic script's front matter. It
  is the language's major version, a whole number, separate from the package's version, and left
  out it is 1. A document written for a later language is the one finding `language-version`,
  with nothing else said of it; `scenet: '1'` is `invalid-field`. The new reference page
  "A document's own keys" has it.
- **`$schema` and `meta` at the top of any document** (#357): the schema an editor checks it
  with, and a mapping of whatever a tool keeps about it, which Scenet reads nothing of yet.
- **`kind: panel` or `kind: scene`** (#357), at the top of a panel or a scene, or `kind: scene`
  in a comic script's front matter. A document is still read by its shape -- with `panels:` it is
  a scene -- and one whose `kind` says otherwise is the new rule `document-kind`, at the `kind`.
- **Extension keys** (#357): a key that starts with `x-`, in lower case, is accepted and
  ignored in any mapping of any document -- at the top, in a panel, a cast member, a script
  entry, a page -- and the JSON Schemas take it everywhere. In a comic script, `@x-note: ...` is
  one too: it was read as the panel's prose.
- **No traceback reaches a user** (#377). A file the system will not read or write -- a
  read-only folder, a full disk, an output name that is a folder -- is one line naming the file
  and the reason, exit 1. Ctrl-C exits 130, with nothing printed; a `--watch` still ends with 0.
  Anything else is an internal error: one line with the exception's type and message and where
  to report it, exit 70, and the traceback only with the new `scenet --traceback` or
  `SCENET_DEBUG=1`. The MCP server reports a crash in a tool the same way, as an error result,
  and keeps serving. The exit codes are listed in the command-line reference.

### Changed (breaking)

- **MCP results are sized for a model, and every failure comes back as findings** (#443, #445): `render` returns the pages of a document with pages unless `panels` asks for some, takes `panels` and `pages` as `compile` does, and declares an output schema (each panel's URI, size and what a screen reader reads, each page's, each export's, and the notes with their rules); `compile` returns a summary (sizes, actors' and balloons' boxes, notes) unless `detail: full` asks for the Core; `get_spec` reads one `heading` or a `search`, and returns its text once; a structured result's text is its compact JSON; a result over 262,144 characters is a `result-too-large` finding that says how to narrow the call; a failed `render`, `compile` or `build` returns `{"findings": [...]}` as `validate` does, with `panel`, `argument`, `allowed` and `suggestion` on every finding; a misspelt or ill-typed argument is a finding that names it; `validate` with `deep` compiles the document and reports the compiler's notes, the same findings `render` gives; and no `fix` sent over MCP names a command or gives a cast member a pronoun.

- **Panel Core is format 2** (#433), the one deliberate shape 1.0 freezes. Every Core document
  now starts with `$schema` (the versioned address of its JSON Schema), `format`
  (`scenet.panel` or `scenet.page`), `format_version` (`"2.0"`, `major.minor`, a string where it
  was the integer 1) and `units` (`0.1mm`). A reader refuses a major it does not know, naming both
  versions, and reads a newer minor of format 2, leaving out what it does not know and saying
  *written by a newer Scenet (2.3); this reads 2.0* instead of reporting a typo. A Core of format 1
  still reads: `PanelCore.from_json` and `PageCore.from_json` upgrade it, and write it back as
  format 2.
- **Lettering is placed in Panel Core** (#434), and an emitter only looks glyphs up. Every
  balloon and caption has a `setting`, one entry for each of its `lines`: the line's `origin`
  (its left edge and its baseline), its `width`, and `offsets`, the distance from the origin to
  each character of each run, kerning included. A renderer needs no kerning table, no advance
  widths, no baseline rule and no centring rule: it takes each character's outline from its face
  and puts it where the Core says. The SVG, the print PDF and the debug overlay no longer read a
  font's kerning, so the fontTools build present when a Core is drawn cannot move a letter, and
  the playground and the command line draw the same bytes from the same Core. It is still format
  `2.0`: format 2 has not been published in a release. `glyph_ids` is reserved, and left out,
  for text that is shaped, and refused when a document gives it. A `font_size` must be more than
  zero. Every SVG and every outlined PDF is byte for byte what it was. With `--live-text`, the SVG
  gives every character its own `x` from the Core, so a viewer's font no longer places the letters,
  and the print PDF's small kerning adjustments between letters follow the rounded offsets in the
  Core. A format 1 Core reads as before: its
  `setting` is worked out when it is read, unless it was lettered in a font of its own, which it
  cannot be and is refused with the reason.
- **Every face is named by digest in Panel Core, and the shipped faces are in the wheel** (#435). `fonts` now lists every face a panel's balloons, captions and sound effects are set in, Source Sans Pro and Bangers included, by family, style and SHA-256; a Core that letters in a face it does not name is refused when read, and a renderer refuses a face whose digest it does not hold, an author's font not handed over or a shipped face of another release, naming the face. The faces are files of the `scenet` package under `scenet/fonts/<family>/`, each family with its `OFL.txt`, so the `fonts` and `font-source-sans-pro` dependencies are gone: no dependency supplies font bytes, and *Dependency licenses* lists the vendored fonts with `scripts/vendored_fonts.py`. The files are the same bytes, so no SVG or PDF moved; every lettered Core gained its `fonts`, and a family declared from one file lists only the faces it letters in. A Core of format 1 is read as lettered in this release's shipped faces.

- **An actor's drawing moved under `drawing`.** `capsules`, `blobs`, `face_marks` and `emanata`
  are no longer keys of an actor but of `actor.drawing`, `{"kind": "mannequin", ...}`; the contract
  (`transform`, `anchors`, `joints`, `features`, `hull`, `face_exclusion`, `gaze`) stays at the top,
  so a puppet drawn some other way adds a kind and leaves it alone. In Python,
  `actor.drawing.capsules`, or `actor.mannequin` for a mannequin or `None`. What is drawn does not
  change: no SVG or PDF differs.
- **A field at its default is left out of a Core, driven by the model.** The hand-kept list of
  fields added later is gone: any field equal to its declared default is not written, so a Core is
  shorter (a caption's `fill` and `ink`, a tail's `control: null` and `width`, an actor's
  `expression: neutral` and `depth: 0`), and a reader reads an absent key as the default.
- **A Core's informational fields are open strings**: `backdrop.place`, `backdrop.time`, a mass's
  `kind`, `camera.shot`, `camera.angle`, the atmosphere's `time` and `actor.marks`. The language
  checks them when it compiles; the Core reader does not, so a Core naming a place a newer Scenet
  added still renders. The schema lists the names it knows as `examples`. In Python they are
  `str`, which a `StrEnum` still equals.
- **`CORE_FORMAT_VERSION` is `"2.0"`**, a string, with `CORE_FORMAT_MAJOR` and
  `CORE_FORMAT_MINOR`. The Core JSON Schemas are published at `schemas/core/2.0/`, where a Core's
  `$schema` points.

- **`scenet mcp --host` beyond this machine needs `--allow-remote`** (#380). A `--host` that is
  not a loopback address, `0.0.0.0` say, is a usage error without it, since the server has no
  authentication. The origins it answers are its own, at its own port: a page served from
  another local port is refused unless `--allow-origin` names it. `scenet.mcp.serve` takes
  `host`, `port`, `timeout` and `origins` by keyword.

- **Every file a document names must be inside its root** (#379, #432). The root is the folder
  `--root` or `root=` names; else the nearest folder at or above the document's that holds a
  `scenet.toml`; else the document's own folder. A path that leaves it, by `..` or through a
  symbolic link, is refused under the rule of the file it names (`font-file`, `image-file`,
  `puppet-file`, `artwork-contract`), before anything outside it is opened; with files sent as
  a mapping, a path that climbs out of the mapping is refused the same way. `scenet build`,
  `scenet check` and `--watch` take `--root DIR`, and every compile and check function that
  takes `base=` or a path takes `root=`. A `scenet.toml` holds nothing yet: a key in it is
  `not-yet`. **Upgrading:** a project that keeps fonts or puppets above its documents, as
  `../fonts/a.ttf`, adds an empty `scenet.toml` at its top, or passes `--root` that folder;
  `--root /` reads what 0.13 read.

- **`scenet build -o out` writes into a folder `out`** (#460), as `-o out/` did: a name with no
  extension is a folder, made if it is not there. It used to be the SVG itself, written with no
  `.svg`, beside `out.pdf`, and a scene's panels as `out.one` and `out.page-1`. A name ending
  in `.svg` is the SVG, as before; any other extension, `-o out.pdf` or `-o out.png`, is now a
  usage error, exit 2, with nothing written. Every SVG written ends in `.svg`.

- **Every puppet declares a core vocabulary of poses and expressions** (#360): the poses
  `standing_neutral`, `arms_crossed`, `hands_on_hips` and `pointing`, and the expressions
  `neutral`, `happy`, `sad`, `angry`, `surprise`, `scared`, `bored`, `coy`, `laughing` and
  `shouting`, which every puppet with face features declares (one with none takes any
  expression, drawn alike). A document that names only these is valid with any puppet; a puppet
  file that leaves one out is a `puppet-file` finding, in that file. A puppet may declare more of its own.
  The JSON Schemas offer the core names for every `pose` and `expression`, and for a member whose
  `reference` names a shipped puppet, that puppet's names only, so `pose: shrugging` on `alice`
  is refused as it is written; `scenet schema --puppet` requires the vocabulary. The puppet
  reference lists it in one table. The gallery's Pip declares it, and example 69 draws it.
- **A `null` in a mapping inside a list is a key not written** (#375), as it is in any other
  mapping: `script: [{sfx: {text: BANG, hollow: null}}]` and `tiers: [{height: null, ...}]` were
  refused, and are read as if the key were left out. A list is never merged into, so there is
  nothing for such a `null` to take away. An item that is `null` is still refused, and so is a
  `null` on a key the language does not have there.
- **Every size, count and length has a limit** (#363), generous for real comics: a panel or a
  page at most 10 000 units (a metre) on a side, 200 panels on a page, 1 000 pages and 10 000
  panels in a document, 50 people in a panel, 100 lines, captions and sounds in its script, 2 000
  characters in a text, and a picture's pixels. `size: [1e12, 1e12]` was clean; a document past a
  limit is now the new rule `limit`, at the value, saying the limit and the value, before
  anything is compiled. The JSON Schemas state the limits they can. The language reference's new
  page "Limits" lists them, with the bytes of the files #379 bounds; `scenet.limits.Limits` holds
  them all, `scenet.limits.DOCUMENT_BYTES`, `IMAGE_BYTES` and `FONT_BYTES` are its byte bounds as
  each read takes them, and `scenet.mcp.build_server(limits=...)` takes tighter ones.
- **A comic script panel draws who is in it, not the whole cast** (#364). The front matter's
  cast is everybody the scene may draw; a panel draws whoever speaks in it or makes a sound in
  it, whomever its own `@cast:` or `@staging:` names, and whomever the panel it is drawn
  `@over:` draws. A silent "Maya runs" panel drew Theo, and an exterior establishing shot drew
  everybody; now a panel of description, captions or sounds only has no cast. To draw somebody
  silent, write `@cast: {THEO: {}}` in that panel. A staging relation of the front matter that
  names somebody a panel does not draw does not apply there. A figure a supplied picture draws
  is still drawn by it.
- **The vocabulary is reviewed for 1.0** (#361). Every key written in more than one place was
  read against the others, and the review is a table in "All keys, A to Z". Three spellings
  moved, and each old one is one finding, where it is written, that says what to write instead:
  - **`shot: wide` is gone**: it was a second name for `long_shot`. Write `long_shot`.
  - **`medium_full` and `cowboy` are `medium_full_shot` and `cowboy_shot`**, the two rungs of
    the ladder that lacked the word. A comic script's *plan américain* is `cowboy_shot`, and Panel
    Core's `camera.shot` writes the new names.
  - **An inset's `size` is its `scale`**: `insets: [{use: clock, at: top_left, scale: 0.3}]`.
    `size` stays a panel's and a page's width and height, and a type size.
- **A script beside `panels:` is refused** (#357), as a description already was: it gave every
  panel of the scene the same lines without a word. `script:` there is now one `unknown-key`
  finding, at the key, that says to write it on the panel that says it, or on one the others are
  drawn `over`; so is `script:` in a comic script's front matter, whose lines are its cues.
- **No actor id or panel name starts with `x-`** (#357), which marks an extension key: under
  `cast:` or `panels:`, such a key is ignored, never an actor or a panel, and `by: x-ray` is
  `invalid-identifier`. `X-ray`, in a capital, is an id.
- **`include`, `defaults` and `kind: book` are reserved** (#357) for a later version of the
  language, each refused as the new rule `not-yet` where it is written: a key that did nothing
  would lose what it holds without a word. `scenet`, `$schema`, `meta` and `kind` are the
  document's, so on a panel under `panels:`, or as a comic script's directive, each is
  `unknown-key`.

- **Tags are refused** (#352): `!!binary`, `!!str`, `!!set`, `!!timestamp` and any `!custom`,
  as the new rule `yaml-tag`, at the tag. `text: !!binary aGVsbG8=` lettered `hello`; write the
  value itself, quoted if it is text.
- **Anchors and aliases are refused** (#352): `&name` and `*name`, as the new rule `yaml-anchor`,
  at the first one written. They expanded without bound; a scene's defaults and `over:` are the
  language's reuse.
- **Merge keys are refused** (#352): `<<:`, as the new rule `yaml-merge-key`, at the key.
- **`yes`, `no`, `on`, `off`, `y`, `n` and the capitalised `True`, `False` are text** (#352), so a
  yes-or-no field refuses them: `hollow: yes` and `off_panel: on` compiled, and now give one
  `invalid-field` finding that says to write `true`. Only `true` and `false` are a yes or a no.
- **A number is written as JSON writes it** (#352): `0x400`, `0o17`, `01750`, `1_0`, `+5`, `.5`,
  `1:30` and `.inf` are text, and a number field refuses each with one `invalid-field` finding
  that says what to write. `panel: {size: [0x400, 01750]}` drew a panel 1024 by 1000 without a
  word, YAML 1.1 having read `01750` as octal; it now says to write `1024` and `1750`.
- **Text is never read as a number or a yes-or-no** (#352): `margin: '10'` and `hollow: 'true'`
  were accepted, the quotes ignored, and are now `invalid-field`, saying to drop the quotes. A
  puppet's and an artwork contract's numbers are held to the same, and an artwork contract's
  `size` to whole numbers: `640.0` is refused, as `640` is a picture's width.
- **`~`, `Null` and `NULL` are text** (#352). Only `null`, or no value at all, is no value.
- **A key is a name** (#352): one that is a list or a mapping is refused, as `syntax`.
- **A tab where YAML expects a space** says so, as `syntax`, with the line to indent with
  spaces, rather than PyYAML's "found character '\t' that cannot start any token".
- **Lettering is never blank** (#353): a `say`, `caption` or `sfx` whose `text` is empty or only
  white space -- `text: ' '`, `text: "\t"` -- lettered an empty balloon, and is now one
  `invalid-field` finding at the text. The JSON Schemas refuse it too, and a `description` of
  only white space, which `scenet check` already refused.
- **Actor ids and panel names follow one grammar** (#355): 1 to 64 letters, digits, `_` and `-`,
  with the marks that accent a letter, starting with a letter or a digit, as the new rule
  `invalid-identifier`, at the name. `Zoé` and `健` are ids; `old man`, `-x` and `""` are not.
  `.`, `/`, `:`, `#` and `@` are reserved for references between documents, and so, in any case,
  are the staging predicates (`left_of`, `behind`, ...) and a comic script's labels (`CAP`,
  `CAPTION`, `SFX` and their French twins), in YAML as in a script. `scenet check` passed a cast
  keyed `a/b` or `left_of`, and a panel called `../../evil` was refused only by `scenet build`;
  each is now a finding at the key, in `check`, `build` and the JSON Schemas alike, which state the
  grammar as `$defs/Identifier`. A comic script refuses a `PANEL 1.5` or a `PAGE 3.5`, whose panels'
  names hold a full stop, at the heading. The gallery's `25-columns` renames its panel `behind` to
  `warning`. The language reference's new page, Identifiers, specifies the qualified reference
  `chapter/panel` a book will use, and reserves `file#panel`.
- **An actor id written as `by:` is text** (#355): `by: 1984` gives one `invalid-identifier`
  finding that says to write `by: '1984'`. A key is still text as written, so `cast: {1984: …}`
  keys the actor `1984`.
- **An unknown key is unknown when its value is `null`** (#353): `colour: null`, or `kind: null`
  in a camera, was taken away unread and the panel compiled. It is now `unknown-key`, as
  `colour: red` is. A `null` on a key the language has still means the key is not written, in a
  single panel as in a scene.

### Changed

- **Two places that cost the same are chosen between the same way on every platform** (#440).
  A balloon, a caption, a sound effect and a line break are each chosen among candidates by
  cost, and a symmetric panel makes two of them equal in theory, a few units in the last digit
  apart in practice. Which one won depended on the platform's maths library. A candidate now
  replaces the best so far only if it is cheaper by more than 10⁻⁹, so a tie goes to the
  candidate tried first. Of the two sides of a speaker, a balloon now tries first the one
  reading starts from: the speaker's left, and right to left their right. Captions already
  did. In 18 gallery examples a balloon or a sound effect moves where two places tied. What
  is quantised is the comparison of costs: whether a sound effect fits inside the frame and
  clear of faces is still decided by the geometry's own tests.
- **Every runtime dependency has a ceiling as well as a floor** (#440), and both ends are
  tested: the gallery is compiled on each floor and on the newest version under each ceiling,
  and under Pyodide, and compared with the goldens byte for byte. The promise of byte-identical
  output now says so: the same release, with PyPI's wheels or Pyodide's builds of dependency
  versions inside the ranges, where a difference found is a bug closed by narrowing a range. fontTools
  stops before 4.69, which subsets fonts differently and would change every PDF lettered in its
  embedded faces. The floors rise to the builds the playground's Pyodide ships, `numpy>=2.4.6`,
  `shapely>=2.1.2`, `fonttools>=4.62.1` and the rest, since the old ones could not even be
  installed on Python 3.12; the default font is pinned to its one release.
- **CI verifies the Python version it tests and caps how long each job may run** (#386).
  The API reference describes its timings as indicative measurements.
- **Ordinary dialogue is never mistyped** (#352). Where the language expects text, a scalar is
  the text it was written as: `text: No`, `text: 1984`, `text: 12:30`, `text: 2024-05-01` and
  `text: 1.50` letter exactly that, where 0.13 refused the first four and would have lettered
  `1.5`. Keys are text as written too, so `cast: {on: …, no: …}` names the actors `on` and `no`.
  `1` and `1.0` are two keys, no longer one. The
  JSON Schemas say every text field accepts a number and a boolean, as the compiler does, so an
  editor validating with them agrees.
- **A key written twice is located at the key** (#352), its whole span, as every refusal of the
  profile is; it was the key's first character.
- **The documentation roadmap links to the release milestones and to each deferred feature's
  issue** (#397). The status page also records settled exclusions with their reasons.

### Removed

- **`SceneDocument` is no longer public; every frontend returns `scenet.ir.DocumentIR`** (#438): its panels by identifier in reading order, its layout, its `meta:`, and what reading it noticed as `Diagnostic`s, so a comic script's notes reach `Book.notes` with their rule ids (`note.message` is the sentence `Book.notes` held). One internal registry of syntaxes, `scenet.frontends.registry.SYNTAXES`, replaces `pipeline.FRONTENDS` and `pipeline.DOCUMENT_LOADERS`, and the pipeline, the CLI, `scenet check`, the MCP server and the playground all read it.

- **The old editor schema URLs under `https://azias.github.io/scenet/schemas/` are retired** (#404).
  In existing `# yaml-language-server: $schema=` directives, replace `azias.github.io`
  with `creatoan.github.io`. The first line of a panel document becomes

  ```text
  # yaml-language-server: $schema=https://creatoan.github.io/scenet/schemas/panel.schema.json
  ```

### Fixed

- **A comic script's notes come back from MCP once, with their rule** (#445): `render`, `compile` and `build` no longer repeat each one as a rule-less `scenet/build-note`.

- **Balloons, captions and sound effects stay above rain and snow in SVG and PDF** (#390).
  Finer, translucent rain crosses the figures while leaving their faces readable.

- **The weekly mutation run kills mutants again, rather than calling a third of them suspicious** (#535): pytest escapes a hand-given test id that is not plain ASCII a second time in a second session in the same process, which mutmut runs, so mutmut asked for tests by ids that no longer existed; those ids are now plain ASCII, and a test holds every id of the suite to it.

- **A long caption or balloon is lettered in a fraction of a second, not minutes** (#547): the line breaker wrapped the text afresh for every run of words and measured each line glyph by glyph again, so an 83-word caption took a minute under the weekly fuzzer and a 2,000-character one hours; the block chosen is the same, to the bit, and the fuzzer's minimise and replay step no longer stops at a crash file.

- **A failed MCP tool call no longer holds a thread's stack until the next garbage
  collection.** A server run in process, without `timeout`, ran each tool in a worker thread,
  and an error raised there was raised again in a way that kept the ended thread referenced.
  Since Python 3.13 an ended thread's stack is released only once nothing references it: each
  refused or failed call kept 8 to 16 MiB of address space, and a run of them under
  `ulimit -v` could leave no room to start a thread. Each call now lets its thread go when it
  ends.

- **Reading a picture or a font no longer reserves its whole size limit.** Every bounded read
  asked for the limit up front: 128 MiB of address space for each picture and 64 MiB for each
  font, however small the file. A process with an address-space limit, a test run under
  `ulimit -v`, or a server reading several documents at once, could fail with a `MemoryError`
  on a file of a few kilobytes. A read now costs the file's size.

- **The description of a panel says where each person stands** (#447). Figures sharing a third
  of the panel were all `left`, `centre` or `right`: three people read "Aiko, centre;
  Grandmother, centre; Ryo, centre". Each figure now has a word of its own wherever it stands
  in a place of its own, worked out from where it was resolved to stand: `far left` and `left
  of centre`, `centre left` and `centre right`, and so on, set out in
  [Panel Core](https://creatoan.github.io/scenet/reference/panel_core.html#the-words). People are
  read left to right, right to left in a comic read that way. The description's words and the
  places in the gallery's SVG titles change; no picture does.

- **A hand-edited Core can no longer put markup in an attribute** (#365). Reading a Core back
  refuses a colour that is not `#rrggbb` (`none` for a sound effect's fill and stroke) and an
  id that is not an identifier, naming where, and the SVG emitter writes every attribute it
  did not compute through its one escaping helper. The SVG a compile writes does not change.

- **A font's name no longer depends on a file name, or on which document was read first** (#439).
  A font with no family in its `name` table was called by the stem of the file it was first read
  from, and a server, `--watch` or the playground keeps a font by its bytes: a second document
  declaring the same bytes under another name got the first document's file name in its Panel
  Core, and a fresh process gave it its own. Such a font is now called by the first twelve
  characters of its SHA-256 digest, the same in every process, and no file name reaches any
  output. A font that names itself is unchanged, and so is every golden.

- **A damaged font is a `font-file` finding** (#378), found by fuzzing: a file that opened but
  failed inside fontTools when its kerning or a glyph was first read was an internal error half
  way through a compile. An author's face is now read through when it is loaded, and anything
  read later that fails is refused as a damaged font. A face whose layout tables were damaged
  failed in print with `--live-text`, though print reads no layout table: they are let go
  before the face is subset.

- **A path to something that is not a regular file is refused** (#379): a folder, a device or a
  pipe named as a font, a picture or a puppet hung the compile or read without end; it is now a
  finding of that file's rule. Each file is read up to a bound, 8 MiB for a document, a puppet
  file or an artwork contract, 128 MiB for a picture and 64 MiB for a font, in the new
  `scenet.limits`, and one larger is refused by its size before it is read.
- **Print PDFs use the ICC registry's exact description of their printing condition** (#404).
- **A PNG is inflated for print no further than its header says** (#379): a few kilobytes that
  inflated to gigabytes were decompressed whole. Data that inflates past or short of the header's
  pixels is refused, and so is a colour type or bit depth PNG does not define, which was an
  internal error.
- **No message quotes what a file the document names holds** (#379), when it was read from disk:
  a fault in a puppet file or an artwork contract is given by its line and its kind. Files sent
  with the document, over MCP or in the playground, are their sender's, and are quoted as before.
- **The cache of fonts a document declared is bounded** (#379), to the 32 used last, so a server
  compiling documents from many users no longer keeps every face it was sent.

- **A linked picture is copied beside the SVG** (#460) when `scenet build` writes anywhere but
  beside the document, at the path the SVG links it by, so the SVG shows it there; a note says
  so. A file already there that is not the picture is replaced, and the build says so even with
  `--quiet`. A picture the document reaches with `..` is not copied, and a note says why. A
  refused build no longer makes the folder it would have written in.

- **`scenet check` on a file that is not UTF-8 is a `syntax` finding** (#377), the one line
  `scenet build` already printed for it, rather than a traceback. A source that vanishes while
  `build` reads it names the file in one line, as a missing file does.

- **A comic-script panel drawn `@over:` a panel of its page is no longer blamed on the front
  matter** in a script with pages: `@over: 1` on page two was looked up as page one's panel, and
  what panel `2-1` wrote was taken for the front matter's. Found by mutation testing.
- **The schemas say a mark is listed once**, as `scenet check` always has:
  `marks: [plewds, plewds]` passed the schema and was refused by the check. Found by the schema
  parity property.
- **A scene default that every panel overrides is still checked**: `camera: ''` beside
  `panels:`, with every panel writing its own camera, passed `scenet check` and built, while the
  scene schema refused it. A default is now read as written, for what it holds on its own -- its
  type, its words, its bounds, a key it does not have -- whichever panels inherit it; what needs
  the rest of a panel is still the panels' to find. Found by the schema parity property.
- **A cycle in depth order is found by `scenet check`** (#364): `a in_front_of b, b in_front_of
  a` passed the check and failed only in the solver, as `layout`; it is now `ordering-cycle`, at
  the relation that closes the cycle, as one left to right always was. No document is known to
  give `layout` any more, and its entry says so.
- **A spoken caption by a character who is drawn is read as a caption** (#452): its label is `Maya, caption: …`, no longer `Maya, off panel: …`, in the SVG title, Panel Core and the semantics export. A voice whose speaker is not drawn is still off panel.

- **A comic-script panel drawn `@over:` another is no longer blamed on the front matter**
  (#357): when panel 1 overrode a front-matter actor with `@cast:` and panel 2 was `@over: 1`,
  `scenet check` reported panel 2's inherited fault at the front matter, whose value was sound.
  It is now panel 2's, at its heading.
- **A fault in a comic script's flow-style front matter is located at its line** (#357):
  `{description: …}`, `{direction: upward}` and `{pages: …}` written on one line under `---`
  were reported at the `---` above them.
- **The JSON Schemas accept exactly what `scenet check` accepts** (#353), for every rule a schema
  can state; a property test holds the two to each other on generated panels and scenes, and
  names the rules no schema can (an id the cast must have, a file that must be read, arithmetic
  between two values). The panel schema took no `null` where a key had no default: `camera:
  null` compiled and was flagged. It refused nothing of these, which `scenet check` does: a
  control character an SVG cannot hold, in any text or actor id; `reference: null` as a member's
  only name; `figure: 1984` beside a `reference`; a `fit` beside `image: null`; a `by` on a
  caption that is not `spoken`; a panel size of zero or less. The scene schema now also refuses
  a tier that holds both `panels` and `columns` or neither, a `slant` with no gutter to lean,
  and `page:` or `pages:` without `panels:`.
- **`off_panel: [left]` is a finding, no longer a crash** (#352). An `off_panel:` written as a
  list or a mapping ended `scenet check` and `scenet build` with a `TypeError`; it is now one
  `invalid-field` finding at the value, naming the four sides.
- **A comic script's panel directives locate their own faults** (#473). A bad puppet in an `@cast:`
  or a missing font in an `@lettering:` is reported at the directive's line, while faults in
  front-matter declarations still point there and are reported once.
- **A panel directive that overrides the front matter is reported at the directive** (#490). An
  `@cast:`, `@lettering:` or `@setting:` that gives a panel its own puppet, pose, font or picture
  where the front matter declares one was reported against the front matter, at a value that
  was fine. It is now the panel's fault, at its directive's line; a fault in the front matter
  itself is still reported once, there.
- **The weekly mutation run finishes again, and covers the front ends and the core** (#345). It
  had not completed since 2026-10-12: three runs reached the 120-minute limit, and the fourth
  failed in mutmut's clean run on a test that reads the generated `emit/cmyk.py`, which mutmut
  had rewritten. It is now one job per leg, each with its own cache and a threshold it fails
  below, listed in `scripts/mutation.py`, and it mutates `frontends/`, `core.py`, `ir.py` and
  `diagnostics.py` as well as `solve/` and `emit/`. Every pull request runs mutmut's clean run,
  the check *Mutation clean run*, so a test that cannot pass in the mutants tree fails before
  merge.
- **A puppet that draws nothing but a face compiles** (#345). Its silhouette was the line
  between two of its joints, and balloon placement made a polygon of it, which ended `scenet
  build` and `scenet check --deep` in a `ValueError` rather than a finding. Lettering now sees
  its face alone, as it does a figure's that declares only a face.
- **The weekly link check passes again** (#346), red since 2026-08-31. The Skia source the
  `feTurbulence` notes cite moved to `SkPerlinNoiseShaderImpl.h`, now linked at a commit rather
  than a branch. The playground's state after the `#` is no longer checked as an anchor, and the
  hosts that answer every automated client with an error (the ACM Digital Library and its DOIs,
  ScienceDirect, PubMed Central, GNOME's GitLab, BlankComic) are skipped, by host, each with the reason.
- **A link to one of the site's own pages is checked by the build that has it** (#486). The
  weekly link check fetched the profile page, which this CHANGELOG links, from the published
  site, which has it only from the next release. Built, a link to a page of the site is now
  that build's own page, and the build fails on a page or an anchor it does not have, on every
  pull request. Links whose address moved for good now name the new one, and JSON Merge Patch
  is cited as RFC 7396, which made RFC 7386 obsolete.
- **A Panel Core of format 2 that lost its header is refused, not wiped** (follow-up to #433).
  A document without `format_version`, `format` and `$schema` is read as format 1, and an actor's
  drawing was replaced by an empty one: the figures vanished from the SVG with no warning, and
  the published schema called the document valid. An actor that already has a `drawing`, which
  format 1 never had, is now refused where it is, saying the header is missing, and the schema
  requires `format` and `format_version`. A real format-1 document upgrades as before.
- **A typo in a drawing's `kind` is refused** (follow-up to #433). `"kind": "mannequinn"` read
  fine and drew the actor as nothing. At 2.0 the only kind is `mannequin`, and any other is
  refused where it is written. A document of a newer minor that draws a kind this Scenet does not
  have still reads: that drawing is left out and named in the warning, as a key it added is, so
  what is written back is a 2.0 document this Scenet reads.
- **The published Core schema and the reader agree** (follow-ups to #365 and #433). The schema
  accepted an `extensions` key that is not a reverse-DNS name, any `format_version` and any
  `$schema`, all of which the reader refuses. It now says what the reader checks, and a test
  holds the two to the same answer on a corpus of hostile documents. A `$schema` is the address
  of its kind's schema at a 2.x version, and is written back as this version's: the reader used
  to keep any string, `javascript:` included, and write it back.
- **One way to write a `format_version`** (follow-up to #433). Non-ASCII digits (`"٢.٠"`) read as
  2.0, `"02.00"` was written back as `"02.00"`, so one document could come out as different bytes,
  and a version of 5000 digits stopped the reader with an internal error. A version is now ASCII
  digits, nine at most each side, with no leading zero, and is written back as `2.0`.
- **Reading a Core fails with a located error, whatever the bytes.** A number thousands of digits
  long, or arrays nested a hundred thousand deep, stopped the reader with an internal
  `ValueError` or `RecursionError`. A Core nests at most 64 deep, `extras` included, on every platform. A sound
  effect's glyph with an empty `char` crashed the SVG emitter; a glyph is now one character.
- **The Panel Core reference says exactly what `extras` keeps.** It said `extras` is written back
  "as it was"; its values are, written as every Core is: keys sorted, `1e2` as `100.0`, and a
  duplicated key keeps its last value.
- **A Panel Core's types are JSON's, and its schema and reader give the same answer.** The
  reader took `"100"` and `"1e2"` for a number, `true` for a number, and `"yes"`, `"true"` and
  `1` for a boolean, where the published schema refuses them; each is now refused where it is,
  naming the type the format has there. The schema now holds a picture's `href` and a puppet
  file's `reference` to the reader's path rule -- not empty, not absolute, no drive, no
  backslash, no control character -- where it took any string.
- **A Core that reads can always be saved.** Half of a surrogate pair (`"\ud800"`) in `extras`
  or `extensions` read fine and made `to_json()` text no file could hold; it is refused where it
  is.

### Security

- **A hand-edited Core can no longer put markup or PDF syntax in any output** (follow-ups to
  #365 and #433). #365 checked only what reaches an SVG attribute. A mass's `kind`, an open string
  since #433, was written between the debug SVG's tags as it was: `"</text><script>…"` read back with
  `PanelCore.from_json` gave a live `<script>` in what `render_debug` drew. A picture's `sha256` was written into the PDF as a resource
  name, so `a(HI)Tj/Imb>>/X` closed its dictionary and drew text. Now every string of a Core is
  refused where it is if no SVG can hold it (a control character, in a balloon's line too, used
  to make the `--live-text` SVG ill-formed), a digest is 64 lowercase hexadecimal digits, the
  debug SVG escapes every string it writes, and the PDF escapes a picture's name as a PDF name. A
  test puts one hostile string in every string of a set of Cores and checks every SVG, export and
  PDF drawn from each. No golden output changes.

## [0.13.0] - 2026-11-12

**Upgrading from 0.12.0.**

- **The depth map of every panel with a ground, floor, water or ceiling changes once** (#227),
  and with it the bytes of its `.depth.svg`: regenerate golden depth maps of your own. Nothing
  else changes, Panel Core included.

### Added

- **The front door and the story** (#323). The README and the site's landing page open the
  same way: the gallery tour's picture, one sentence on what Scenet does today, buttons to the
  playground, the gallery and the install guide, the AI-generated notice word for word, and a door
  for each reader: Discover, Write comics, Build with Python, Drive from a model, Contribute. The
  README is the PyPI page too, so every link in it is absolute and it stays under 120 lines; a
  test holds it to both. About gains **Why Scenet**, rewritten for
  what Scenet is now, with the style layer defined; **What Scenet does today**, a feature matrix in
  place of the phase log, whose every "since" is checked against the releases mined from the tags
  and the CHANGELOG, unreleased work marked; and **What's new**, this file. The navbar reads Learn,
  Guides, Language, Python API, Gallery, Playground, About, with Contribute in the footer; the
  how-to guides are grouped by what the reader is doing, a line each; and **Use the playground**
  documents every button, Puppet… included, which a test holds to the page's toolbar.
  *Design decisions* is named so and grouped by theme, the PDF print spike is a design note marked
  superseded, the glossary gains character, scene, sequence, page, book and retreat, and reader
  pages say what a thing does rather than which issue added it.
- **One umbrella panel.** The gallery's `01-two-characters` is the example every page shows: the
  README, the landing page, the skill and the Python track. The language reference's complete
  example, gallery `71`, is that panel with a setting, and a test holds every copy to it. The six
  files at the top of `examples/` are folded into the gallery, whose files the reference's commands
  now name.

- **Learn Scenet from Python** (#322): the developer's track, five chapters under
  `docs/tutorial/python/`, from `pip install scenet` to Scenet inside a program of your own.
  *Compile and render* calls every `compile_*` entry point and every renderer, writes files,
  and hands fonts and pictures back with `fonts=` and `embed=`; *Read what it decided* reads
  a Panel Core as objects and as JSON, edits one and draws it again, and shows determinism;
  *Errors and notes* walks the `ScenetError` tree, a fault's rule and place, and notes
  matched by their codes; *Bring your own* adds a puppet library, a font as `metrics=`, a
  document's files as `base=`, and a picture; *Outputs, batch and CI* builds a folder,
  keeps golden files, runs `scenet check`, writes SARIF from Python, and calls the MCP tools
  and server in process. Every example is a complete script followed by what it prints:
  the test suite runs each one alone, in a folder holding the documents its chapter saved,
  and compares its output with the page. `tests/test_python_track.py` holds every chapter
  to its parts, its examples to their output, and the track to every public `compile_*` and
  `render_*` function, each called and linked to its reference page. The Tutorial page now
  leads to both tracks.

- **The author's tour** (#321): twelve chapters under `docs/tutorial/`, from a first panel to
  a printed page, comic scripts, art and puppets of your own, right to left, and what Scenet
  tells you. Each shows what you will make, as a gallery picture, beside its complete
  document; builds it and says what the compiler decided; opens its examples in the
  playground; runs `scenet check`; and links the key cards and the diagnostics entries. The
  gallery's groups are now the tour's chapters, in its order, in the playground's menu too,
  and the Gallery page sends each group to its chapter. `tests/test_tutorial.py` holds every
  chapter to that shape, every "Try it" list to its group, every printed output to what the
  command prints, and the tour to the whole language: every key of a panel or a scene, and
  every top-level key of a puppet file and an artwork contract, is written in a chapter's
  document and linked to its card. The first chapter, `first_panel.md`, is rewritten for an
  author: it installs with `uv tool install`, builds the file it wrote, and names a note by
  its id.
- **The install guide names the `mcp` and `watch` extras.**
- **A documented command runs on the files its page wrote.** A `bash` block in the docs now
  finds every file a block above it, captioned with a file name, shows, and the gallery's
  pictures, fonts and puppets; a line ending in `# exits 1` must exit 1, so a page can show
  `scenet check` failing on a mistake. A captioned copy of a gallery example counts as that
  example.

- **The command-line reference is complete** (#320). Every option of every command has an
  example, which the test suite runs -- a `--watch` example runs its first build -- and every
  command and option says the release it appeared in, mined from the tags into
  `docs/reference/cli.since.toml` by `scripts/mine_cli_since.py`: `--pdf`, `--mono`, `--watch`
  and `--puppet` are 0.13, not yet released. `scenet schema` has an exit-status table, held to
  a scenario for each code as the other commands' are. Each rule in the table of rules links
  its entry in the diagnostics reference. A test fails on an option without an example or a
  release, and on an issue number in the page.
- **A finding links its entry** (#320). SARIF gives every rule a `helpUri`, its entry in the
  diagnostics reference, and its `help` ends by naming that entry, in text and in Markdown, so
  code scanning and an editor send a reader to why it happens and how to fix it. The MCP
  server's findings carry the same address as `help_uri`, and the VS Code extension opens the
  rule's own entry from **Problems** rather than the list of every rule.
  `scenet.diagnostics.help_uri` gives the address for an id. `puppet-file`'s help names the
  published how-to instead of a path in the repository. The spec pack's `diagnostics` part
  and the skill's `references/diagnostics.md` are the reference page itself, entry for entry,
  with its documents and their fixes, the compile notes included; a cross-reference to the
  Python API in any page the pack carries is printed as code instead of as raw MyST.
- **A diagnostics reference** (#320), as Rust's error index is: an entry for each of the 37 rules
  `scenet check` reports and each of the 8 notes the compiler gives, at
  `docs/reference/diagnostics.md`. An entry gives the id, its level, what it says, why it
  happens, how to fix it, the keys that can give it, the release it was first given in and the
  gallery examples that show it -- then a document that gives it, what `scenet check` or
  `scenet build` prints of that document, and the same document fixed. The page is generated by
  `scripts/build_diagnostics.py` from the catalogue and `tests/rule_corpus/`, which gains a
  fixed twin for every document in `fixed/` and a document for every compile note; the test
  suite holds each document to giving exactly its diagnostic and each twin to giving nothing.
  The compile notes are described in a new catalogue, `scenet.diagnostics.COMPILE_NOTES`, as
  the rules are. Every key card links the entry of each diagnostic it can give, compile notes
  included, and every entry links back to its keys. The gallery's "Read about it" for the
  examples of "What Scenet tells you" opens the entry of the note they show. A
  `{scenet-example}` can show a fault on purpose with `:gives: <id>`: the build fails unless the
  document gives exactly that. "Since" is mined from the release tags into
  `docs/reference/diagnostics.since.toml`.
- **Every key of the language has a card** (#319), as a cppreference entry does: all 128 keys a
  panel, a scene, an artwork contract or a puppet file can write. A card opens on the key's
  meaning -- the line an editor shows on hover -- then a table of where it is written (in a
  document and in a comic script), its type, values, default, the release it appeared in, the
  findings it can give and the gallery examples that show it; then what it means, how it
  resolves against everything else and its limits; then a minimal document, compiled when the
  documentation is built by a new `{scenet-example}` directive and shown with its picture and an
  "Open in the playground" link. The facts are generated from the published schemas by
  `scripts/build_language_pages.py`, between markers, and a test fails on a key without a card,
  a card for a key that does not exist, a stale table or an example that does not compile.
  "Since" is mined from the editor's schemas at each release tag into
  `docs/reference/language/since.toml`, values added later marked on their own (`warm`, 0.13).
  Every default an audit found unstated is now stated, the nine placement zones are listed, and
  the missing sections are written: the scene document (`panels`, `over`, the merge rules and
  `null`), the staging mapping form, `setting`'s own keys, the camera's retreat, puppet files
  and artwork contracts. An **All keys, A to Z** page lists every key, and a **glossary** says
  what the reference's words mean. The gallery's "Read about it" opens the card of the key an
  example shows, and `unknown-key` and `invalid-field` send a reader to the index. The spec pack
  and the skill print each card's example as YAML and each included file in full.
- **The language reference is a page per block** (#319). `docs/reference/language/` holds an
  overview, the blocks, a complete example, conflicts and determinism, then a page each for
  `panel`, `camera`, `setting`, `cast`, `staging`, `script`, `description`, `lettering`,
  `direction`, `palette`, and `page` and `pages`. The old page keeps each heading it had, with a
  link to its new home, so a link written before the split still lands on what it named. The
  gallery's "Read about it", every page of the documentation, the spec pack's `language` part
  and the skill's `references/language.md` follow the pages; a rule's help names the published
  reference instead of a path in the repository.
- **Every key a document can write says what it means on hover** (#319). The editor's four JSON
  Schemas -- panel, scene, artwork contract and puppet -- give each key a description of its
  own, one paragraph, where 4 of 77 had one: the meaning now sits under each field in the
  models, which the Python reference shows too. A definition's description is its summary
  alone, and no description carries a Sphinx role, a docstring section, a doctest, an issue
  number or the repository's own agent instructions. A test fails on a key without a
  description, and on any of those. `llms.txt` and the spec pack's schema part list all four
  schemas, and the line describing the command line names `scenet schema`. The copies the site
  serves for one version link that version's pages, pictures and schemas, `/dev/` or `/vX.Y/`;
  the committed copies link the root, as before.
- **Every public name explains itself as a reference entry** (#318). Each name in
  `scenet.__all__` has a summary, an example that imports it from `scenet` and shows its
  output, and See also; each function its parameters, what it returns, exactly which public
  errors it raises and when, and a note on its limits. A test over `__all__` holds each to it.
  Issue numbers are gone from every docstring, which says what the thing does instead.
  `CompileResult`'s `core`, `placements` and `posed` are described, so the reference lists
  them, as are 68 other fields no description reached, and a test fails on a field of an
  exported model left undescribed; a field described with `Field(description=...)` is shown
  with it. Fourteen `Returns:` sections no longer render their first words as a type, and a
  test keeps them so. An alias such as `FaceMark` reads `FaceStroke | FaceDisc`, without
  pydantic's metadata. `panel_core.md` has a table of every Panel and Page Core field, made
  from the models. The library guide covers all seven renderers, books and pages, `fonts=`,
  `embed=` and `metrics=`, building a panel in Python, the Core object model, and threads,
  caches and the files a compile reads. The editor's JSON Schemas leave a docstring's Python
  sections out of a description, which an author writing YAML has no use for.
- **The Python reference has a page for every public name** (#318). Each opens on a card -- its
  import line, the module that defines it with a link to its source, what to install, the
  release it appeared in and how stable it is -- then its signature and docstring. A function
  or main class has a page of its own; enumerations share one per group, and so do the errors.
  `scripts/build_api_pages.py` writes them, and the index's overview, from `__all__`'s own
  groups, where the hand-kept table had left out 25 names; `--check` and a test fail on a
  stale page. "Since" is mined from `__all__` at each release tag into
  `docs/reference/api/since.toml`, with each parameter a function gained later marked
  `versionadded`; a test fails on a public name without one. The module pages now document the
  internals alone, marked as outside semantic versioning. A Guarantees page says what stays
  stable, what determinism covers, what threads may share and which caches they do, which files
  a compile reads, and how long it takes. `FontMetrics`, which `metrics=` and `fonts=` take, is
  importable from `scenet`.
- **The print PDF says what its colours are** (#283). RGB pictures are tagged with the ICC's
  sRGB profile, shipped in the package and written once per file; grey pictures and CMYK JPEGs
  keep their device space. An output intent names the printing condition the CMYK twins were
  made for, `CGATS21-2-CRPC6`, by its registry identifier, without embedding its profile. Every
  page blends its transparency in CMYK, and the file says it is not trapped. No PDF/X
  conformance is claimed: no free tool can check it. A test holds every gallery PDF to the
  PDF/X-4 requirements the writer can meet, and the print how-to says what is missing and how a
  printer converts the file.
- **Panels that bleed past the trim** (#281). A page placement's `bleed: true` runs its frame out
  to the bleed line on every side that reaches the page's margin, `bleed: [top, left]` on those
  sides; no border is drawn there. The cast is staged in what the reader sees, out to the trim,
  and lettering keeps inside the frame as it was, so the trim cuts neither. Panel Core gains
  `open` and `lettering`, a Page Core frame `bleed`, each only where something bleeds. Gallery
  example 73 writes every form of the key.
- **A tinted palette prints in colour** (#280). Every colour the compiler owns has a CMYK twin
  under CGATS21-2-CRPC6 (GRACoL 2013), converted from its sRGB colour through the condition's
  ICC profile with littleCMS, relative colorimetric with black point compensation, and committed
  as `scenet.emit.cmyk`; `scripts/make_palette.py` generates it and `--check`s it, with the
  profiles in `scripts/profiles/` and Pillow as a pinned dev dependency. The print PDF draws a
  tinted mass, veil, rain and `warm` caption in its twin, lettering staying 100% black over it.
  `--mono` and `render_pdf(..., mono=True)` print the greys instead: the same file as the
  document's `palette: mono` twin. A colour none of the palette's prints its grey, with a note;
  the note that a tinted panel prints in its greys is gone. Greys follow the same condition: a
  grey prints on black alone at the K that prints its lightness there, read from black's ramp
  measured through the profile, where K = 1 − L printed far too light (`#707070` went from K 45%
  to 69%), so every PDF's greys move once. The tints and the ramp were checked against the
  profile, never on paper.
- **The fog and cloud veil in print** (#282). The print PDF drew no veil, and said so; it now
  carries the same noise the SVG's `feTurbulence` draws, computed by the compiler from SVG 1.1's
  reference algorithm and laid over the veil's ink as a soft mask, where the SVG paints it, at
  127 dpi. Where the reference code would divide by a zero gradient, the gradient stays zero, as
  Chromium keeps it. `scenet.emit.turbulence` computes it, in numpy, to the same bytes everywhere;
  `print_notes` no longer mentions the veil.
- **Live text in the print PDF** (#284). `scenet build --pdf --live-text`, `render_pdf(...,
  live_text=True)` and the playground's Print tab with live text on letter balloons and
  captions as text, so the words can be selected, searched and copied. Each face is embedded
  as a subset of the glyphs it draws, at its own glyph ids, and every glyph lands where its
  outline would, at the advance and kerning the solver measured. A face goes in only where
  its licence allows: the font's `OS/2` `fsType` is read as the OpenType specification says,
  and a face that may not be embedded, or a CFF2 one, keeps its lettering in outlines, with a
  note. Sound effects stay outlines. Outlines remain the default, and no PDF changes unless
  asked. `scenet.emit.pdf_fonts` carries a face; `FontMetrics` keeps its bytes and gives a
  character's glyph id.
- **The README shows the gallery's tour** (#243), as `scenet build` draws it, and links the
  Gallery page. The picture is fetched from GitHub by its full address, so PyPI's project page
  shows it too.
- **Every section of the language reference shows its construct** (#243): a picture of a gallery
  example, and a link to each example whose `doc:` names the section, on the Gallery page. A test
  holds every section to it, or to a written reason for showing nothing, such as Determinism's.
  The spec pack and the agent skill carry the same pictures and links.
- **Gallery examples 71 and 72** (#243). 71 is the language reference's complete example, a
  test keeping the two identical, so the reference can show what it compiles to. 72 shows one
  shore under each `horizon`, which no example showed before. Example 69 now reads about its
  puppet in the language reference's section on puppets of your own.
- **A Gallery page in the documentation** (#243), beside the tutorial: every example the
  playground offers, in its menu's order and under its groups, each with its summary, its
  pictures, a link that opens it in that version's playground, the page that explains it and
  its source. Each picture's alternative text is what its SVG says to a screen reader.
  `scripts/build_spec.py` writes it from the manifest, and a test fails if it is stale.
- **A picture of every gallery example, for the documentation** (#243). `docs/images/gallery/`
  holds each example drawn whole, as `scenet build` writes it: its pages, or else its strip, or
  else its one panel, with the picture it is lettered over written in. `update_golden.py`
  rewrites them with the goldens and a test holds each to its digest, so none can drift from
  what the compiler draws. The home page and the `palette` section show theirs from there.
- **How-to: Print a comic** (#80): a page's printed size and bleed, what prints in which ink,
  what print leaves out, and checking the plates with Ghostscript. The design decisions record
  why print is an emitter from Core rather than a converter, and the black-plate rule.
- **Print in the playground and the gallery** (#80). The playground's Print tab shows a
  document's print PDF in the browser's own viewer, with what print leaves out, and Download
  saves it. Gallery example 70 is a US comic page made for print, with its bleed.
- **`scenet build --pdf`** (#80) writes the document as one print PDF beside its SVGs, a
  PDF page per page or per panel, with what print leaves out said in notes. `-o` still names
  the SVG; a `.pdf` there is refused.
- **A page prints at a size, with a bleed** (#80). A page unit prints as a tenth of a
  millimetre, so the default page is 200 × 300 mm and a US comic is
  `size: [1682.75, 2603.5]`. `page: {bleed: 31.75}` runs the printed sheet 0.125 in past the
  trim on every side; nothing on the page moves, and a page without it is what it was. A
  panel can bleed into it since #281.
- **A print PDF, from Python** (#80): `render_pdf` draws a document as a PDF a printer
  takes. Lettering, balloon borders and every line are 100% black and overprint, so type stays
  sharp when the colour plates drift; the paper knocks out; greys are black tints; the night
  foreground prints rich black; a tinted palette prints its colours' CMYK twins (#280). A page
  unit prints as 0.1 mm. The file is byte-identical from run to run, with no date in it. Supplied
  pictures go in with their pixels unchanged: a JPEG and most PNGs as the file's own data, the
  rest decoded and stored uncompressed, alpha as a soft mask. `print_notes` says what print leaves
  out or changes, and names a picture that prints below 300 dpi.
- **A puppet of your own, from a document (#242).** A cast member names a `*.puppet.yaml` file
  by its path, relative to the document, as it names a font or a picture:
  `reference: puppets/pip.puppet.yaml`. So `scenet check` and `scenet build` read it beside the
  document, `--watch` rebuilds when it changes, the playground has **Puppet…** beside
  **Font…** and **Image…**, and the MCP server takes it in `files`, where `list_puppets` now
  describes it too. A reference that does not end in `.puppet.yaml` is a shipped puppet's name,
  as before, and Panel Core records the reference as written, for the camera as for the actor.
  A file that is absolute, missing or not a puppet is the new rule `puppet-file`: in the puppet
  file, at the key that is wrong, when the document is checked as a file, and on the line naming
  it otherwise. `scenet check` and `scenet build` refuse a puppet file given as a document.
- **`scenet schema --puppet`**, the JSON Schema for a puppet file, so an editor completes and
  checks a `*.puppet.yaml` as it does a panel. It is the model's own, plus every landmark
  required, `head_top` zero and a `standing_neutral` pose. The VS Code extension ships it for
  every `*.puppet.yaml`, the site publishes it beside `artwork.schema.json`, and a test fails
  if the site leaves off a schema the extension ships.
- **Pip, the gallery's own puppet (#242).** A child five heads tall, where alice and bob are
  both seven and a half, with a knot of hair, cast beside alice in example 69 in every pose and
  expression it has. The coverage test holds a puppet the gallery ships to that as it holds the
  shipped ones, and the spec pack prints it after its example.
- **The gallery writes the comic-script format in full (#241).** Six scripts, 63 to 68, each in
  a convention writers use: one kept in Markdown, a manga read right to left over two pages, two
  French planches that walk the shot ladder in abbreviations and in full, one written like a
  screenplay, and a letterer's script after Blambot's. Between them they write every word a cue,
  a caption or a sound may carry in parentheses, every French shot and angle, every keyword a
  heading or a label opens with, every directive, and the forms of line no table holds, from a
  heading in Markdown to a panel before the first PAGE. A new test reads them as the script
  frontend reads them, from its own tables and patterns, so a word or a keyword the frontend
  gains fails it until an example writes it. *Write a panel as a comic script* links each
  convention to its example in the playground.
- **A *Try it* link over a gallery example's try-this.** The playground puts it over the
  `# Try this:` comment, and it uncomments the line under it, `# ` and all, as one edit Ctrl+Z
  takes back. Deleting only the `#` by hand left a space too many, and a comic script, whose
  try-this ends its front matter, has no comment for Ctrl+/ to toggle.
- **The gallery shows what the checker and the compiler tell you (#240).** A new group,
  *What Scenet tells you*, has an example for every note: `word-limit`, `panel-count`,
  `looks-like-dialogue` and `dropped-relation` from `scenet check`, and from the compiler a
  camera that retreats, a tail that bends around a face, a mouth a picture's fit crops away,
  marks cut off by the frame, an inset over a face, a slant through a face, and a regular face
  standing in for the italic and bold italic ones a document did not name (examples 53 to 62,
  and 10). Each says what to change to make its note go away, and ends with a commented line
  that, uncommented, is an error located on that line. The manifest declares the notes each
  example gives under `notes:`, and the tests hold every example to exactly those: eight older
  examples gave `camera-retreated` without anybody checking, and now say so.
- **Every compile note has a name.** `CompileResult.compile_notes` gives each note with what
  kind it is — `camera-retreated`, `curved-tail`, `cropped-mouth`, `cropped-marks`,
  `inset-covers-face`, `slant-cuts-face`, `italic-stand-in` or `bold-italic-stand-in` — as a
  `CompileNote`, exported beside `CompileResult`. `notes` still gives the sentences, word for
  word: match on the name, which stays when a sentence is reworded.
- **The playground lists what `scenet check` notes**, each under its rule and a click away
  from its line, as an error is, then what the compiler noted, under its name. A check's note
  was a squiggle in the editor and nothing more.
- **The gallery writes every construct of the language, and a test reads it against the
  schemas (#239).** Eleven examples, 42 to 52: a font of your own (Comic Neue, in
  `examples/gallery/fonts/` with its licence), a sound pulled toward a zone from its source,
  the five zones between the corners, a description, staging spelled out as subject, predicate
  and object, a mass in front of the cast, a document of two pages with an inset read after its
  panel, leaving somebody out with `null`, a look at a voice from off panel, puppets that become
  a picture's figures, and a JPEG. `scripts/make_gallery_photo.py` paints the JPEG and encodes it
  itself. The coverage test now walks each document beside the published panel and scene
  schemas, so a word in a comment no longer passes it: every property, enum value, form and
  signed number they offer must be written, as must the removals the docs teach, every pose and
  expression of every puppet, a second page, and both picture formats.

- **The playground's gallery is a guided tour (#237).** It opens on a new example,
  `38-tour.scene.yaml`: one page lettered over both gallery pictures in colour, with posed
  puppets, figures a picture draws, a locale caption, a thought, emanata, a sound effect and an
  inset. The menu groups the examples by theme, Previous and Next walk them in that order, and
  under the editor each says in a sentence what it shows, with a link to the page of the
  documentation that explains it. `#example=<file>` opens a gallery example by name, a link
  that does not go stale as a `#src=` share link does when the example changes.
- **The playground shows every output (#238).** Depth, Mask, Pose, Boxes and Semantics tabs
  show the exports for image models of every panel of any document, side by side under each
  panel's name, made only while one of them is open. A **Screen reader** tab lists what a
  screen reader is given: every image and group the SVG names, nested, with its words. A
  **Files** tab shows the files beside the document: the gallery's pictures and artwork
  contracts, and the fonts and pictures you add. An **Output** menu letters with live text, as
  `--live-text` does, and shows a document of several panels as its pages, a strip, or each
  panel on its own. A document of several panels downloads its exports as one ZIP, each file
  named as `scenet build --conditioning` names it.
- **`scenet.emit.preview` draws the pose and the boxes** to be looked at: each actor's skeleton
  in OpenPose's colours, and each box labelled with its phrase in its region's colour in the
  mask. `scenet.emit.export.conditioning_archive` puts every panel's exports in one ZIP, the
  same bytes on every run and every platform.
- **The gallery manifest gains `groups:`, `start:`, and `group:`, `summary:` and `doc:` on
  every entry**, and its titles are short names. Entries are only ever appended, as its header
  now says: a playground draft remembers its example by position. The spec pack prints each
  example's summary under its title.
- **`scenet build --watch`** (#78) rebuilds when the source or compilation dependencies change,
  with debounced saves and recovery after failed builds. The optional `watch` extra installs
  the file-watching dependency.
- **The tinted ladder** (#244), the first step of the colour policy: the value ladder in
  colour, each value with the OKLab lightness of the grey on its rung, so that a panel drawn in
  it is, in monochrome, the panel drawn in greys. Each hour has a shadow hue at the foreground and
  an atmosphere hue at the sky, and the rungs move between them. `TINTED` in
  `scenet.solve.backdrop` is generated from those two ends by `scripts/make_palette.py`, and
  `scripts/setting_sheet.py --palette tinted` draws every place and weather in it.
- **`palette: mono | tinted`** (#244), what a panel is drawn in. `tinted` draws every value on the
  ladder (the masses of a setting, the veil and the rain) in its twin colour. `mono`, the default,
  is what every panel already was. It is written where `lettering` is: at the top of a panel, beside
  `panels:` for every panel, on one panel for that panel alone, or in a comic script's front matter
  or as `@palette:`. A panel may have its own, for a flashback in grey on a page in colour. Panel Core
  keeps every grey where it was and adds `colour` beside it (`fall_colour` for rain), with `palette`
  at the top, all left out in `mono`: no existing Core, SVG or export changes. Every decision is
  still made on the grey, so a tinted Core with its colours taken out is the mono one. The pose,
  boxes, depth and mask exports are the same in every palette, and the semantics names the palette
  when it is not `mono`. `Palette` is exported, and `colour_for` gives a grey's twin.
- **`scenet build --mono`** (#244) draws a tinted document as a black-and-white edition, without
  editing it: every value as its grey, and every panel, page and strip byte-identical to what the
  same document writes with `palette: mono`. `render`, `render_page`, `render_pages` and
  `render_strip` take `mono=True`, MCP `render` takes `mono`, and `PanelCore.as_mono()` gives the
  panel with its colours taken back out, which is the mono Core.
- **`tone: warm`** (#244), the yellow `locale` caption that #28 left out for want of a colour policy.
  Its value is the `day` row's atmosphere rung, `#eeeeee`, taken by index as `pale` and `ink` are,
  and it is lettered in ink. Under `palette: tinted` its box is drawn in that grey's twin, the pale
  yellow `#fef0a1`, which the ink reads on at 16:1. In `mono` it is the grey, which is what a
  black-and-white reprint does to a yellow caption. Panel Core records the yellow as the caption's
  `colour`, beside `fill`, and leaves it out in `mono`. `paper`, `pale` and `ink` stay neutral in
  every palette.
- **Colour in the gallery and the reference** (#244). Two gallery examples, *Every hour in colour*
  and *A flashback in grey*, join *A yellow caption*. The language reference has a `palette`
  section with both pages as pictures, and `warm` in the `tone` table. Panel Core's reference
  documents the colour keys, and the design decisions record why colour is a twin of value.

### Changed

- **CI measures coverage on Python 3.14 only.** The 90% branch-coverage gate stays on the Linux
  3.14 job; the 3.12, 3.13 and Windows jobs run every test, doctest and documentation example
  with `--no-cov`. Before 3.14, coverage cannot use `sys.monitoring` for branches, and its
  tracer made the required 3.12 job the one every pull request waited for. A test holds the
  workflow to it.
- **The fix for `puppet-file` names `scenet schema --puppet`** (#271), as the fix for
  `artwork-contract` names `--artwork`, and the asset-contract reference names the schema
  beside the puppet it shows. A test runs every `scenet schema` command a fix names, so a fix
  cannot point at a schema the command does not print.
- **`scenet build --watch` keeps one file watcher open** (#266), where it opened and closed one
  about ten times a second, and watches each folder without its subfolders: a document at the
  root of a project no longer has its `.venv` or `node_modules` watched. The watcher moves only
  when a rebuild reads other files, or a missing folder appears. A file is read and hashed again
  only once its size or modification time moves, so fonts and pictures are no longer reread on
  every poll, with or without `watchfiles`; touching a file still rebuilds nothing. A file
  written less than two seconds before a poll is hashed again at the next one, so a save that
  keeps both its size and its timestamp (FAT, some network shares) is still seen.
- **A note in the playground is styled as information**, neutral and marked ℹ, not as an
  orange warning: nothing is wrong when the compiler says what it decided.
- **The gallery's CI job drops the notes the manifest declares before code scanning**
  (`scripts/check_gallery.py`), so the examples that give a note on purpose open no alert. An
  error, or a note nobody declared, is still uploaded and still fails the job.
- **`lightness` and `contrast_ratio` refuse a colour** (#244) with a `ValueError`, rather than
  answer for it with a formula that is exact only for a neutral grey. Every decision the compiler
  makes from a value is made on the grey.
- **A ground, floor or stretch of water recedes in the depth export** (#227), instead of standing
  as one flat grey that a depth model reads as a wall. Each is a straight vertical ramp from its own
  step at the horizon to the farthest figure's step at the bottom edge, white when every figure
  is; a ceiling is the same ramp running up to the top edge. A flat surface's inverse depth is
  linear in screen height, so the straight ramp is the shape perspective gives. The ramp is never
  darker than its plane's step, so the painter's order holds, and never paler than a figure
  standing on it. A ground in the foreground plane stays flat, and so does every other kind. Each
  ramped region's paint names its step as the fallback. A hand-edited Core with no horizon has
  each surface recede from its own far edge.

### Fixed

- **A YAML document's `PanelSyntaxError` carries its rule and place** (#322). A fault
  validation found reached a caller with `rule=None` and `loc=()`, only the message saying
  what and where, though a comic script's error already carried both. Now `rule` and `loc`
  are those of the first fault, as `scenet check` orders them; a fault in a panel of a scene
  keeps its rule, and its `loc` starts at `panels` and the panel's name, as every other
  fault in a scene's does.
- **Build and check a comic in CI installs the current release.** Its workflow pinned
  `scenet==0.10.0`; it pins 0.12.0, and a test holds the pin, and the release the page says
  it was checked with, to the version in `pyproject.toml`.

- **The language reference states what the compiler does** (#319). `panel.size` was called
  required; it is `[1000, 1000]` when left out. The caption key table left out the `warm` tone.
  The shot-type reference said a panel may raise its footroom, which no key does: each shot
  sets its own. "Five authored layers" left out `lettering`, `palette`, `direction` and
  `description`, which the opening table now lists. The spec pack and the skill said two
  figures *need* a left-to-right order; the compiler orders them by `at:`, then by actor id,
  and the reference now says so and recommends stating the order with `left_of`. Issue
  numbers are gone from the page, and a test keeps them out.
- **The Python API reference renders** (#316). Every version of the site since v0.8 showed it
  as raw reStructuredText: `.. py:class::` as text, `sphinx_autodoc_typehints` noise, and
  doctests run together into one paragraph. Its pages called autodoc from MyST fences, which
  read autodoc's output as Markdown, so `objects.inv` held no Python object, none of the
  guides' `{func}` links went anywhere, and no page linked its source. Autodoc now runs in
  `{eval-rst}` fences, and docstrings are reStructuredText throughout: their nine Markdown
  tables are grid tables, and their Markdown headings, links and indented examples are rST.
  The documentation build now fails on a reference that reaches nothing (`nitpicky`), on raw
  markup on any built page, and on a name in `scenet.__all__` that `objects.inv` lacks. Each
  field is documented once: `undoc-members: False`, which Sphinx reads as on, is gone. Enum
  members stay; `__new__` on every `StrEnum` and pydantic's validators go. `Side`,
  `TypeSize`, `CoreImage` and `CoreModel` join their modules' `__all__`, and the ten modules no
  page documented are on the reference.
- **Every example works pasted into a fresh file, and every document shown compiles** (#317).
  Docstring examples ran in their module's globals, so 37 called what they document without
  importing it; each now runs with builtins only, and imports what it uses. Each Python block of
  a page runs in a namespace of its own, where two leaned on the block before. A public name is
  imported from `scenet`, which 19 docstrings imported from the module defining it. Every `yaml`
  and comic-script block in the documentation and the README is compiled as the document it
  shows: the README's comic script, and the how-to's first one, which named a cast they never
  declared, now carry their front matter, and the language reference's short examples are
  complete panels. A block that is only a part of a document says so in a caption, `Part of
  story.scene.yaml`, and comic scripts are fenced as `scenet-script`. A test fails on each of
  the four mistakes; `CONTRIBUTING.md` and the testing guide state the rule.
- **`except ScenetError` catches every error a public call raises** (#318), as `scenet.errors`
  promised and 34 plain built-in raises denied. Each keeps the built-in it was, so an `except`
  written for that still works. New, all importable from `scenet`:
  - `RenderError`, a `ValueError`: a renderer was not handed a font the Core was lettered in,
    a picture's bytes, or a panel a page places; was handed nothing to draw, or panels read two
    ways; or a picture print cannot carry.
  - `UnknownActorError`, a `KeyError`: `PanelCore.actor` and `PanelCore.speaker`, for a name
    the panel does not hold.
  - `FileReadError`, an `OSError` with the system's `errno`, `strerror` and `filename`, and
    `MissingFileError`, also a `FileNotFoundError`: every function that takes a path, for a
    file it cannot read.
  - `MalformedAssetError`, an `AssetError` and a `ValueError`: `load_puppet` for a file that
    is not a well-formed puppet, which was pydantic's `ValidationError`;
    `PuppetLibrary.from_directory` for a name declared twice; a font file that cannot be
    measured.
  - `CoreSyntaxError`, a `SourceError`: `PanelCore.from_json` and `PageCore.from_json`, which
    raised `json.JSONDecodeError` or `ValidationError`.

  `compile_book_file` and `compile_document` raise `SourceError` for an extension no frontend
  reads, and a document that is not UTF-8 is a `PanelSyntaxError` under rule `syntax`, where it
  was a `UnicodeDecodeError`. `UnknownPoseError` and `UnknownExpressionError`, which
  `PuppetSpec` already raised, are importable from `scenet` too. An `except
  pydantic.ValidationError` around `load_puppet`, or `except json.JSONDecodeError` around
  `from_json`, no longer catches; `except ValueError` does. Building a model yourself, such as
  `PanelIR(...)`, still raises pydantic's `ValidationError`, as `scenet.errors` now says. A test
  fails on any plain built-in raised where a caller could see it.
- **A right-to-left document without pages prints right to left** (#296). Its print PDF, one
  page per panel, did not say `/Direction /R2L`, which only pages read right to left wrote, so
  a reader laid it out left to right.
- **The playground's print PDF is the one `scenet build --pdf` writes** (#294). It carried the
  picture of a panel no page places, which nothing draws, and refused the whole document when
  that picture was one print cannot carry, such as a lossless JPEG. `render_pdf` now takes only
  the pictures of the panels it prints.
- **`scripts/build_site.py` builds on Windows.** It read the releases `gh` lists in the system's
  code page rather than in UTF-8, so a curly quote in a release's notes stopped the build
  before it downloaded anything.
- **The spec pack's pictures are on the site.** The language reference shows two pictures for
  `palette`, and the spec pack and the agent skill, which carry the reference with every link
  made absolute, linked them at `images/palette/` on the site, where nothing was: Sphinx serves
  a page's pictures from `_images/`. Each version of the site now serves `docs/images/` at
  `images/`.
- **Add your own character is rewritten around a puppet file a document casts (#242).** It said
  puppets have no expressions, though both shipped ones have ten, and its sample puppet named
  joints it never declared. It now shows the gallery's pip in full, as the file it is, says how
  to cast one from a document, the command line, the playground, MCP and Python, and lists every
  fault validation catches.
- **A fault in a puppet is said at the key that is wrong.** The checks of a whole puppet — a
  landmark out of order, a joint naming a parent that does not exist — reported it at the top of
  the file; each now names its key, worded as before.
- **A puppet must declare `standing_neutral`**, the pose a cast member gets when it names none.
  Without it every such member was `unknown-pose`, each on its own line, and nothing said the
  puppet was what was wrong; now it is one finding, at the puppet's `poses`.
- **`scenet check` reads the shipped puppets once per document**, as its reference always said,
  rather than once for every panel it checks.
- **A numbered line from somebody nobody draws is a line.** In a comic script,
  `1. PHONE (OP): Ring.` was read as prose, without a word, though `PHONE (OP): Ring.` is a
  line: a lettering item's number was set aside only before a cast member's cue. Somebody heard
  from off panel or in voice over need not be cast, numbered or not.
- **A line indented to match no line above it is said to be** (#261). PyYAML calls it
  "expected <block end>", which says nothing of the space too many or too few behind it;
  the message now says how far in the line is, and how far in the line it likely goes with
  is: deleting the `#` of a gallery example's try-this line and leaving its space, say.
- **A syntax error in a comic script's front matter is located** (#261): rule `syntax`, on its
  line of the file, where it was rule `invalid-field` on line 1, with line numbers counted
  from the front matter's first line.
- **The how-to on debugging a layout named two of the compiler's notes**; there are eight,
  now each in a table with what to do about it.
- **The scene schema accepts a `null` wherever `settle` applies one** (#239): `camera: null` on
  a panel of figures over one with a camera, as the docs teach, was underlined in an editor and
  compiled. Any key a scene reaches through mappings may now be `null`; a list entry is still
  whole. The panel schema is unchanged.
- **A member left out with `null` keeps the look at them while heard from off panel** (#258).
  `cast: {carol: null}` dropped the panel's own `bob looking_at carol`, with a
  `dropped-relation` note, even while Carol spoke `off_panel` there, and her `off_panel: true`
  ended on the side nearer her balloon. As with a comic script's `CAROL (OP)`, Bob now turns
  toward her side and her line ends on the side she was written to stand on; every other
  relation that names her still goes. In a script, `@cast: {CAROL: null}` beside `CAROL (OP)`
  is no longer refused as drawing her.
- **The contributor documents say what CI does** (#324). `CONTRIBUTING.md` lists every gate
  CI runs, `basedpyright` and the documentation build included, installs every dependency
  group, says what to regenerate when the output moves, and asks for the commit titles the
  history actually has rather than Conventional Commits; it and the maintainer guide link each
  other. Both, with `CLAUDE.md` and the design decisions, say to quote forward references,
  since the 3.12 floor needs it: two of them said the opposite. The design decisions call
  `basedpyright` blocking, as `ci.yml` has made it, and gain the section on the floor the
  install guide links. The maintainer guide has a row for every check a pull request runs.
  `SECURITY.md` says alpha, names the release that gets fixes, and covers what Scenet really
  reads and serves: `scenet mcp` over HTTP, fonts, pictures, artwork contracts, puppet files and
  paths that climb out with `..`. The pull request template asks for a CHANGELOG line and lists
  every generator; the bug report takes a scene, a comic script and the files a document names.
  Every kind in this file is one heading per release, and tests hold all of it to the
  repository.

## [0.12.0] - 2026-10-29

**Upgrading from 0.11.1.**

- **A font path written with `\` between folders is refused**, on Windows as everywhere else:
  write `/`. So is one holding a control character, which used to crash `build` and `check`.
- **`conflicting-setting` covers a picture too**: an `image` beside a `place`, `masses` or a
  `horizon`. Its SARIF description and help say so; a place beside masses is reported exactly
  as before. A panel that inherits a place and names an image is refused the same way; it
  writes `place: null` beside the image.
- **A comic script's prose is now read**, as its panel's description. A line of it holding a
  control character an SVG cannot hold, which used to pass unnoticed, is reported at that
  line as `invalid-field`. `description` in a script's front matter is refused.
- **Every Panel Core gains `description`, and each balloon, caption and sound effect a
  `label`.** Nothing else in it moves, and `format_version` stays 1: a Core without them is
  still valid and writes back byte for byte, but golden Core files of your own will need
  regenerating once. 0.11 refuses the new keys.
- **Every Panel Core gains `camera`; each actor `joints`, `features` and, when it looks at
  somebody, `looking_at`; a backdrop of masses `time` and, for a named place, `place`** (#72).
  Nothing else in it moves, no SVG changes, and `format_version` stays 1: a Core without them is
  still valid and writes back byte for byte, but golden Core files of your own will need
  regenerating once. Every gallery Core was compared with its 0.11.1 golden and differs by these
  keys alone. A panel whose cast a picture draws has no `camera`, and 0.11 refuses the new keys.
- **A balloon over its own speaker's body costs what it always should have** when the actor id
  is not the puppet's name (`ALICE: {reference: alice}`, `carol: {reference: alice}`). Such a
  speaker was charged as a bystander, so balloons drifted away from them. Three gallery
  panels letter differently, each balloon now beside its speaker: regenerate golden Cores of
  your own that cast an actor under another name.
- **`CaptionEvent.prefer` is `None` when it was not written**, where it used to read `top_left`:
  an unwritten zone is where reading starts, which the solver decides from `direction`. A caption
  is placed exactly where it was. Code reading it from the Python API takes `None` as `top_left`
  for a left-to-right panel.
- **`CastMember.reference` may be `None`**, for a member that is a figure a picture draws, and
  `CompileResult.camera` is `None` for a panel whose cast is all figures. Code reading either
  from the Python API narrows them first; `PanelIR.puppets()` gives every puppet's reference.
  A member that names neither a puppet nor a figure is reported exactly as before.
- **Every SVG's bytes change once**, to carry what a screen reader reads: a `role` and a `<title>`
  per panel, and `aria-hidden` on a page's own shapes. Nothing is drawn
  differently and lettering stays outlines. `--no-aria` (`aria=False`) gives back exactly the
  SVG written before, for a pipeline that post-processes it; debug overlays are unchanged.

### Added

- **Export a panel's staging for image models** (#72): `scenet build --conditioning` writes five
  files beside each panel's SVG — the pose as OpenPose COCO-18 JSON, a phrase and a box per
  figure as GLIGEN takes them, a depth map (stepped grey planes in painter's order, white near),
  an instance mask under the panel's own ids, where a character keeps its colour across panels
  unless another in the same panel has the same hue, and the semantics: camera, setting, cast
  with each character's mask colour, and lettering, as structure and never as a prompt. No model runs in Scenet: each is one more
  emitter reading Panel Core, text, JSON or SVG, byte-identical like the rest, and nothing is
  rasterised. The pose names left and right as OpenPose does, by the subject's side; a point
  outside the panel, an ear, or a joint a puppet does not name is `0, 0, 0`. Figures a picture
  draws have boxes and masks and no pose; a picture is the far plane; a panel read right to left
  exports the same pose, boxes, depth and mask. `render_conditioning` and `Conditioning` join
  `scenet.__all__`; MCP `render` takes `conditioning` (still five tools); the playground offers
  the five downloads for a one-panel document. See the how-to, "Export a panel's staging for
  image models".
- **`direction: ltr | rtl`, which way a comic is read** (#68): `rtl` for manga, read from the
  top right. It is the comic's progression, not its text's, and EPUB's word for it. Written once
  for the whole document — at the top of a panel, beside `panels:`, or in a comic script's front
  matter — and inherited by every panel; a panel's own, and a script's `@direction:`, are the new
  rule `panel-direction`. The editor's schema offers it. Panel Core and Page Core record it when it
  is `rtl`; a left-to-right Core is byte-identical and `format_version` stays 1.
- **A panel read right to left is lettered from the top right.** A balloon or caption may never sit
  above and right of one before it; a caption with no `prefer`, and a voice from off panel with no
  side named, start top right; every tiebreak between equal placements is mirrored, so the mirror
  image of a panel is lettered as the exact mirror of the original; and a generated description
  names the cast from the right. Nothing in the picture moves: figures, gaze, tails and sound
  effects are byte-identical, and `prefer:`, `at:` and named sides keep meaning places on the panel.
  The debug overlay says "read right to left".
- **Pages and strips read right to left.** Under `direction: rtl` a tier's first panel, or first
  column, is at its right; each frame is the one the tier reversed would have, so every panel
  keeps its size and its art, an inset keeps its corner and a slant leans as written. The pages of
  a document side by side (`render_pages`, the playground) and a strip start at the right, and every
  one is still written in reading order. A strip or a row of pages read two ways is refused.
- **Two gallery pages**, the same manga page read right to left and left to right.
- **`setting: {image: ..., fit: cover | contain}`**: a picture drawn elsewhere, behind the
  cast (#70). It is a backdrop of its own, so it is written instead of a `place` or
  `masses`, never beside them or beside a `horizon` (`conflicting-setting`); a `fit` with
  no image is `invalid-field`. A panel that inherits a place writes `place: null` beside
  its image, and the editor's schema now accepts that `null`.
- **The picture is read from its PNG or JPEG header**, beside the document as a font is, and
  only its size is taken. `scenet check` reports a picture that is absolute, missing, not a PNG
  or JPEG, or turned by its EXIF orientation as the new rule `image-file`, without the solver.
  Text compiled with no folder may be handed the files it names instead: `base` takes a
  mapping from the path the document writes to the file's bytes, for fonts as for pictures.
- **The picture is placed, and Panel Core records it.** Centred, filling the panel (`cover`)
  or shown whole inside it (`contain`), never stretched. `backdrop.image` holds the path as
  written, the media type, a digest of the bytes, the pixel size, the fit in SVG's words and
  the rectangle it is drawn in; over a picture `backdrop.horizon` is left out. A Core of masses
  is byte-identical, and `format_version` stays 1. The picture costs a balloon nothing and does
  not move the camera, and a generated description names no place and no hour over it — only
  the weather drawn on top.
- **The picture is drawn**, as an `<image>` on the paper, under every figure and the weather,
  in the rectangle Panel Core placed it in. It is linked by `xlink:href` — Inkscape does not
  load plain `href` — to the path exactly as written, which resolves when the SVG is beside
  the document; `scenet build --embed-images` (`embed=` on every renderer) writes its bytes in
  as a `data:` URI instead, and `build` says so in a note when a link will not resolve. The
  debug overlay shows where it was placed. A new how-to, *Letter over your own art*, and a
  gallery example drawn over a picture the repository paints itself, under its own licence.
- **The MCP server's `validate`, `compile` and `render` take `files`**: the files a document
  names, by the path it writes, as base64. They stand in for the document's folder, read in
  memory, so a model can letter over a picture — or in a font — it sends; `render` embeds
  the picture. Still five tools.
- **The playground's Image… button** adds a `.png` or `.jpg` to the document's `art/` folder,
  for as long as the tab is open, and the preview and every download embed it. The VS Code
  preview embeds pictures too, since it is not drawn beside the document.
- **An artwork contract** declares the figures a supplied picture draws (#71): beside
  `art/p01.png`, `art/p01.art.yaml` gives each figure's `face` (a disc lettering may not
  cover), `mouth` (where a tail ends) and `body`, and `keep_out` regions lettering should stay
  off, all in the picture's own pixels, with the `size` they were measured on.
  `scenet schema --artwork` emits its JSON Schema, which the VS Code extension associates with
  `*.art.yaml` and the documentation site publishes beside the others. Panel Core records what a
  contract declares, mapped into the panel through the picture's fit: `figures`, beside
  `actors`, and the picture's `keep_out`. Both are left out when empty, so every Core reads and
  writes as before and `format_version` stays 1; the debug overlay draws each figure's face,
  mouth and body, and each keep-out.
- **Figures a picture draws, in the cast** (#71): `cast: {ana: {figure: ana}}` in place of
  `reference:`. The panel's picture's artwork contract says where each face, mouth and body is,
  and lettering is placed by the same rules as around a puppet: never over a declared face —
  anybody's in the picture, cast or not — tails aimed at the mouth, bodies and keep-out regions a
  cost. The camera and staging do not run. A cast figure a panel's picture does not draw is not in
  that panel. Four new rules, each from the cheap pass: `unknown-figure`, `artwork-contract`
  (reported in the contract when the document is checked as a file), `conflicting-cast` (a puppet
  and a figure at once, a puppet's key on a figure, a mixed cast, one figure played twice) and
  `figure-staging` (staging naming a figure, a camera over figures). A `cover` crop that cuts a
  speaking figure's mouth out of the panel ends its tail on the frame, with a note. `scenet check`
  and `build` refuse a `*.art.yaml` given as a document. The panel and scene schemas accept
  `figure`.
- **A gallery example of figures a picture draws**, `35-figures.scene.yaml`: a station
  platform painted by `scripts/make_gallery_figures.py`, with its artwork contract written from
  the same constants, lettered under `cover` and `contain`. Two of its three people are cast,
  the third is kept clear of all the same, and its timetable board is a keep-out.
- **Contracts travel with their picture.** The playground's Image… button adds a picture's
  `.art.yaml` beside it, cleaned to the same name so the two pair; the MCP server takes it in
  `files`, its instructions and `get_spec`'s characters part say so, and the spec pack prints
  the gallery's contract. Still five tools. A how-to, *Letter the people in your own art*.
- **A panel's `description`**: what it shows, in words, for a reader who cannot see it.
  Written as `description:` in YAML; in a comic script, the panel's prose is it — its lines
  one paragraph, Markdown's markers taken off — unless an `@description:` directive, kept
  exactly as written, says something else. It is carried and never interpreted, for
  accessible output to read (#76). It describes one panel, so it is never inherited: beside
  `panels:` or in a script's front matter it is refused as `unknown-key`, and a panel drawn
  `over:` another does not take its parent's.
- **Panel Core carries the words a panel is read in**, built in the pipeline so the emitter
  copies them. `description` is the panel's own, or generated from what it holds — `Medium
  shot. A street at night, in the rain. Alice, left, pointing, angry, looking at Bob; Bob,
  right, arms crossed, sweating.` — and every balloon, caption and sound effect has a
  `label`: who says it, how, and the words, `Bob, whispering: I know.` Read in `order`, they
  are the panel's text as its reader takes it. Generated text is templated English.
- **A screen reader can read the panel** (#76). Each panel is one image, `role="img"`, named
  by one `<title>`: the description, then every balloon, caption and sound effect in reading
  order — in the name, since a description alone is often not spoken, and nowhere else, since
  NVDA read a `<desc>` a second time. It needs no id, so panels inlined together in one page
  cannot name each other. A strip or a page is a named `role="group"` of its panels, in reading order.
  `scenet build --no-aria`, `aria=False` on every renderer and `aria: false` on the MCP server's
  `render` leave it all out. Checked with NVDA 2026.2 and Edge 155, and against Edge's UI Automation
  tree; results, and how to check with VoiceOver, are in the new how-to, *Make a panel a
  screen reader can read*.

### Changed

- **A page's SVG writes its panels in reading order**, insets included, since document order is
  what a screen reader follows. An inset used to be painted after every other panel to stay on
  top; now its parent is cut around the inset's ring instead, so an inset `read: before` its
  parent comes first and is still on top. The page looks the same, to within anti-aliasing along
  the rings; only a page with insets changes, and only its bytes.
- **The strip and the page place a panel's body**, built for them, instead of cutting it out of
  the panel's serialised SVG, which made the panel's first two lines something they silently
  depended on. Byte for byte the same.

### Fixed

- **A backdrop of more than ten masses is drawn back to front.** Mass ids are numbered back
  to front, and the painter's sort compared them as text, so `m10` was drawn before `m2`: ten
  walls and a window in one plane painted the window, one rung paler, out under the walls. Masses
  in one plane are now drawn in the order Panel Core lists them. No gallery panel has more than
  ten, and none changes.
- **A speaker is forgiven a balloon over their own body whatever the actor is called.** The
  placer half-weights the speaker's silhouette, and looked the speaker up by the puppet's name
  while the silhouettes are keyed by actor id. An actor called anything but its puppet, which
  every comic script's capitals are, was charged as a bystander: in the gallery's comic script
  a line moved to the far corner of the panel behind a tail bent outside it.
- **A font path with a backslash is refused on every system**, as `font-file`. Windows read
  `fonts\Comic.ttf` as a folder and a file, and every other system as one file name, so the same
  document lettered in its font on one machine and was refused on the next. Write `/` between
  folders.
- **A control character in a font path is a finding, not a crash.** `lettering: {font:
  "fonts/a\0.ttf"}` reached the file system, whose `ValueError` was not one the compiler
  reports, so `scenet build` and `scenet check` both ended in a traceback. Any control
  character in a declared path is now `font-file`, naming the character.
- **Mutation testing runs again.** `mutation.yml` installed only the `mutation` group, and the
  documentation site's tests need `docs`, so mutmut's clean run failed and no mutant was tried.
  It now installs every group, as CI's test jobs do.
- **The VS Code preview draws each figure with its own clip.** It inlines every SVG a build
  wrote into one page, and a page has one set of ids, so a second panel in a slanted tier was
  clipped by the first one's outline, and page 2's panels by page 1's frames. Each figure's
  ids, and every reference to one, now carry a prefix of their own.

## [0.11.1] - 2026-10-18

**The documentation site documents the release you install, and shows off its playground;
and two comic-script fixes.** The site's root now serves the latest release, `main` moves under
`/dev/`, and each minor version keeps its own path; the playground says which version it runs,
and the home page shows its example compiled, with a button to open it there. A full stop
now ends a PAGE heading, and no line of a comic script can stall the compiler.

**Upgrading from 0.11.0.** The language, the command line and the Python API are unchanged,
and so is every YAML document's output. A comic script changes only where a PAGE heading
ends in a full stop, as in `PAGE 7.` or `PAGE TWENTY ONE.`: see Fixed.

### Added

- **The documentation site documents what you install.** Its root, and every address
  already in use there — the documentation, the playground, `schemas/panel.schema.json`,
  `scenet-spec.md`, `llms.txt` — now serves the latest release, not unreleased `main`.
  `main` moves to [`/dev/`](https://creatoan.github.io/scenet/dev/), and each minor version
  from 0.8 stays online under its own path, such as
  [`/v0.10/`](https://creatoan.github.io/scenet/v0.10/), its playground running that
  release's compiler. A version switcher in the navbar keeps the page you are on. `/dev/` and
  older versions carry a banner linking to the same page in the latest. Pin a schema or the
  spec pack to a release by putting its version in the path:
  `…/scenet/v0.11/schemas/panel.schema.json` (#171).
- **Each release attaches its built site** as `scenet-X.Y.Z-site.zip`, built from the wheel
  it publishes, before PyPI. The site serves every version from these, unchanged. Releases
  0.8.0 to 0.11.0 have theirs backfilled.
- **The playground says which version it runs**, with the same version switcher as the
  documentation, keeping a shared document across the switch. On `main`'s and on an old
  release's it says so, with a link to the latest. Playgrounds built before this change,
  those of 0.11.0 and earlier, carry no switcher.
- **The documentation's home page shows its example compiled** — the file `scenet build`
  writes for it, kept current with the golden files — and a button opens that example in the
  playground. The navbar names the playground beside the sections, and every link to it
  opens the playground of the version being read.
- **Dependencies and code are watched by GitHub's own security tooling.** Dependabot alerts
  and security updates cover the dependency graph, which GitHub builds from `uv.lock` and both
  `package-lock.json` files, transitive dependencies included. A pull request adding a
  dependency with a high or critical vulnerability fails dependency review. CodeQL analyses
  the Python, the TypeScript and the workflows on every pull request, on `main` and weekly.
  Secret scanning rejects a push that contains a credential. See `SECURITY.md`.

### Changed

- **Every pull request checks the package as a release would.** CI's new Package job builds
  the sdist and the wheel, runs `twine check --strict` on them, smoke-tests the wheel from an
  empty directory, and builds the wheel again from the sdist alone, comparing the two. The
  smoke test is now one script, `scripts/smoke_wheel.py`, that the release runs too.
  Nothing is published: TestPyPI stays a manual rehearsal.

### Fixed

- **A full stop ends a PAGE heading, as it ends a PANEL one.** `Page 4B.` named its page
  `4B.` and `PAGE 7.` a page called `7.`; `PAGE TWENTY ONE.` and `PLANCHE 3.` were not
  read as headings at all, since `ONE.` and `3.` are not numbers, so their panels ran on
  into the page before. They are pages `4B`, `7`, `21` and `3` now. A full stop inside a
  label, as in `PAGE 3.5`, stays.

### Security

- **A comic script cannot stall the compiler with one crafted line.** The PAGE heading
  pattern backtracked exponentially on a line like `PAGE !-!-!-…(`: fifty characters took
  seconds, and each two more took four times as long. Found by CodeQL, which led to the
  rest: the PAGE, SFX, caption and cue-with-its-line patterns each let two parts take the
  same run of space, so a long gap was quadratic or cubic -- a caption line of sixty
  thousand tabs took twenty seconds, an SFX line with a note three minutes. Every line
  is now read in time linear in its length, so `scenet build`, `scenet check` (which the
  editor runs on open and save), the MCP server and the playground cannot be hung by a
  script. The patterns read every script as before, with one exception at the edge: in
  `PAGE A - .` the full stop now ends the heading, as it already did in `PAGE A .`,
  rather than ending the label.
- **The playground's DOMPurify is 3.4.17**, past two advisories affecting versions up to
  3.4.15 (GHSA-6688-9rhm-gjv2, GHSA-p98j-92pf-mc4p). It reaches the playground through
  monaco-editor, which pins an older version, so the override that lifts it is raised by
  hand: Dependabot's security update cannot do it.

## [0.11.0] - 2026-10-17

**Lettering, sound effects, and comic scripts as publishers write them.** A stressed word is
lettered in bold italic, every pair is kerned, the type size can be set, and an author can
letter in their own face. Sound effects are lettered into the picture in a display face. A comic
script may be written as Dark Horse publishes its format, or in French, with captions that carry
speech, voices from off panel, small type, and its PAGE headings laid out as pages; `scenet
check` gains notes, the first of them a publisher's word limits.

**Upgrading from 0.10.**

- **Every example's lettering shifts slightly.** Kerning makes most balloons and captions up to
  about 1.5% narrower, and where two positions had scored nearly equal a balloon may sit
  somewhere else. Golden files of your own will need regenerating once.
- **A few comic-script lines mean something new**, each listed under Changed: prose before the
  first heading is a title page, `PANEL ONE` is panel `1`, `Panel 1. A description.` is a
  heading, an all-caps `NAME: text` with NAME in the cast is dialogue, a bare `CAPTION` starts a
  caption, and `CAP`, `CAPTION` and `SFX` are reserved.
- **A comic script with PAGE headings now writes its pages**, and the panels on them are
  compiled at the size of their frames and lettered at the page's one size, so they look
  different; the front matter's `panel: {size}` now sizes only panels on no page.
- **`scenet check` can print notes** -- `file:line:column: note: rule: message` -- and exits 0
  when there are only notes. The MCP server's findings gain `level`, and `validate` calls a
  document with only notes valid.

### Added

- **`scenet check` reports notes as well as errors.** A note is a house limit rather than a
  contradiction: the document still builds, so a note never fails the check. The first is
  Dark Horse's word limit, `word-limit`: a balloon or caption over about 25 words, or a
  panel over about 50, in YAML and in comic scripts alike. Words are counted as lettered,
  so `--` and emphasis underscores add none, and sound effects are not counted.
  - In text, a note reads `file:line:column: note: rule: message`; an error's line is
    unchanged.
  - In SARIF, the level comes from the rule, in `defaultConfiguration` and in each result,
    so VS Code and the playground show a note as information.
  - `check` exits 1 only on an error, and prints `ok` for a document with only notes.
  - The MCP server's findings gain `level`, and `validate` calls a document valid when
    none is an error. (Part of #75)
- **Comic scripts in Dark Horse's published layout compile.** `PAGE ONE (five panels)` is a
  page heading whose count is checked against the panels under it, as the new
  `panel-count` note. `Panel 1. Alice and Bob on a corner.` is a panel heading with its
  description on the same line, and `Panel One` is panel `1`. A title page — the writer's
  name and address — may come before the first heading. Markdown's `## PANEL 2`,
  `**PANEL 2**` and horizontal rules are read as the headings and blank lines they mark.
  A cue with nothing said under it, and a name in capitals with a line under it on the
  title page, are `looks-like-dialogue` notes. `scenet build` prints these notes, and
  `Book.notes` carries them. (Part of #75)
- **Comic scripts read Dark Horse's lettering labels.** `CAP:` and `CAPTION` take their
  text from the line or the lines under them; Dark Horse's `CAP/ALICE` is a spoken
  caption by Alice, with the writer's quotation marks taken off so they are not doubled;
  `ALICE (V.O.)` is a voice over, lettered as a spoken caption. `ALICE: Hello.` is
  dialogue when Alice is in the panel's cast, and a `looks-like-dialogue` note otherwise.
  `(burst)` is a shout, several parentheticals are read together, and Blambot's numbered
  items, `1. ALICE:`, are read with their number set aside. (Part of #75)
- **`@over:` in comic scripts** writes a panel as a change to another, with the merge
  rules `over:` has in YAML: the panel inherits the other's directives, never its
  dialogue. `@over: 1` names panel 1 on the same page first, then the panel named `1`. A
  missing panel, a cycle or a panel over itself is one `composition` finding at the
  `@over:` line. (Part of #75)
- **Off-panel speech.** `say: {by: caller, text: "Open up!", off_panel: left}` is spoken by
  somebody nobody draws: the balloon's tail ends on the frame, on that side, or on the
  slanted outline of a slanted panel. `off_panel: true` lets the compiler take the nearer of
  left and right. The speaker is not in the cast, and one who is drawn cannot speak from off
  panel: the new error `off-panel-speaker`. Panel Core balloons gain `off_panel`, the side,
  written only when set, so no existing Core changes. (Part of #75)
- **`ALICE (OP)` in a comic script is off-panel speech**, as are `(OFF)`, `(O.S.)` and
  `(O.C.)`. Alice is left out of that panel's cast and of the staging that names her, each
  relation with a `dropped-relation` note, and her tail ends on the frame on the side she
  was written to stand, unless the cue names one, `(OP, right)`. A cue for somebody never
  cast, `PHONE (OP)`, works too. (Part of #75)
- **Small lettering.** `say: {..., size: small}` letters a line at three quarters of the
  dialogue size, in a balloon padded as the normal size would be: muttered, as Blambot
  describes it. A comic script's `(small)` and `(weak)` give it. (Part of #75)
- **French comic scripts.** `PLANCHE 1 (six cases)`, `CASE 2` and `VIGNETTE 2` are headings;
  `RÉCITATIF`, `CARTOUCHE` and `NARRATIF` are captions; `ONOMATOPÉE` is a sound effect;
  `LÉA : « Bonjour. »` is a cue and its line, with a no-break space before the colon. `(pensée)`
  is a thought, `(off)` and `(hors champ)` off-panel speech. `@shot:` and `@angle:` take the
  *échelle des plans* — `gros plan` is `big_close_up`, `plan rapproché épaule` is `close_up` —
  and *plongée*, *contre-plongée*. Both highlighters follow, and the gallery gains
  `33-planche.script`. (Part of #75)
- **A figure may look at somebody heard from off panel**: `bob looking_at carol`, where Carol
  speaks `off_panel: left`, turns Bob toward the left of the frame and aims his eyes out of it.
  With no side named, Carol is heard from the side Bob faces. In a comic script,
  `BOB looking_at ALICE` now survives `ALICE (OP)` instead of being dropped with a note.
  (Part of #75)
- **`null` leaves an inherited cast member out of a panel**: `cast: {bob: null}` in a scene's
  panel, under `over:` or over the scene's defaults, or `@cast: {BOB: null}` in a script. It
  follows JSON Merge Patch (RFC 7386), "If the value is null, remove". The staging relations
  that name him go too, each a `dropped-relation` note, and the JSON Schema accepts the `null`.
  (Part of #75)
- **French delivery words**, from the BnF's sheet on balloons: `(murmure)` and `(chuchoté)` are
  a whisper, `(cri)` and `(crié)` a shout, `(à voix basse)` small type. (Part of #75)
- **`compile_script`** compiles a comic script handed over as text, exactly as `scenet
  build` compiles a `.script` file. `scenet check --deep`, the MCP server and the
  playground now all go through it, rather than assembling a script each their own way.
  (Part of #75)

- **A stressed word is lettered in bold italic.** Write it between underscores, the way a
  script underlines it: `I _told_ you`. It works in dialogue and captions, in YAML and in
  comic scripts, and the word is measured in bold italic as well as drawn in it, so it
  widens its balloon by exactly as much as it is drawn wider. An underscore inside a word
  stays an underscore, and `\_` writes one anywhere. Emphasis that is opened and never
  closed is reported as `unbalanced-emphasis`, and a value starting with `*`, which YAML
  reads as an alias, now says to quote it. Panel Core gains `runs` beside `lines`, written
  only for a line with emphasis, so every existing panel compiles byte for byte as before.
  (Part of #74)

- The editor guide shows how to see `scenet check` findings in VS Code today: write them
  as SARIF and open the file with Microsoft's SARIF Viewer. (Part of #77)
- **The VS Code extension shows what `scenet check` finds**, as you open and save a panel,
  scene or comic script: an actor not in the cast, an ordering cycle, a pose the puppet
  lacks, which the schema cannot see. Each finding is underlined where it is and listed
  under Problems with its rule, linked to its explanation, and goes away when it is fixed.
  `scenet.checkDeep` adds `--deep`; `scenet.checkOnSave` turns it off. If `scenet` cannot
  be run, or crashes, a notification says so once rather than leaving the list empty.
  (Part of #77)
- The extension is now versioned with the compiler, starting at 0.10.0, so the `.vsix` on
  a release says which release it belongs to.
- **The VS Code extension highlights comic scripts**, as the playground does: headings,
  directives, captions, cues and their parentheticals, dialogue set apart from prose, and
  the front matter as YAML. Both highlighters are tested against one set of fixture
  scripts, which are themselves checked against the compiler's reading, so neither can
  drift from the other or from the format. (Closes #77)

- **Type size can be set**: `lettering: {size: N}` is the dialogue size in panel units,
  and captions keep their proportion to it. Set beside `panels:` it applies to every
  panel, so a whole page letters at one size you chose; on one panel, to that panel
  alone; in a comic script, in the front matter or an `@lettering:` directive. Left out,
  nothing changes. (Part of #74)
- **Letter in your own face.** `lettering: {font: fonts/Comic.ttf}`, or a file per face
  under `regular`, `italic` and `bold_italic`, sets the lettering in fonts the document
  names, read relative to the folder it is in -- never a system font, and never an
  absolute path. A face left out stands in from one given, and the compiler says so when
  that matters. Panel Core records each face by family, style and a digest of its bytes,
  never a path; the renderer is handed the fonts and refuses a panel whose fonts it was not
  given; `--live-text` names the family measured. A font that is missing, absolute or not
  a font is the new rule `font-file`, located at the face. The playground gains **Font…**
  to add a file for the session. Capitals stay as you type them, and Source Sans Pro stays
  the default; both are recorded. (Part of #74)
- **Scenet ships a display face for sound effects**: Bangers, by Vernon Adams, under the
  SIL Open Font License 1.1. No package carries it, so it is vendored inside the wheel with
  its licence beside it, recorded in `THIRD_PARTY_NOTICES.md`, and pinned by a test to the
  file in google/fonts. Nothing letters in it yet; sound effects will. (Part of #73)
- **Sound effects.** `- sfx: {text: BLAM, from: bob}` letters a sound into the picture in
  the display face, with no balloon: `small`, `medium` or `large`, turned by `rotate`, bent
  along an `arc`, and `hollow` for an open effect the art shows through. It is placed by
  candidates and cost near its source or in its `prefer:` zone, never covers a face, and
  is never given a coordinate. Balloons pay to cover it, as they pay for emanata, and no
  figure moves for it. It takes its number in the script's reading order without the
  geometric rule. Panel Core gains `sfx`, every letter already turned and placed; the
  debug overlay shows each one's footprint; `scenet check --deep` reports one with
  nowhere to go as `sfx-placement`; `lettering.font` can name a `display` face. Panels
  without one compile exactly as before. (Part of #73)
- **Sound effects in comic scripts**: `SFX: BLAM`, `SFX (BOB, large): KRAK` for its source
  and size, and Dark Horse's bare `SFX:` cue with the sound on the next line -- which used
  to be dropped as prose, or read as a character called SFX. An `SFX:` cue with nothing
  under it is reported rather than lost. The playground and the VS Code extension
  highlight them, and the playground colours an effect's `from:` as an actor. Sound
  effects are recorded in `docs/explanation/design_decisions.md` and `prior_art.md`.
  (Closes #73)
- **A comic script's PAGE headings lay its panels out on pages**, as a scene's `pages:`
  does. A page's panels go into tiers by a fixed rule — at most three tiers up to nine
  panels, an odd one alone in the middle tier — or by `@tiers: 2 1 2` written right after
  the heading. The front matter's `page:` sets the format; `pages:` there is an error, as
  is a `@tiers:` that does not add up or is written elsewhere, under `page-layout`.
  `scenet build` writes each page, with its Page Core and overlay. With it, every row of
  #75 is done: the spec pack, the Agent Skill and *Drive Scenet from a model* now say that
  Dark Horse's format and French scripts are read as written. (Closes #75)

### Changed

- **Comic scripts: what a few lines mean has changed** (Part of #75):
  - Prose before the first PANEL heading is a title page, not an error. A directive, a
    caption, a sound effect or a cast member's cue there is still one.
  - A panel numbered in words is named by its number: `PANEL ONE` is panel `1`, and
    `scenet build` writes `name.1.svg` for it rather than `name.ONE.svg`.
  - `Panel 1. A description.` is a heading; it was prose.
  - A line of three or more `-`, `*` or `_` ends a speech, as a blank line does; it was
    joined onto the speech.
  - An all-caps `NAME: text` with NAME in the cast is dialogue; it was prose. One in the
    middle of a speech starts a new balloon; it was joined onto the speech above.
  - A bare `CAPTION` line starts a caption whose text is under it; it was an error.
  - `CAP`, `CAPTION` and `SFX` are reserved, and cannot be a cast member's id.
  - A balloon's text in one pair of quotation marks is lettered without them.
  - A script with PAGE headings now writes its pages, `name.page-1.svg` and on, and the
    panels on them are compiled at the size of their frames and lettered at the page's
    one size, so they look different from before. The front matter's `panel: {size}`
    now sizes only panels that are on no page.
- **Lettering is kerned.** Pair adjustments are read from the font's GPOS `kern` feature,
  or a legacy `kern` table, and applied to measurement and to the glyph outlines alike, so
  what is measured is still exactly what is drawn. Every example's output changes once:
  most balloons and captions come out slightly narrower, by up to about 1.5% (a kern pair
  can loosen as well as tighten, so a few grow a little), and where two positions had
  scored nearly equal a balloon may sit somewhere else. `--live-text` relies on the
  renderer kerning as the compiler measured it, which browsers do by default. Checked pair
  by pair against HarfBuzz, which is a test dependency only. (Part of #74)
- The VS Code extension's comic-script grammar is generated from one definition of each
  kind of line, rather than hand-written with every heading spelled out in up to four
  places. Highlighting is unchanged. (Part of #75)

### Fixed

- **A `--` or `...` written apart from its word could be lettered alone on the last line**,
  or at the start of one: `the lamp is out --` broke before the dash. Blambot sets both with
  no space, so a dash or an ellipsis now stays with the word it is written against. The space
  is still lettered as written; no gallery example moves. (Part of #75)
- **A line between a PAGE heading and its first PANEL was filed into the panel before the
  page**: a speech there was spoken in the previous page's last panel. It now belongs to
  the page, and a speech there is an error, since it belongs to no panel. (Part of #75)
- **The playground took a YAML panel that opens with a `---` document marker for a comic
  script**, and a script written as Dark Horse asks, `Panel 1.`, for YAML. A script is now
  told by its fenced front matter or a panel heading in any of its forms. (Part of #75)
- **Spoken captions by two speakers were quoted as one run.** Consecutive `spoken`
  captions open a quote each and close only the last, but the run did not end when the
  speaker changed, so the first speaker's words were never closed. A change of `by` now
  ends the run. No shipped example moves. (Part of #75)
- **A comic-script directive written twice in one panel silently kept the second.**
  `@setting: {weather: rain}` and then `@setting: {place: docks}` lost the rain. The second
  is now `duplicate-key`, at its line, naming the first. An `@script:` directive, which the
  panel's cues used to overwrite without a word, is `duplicate-key` too. (Part of #75)
- **A fault in a comic-script panel kept neither its rule nor its line.** Everything
  validation found was reported as `invalid-field` at the PANEL heading: a speaker not in
  the cast, an unknown place, a bad `@shot:`. It now keeps its own rule (`unknown-actor`,
  `unknown-place`, ...) and points at the cue or directive that holds it. When a panel
  has several, the first in reading order is reported. (Part of #75)
- **A cue with an accented name lost its dialogue.** `HÉLÈNE` or `ZOË (whisper)` failed the
  cue pattern's A-to-Z capitals, so the cue and the line under it were filed as prose
  without a word. Any capital letter now starts a cue, in the compiler and in both
  highlighters. A script is also read composed (Unicode NFC), so a name a macOS editor
  stored as `E` and a separate accent matches the front matter's `É`. (Part of #75)
- **A comic script saved with a byte-order mark** was rejected for having content before
  the first PANEL heading: the mark hid the front matter. It is now ignored. (Part of #75)
- **Line numbers in a comic script's findings could be wrong** after a line holding a
  line separator, form feed or similar character, which Python splits a line at and an
  editor does not. Lines are now split at line feeds alone. (Part of #75)
- **The VS Code preview could not run `uv run scenet`**, the setting its README suggests:
  it ran the compiler from wherever VS Code runs extensions, its own install directory,
  where `uv` finds no project. It now runs from the document's workspace folder.
- **The VS Code extension could not run `scenet` from a path with a space in it**, such as
  one under `C:\Program Files`, though `scenet.executable` asks for an absolute path: the
  setting was split on every space. A part in double quotes now keeps its spaces.
- **A comic-script finding repeated its file in the message**, spelled as it was typed. Given
  an absolute path, `scenet check` wrote that path into its SARIF output, and the finding's
  fingerprint changed with the spelling. The location still names the file.
- **A SARIF fingerprint depended on how the file was named on the command line**, for every
  kind of document: `a.panel.yaml` and its absolute path gave two fingerprints for one
  result, so an editor and CI would have raised two alerts for one fault. It now uses the
  `uri` the result reports. A path given relative to the working directory, as CI gives
  it, keeps the fingerprint it had.
- **SARIF output did not say what a column counts.** SARIF 2.1.0 requires `columnKind` on a
  run with results, and without it an editor counting UTF-16 code units, as VS Code does,
  points one column further off past each emoji. It is now `unicodeCodePoints`.
- **A comic-script finding pointed at the first character of its line** in SARIF, which
  claimed a precision the parser does not have. Its region is now the whole line, so an
  editor or code scanning underlines the line.
- **The playground never coloured a comic script's `PAGE` and `PANEL` headings**, and the
  line after a cue with a parenthetical, such as `BOB (whisper)`, was not shown as dialogue.
  Monaco refused those three highlighting rules and dropped the lines without a word. The
  rules are fixed, and a test now runs them through Monaco's own lexer, where a refused rule
  fails.
- **The playground coloured a comic script by older rules than the compiler reads it by.**
  `Panel 1.`, `ALICE:` and `CAPTION: Later.` were shown as prose; a cue did not end the
  speech before it; and a `---` scene divider opened front matter that never closed,
  colouring the rest of the script as YAML. It now follows the script frontend line for
  line, and shared fixtures, checked against the frontend, hold it there.
- **Toggle Line Comment in a VS Code comic script wrote `//` lines**, which the format does
  not have: the compiler kept them as prose, or read them as dialogue under a cue. The
  extension no longer declares a comment syntax for scripts, as the playground never did.
- **`scenet check --format sarif` crashed on a caption that named a speaker it cannot
  have**, such as `by:` on a `locale` caption. Its rule, `caption-speaker`, had never been
  added to the catalogue, so writing the finding as SARIF, or returning it from the MCP
  server's `validate` tool, ended in a `KeyError`. The rule is now catalogued and
  documented, the finding points at `by:` rather than the whole caption, and a test holds
  every rule the compiler raises to the catalogue.

## [0.10.0] - 2026-10-10

**Pages.** A scene can now be laid out on pages -- tiers of panels, columns beside them,
insets set into corners and gutters that lean -- and `scenet build` writes each page beside
its panels. This release also closes more than twenty ways a document could lose something,
point at the wrong line, or end in a traceback, and the test suite now holds the compiler to
its promises with generated documents, golden outputs on every platform and weekly mutation
testing.

**Upgrading from 0.9.**

- **Some documents that compiled now refuse**, each for a fault that was losing something
  without a word: a key written twice in YAML, a panel named with an unquoted number, `.inf`
  or `.nan` anywhere, a control character in a line or an actor id, an inset that does not
  fit its panel, and two outputs that would be the same file.
- **Every panel with lettering renders slightly differently.** Glyphs are now drawn at the
  size they were measured, which at some sizes is 14% smaller than before; a strip's ids are
  prefixed by each panel's position; and `--strip` no longer writes a strip of one panel.
- **Some findings moved**: an unknown speaker is at `script.N.say.by`, a block-style key at
  its own line, a broken `over:` at the `over:`. Code that matched on the old paths, the MCP
  server's `where` included, needs updating.
- **A comic script that numbers its panels per page** now names them by page and panel
  (`2-1`), where before the later page overwrote the earlier one.

### Added

- **Pages.** A scene can lay its panels out with `pages:`: each page a list of tiers, each
  tier a list of panels, and a weight for each tier's height and each panel's width, shared
  out of what `page:`'s margin and gutters leave, the way CSS Grid shares a row. A panel on a
  page is compiled at its frame's size and nothing else changes about it, except that every
  panel on a page letters at one type size. (#66)
  - `scenet build` writes each page as `stem.page-<n>.svg`, with its Page Core and overlay
    under `--core` and `--debug`, and refuses a panel whose file would be a page's.
  - A new tier, **Page Core**, records where every frame is and the type height the page
    shares. `compile_book` returns the panels and the pages; `render_page` and
    `render_pages` draw them.
  - `scenet check` reports `scenet/page-layout` for a placement naming no panel, a panel
    placed twice, or no room left by the margin and gutters.
  - The published schema, the VS Code extension and the playground understand pages; the
    playground shows a document's pages side by side, and its Panel Core view holds the
    Page Cores. MCP `compile` returns each Page Core and `render` one SVG per page.
  - A gallery example, a how-to (*Compose a page*), and a prior-art entry on where the rules
    come from: Cohn's reading-order experiments, Peeters, Groensteen, CSS Grid.
- **Columns on a page**: a tall panel beside a stack. A tier can hold `columns:` in place of
  `panels:`, each column a stack of panels shared out by `height`, and a column of one panel
  spans the whole tier. A tier of columns is read down each column before across, as readers
  read a stack blocked by a tall panel. Two stacks side by side block nothing, readers go
  across them, and `scenet check` refuses them as `page-layout`. (Part of #67)
- **Insets**: a small panel set into a corner of another, drawn over it inside a ring of white.
  `insets:` on any placed panel takes a corner, a `size` (a fraction of the parent, at most a
  half) and `read: before` or `after`. Readers split about evenly over an inset, so its place
  in the reading order is written, never guessed: after its parent by default. (Part of #67)
  - The parent's art does not move. Its lettering keeps clear of every inset, as firmly as of
    a face, and its Panel Core records what it kept clear of as `exclusions`. A note says when
    an inset covers a face.
  - Page Core frames gain `inset_of` and `clearance`, and the page paints every inset over its
    parent whatever its reading order. Neither new field is written where it is unused, so
    every existing Core is byte-identical.
  - `scenet check` reports two insets that overlap as `page-layout`, located at the second.
  - The debug overlay draws what an inset covers. A gallery example, and a section of the
    *Compose a page* how-to.
- **Slanted tiers**: `slant` on a tier of panels leans every gutter in it, up to 30 degrees
  either way, for a beat that should not sit square. Neighbours share one cut, a gutter stays a
  gutter wide across it, and the tier's outer edges stay upright, so every frame is a convex
  four-sided shape. (Closes #67)
  - A slanted panel is staged in its bounding box and cropped to its `outline`, which its Panel
    Core and its Page Core frame record; its lettering stays inside the outline, a margin in. A
    note says when the cut runs through a face.
  - A rectangle writes no `outline`, so every existing Core and page is byte-identical.
  - `scenet check` refuses, as `page-layout`, a slant on a tier of columns, on a tier of one
    panel or on panels with insets, and one too steep to leave every panel some width.
- `scenet/duplicate-panel`, the finding for two panels in a script that would still share a
  name: `PANEL 1` twice on one page, or twice with no PAGE heading between them. It points at
  the heading that repeats. (#63)
- `scenet/duplicate-key`, the finding for a key written twice in one YAML mapping. It points
  at the second and names the line of the first. (#83)

- **Golden outputs, checked on every platform.** The gallery is built through `scenet build`
  in every CI job, Windows included, and the bytes on disk must match committed goldens: every
  Panel and Page Core in full, and a digest of every SVG. Two processes with different hash
  seeds, and a relative path against an absolute one, must write the same bytes, and no output
  may hold the path it came from. `scripts/update_golden.py` regenerates them. (#94)
- **Weekly mutation testing of the solver and the emitters.** `.github/workflows/mutation.yml`
  runs [mutmut](https://github.com/boxed/mutmut) over `solve/` and `emit/` every Monday and
  on demand, and reports every small edit to the code that no test notices, with the score in
  the job summary. A second job runs the property tests with fresh random seeds and 300
  examples each. Neither runs on pull requests or blocks a merge. mutmut is in its own
  `mutation` dependency group, so a plain `uv sync` does not install it. (#95)
- **The command-line reference is a tested contract.** Each command's options, choices,
  defaults and exit statuses, the frontends, and every behavioural sentence in
  `docs/reference/cli.md` are checked against the code in both directions, so neither can
  drift alone. Every rule has a document in `tests/rule_corpus/` that must produce exactly
  one finding of it. And the `scenet` commands in the documentation's shell examples now run
  in the test suite, as its Python examples already did. (#93)
- **Property-based tests for pages, scripts and broken documents.** Generated books are
  held to the documented reading order, worked out from the pages as written, to frames that
  stay inside the margins and clear of each other, and to sound SVG with ids unique across
  pages. Generated comic scripts lose no panel and no line. And a valid document given any
  one mistake from a catalogue of twenty-odd must get exactly one finding from `scenet
  check`, under the right rule and on the right line; arbitrary input must never get a
  traceback. The eight bugs they found are fixed above. (#92)
- **Property-based tests.** The checks a compiled panel must pass, which ran on five
  hand-written panels, now also run on panels Hypothesis generates: lettering inside the
  margin, off every face and in reading order against every earlier box; an SVG that
  parses, whose ids resolve and whose glyphs are drawn at their measured size; compiles
  that are byte-identical; Panel Core that round-trips; and `scenet check --deep` agreeing
  with the compiler. The examples are fixed, so a failure replays on every machine.
  `docs/maintainer/testing.md` explains the profiles and how to add a generator. (#91)

### Fixed

- **The same panel could compile to different bytes.** kiwisolver, which places the cast,
  keys its internal maps by object address, so the same layout solved twice could come back
  a few ulps apart. A coordinate derived from it that sat on a rounding boundary then
  printed as `247.95` in one compile and `247.96` in the next, in the same process. Solved
  positions are now snapped to a millionth of a unit as they leave the solver, far above
  that noise and far below anything the output shows. One gallery golden moves by 0.01 as a
  result. Found by the weekly Hypothesis exploration. (#117)
- **One mistake in a puppet part was reported six times.** A part is a bone (`from`, `to`,
  `width`) or a blob (`at`, `radius`), and a bone with a bad `width` was also tried as a blob,
  so pydantic listed five more errors about a blob nobody wrote, under paths naming its
  classes. A part is now checked only as the kind its keys say it is, at `parts.N.bone` or
  `parts.N.blob`, and a part with the keys of both kinds or of neither is one error that
  says what a part must be. The same fix #98 made for script entries. (#92)
- **A font with no character map raised `KeyError: 'cmap'`** from inside fontTools when
  passed as `metrics=`, instead of the `ValueError` that `FontMetrics` documents for a font
  it cannot measure text against. Found while triaging mutation testing. (#95)
- **`scenet build` could silently overwrite one output with another.** Only a panel named
  like a page was refused. A panel named `strip` replaced the strip, `x.debug` replaced panel
  `x`'s overlay, and two names differing only in case wrote one file on Windows and macOS.
  Every output is now planned before anything is written, and two that would be the same
  file, compared ignoring case, are a usage error: exit 2, nothing written. (Refs #93)
- **A panel name holding `/` or `\` made `scenet build` end in a traceback.** It is now a
  usage error, exit 2, saying why the name cannot be part of a file name. (Refs #93)
- **`--strip` wrote a strip of one panel** for a scene with a single panel, although the
  reference says it is ignored for one; only a document whose panel was called `panel`
  skipped it. A strip now needs more than one panel. (Refs #93)
- **An unknown speaker was located one step short of its `by:`.** The finding's path was
  `script.0.by`, which the document does not have -- a line is written `- say: {by: ...}` --
  so a script in block style was pointed at `- say:` rather than the `by:` line. The path is
  now `script.0.say.by`, as every other fault in a script entry has been since the verb picks
  the event, and the finding lands on the unknown name itself. The MCP server's `where` field
  for it changes the same way. (Refs #92)
- **Some findings pointed at the wrong line, or at no line at all.** A syntax error at the
  very end of a file -- a bracket never closed -- was put on the line after the last one,
  which an editor or code scanning cannot show. And a key whose value is a block, such as
  `panel:` with its fields beneath it, was located at the block's first field: a panel whose
  margin left no room pointed at `size:`, and a cast member missing `reference` at whatever
  key it did have. The first now sits at the end of the last line, the second at its key.
  (Refs #92)
- **A broken `over:` was located at the whole `panels:` block.** `scenet check` pointed a
  missing parent, a cycle or an `over:` that is not a name at the first line of `panels:`,
  wherever the fault was. It now points at the `over:` to change, and a missing parent's
  message names the panel that refers to it. (Refs #92)
- **A misspelled required key was reported twice.** `referense: alice` came back as an
  unknown key and as a missing `reference`, both at one place, for one mistake. When an
  unknown key closely matches a required key missing from the same mapping, `scenet check`
  and `build` now report one `scenet/unknown-key` finding, ending "did you mean
  'reference'?". An unrelated unknown key beside a missing one is still two findings. (Refs #92)
- **A staging sentence relating an actor to itself was filed under the wrong rule.**
  `alice left_of alice` came back from `scenet check` as `scenet/invalid-field`, although
  `scenet/reflexive-relation` exists for exactly this; the frontend rewrote the error and lost
  the rule. It is now reported as `reflexive-relation`, and `build` keeps the rule and location
  of every fault the frontend finds itself -- an unknown place too -- as `check` does. (Refs #92)
- **An inset could be drawn outside the panel it is set into.** An inset sits a gutter in
  from its corner, so in a panel narrower or shorter than that it landed over the next panel
  or the page margin, and `scenet check` said nothing. An inset that does not fit is now
  refused as `scenet/page-layout`, at the inset, saying what to change. (Refs #92)
- **A document nested a few hundred levels deep ended in a traceback.** PyYAML reads a
  document recursively, and Python's recursion limit is not a YAML error, so `scenet check`,
  `check --deep`, `build` and a comic script's front matter all ended in `RecursionError`.
  It is now reported as invalid YAML: "the document is nested too deeply to read". (Refs #92)
- **A control character in a panel wrote an SVG no XML parser accepts.** A `\x07` in a line
  of dialogue broke `--live-text` output, and one in an actor id broke the default output too,
  through its `id` attribute. XML cannot hold these characters even escaped, so a line, a
  caption or an actor id holding one is now refused as `scenet/invalid-field`, naming the
  character. Tab, line feed and carriage return are still accepted. (Refs #91)
- **A panel named with a number beside one named with a word crashed** `scenet check` and
  `scenet build` with a `TypeError` traceback. YAML reads an unquoted `1:` as a number and
  `null:` as nothing, and the names could not be sorted together. A panel's name is text, as
  a cast member's id already was, so each one that is not is now reported as
  `scenet/invalid-field` at the name, with the quoted spelling to use instead. (#92)
- **Lettering was drawn larger than it was measured.** Each glyph's scale, the font size over
  the font's units per em, was written to two decimal places like a coordinate. At size 35
  that is 0.035, written as 0.04, so every letter was drawn 14% larger than the width the
  balloon was sized for and its neighbours were spaced for. The scale is now written to six
  places, and a test holds every drawn glyph to its measured size. (#91)
- **An infinite or undefined number ended the interpreter.** `.inf` and `.nan` are valid YAML
  floats, and one in a panel's or a page's size, margin, height or width passed `scenet check`
  and then reached the solver, where kiwisolver stopped the process outright: no traceback,
  no message, no output. Every number a document, a puppet or a Panel Core holds must now be
  finite, and one that is not is reported as `scenet/invalid-field` at its key. (#91)
- **One mistake in a script entry was reported up to four times** by `scenet check`. A
  caption with `kind: narration` also came back as every reason it was not a `say`, all at
  the same place. The entry's verb now picks the event it is checked against, so the one
  real fault is reported, at the field it is in (`script.0.caption.kind`). A face mark in a
  hand-edited Panel Core is picked by its `mark` the same way. Entries built in Python
  without a verb are still accepted, and the published schema is unchanged.
- **`-o` naming a directory crashed** `scenet build`, `check` and `schema` with a traceback;
  `scenet build x.panel.yaml -o .` was enough. `build` now writes into a directory under the
  default name, as `cp` does. A directory is one that exists, or a path ending in `/`. `check`
  and `schema` write one file of their own, so they refuse a directory with a usage error.
- **`scenet check -o FILE` ignored `-o` in text format.** The findings went to the terminal
  and no file was written, although the reference said it wrote the report to the file. It
  now does, as it already did for SARIF. The file is empty when every document is valid.
- A mistake inside one tier of `pages:` was reported twice by `scenet check`. The second
  report said the list of tiers was empty, which it was not: pydantic also calls a tuple too
  short when one of its items fails. That echo is now dropped wherever pydantic's errors
  become findings.
- **Output was not byte-identical across platforms.** On Windows, every SVG, Core, overlay,
  strip and page that `scenet build` wrote had CRLF line endings, as did reports and schemas
  written with `-o` and `scenet schema` redirected from stdout. The same build on Linux
  wrote LF. Everything is now written as UTF-8 with LF everywhere. A SARIF report printed to
  a Windows console no longer fails on a character outside its code page. CI now runs the
  test suite on Windows as well, where a test checks the written bytes.
- **A comic script could lose panels and dialogue without saying so.** Three cases, none of
  which raised anything. (#63)
  - **Panel numbers that start again on each page** overwrote each other, so
    `PAGE ONE / PANEL 1 / PANEL 2 / PAGE TWO / PANEL 1` compiled two panels. Publishers' script
    formats number panels per page, so this is the common case. When numbers repeat, every
    panel is now named by its page too: `PANEL 1` under `PAGE TWO` is `2-1`, written to
    `name.2-1.svg`. Spelled-out pages are named by their number. A script that numbers
    straight through keeps its names.
  - **Dialogue wrapped onto a second line** lost that line. A speech now runs to the next blank
    line, joined with spaces. Prose written directly under dialogue with no blank line between
    them now joins the speech; a line that looks like a cue still starts a new one.
  - **`PANEL 1:`** named the panel `1:`, and `scenet build` wrote `name.1:.svg`, which Windows
    cannot hold. `PANEL 1:` and `PANEL 1.` both name panel `1` now.
- **`--strip` let figures spill out of their panels, and repeated every id.** A shot crops
  the body at the frame, and a panel on its own hides the rest behind its `viewBox`; in a
  strip nothing clipped, so bodies drew into the gutter. Each panel is now clipped to its
  frame, overlay included, so a panel looks the same in a strip as alone. And every id is
  unique: each panel's ids, and the references to them, are prefixed by its position (`p1-`,
  `p2-`), never by its name, which could not be kept safe inside `url(#...)`. The strip's
  output changes; a single panel's is byte-identical. `render` and `render_debug` take an
  `id_prefix` for this, empty by default. (#64)
- **Reference documents disagreed with the code in eight places**, now each true again and the
  first three held there by a test. (#65)
  - `shot_types.md`, the normative one, said `angle` moved the eye-line. It has always
    scaled headroom (×0.5, ×1.0, ×1.6), as the code, the IR and gallery 03 say.
  - The puppet example in `asset_contract.md` used fields the contract never had, so a
    puppet written from it would not load. It is now a complete puppet that does.
  - The rule table in `cli.md` lacked `unknown-place` and `conflicting-setting`.
  - The constraint table in `language.md` had panel bounds as required and ordering as
    strong; it is the other way round, on purpose.
  - `BalloonKind` said speech and whisper balloons were ellipses and thought balloons
    clouds; they are rounded rectangles and an ellipse.
  - The editor guide claimed highlighting for `.script` files, which the extension does
    not have (#77). The comic-script guide said rain was not a construct (it has been since
    0.6.0), and the status page still listed tinted captions as planned and pages as
    untracked.
- **A key written twice in YAML lost the first without a word.** PyYAML keeps the last of
  two equal keys, so `cast: {alice: …, alice: …}` compiled one character and `scenet check`
  called it `ok`; the same went for panels, settings and a puppet's poses. Every YAML Scenet
  reads (panels, scenes, a script's front matter and `@` directives, puppet files) now
  refuses a repeated key, as the YAML specification says it should. A merge key's override
  is still allowed. Documents that compiled with a silently dropped key now fail; that is
  the fix. A puppet file that is not valid YAML is now an `AssetError` naming the file,
  rather than PyYAML's bare error. (#83)

## [0.9.0] - 2026-10-03

A release for maintainers: Scenet can now be listed in the MCP registry from a workflow. The
language, the compiler and the `scenet mcp` server are unchanged from 0.8.0.

### Added

- **A workflow lists releases in the MCP registry.** `mcp-publisher login github` cannot publish
  under an organisation namespace, because the registry's GitHub App is not installed on the
  organisation and `io.github.creatoan/*` answers 403 whatever the role. The new
  `.github/workflows/registry.yml` logs in with the workflow's OIDC token instead, which proves the
  namespace through the repository and needs no secret. Run it by hand for an existing tag, or set
  the repository variable `MCP_REGISTRY_PUBLISH` to have `release.yml` call it after each release.
  It checks that `server.json` names the tag's version and that the version is on PyPI before it
  publishes, and pins `mcp-publisher` to a version and a SHA-256. (#60)

### Fixed

- **The release guide advised `mcp-publisher publish --dry-run`, which publishes.** `publish` has no
  such flag, so an unknown one is ignored and the listing happens. The guide now says to use
  `validate`, which checks the manifest against the live registry and changes nothing. (#60)

## [0.8.0] - 2026-10-02

Models can now be told how to write Scenet, and can check what they wrote: a spec pack, an
Agent Skill and an MCP server. A comic's marks — sweat, dizziness, oaths, dust — join the
language, and diagnostics in comic scripts and shared casts now point at the right line.

### Added

- **Emanata: what a comic draws around a character.** A cast member takes `marks:`, a list
  from Mort Walker's *Lexicon of Comicana*: `plewds` (sweat flying off the head), `squeans`
  (dizziness), `grawlixes` (an oath, as a spiral, a star, a bolt and a hash) and `briffits`
  (the dust of a hasty exit). A list rather than a second `expression:`, because they compose
  — a character can be angry *and* sweating. Every puppet gets every mark; nothing new is
  declared per puppet. At `long_shot` each mark collapses to a dot, and a figure too small to
  have a face has none. (#21)
- **Marks cost a balloon space, and never move anybody.** They are drawn outside the head,
  where balloons go, so each mark has a zone that balloons and captions pay to cover —
  weighted above covering a body, with no discount for the speaker. They stay out of the
  hull, so staging, the camera and every figure are exactly where they would be without them,
  and a crowded panel still compiles. The camera makes no room for them either, so a mark
  cropped by a tight shot is reported in the compile notes. The debug overlay draws the zones.
- `scripts/contact_sheet.py --marks` renders every mark across the shot ladder, and the
  gallery gains `23-emanata.scene.yaml`.
- **A way to tell a model how to write Scenet.** The **spec pack** puts the language
  reference, the shot types, the comic-script format, the shipped characters, every
  diagnostic rule, the JSON Schema and the whole gallery in one file, published at
  [`/scenet-spec.md`](https://creatoan.github.io/scenet/scenet-spec.md) beside an
  [`llms.txt`](https://creatoan.github.io/scenet/llms.txt). It is what to hand a chat app
  that cannot run code, such as NotebookLM, which can then write a comic script for you to
  compile. [`skills/scenet`](https://github.com/creatoan/scenet/tree/main/skills/scenet) is
  an [Agent Skill](https://agentskills.io/home) for coding agents. All of it is generated from
  the compiler's own sources, and a test fails if a committed copy goes stale. (#11)
- **`scenet mcp`, an MCP server**, so a model can validate its own panel, read findings
  that name the rule, the line and the fix, and render the result with nobody relaying
  errors. Five read-only tools — `get_spec`, `list_puppets`, `validate`, `compile`,
  `render` — over stdio or Streamable HTTP, on protocol revision 2026-07-28. It needs the
  new optional extra: `pip install 'scenet[mcp]'`. A `server.json` describes it for the
  official MCP registry. (#11)
- [Driving Scenet from a model](https://creatoan.github.io/scenet/howto/drive_from_a_model.html),
  a how-to for each kind of client, and two entries in prior art: WordsEye, the ancestor of
  text-to-scene, and Gumin et al. 2025, the strongest argument against a declarative
  language, recorded for what it actually found. (#11)

### Changed

- **Panel Core actors gain `marks`, `emanata` and `emanata_zones`.** All default to empty, so
  `format_version` stays 1 and a Core document written before them still reads. Every actor
  now serialises the three keys, so a golden file captured against 0.7.0 will differ by them
  — and by nothing else: every example in the repository lays out byte-identically.

### Fixed

- **A comic script's line numbers counted from the end of its front matter**, not from the
  top of the file, so `scenet check` and the playground pointed several lines above the
  fault in any script with a cast block — which is nearly all of them.
- **A panel in a comic script that failed validation** — a misspelled `@shot:`, say — was
  reported at line 1 whichever panel it was. It is now reported at that panel's `PANEL`
  heading.
- **A bad name in a shared cast was reported once per panel**, every copy pointing at the
  panel rather than at the line that was wrong — in a comic script's front matter, all
  of them at line 1. A fault in a scene's defaults or a script's front matter is now
  reported once, where it is written. A panel's own mistakes still carry its name.
- **`scenet build` printed a traceback for a file with an unsupported extension**, and
  `scenet check` called the same file `ok`. Both now report it as a usage error, exit 2.
- **`scenet build foo.panel.yml` wrote `foo.panel.yml.svg`.** `.yml` is now named
  exactly as `.yaml` is: `foo.svg`.
- The command-line reference's `scenet check examples/gallery/*.yaml` examples failed,
  because the glob also matched the gallery's manifest. CI's gallery check now includes
  the gallery's comic script, which it had skipped.

## [0.7.0] - 2026-10-02

The playground became a place to work, the editor schema stopped rejecting valid
documents, and the project moved to the `creatoan` organisation.

### Added

- **The playground became a place to work, not just a demo.** The output zooms and pans —
  scroll or pinch about the pointer, drag, double-click for Fit or 100%, `+ - 0 1` and
  the arrows — and keeps the zoom while you edit. **Download** saves the panel as SVG or a
  2× PNG, the overlay, the Panel Core and the source, named as `scenet build` names them;
  `Ctrl+S` saves the source. Edits survive a reload, and **Share** copies a link that
  carries the whole document in its fragment, so no server is involved. A failed compile
  is reported by the same checker `scenet check` runs: each finding is a squiggle on its
  own line, and the list under the output jumps to it. Actors, staging relations and
  script verbs are coloured; Panel Core opens in a read-only editor with folding; the
  split between the panes can be dragged; the output can go full screen. The editor also
  shows the example at once instead of sitting empty while Python boots. (#45)
- `render_strip(..., debug=True)` lays out each panel's overlay where the strip puts the
  panel, so a scene has an overlay too. (#44)

### Changed

- **The project moved to [`creatoan/scenet`](https://github.com/creatoan/scenet).**
  GitHub redirects the repository, its issues and pull requests, and `git` remotes. The
  documentation and playground are now at
  [creatoan.github.io/scenet](https://creatoan.github.io/scenet/); **the old
  `azias.github.io/scenet` addresses do not redirect**, because GitHub Pages never does.
  If a YAML document names the schema, update its first line to:

  ```yaml
  # yaml-language-server: $schema=https://creatoan.github.io/scenet/schemas/panel.schema.json
  ```

### Fixed

- **The published JSON Schema rejected the syntax people write.** It described the IR,
  after the frontend has rewritten staging sentences, `- say:` wrappers, `place:` and
  partial scene overrides away — so 21 of the 22 gallery documents failed it, and the
  playground and the VS Code extension underlined lines that compiled. The new
  `scenet.schema` module puts each of those back; a test now validates every shipped
  example against the shipped schema. (#44)
- **The overlay wrote actor ids into SVG unescaped**, in an `id` attribute and in text
  labels. The playground puts that SVG into the page, so an actor id could close its
  attribute and add markup. Identifiers are now escaped as they already were in the
  panel itself. (#44)
- **`scenet check` reported a bad staging sentence or script entry against the whole
  document.** It now points at the entry — an unknown predicate, a malformed sentence,
  an unknown verb. (#44)

## [0.6.0] - 2026-08-27

Setting: a panel can now show where and when it happens — and a caption box can be
tinted to read against it.

### Added

- **The setting layer: a panel can show where and when it happens.** Every panel rendered
  figures on white; there was no `setting` block at all. Captions (0.4.0) shipped the
  cheap half of establishing place — a `locale` box can *say* `MIDNIGHT. THE DOCKS.` —
  and this is the expensive half.

  ```yaml
  setting:
    place: docks
    horizon: mid
    time: night
    weather: rain
  ```

- **Backdrops are described tonal masses, never drawn geometry.** Crisp architecture needs
  a vanishing point and this is deliberately a flat, orthographic compiler, so drawn
  buildings would fight the compiler's own model — soft masses have no perspective to get
  wrong. It is also how comics actually establish place: **notan** (Dow, *Composition*,
  1899) says place is read from the arrangement of masses rather than from rendered
  detail, and **aerial perspective** supplies the parametric rule — with distance, value
  contrast drops toward the atmosphere.
- **Twelve mass kinds, from COCO-Stuff supercategories** — `building`, `ground`, `plant`,
  `sky`, `solid`, `structural`, `water` outdoors, `ceiling`, `floor`, `furniture`, `wall`,
  `window` indoors. Taken from an existing taxonomy of *stuff* rather than invented, for
  the same reason the predicates came from Visual Genome. Not its leaf names: the real
  classes are `building-other` and `sky-other`, and nobody should have to type that.
- **Ten named places** — `alley`, `desert`, `docks`, `field`, `forest`, `mountain`,
  `office`, `room`, `shore`, `street` — each expanding into a mass list the author could
  have written themselves. That rule is what keeps a preset a library rather than a second
  opaque format, and it is enforced by a test. The expansion happens in the frontend, so
  the IR has no `place` field at all — the same treatment `alice left_of bob` gets.
- **`plane` reuses the existing painter's order** rather than introducing a second one.
  The three backdrop planes take negative depths; `foreground` takes one above the
  frontmost actor, so a foreground mass draws over the cast the way a silhouetted doorway
  does. Value follows from the plane and from nothing else, which is what keeps the notan
  reading literal.
- **`time` and `weather`.** `time` supplies the two ends of the value ladder rather than
  tinting a daytime panel, so `night` is a darker, narrower ladder — and the ladder stays
  monotonic in depth at every hour by construction. `weather` adds `fog` as a
  `feTurbulence` veil, and `rain` and `snow` as that veil plus falling marks.
- **`CoreBackdrop`** on Panel Core, carrying fully resolved numeric polygons and tone
  values — the same discipline as `capsules`, `blobs` and `face_marks`, so the emitter
  still makes no layout decision. Absent on a panel that says nothing about where it is,
  which is why this needed no `format_version` bump.
- **Masses are a soft cost for balloon placement, never an exclusion.** Balloons sit over
  backgrounds routinely; that is what a background is for. Covering one costs an order of
  magnitude less than covering a face, weighted so a foreground silhouette costs more than
  empty sky.
- **`scenet check` reports `unknown-place` and `conflicting-setting`**, each naming the
  field. A place and a mass list together is rejected rather than guessed at: a place *is*
  a mass list.
- **`scripts/setting_sheet.py`**, the calibration instrument — every place against every
  hour on one sheet, every weather on another. Whether three greys read as depth is not a
  question a test can answer, and four things moved because of what the first sheet showed.
- Gallery examples 19, 20 and 21, and a `docs/reference/language.md` section for the block.
- **Caption boxes can be tinted.** Captions shipped in 0.4.0 with four kinds and the
  typography that goes with them, and one value: `#ffffff`, hardcoded in the emitter. A
  `tone` key now chooses from a three-value palette.

  ```yaml
  - caption: {text: "Noon. Nothing for miles.", kind: locale, tone: ink}
  ```

  The failing case is the pale end, not the dark one. A caption box is opaque, so its
  lettering was never at risk — the text sits on the fill whatever is behind it. The
  *box* is what stops reading: against the ladder above, a white box on a noon sky is
  1.16:1, and only the stroke separates it at all.
- **The palette is rungs of the backdrop's own value ladder** — `paper` `#ffffff`, `pale`
  `#adadad`, `ink` `#090909`, the last two taken from the `day` row by index rather than
  restated, so lettering and backdrop cannot drift apart as either is tuned. `paper` is
  the default, so no existing panel moves. No free-form `fill:`, and no yellow: an open
  colour field would be this language's one open vocabulary, and the classic yellow
  `locale` box would be the first non-neutral value in the codebase.
- **`ink` inverts the lettering to paper** — reversed type — chosen by contrast in the
  solver and carried on `CoreCaption` as `fill` and `ink`. The same rule and the same
  reason as falling rain, and it leaves the emitter with no decision about which mark
  reads. Both fields are defaulted, so a Core document written before this still parses
  and no `format_version` bump was needed.
- **The lettering floor is enforced rather than asserted.** `contrast_ratio` in
  `solve/backdrop.py` measures WCAG relative luminance — the ladder is *spaced* in OKLab
  because that predicts even perceived steps, but legibility is *checked* against the
  published threshold. Every tone clears 4.5:1 against its own lettering, and every rung
  of every hour has at least one tone above 3:1 to sit on. This is the one visual rule in
  the compiler with an objective answer, so it is a test rather than a taste.
- Gallery example 22, a `tone` row and section in `docs/reference/language.md`, and
  `fill` / `ink` in `docs/reference/panel_core.md`.

- **`scenet check --deep`.** Runs the full compiler on any document that passes the
  cheap checks, to additionally catch `layout` and `balloon-placement` failures — the
  two rules in the catalogue that were in the catalogue but unreachable from `check`.
  Off by default: it costs a real compile, including font metrics, and `check` stays
  the cheap pass it is documented as unless asked otherwise.

### Changed

- **`long_shot` reframes noticeably wider, and `wide` with it** — headroom `0.14` → `0.28`,
  footroom `0.06` → `0.10`. `solve/camera.py` admitted the problem in a comment: with no
  environment to show, `long_shot` and `full_shot` crop at the same landmark and could
  differ only by a little headroom, so two rungs at the widest end of the ladder stayed
  degenerate. There is an environment now, so a long shot can mean what it says — the
  figure fills roughly two thirds of what a full shot does. **Every existing panel that
  asks for `long_shot` or `wide` renders smaller than it did.** The comment is gone and
  `docs/reference/shot_types.md` is updated.
- **`PanelSyntaxError` carries an optional `rule` and `loc`**, so a check the frontend
  performs itself can name a catalogue rule and a field instead of arriving as a generic
  `invalid-field`. Both default to nothing, so every existing raise is unchanged.
- **The determinism boundary is written down** in `docs/reference/language.md`: the
  contract is on the emitted SVG *text*, which stays byte-identical, and has never been on
  pixels. `feTurbulence` is reproducible by specification and browsers still agree only
  approximately on what to paint from it. Stated now, while adding the first feature that
  depends on it, rather than left for somebody to rediscover when a screenshot test flakes.
- `docs/explanation/prior_art.md`: shape grammars move from *future* to **load-bearing**,
  with the finding that no open-source Python CGA implementation exists — the reference one
  is commercial, inside Esri CityEngine — so the formalism is reused rather than a library.
  Notan, aerial perspective and COCO-Stuff are added as load-bearing; physically based sky
  models (Preetham, Hosek-Wilkie) are recorded as examined and rejected, since they solve a
  radiometric problem this compiler does not have.

- **`PuppetSpec.pose_angles` and `.expression_states` raise `UnknownPoseError` and
  `UnknownExpressionError`** on a name the puppet does not declare, rather than a bare
  `KeyError`. Both are also `KeyError` — following the precedent `UnknownPuppetError`
  already set — so `except KeyError` and the documented `Raises: KeyError` on both
  methods keep working unchanged.

### Fixed

- **`extreme_close_up` framed the forehead, not the eyes.** Its crop landmark (`eyes`)
  sits inside the face rather than at its edge, and the anchoring rule bottom-anchors
  every crop line — which put the eyes exactly on the panel's bottom edge and the rest
  of the eye region, and the whole face centre, below it. `extreme_close_up` now
  carries `footroom: 0.45`, the only lever that can move a crop line off the bottom
  edge; headroom cannot, because it shifts the figure down and shrinks it by exactly
  the same amount. `docs/reference/shot_types.md` explains why in the **Resolution**
  section, and the table now shows the footroom instead of `—`.
- **`scenet check` said nothing about an unknown `pose:` or `expression:`, then `scenet
  build` crashed with a bare `KeyError`.** The IR validates syntax and structure
  without knowing the puppet library exists, so `pose: smirking` passed every check and
  only failed once the solver tried to look it up. `check` now resolves every cast
  member's `reference`, `pose` and `expression` against the puppet library — reading it
  once per document, only when there is a cast to check — and reports `unknown-pose`,
  `unknown-expression` and (newly reachable from `check`) `unknown-puppet`, each with a
  `ruleId` and a location naming the field. This closes the `check`/`build` gap
  entirely rather than for two known bad field names: `--deep` (below) extends the same
  guarantee to `layout` and `balloon-placement`.

### Upgrading

Nothing was removed and no document stops compiling. Four things a caller should expect
to see move:

- **Every panel that asks for `long_shot` or `wide` renders smaller.** The two rungs at
  the wide end of the ladder were degenerate with no environment to show, and now that
  there is one they are not. This is the change most likely to be visible in your own
  panels.
- **`extreme_close_up` frames the eyes rather than the forehead.** Any panel using it
  renders differently, and correctly, for the first time.
- **Panel Core output has changed for any panel with a caption.** `CoreCaption` gained
  `fill` and `ink`, and `PanelCore` gained `backdrop`. All three are defaulted or
  optional, so a 0.5.0 document still parses and `format_version` did not move — but a
  golden file captured against 0.5.0 will differ.
- **Eleven names joined `scenet.__all__`** — `SettingSpec`, `Mass`, `MassKind`, `Plane`,
  `Spans`, `Horizon`, `TimeOfDay`, `Weather`, `PLACES`, `Place` and `CaptionTone`.
  Additions only; nothing was removed or renamed.

### Known limitations

- **A caption's tone is checked against the palette, not against the panel it lands in.**
  The contrast floors hold between every tone and every rung of the ladder, which is what
  makes them enforceable — but nothing warns you that *this* caption was placed over a
  foreground mass it barely separates from. The information is all present by the time
  the box is placed; the check is not written.
- **No yellow caption box.** The classic yellow `locale` box would be the first
  non-neutral value in the codebase, and the language has no colour policy to put it
  under yet. The three tones that shipped are neutral greys from an existing ladder.
- **A caption tone is per caption, with no panel-level default.** A letterer would set
  one once for a page; here you write it on each box that wants it.
- **A backdrop is tonal masses, and will not draw a specific building.** That is the
  design, not a gap — but it does mean `place: docks` gives you the docks in the way a
  thumbnail does, not in the way a background artist would.

## [0.5.0] - 2026-08-26

Faces: a character can now look like something.

### Added

- **Faces.** A character can now look angry, bored or asleep. `expression:` on a cast
  member selects one by name, exactly as `pose:` does — because a face is the same kind
  of thing as a body: a small closed set of arrangements a character can be in.
- **The odd part was that the face was already in the contract and simply never drawn.**
  The puppets declared `eyes` and `chin` landmarks and `eyes`/`mouth` anchors, `FaceSpec`
  reserved a disc no balloon may cover, and the emitter drew the head as one filled
  circle. This is the rendering that was missing, not new modelling.
- **Ten expressions, and they are a drawing convention.** `neutral`, `happy`, `laughing`,
  `coy`, `bored`, `scared`, `sad`, `angry`, `shouting`, `surprise` — Comic Chat's emotion
  wheel plus `surprise`, taken from a system that actually rendered faces for live
  conversations rather than from a psychology of emotion. They are the small closed set of
  faces comics draw, **not** a claim that a person feeling anger produces this face;
  Barrett et al. 2019 is recorded in `prior_art.md` so that claim is never reintroduced.
- **Feature points, named after MPEG-4 FDP groups** — brow, eye, nose, mouth — with a
  mapping to MediaPipe landmark indices in the asset contract. The groups are the reusable
  part; the standard's 66 displacements are a measurement, not a notation. No jaw: the head
  is a circle that does not deform, so a jaw group would have nothing to move.
- **`looking_at` finally shows on the face.** Pupils are aimed at whoever a character is
  looking at, using a vector computed after placement and stored as `CoreActor.gaze_aim`.
  The existing `gaze` was the head's forward direction — horizontal for every actor in
  every panel, since no pose rotates the head — so a pupil offset by it would have shown
  nothing that mirroring did not already show.
- **`CoreActor.face_marks`**, as sampled polylines and discs. Curves are sampled during
  compilation, so everything an expression does is a number in Panel Core and the emitter
  keeps making no decisions.
- **`scripts/contact_sheet.py`** renders every expression at every shot type onto one page.
  Whether a furrowed brow reads as anger at fourteen panel units is not a question a test
  can answer, and this is the instrument for answering it by looking.
- Two gallery examples: ten expressions across a scene, and a big close-up that is the
  first panel in the gallery to show a face at all.

### Changed

- **Level of detail.** Below a threshold face radius no features are drawn, because five
  of them inside a head a couple of dozen units across stop being a face and become a
  smudge. Panels large enough to show a face are unaffected.

### Upgrading

Nothing was removed and no document stops compiling. Two things a caller might notice:

- `CoreActor` gained `expression`, `gaze_aim` and `face_marks`. A panel whose puppets
  declare no features compiles exactly as before, but the shipped puppets now declare
  some — so **Core output for any panel using `alice` or `bob` has changed**, and a
  golden file captured against 0.4.0 will differ.
- `scenet.assets.contract` gained `Feature`, `FeatureSpec`, `ExpressionSpec` and the
  three state enums. They are puppet-authoring types and are not in `scenet.__all__`;
  `expression:` in a document is a plain name, as `pose:` is.

### Known limitations

- `extreme_close_up` frames the forehead rather than the eyes. The crop rule anchors a
  shot's landmark at the bottom of the frame, which is right for every rung except the
  tightest, where the landmark sits inside the thing being framed. Correct per
  `shot_types.md`, which is normative, and newly visible now that there is a face to
  look at.
- An unknown `expression:` is not reported by `scenet check` and fails the build with a
  bare `KeyError`, exactly as an unknown `pose:` has always done. Consistency was the
  deliberate choice; the fix belongs to the checker.

## [0.4.0] - 2026-08-26

Captions: a panel can now speak in its own voice.

### Added

- **Captions.** A panel can now state where and when it happens without a character having
  to explain it out loud, which is the thing writers are told not to do. `- caption: {text:
  "Midnight. The docks."}` in YAML, `CAPTION: Midnight. The docks.` in a comic script.
- **The four caption kinds are the letterers' own** — `locale`, `monologue`, `spoken` and
  `editorial`, from Blambot's *Comic Book Grammar & Tradition* rather than invented, as the
  predicates were taken from Visual Genome. Note for anyone who guessed otherwise:
  "narration" is not one of them.
- **Italic is a real face, not a skew.** The italic of the same family already shipped in a
  declared dependency, so the three italic kinds are *measured* in the face they are drawn
  in. A synthetic oblique would measure as the roman face and draw as neither, which is
  exactly the disagreement between solver and emitter the lettering tier exists to prevent.
- **Quotation marks are lettering, so the compiler applies them.** In a run of consecutive
  `spoken` captions each opens with a quote and only the last one closes — Blambot's rule,
  objective enough to test. They are added before measurement and carried through Panel Core
  in `lines`; marks added by the emitter would not fit the box drawn for them.
- **A caption may name an off-panel speaker.** `by` on a `spoken` caption is the one place
  in the language where an actor id is allowed not to resolve, and deliberately: somebody
  off panel is not in the cast, which is the whole point of saying they are off panel.
- **`PanelCore.captions`**, and a sixteenth gallery example.

### Changed

- **Balloons and captions are placed in one pass, sharing one reading order.** `order` now
  counts across both, so a caption written between two lines of dialogue takes the number
  between theirs. Placing every caption first would have been simpler and wrong — a caption
  written last would have imposed reading order on the balloons before it. Panels without
  captions are unaffected, which is why the Core format version did not move.

### Upgrading

Nothing was removed and no document stops compiling. A panel with no captions compiles to
byte-identical Core. Three things a caller might notice:

- `PanelCore` gained `captions`, and `CoreBalloon.order` is now a position in the panel's
  whole reading order rather than an index among balloons. They differ only once a panel
  has a caption in it, so anything reading `order` as "which balloon is this" wants
  `balloons.index(...)` instead.
- `scenet.__all__` gained `CaptionEvent` and `CaptionKind`.
- `solve.balloons.place_balloons` is now `place_script` and returns a `ScriptLayout`
  rather than a tuple of balloons. `scenet.solve` is internal and outside the versioning
  promise, but it is a name that existed and does not any more.

## [0.3.0] - 2026-08-26

Diagnostics a machine can read, and the deploy that had quietly been failing for a week.

### Added

- **`scenet check`** validates documents without compiling them, and exits non-zero if
  anything is wrong. It does not stop at the first fault: pydantic reports every field
  error at once, and several files are reported together, because whoever is fixing them
  — a person or an agent — wants the whole list rather than one round trip per mistake.
- **`--format sarif`** emits [SARIF 2.1.0](https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html),
  the OASIS standard GCC, Clang and MSVC emit and GitHub code scanning ingests directly.
  **This matters more than the published JSON Schema does**: the checks that catch what a
  generator actually gets wrong — every actor id resolving to a cast member, the
  `left_of`/`right_of` graph being acyclic — are `model_validator`s, and neither is
  expressible in JSON Schema at all. Structured diagnostics are what make a
  generate/validate/repair loop work.
- **A stable rule catalogue.** Every finding carries a `ruleId` such as
  `scenet/unknown-actor`, and those identifiers do not change across releases — a
  `ruleId` that moves silently closes every alert referencing the old one and opens a
  duplicate under the new one.
- **`scenet.diagnostics`** is a public module: `diagnose_source`, `diagnose_file` and
  `to_sarif` give the same findings without the process boundary.
- **CI checks the gallery** and uploads the result to code scanning, so a broken example
  becomes an annotation on the pull request that broke it.

### Changed

- **`ScriptSyntaxError` carries its line as a number**, not only inside the message text,
  so comic scripts get positions too. Lines only: a script line is prose, and a column
  would imply a precision the parser does not have.
- **`RuleViolationError`** is a new exported error type. It is raised only inside pydantic
  validators and never escapes as itself, so it deliberately does not inherit
  `ScenetError` — that would promise an `except ScenetError` clause could catch it.
- **CI builds the playground assets**, so a break there fails a pull request instead of
  the Pages deploy after merge.

### Fixed

- **Diagnostics now name the field rather than the document.** pydantic reports a
  model-level validator's location as `()` — the whole document — because a validator has
  no way to say which field it was unhappy about. The two checks that matter most both
  knew the exact path and had nowhere to put it, so an unknown speaker reported
  `at <root>`. It now reports `at script.0.by`, in the prose output as well as in SARIF.
- **The documentation site and playground had not deployed since `6a43750`.** The
  playground refuses a wheel older than the source it was built from — a guard that
  exists because a silently stale playground once cost an hour. Its freshness walk
  covered every file under `src/`, including `__pycache__`, and the Pages workflow builds
  the wheel *then* builds the documentation, where Sphinx `autodoc` imports `scenet` and
  the interpreter writes fresh bytecode. So every deploy compared the wheel against its
  own doc build and refused. `v0.2.0` shipped while this was broken.
- **The stale-wheel error now names the offending file.** "older than `src/`" pointed at a
  directory of four hundred files when the culprit was one nobody thinks about.
- **`scenet check` understands scene documents.** A `panels:` document validated as a
  single panel reported `panels` as an unknown key — a confident, wrong diagnostic on
  every valid scene file in the repository. Found while wiring the gallery into CI.

### Upgrading

Nothing was removed and no document stops compiling. Two things a caller might notice:

- Diagnostic messages for unresolved actor ids and ordering cycles now name a path
  instead of `<root>`. Anything asserting on the old `at <root>:` text will need updating.
- `scenet.errors.__all__` gained `RuleViolationError`.

## [0.2.0] - 2026-08-26

A correctness release for the shot ladder, and a pass over the things the project says
about itself. **Panels using `medium_full`, `long_shot`, `full_shot` or `wide` render
differently than they did in 0.1.0** — see below before upgrading.

### Changed

- **`wide` remains an exact synonym for `long_shot`**, and the gallery example now says so,
  so the two identical panels read as intentional rather than broken.
- **The playground moved above the fold** in `README.md` and `docs/index.md`, and the
  repository homepage points at it. It runs the real compiler under Pyodide and it was the
  last section of the landing page, below the licence in reading order.
- **`docs/explanation/status.md` gained a Planned section.** Its phase table stopped at 6,
  so everything in the tracker was invisible in the one document claiming to be
  authoritative. The tickets are listed without numbering them into phases, because that
  order is genuinely not decided.
- **`docs/index.md` names Diátaxis.** The four sections always followed it; saying so tells
  a contributor where a new page belongs.

### Fixed

- **Shots that show feet now actually show them.** The crop lands the `feet` *landmark* on
  the frame edge, but the drawing continues past it: the ankle sits exactly on that
  landmark and the shin is a round-capped stroke, so half its width fell below. At long
  shot that was nine panel units hanging outside a 560-unit panel — the one thing a long
  shot is defined by not doing. `ShotSpec` gains `footroom`, non-zero only for the shots
  that show feet. It is also right compositionally: a figure standing on the exact bottom
  edge reads as falling out of the panel rather than standing on anything.
- **`medium_full` and `cowboy` are no longer the same shot.** Both cropped at `mid_thigh`,
  so the ladder had nine rungs while claiming ten, and two adjacent panels in the gallery
  were identical for no reason a reader could see. Medium full — the three-quarter shot —
  cuts at the **knees**; the cowboy or American shot cuts at **mid-thigh**, a framing that
  comes from 1930s Westerns needing the holster in frame. Two tests asserted they were
  aliases, so the bug was pinned in place by its own test suite.
- **The normative shot-type table was wrong.** `docs/reference/shot_types.md` calls itself
  normative and claimed `long_shot` had a headroom of `0.60`; the code uses `0.14`. It also
  still listed `cowboy` as an alias. A test now parses that table and asserts every crop
  landmark and headroom matches the code — a specification nobody checks is a comment in a
  different file.
- **The language reference no longer says nothing works.** `docs/reference/language.md`
  opened by telling every reader — and every model retrieving it — that "at present,
  nothing compiles", which stopped being true at phase 1, while `status.md` two clicks
  away listed phases 0–6 as done and called itself authoritative. The more-read document
  was the wrong one.

### Upgrading

No document stops compiling and no API changed. What changed is geometry, so identical
input produces different SVG:

- `medium_full` crops at the knees rather than mid-thigh, drawing the figure smaller.
- `long_shot`, `wide` and `full_shot` reserve footroom, which reduces the space available
  to the figure and so its scale.

If you have committed `.core.json` or SVG output for panels using those shots, regenerate
it.

## [0.1.0] - 2026-08-23

First release. A comic panel goes in as a semantic description and comes out as SVG,
deterministically — constraint solving and computational geometry, with no generative
image model anywhere in the pipeline.

### The language

- **Panel documents** (`*.panel.yaml`): panel size and margin, camera shot and angle, a
  cast of characters with poses and anchors, staging relations written as sentences
  (`alice left_of bob`), and dialogue.
- **Sequences** (`*.scene.yaml`) with `over:` sparse override, borrowed from OpenUSD's
  composition arcs: a panel names a parent and states only what differs.
- **Comic script** (`*.script`), the format writers already use, with a YAML preamble for
  what a script has no way to say. Prose descriptions are preserved and never interpreted.

All three produce the same validated IR, so nothing downstream knows there is more than
one syntax.

### The compiler

- **Camera framing** from anatomical crop landmarks — the waist, the chest, the shoulders
  — rather than a fraction of panel height, so a shot type does not bake in one body and
  one pose. One camera and one scale per panel.
- **Actor placement** through a Cassowary solver, with priorities: non-overlap and declared
  ordering are required, panel bounds are strong, requested anchors are weak. A crowded
  panel lets a figure bleed off the edge rather than refusing to compile.
- **The camera retreats** when a cast will not fit across the frame, and says so, because a
  panel that is quietly not the shot you asked for is a panel you cannot debug.
- **Lettering** measured against real font metrics, with line breaking scored on the shape
  a letterer would choose. The font is a declared dependency, never a system lookup —
  determinism requires text to measure identically everywhere.
- **Balloon placement** by scored candidate search: a balloon may never cover a face, and
  reading order is a hard constraint checked against every predecessor rather than only
  the last one.
- **Tail routing** that stops at the face outline instead of the mouth anchor buried
  inside the head, and bends around an obstructing face when it must.

### Three tiers, all of them yours

```
*.panel.yaml  →  IR (scene graph)  →  Panel Core (.core.json)  →  SVG
```

Panel Core is a real, writable format rather than a hidden data structure: a layout can be
exported, read, diffed, hand-adjusted, and read back for emission.

### Tools

- `scenet build`, with `--core`, `--debug`, `--strip` and `--live-text`.
- `scenet schema`, generating the JSON Schema from the compiler's own models.
- A **browser playground** running the compiler unmodified under WebAssembly via Pyodide,
  with a Monaco editor fed that same schema, and fifteen worked examples. Entirely
  self-hosted: it makes no request to any other origin.
- A **VS Code extension** with schema-driven completion, validation and a live preview.

### The library

- `import scenet` exposes a curated public API: compiling, parsing, rendering, both
  intermediate tiers, the describing types, puppets and one error hierarchy rooted at
  `ScenetError`.
- Ships `py.typed`, so downstream type checkers read the annotations directly.

### Documentation

Structured on Diátaxis — tutorial, how-to, reference, explanation — and built with Sphinx.
**Every Python example is executed by the test suite**, so an example that omits an import
or has drifted out of step with the code fails the build.

### Security

- Identifiers and dialogue are escaped into their SVG attributes and elements. An actor id
  containing a quotation mark could previously close its own attribute, which is a
  scripting vector wherever the output is rendered inline.
- Dependency licenses are gated in CI against an explicit allowlist, checked against a
  runtime-only environment.
- Published to PyPI through Trusted Publishing with Sigstore attestations, so the
  repository holds no publishing credential of any kind.

### Known limitations

- Page composition — tiers, panels of varying size, the page-level reading path — is not
  built. `--strip` lays panels in a row and nothing more.
- There is no interpretation layer: a panel has no *style*, and figures render as
  wireframe puppets.
- Prose in a comic script is preserved but never interpreted. Describing rain does not
  produce rain.
- `long_shot` and `full_shot` crop at the same landmark, so with no environment to show
  they can differ only by headroom.

[Unreleased]: https://github.com/creatoan/scenet/compare/v0.18.0...HEAD
[0.18.0]: https://github.com/creatoan/scenet/compare/v0.17.0...v0.18.0
[0.17.0]: https://github.com/creatoan/scenet/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/creatoan/scenet/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/creatoan/scenet/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/creatoan/scenet/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/creatoan/scenet/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/creatoan/scenet/compare/v0.11.1...v0.12.0
[0.11.1]: https://github.com/creatoan/scenet/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/creatoan/scenet/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/creatoan/scenet/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/creatoan/scenet/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/creatoan/scenet/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/creatoan/scenet/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/creatoan/scenet/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/creatoan/scenet/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/creatoan/scenet/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/creatoan/scenet/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/creatoan/scenet/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/creatoan/scenet/releases/tag/v0.1.0
