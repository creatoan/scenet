# A document's own keys

Every document -- a panel, a scene, a comic script's front matter, a puppet file, an artwork
contract -- may say a few things of itself at its top: the language it is written in, the schema an
editor checks it with, and its title, rights and makers. A panel and a scene may also say which
language their words are in, and which kind of document they are. None of these is a panel's: beside `panels:`, they are not defaults any
panel inherits, and on a panel under `panels:` each is `unknown-key`.

```{scenet-example}
scenet: 1
$schema: https://creatoan.github.io/scenet/schemas/scene.schema.json
kind: scene
language: en
meta:
  title: The wait
  rights: CC BY 4.0
  identifier: urn:example:the-wait
  creators: [{name: Scenet contributors, role: writer}]
  date: 2024-05
cast:
  alice: {reference: alice, at: left_third}
  bob: {reference: bob, at: right_third}
panels:
  wide: {}
  close: {over: wide, camera: {shot: close_up}}
```

And any key that starts with `x-` is an [extension](#extension-keys), which Scenet ignores wherever
it is written.

## `scenet`

<!-- facts: scenet -->
The language the document is written in: the major version of the Scenet language, an integer, which is not the version of the package. Left out, it is 1. A document written for a later language is refused, with nothing else said of it.

| | |
|---|---|
| Where | The top of any document: a `.panel.yaml`, a `.scene.yaml`, an artwork contract, a puppet file. In a comic script: the front matter only |
| Type | a whole number |
| Values | 1 |
| Default | none |
| Since | 0.14 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`language-version`](../diagnostics.md#language-version) |
<!-- /facts -->

The language is Scenet's own version number, separate from the version of the package: a release
that only adds to the language, or fixes the compiler, keeps it. It is written as a whole number,
never quoted: `scenet: '1'` is text, and `invalid-field`, as are `scenet: 1.5` and `scenet: true`.
JSON has one kind of number, so `scenet: 1.0` is the number 1 to a JSON Schema, and to Scenet too.
It is written in [the page's example](#a-documents-own-keys).

A document written for a later language than this Scenet reads is not one of this language with
mistakes in it. So nothing else in it is checked, and `scenet check` says one thing,
`language-version`:

```text
x.panel.yaml:1:9: language-version: written for Scenet language 2; this is language 1. Compile it with a later Scenet, one that reads language 2
```

## `$schema`

<!-- facts: $schema -->
The JSON Schema an editor checks the document with: a path or a URL. Scenet reads its own schema, whatever this says.

| | |
|---|---|
| Where | The top of any document: a `.panel.yaml`, a `.scene.yaml`, an artwork contract, a puppet file. In a comic script: the front matter only |
| Type | text |
| Default | none |
| Since | 0.14 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field) |
<!-- /facts -->

An editor that reads JSON Schema, VS Code's YAML extension among them, takes `$schema` as the
schema to check the document with. The four Scenet publishes are in
[`editor/schemas/`](https://github.com/creatoan/scenet/tree/main/editor/schemas). Scenet itself
reads its own, whatever this names. It is written in [the page's example](#a-documents-own-keys).

## `meta`

<!-- facts: meta -->
What the document says of itself: its title, rights, identifier, creators and date. No other key is taken, `x-` ones excepted. The SVG of a page and the PDF hold it.

| | |
|---|---|
| Where | The top of any document: a `.panel.yaml`, a `.scene.yaml`, an artwork contract, a puppet file. In a comic script: the front matter only |
| Type | a mapping |
| Default | none |
| Since | 0.14 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`unknown-key`](../diagnostics.md#unknown-key), [`duplicate-key`](../diagnostics.md#duplicate-key) |
<!-- /facts -->

`meta` takes these keys and no other: any other is `unknown-key`, so a key of your own starts with
`x-`, as in `meta: {x-tool: draft}`, and is [ignored](#extension-keys). Every key may be left out. It is written in [the page's example](#a-documents-own-keys).

Every value is text, as everywhere in the language: `title: 1984` is the title `1984`. `true`, a
list or a mapping where text is expected is `invalid-field`, and so is text of nothing but white
space or holding a character an SVG cannot. Each text is at most 2,000 characters. Nothing is taken
from the clock: a document with no `date` has none.

What a document says of itself is written where whoever files it looks:

| Key | In the SVG of a page | In the PDF |
|---|---|---|
| `title` | The page's name, *The wait, 2/3*, and `dc:title` | `Title`, which a reader shows in place of the file's name, and `dc:title` |
| `creators` | Each name, `dc:creator` | `Author`, the names joined by `; `, and `dc:creator` |
| `rights` | `dc:rights` | `dc:rights` |
| `identifier` | `dc:identifier` | `dc:identifier` |
| `date` | `dc:date` | `dc:date`; never the date the file was made, which Scenet does not write |

`dc:` is [Dublin Core](https://www.dublincore.org/specifications/dublin-core/dces/): in the
`<metadata>` of a page's SVG, and in the PDF's XMP packet. A creator's `role` has no place in either,
so it is in the Book Core alone, as is everything else here. The SVG of one panel, and a strip, hold
none of it. In a puppet file or an artwork contract, `meta` is about that file, and reaches no
output.

## `meta.title`

<!-- facts: meta.title -->
The title of the work.

| | |
|---|---|
| Where | The top of any document: a `.panel.yaml`, a `.scene.yaml`, an artwork contract, a puppet file. In a comic script: the front matter only |
| Type | text |
| Default | none |
| Since | 0.18 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`limit`](../diagnostics.md#limit) |
<!-- /facts -->

The title of the work. It names each page, and the PDF. It is written in [the page's example](#a-documents-own-keys).

## `meta.rights`

<!-- facts: meta.rights -->
Who holds which rights in it: a copyright notice or a licence.

| | |
|---|---|
| Where | The top of any document: a `.panel.yaml`, a `.scene.yaml`, an artwork contract, a puppet file. In a comic script: the front matter only |
| Type | text |
| Default | none |
| Since | 0.18 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`limit`](../diagnostics.md#limit) |
<!-- /facts -->

A copyright notice or a licence, as one line of text. It is written in [the page's example](#a-documents-own-keys).

## `meta.identifier`

<!-- facts: meta.identifier -->
What identifies it, such as an ISBN or a URL.

| | |
|---|---|
| Where | The top of any document: a `.panel.yaml`, a `.scene.yaml`, an artwork contract, a puppet file. In a comic script: the front matter only |
| Type | text |
| Default | none |
| Since | 0.18 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`limit`](../diagnostics.md#limit) |
<!-- /facts -->

What tells this work from every other: an ISBN, a URN, a web address. It is written in [the page's example](#a-documents-own-keys).

## `meta.creators`

<!-- facts: meta.creators -->
Who made it, each by name, with the role of each: at most 100.

| | |
|---|---|
| Where | The top of any document: a `.panel.yaml`, a `.scene.yaml`, an artwork contract, a puppet file. In a comic script: the front matter only |
| Type | a list of mappings |
| Default | none |
| Since | 0.18 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`limit`](../diagnostics.md#limit) |
<!-- /facts -->

A list, each with a `name` and, if you like, a `role`, at most 100 of them. The order is
yours, and is kept. It is written in [the page's example](#a-documents-own-keys).

## `meta.creators[].name`

<!-- facts: meta.creators[].name -->
Their name.

| | |
|---|---|
| Where | The top of any document: a `.panel.yaml`, a `.scene.yaml`, an artwork contract, a puppet file. In a comic script: the front matter only |
| Type | text |
| Default | none: required |
| Since | 0.18 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`missing-field`](../diagnostics.md#missing-field), [`limit`](../diagnostics.md#limit) |
<!-- /facts -->

The name of a person or a studio. It is written in [the page's example](#a-documents-own-keys).

## `meta.creators[].role`

<!-- facts: meta.creators[].role -->
What they did, in your words: `writer`, `artist`, `letterer`.

| | |
|---|---|
| Where | The top of any document: a `.panel.yaml`, a `.scene.yaml`, an artwork contract, a puppet file. In a comic script: the front matter only |
| Type | text |
| Default | none |
| Since | 0.18 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`limit`](../diagnostics.md#limit) |
<!-- /facts -->

What that creator did, in your own words. It is kept in the Book Core. It is written in [the page's example](#a-documents-own-keys).

## `meta.date`

<!-- facts: meta.date -->
When it was made or published: a year, a month or a day, `2024`, `2024-05` or `2024-05-31`.

| | |
|---|---|
| Where | The top of any document: a `.panel.yaml`, a `.scene.yaml`, an artwork contract, a puppet file. In a comic script: the front matter only |
| Type | text |
| Default | none |
| Since | 0.18 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field) |
<!-- /facts -->

A year, `2024`, a month, `2024-05`, or a day, `2024-05-31`, written with or without quotes,
and only a day the calendar has: `2023-02-29` and `2024-13` are `invalid-field`, as are a
time of day and `01/05/2024`. It is written in [the page's example](#a-documents-own-keys).

## `language`

<!-- facts: language -->
The language the document's words are written in, as a BCP 47 tag: `fr`, `pt-BR`, `zh-Hant`. A screen reader pronounces them in it. Left out, no output says one. It says nothing of `scenet`, the version of the Scenet language.

| | |
|---|---|
| Where | A `.panel.yaml`; the top of a `.scene.yaml`. In a comic script: the front matter only |
| Type | text |
| Default | none |
| Since | 0.18 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`limit`](../diagnostics.md#limit) |
| In the gallery | [In its own language](../../gallery.md#in-its-own-language) |
<!-- /facts -->

The language your words are written in, for whoever hears them: a screen reader pronounces a French
balloon as French once the file says `fr`. It changes nothing that is drawn. It is not `scenet`, the
version of the Scenet language a document is written in.

It is a [BCP 47](https://www.rfc-editor.org/info/bcp47) tag: a code of two or three letters, `fr`,
then, when it matters, a script, `zh-Hant`, or a region, `pt-BR`. A private one starts with `x-`. It
is kept as you write it, and no list of languages is looked up, so a code nobody uses is accepted.
What cannot be a tag is `invalid-field`: `french`, `fr_FR`, a number, a flag, a list. A tag is at most
100 characters, and a longer one is `limit`. Norwegian needs no quotes: `language: no` is text.

The SVG of a panel, of a page and of a strip says it on its root, as `lang` and `xml:lang`, and the
PDF in its catalogue, as `/Lang`. The debug overlay and the depth and mask pictures do not. Left out, no output says a language: Scenet does not guess.

The words Scenet writes itself are in English. A name that is all Scenet's, *A page of 3 panels.*,
says so with `lang="en"`. A description Scenet generated is part of the panel's name, beside your
own words, and is read in your language: write each panel's
[`description`](description.md#description) yourself in a comic that is not in English. It is written
in [the page's example](#a-documents-own-keys).

## `kind`

<!-- facts: kind -->
Which kind of document it is: `panel`, or `scene` for one with `panels:`. A document is read by its shape whether it says or not, so one that says it is a scene and has no `panels:` is refused, as is the other way round. `book` is kept for a later version of the language.

| | |
|---|---|
| Where | A `.panel.yaml`; the top of a `.scene.yaml`. In a comic script: the front matter only, where it is `scene` |
| Type | a name |
| Values | `panel`, `scene`, `book` |
| Default | none |
| Since | 0.14 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`document-kind`](../diagnostics.md#document-kind), [`not-yet`](../diagnostics.md#not-yet) |
<!-- /facts -->

A document is read by its **shape**, whether it says its kind or not: one with `panels:` is a
scene, and one without is a panel. `kind` confirms it, so a document that says one thing and is
another is `document-kind`, at the `kind`: `kind: scene` with no `panels:`, or `kind: panel` with
them. A comic script is always a scene. `kind: book` is kept for a later version of the language,
which reads books, and is `not-yet`. It is written in [the page's example](#a-documents-own-keys).

## `include`

<!-- facts: include -->
Kept for a later version of the language, which will read one document into another. Refused until then.

| | |
|---|---|
| Where | A `.panel.yaml`; the top of a `.scene.yaml`. In a comic script: the front matter only |
| Type | nothing yet: only `null`, which is not writing it |
| Default | none |
| Since | 0.14 |
| Diagnostics | [`not-yet`](../diagnostics.md#not-yet) |
<!-- /facts -->

Kept for a later version of the language, which will read one document into another. Until then it
is `not-yet`, where it is written: a key that did nothing would lose what it holds without a word.
`include: null` is the key not written, as `null` is for any key. The
[page's example](#a-documents-own-keys) leaves it out.
[Book support and document inclusion](https://github.com/creatoan/scenet/issues/412) are tracked together.

## `defaults`

<!-- facts: defaults -->
Kept for a later version of the language. Refused until then: in a scene, a key written beside `panels:` is a default every panel inherits.

| | |
|---|---|
| Where | A `.panel.yaml`; the top of a `.scene.yaml`. In a comic script: the front matter only |
| Type | nothing yet: only `null`, which is not writing it |
| Default | none |
| Since | 0.14 |
| Diagnostics | [`not-yet`](../diagnostics.md#not-yet) |
<!-- /facts -->

Kept for a later version of the language, and `not-yet` until then. Today a default of a scene is
any key written beside `panels:`, which every panel inherits, as in [the page's example](#a-documents-own-keys).

## Extension keys

A key that starts with `x-`, in lower case, is an **extension**: a tool writes it to annotate a
document, and Scenet ignores it and everything under it. It may be written in any mapping of any
document -- at the top, in a panel, in a cast member, in a script entry, in a page -- and the JSON
Schemas take it everywhere too, holding anything.

```{scenet-example}
x-generator: storyboard-tool 3
cast:
  alice: {reference: alice, x-colour-note: red coat}
script:
  - say: {by: alice, text: Over here!}
    x-take: 2
```

`X-note`, in a capital, is no extension: it is a key like any other, and `unknown-key` unless the
language has it. In a comic script, a directive `@x-note: ...` is an extension too, and is neither a
directive nor the panel's prose.

So no [identifier](identifiers.md) starts with `x-`. Under `cast:` or `panels:`, a key that does is
an extension, never an actor or a panel: nothing can stage it, place it on a page, or be drawn
`over` it. Written as a value, `by: x-ray` is `invalid-identifier`. Any other mapping whose keys an
author chooses -- a puppet's poses, an artwork contract's figures -- is the same: an `x-` key there
is an extension, never a pose or a figure.
