"""Every syntax-error message, word for word (#579).

`test_safe_yaml.py` holds what each message must say and must not say, as words it contains.
That leaves a message free to gain stray text or lose a clause the words do not name, and a
change to the wording of a hint should be a decision, not an accident. So each document of
the gallery has its whole message here: what an author reads when it fails to parse.

The second table is documents of no use to an author -- broken in odd places, the way a
search for mistakes the first table does not make found them -- each one a place where a
change to the hint's code changes its words, and the first table's documents did not.

When a message is reworded on purpose, the tables move with it; read the diff as prose.
"""

import pytest
import yaml

from scenet.safe_yaml import describe, load

#: document -> the message `describe` gives for the error loading it raises.
_MESSAGES: list[tuple[str, str]] = [
    (
        "text: 'It's fine'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        'text: "He said "no" twice"\n',
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "script:\n  - say: {by: alice, text: 'It's fine'}\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        'script:\n  - say: {by: alice, text: "He said "no" twice"}\n',
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: 'x' y\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        'a: "x" y\n',
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: 'x' 'y'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: 'x'y\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: 'it''s' x\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: [a, 'b' c]\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        'a: [a, "b" c]\n',
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: {b: 'c' d}\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "staging: [a, b] extra\n",
        "more text follows the `]` that ends a value. Separate items "
        "with a comma, or if it is all one piece of text put the "
        "whole value in quotes",
    ),
    (
        "a: [b c] d\n",
        "more text follows the `]` that ends a value. Separate items "
        "with a comma, or if it is all one piece of text put the "
        "whole value in quotes",
    ),
    (
        "a: {b: 1} c\n",
        "more text follows the `}` that ends a value. Separate items "
        "with a comma, or if it is all one piece of text put the "
        "whole value in quotes",
    ),
    (
        "a: {b: 1} c: 2\n",
        "more text follows the `}` that ends a value. Separate items "
        "with a comma, or if it is all one piece of text put the "
        "whole value in quotes",
    ),
    (
        "a: [[1] 2]\n",
        "more text follows the `]` that ends a value. Separate items "
        "with a comma, or if it is all one piece of text put the "
        "whole value in quotes",
    ),
    (
        "a: [{b: 1} 2]\n",
        "more text follows the `}` that ends a value. Separate items "
        "with a comma, or if it is all one piece of text put the "
        "whole value in quotes",
    ),
    (
        "a: {b: [1] d}\n",
        "more text follows the `]` that ends a value. Separate items "
        "with a comma, or if it is all one piece of text put the "
        "whole value in quotes",
    ),
    (
        "a: 1\n|\n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "a: [1]]\n",
        "this `]` closes a bracket that was never opened: remove it, "
        "or put the whole value in quotes if it is text",
    ),
    (
        "staging: [a, b, ]]\n",
        "this `]` closes a bracket that was never opened: remove it, "
        "or put the whole value in quotes if it is text",
    ),
    (
        "text: x\n]\n",
        "this `]` closes a bracket that was never opened: remove it, "
        "or put the whole value in quotes if it is text",
    ),
    (
        "a: {}}\n",
        "this `}` closes a bracket that was never opened: remove it, "
        "or put the whole value in quotes if it is text",
    ),
    (
        "a: }\n",
        "this `}` closes a bracket that was never opened: remove it, "
        "or put the whole value in quotes if it is text",
    ),
    (
        "text: ]\n",
        "this `]` closes a bracket that was never opened: remove it, "
        "or put the whole value in quotes if it is text",
    ),
    (
        "- a\n- b\nc: d\n",
        "a `key: value` line follows `- ` list items that start at "
        "the same place, and a key cannot sit among list items. "
        "Start it further in to put it inside the last item, or "
        "further out to leave the list",
    ),
    (
        "script:\n  - a\n  b: 1\n",
        "a `key: value` line follows `- ` list items that start at "
        "the same place, and a key cannot sit among list items. "
        "Start it further in to put it inside the last item, or "
        "further out to leave the list",
    ),
    (
        "a:\n  - b\n  c: d\n",
        "a `key: value` line follows `- ` list items that start at "
        "the same place, and a key cannot sit among list items. "
        "Start it further in to put it inside the last item, or "
        "further out to leave the list",
    ),
    (
        "a: b\n- c\n",
        "a `- ` list item follows `key: value` lines that start at "
        "the same place, and a list cannot sit among keys. Start it "
        "further in to put it under the key it belongs to, or write "
        "the key before it",
    ),
    (
        "a: 1\n- b\n",
        "a `- ` list item follows `key: value` lines that start at "
        "the same place, and a list cannot sit among keys. Start it "
        "further in to put it under the key it belongs to, or write "
        "the key before it",
    ),
    (
        "- a: 1\n  - b\n",
        "a `- ` list item follows `key: value` lines that start at "
        "the same place, and a list cannot sit among keys. Start it "
        "further in to put it under the key it belongs to, or write "
        "the key before it",
    ),
    (
        "a: b\n: c\n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "a: [1, 2}\n",
        "this `}` does not match the `[` opened at line 1, column 4: a `[` is closed with `]`",
    ),
    (
        "a: {b: [1}\n",
        "this `}` does not match the `[` opened at line 1, column 8: a `[` is closed with `]`",
    ),
    (
        "a: {b: [1, 2}}\n",
        "this `}` does not match the `[` opened at line 1, column 8: a `[` is closed with `]`",
    ),
    (
        "a: [b, }\n",
        "this `}` does not match the `[` opened at line 1, column 4: a `[` is closed with `]`",
    ),
    (
        "a: {b: ]}\n",
        "this `]` does not match the `{` opened at line 1, column 4: a `{` is closed with `}`",
    ),
    (
        "a: {b: [c, d}]\n",
        "this `}` does not match the `[` opened at line 1, column 8: a `[` is closed with `]`",
    ),
    (
        "staging: [a, , b]\n",
        "a value is missing before this `,`: two commas in a row, or one straight after `[` or `{`",
    ),
    (
        "a: {b: 1,, c: 2}\n",
        "a value is missing before this `,`: two commas in a row, or one straight after `[` or `{`",
    ),
    (
        "a: [,]\n",
        "a value is missing before this `,`: two commas in a row, or one straight after `[` or `{`",
    ),
    (
        "a: {,}\n",
        "a value is missing before this `,`: two commas in a row, or one straight after `[` or `{`",
    ),
    (
        "a: [b, :]\n",
        "a value is expected here, but `:` cannot start one: write "
        "the value, or put the text in quotes",
    ),
    (
        "a: {: 1}\n",
        "a value is expected here, but `:` cannot start one: write "
        "the value, or put the text in quotes",
    ),
    (
        "a: [- b]\n",
        "a value is expected here, but `-` cannot start one: write "
        "the value, or put the text in quotes",
    ),
    (
        "a: [\n",
        "the text ends inside a `[` or `{` that is never closed: add the matching `]` or `}`",
    ),
    (
        "a: {\n",
        "the text ends inside a `[` or `{` that is never closed: add the matching `]` or `}`",
    ),
    (
        "cast: {ALICE: [\n",
        "the text ends inside a `[` or `{` that is never closed: add the matching `]` or `}`",
    ),
    (
        "a: [b\n",
        "the `[` opened at line 1, column 4 is never closed: add the matching `]`",
    ),
    (
        "a: {b\n",
        "the `{` opened at line 1, column 4 is never closed: add the matching `}`",
    ),
    (
        "a: [1, 2\nb: 3\n",
        "this is not valid YAML inside the `[` opened at line 1, "
        "column 4, which is still open here: check that items are "
        "separated by commas, that the `]` comes where it should, "
        "and quote any text that holds a `:` or a `,`",
    ),
    (
        "a: {b: 1\nc: 2\n",
        "this is not valid YAML inside the `{` opened at line 1, "
        "column 4, which is still open here: check that items are "
        "separated by commas, that the `}` comes where it should, "
        "and quote any text that holds a `:` or a `,`",
    ),
    (
        "text: Wait: what?\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        "of unquoted text. Put the whole value in quotes: text: "
        '"Wait: what?"',
    ),
    (
        "a: {b: c: d}\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        'of unquoted text. Put the whole value in quotes: b: "c: d"',
    ),
    (
        "a: [a: b: c]\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        'of unquoted text. Put the whole value in quotes: a: "b: c"',
    ),
    (
        "a: b\n  c: d\n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "a:\n  - b\n    c: d\n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "a: 'x\n",
        "the single quote opened at line 1, column 4 is never closed: end the value with another '",
    ),
    (
        'a: "x\n',
        'the double quote opened at line 1, column 4 is never closed: end the value with another "',
    ),
    (
        'a: "\\q"\n',
        "a backslash inside a double-quoted value starts an escape, "
        "and this one is not a valid one. Write `\\\\` for a "
        "backslash, or put the value in single quotes",
    ),
    (
        "cast: `a`\n",
        '"`" cannot start unquoted text. Put the whole value in quotes',
    ),
    (
        "cast: @a\n",
        "`@` cannot start unquoted text. Put the whole value in quotes",
    ),
    (
        "a: b\n@c\n",
        "`@` cannot start unquoted text. Put the whole value in quotes",
    ),
    (
        "a: %b\n",
        "`%` cannot start unquoted text. Put the whole value in quotes",
    ),
    (
        "cast:\n  alice: 'It's'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "script:\n  - say:\n      text: 'It's fine'\n      by: alice\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "cast:\n  alice: [a, b] extra\n",
        "more text follows the `]` that ends a value. Separate items "
        "with a comma, or if it is all one piece of text put the "
        "whole value in quotes",
    ),
    (
        "panel:\n  size: [1, 2]]\n",
        "this `]` closes a bracket that was never opened: remove it, "
        "or put the whole value in quotes if it is text",
    ),
    (
        "cast:\n  alice: {x: 1}}\n",
        "this `}` closes a bracket that was never opened: remove it, "
        "or put the whole value in quotes if it is text",
    ),
    (
        "a:\n  b: 1\n  c: 2\n d: 3\n",
        "line 4 is indented 1 space, which matches none of the "
        "blocks that are still open above it. YAML reads what "
        "belongs with what from indentation alone: if it goes with "
        "line 3, indent it 2 spaces",
    ),
    (
        "script:\n  - say: by: bob, text: hi}\n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "a: b: c, d: e]\n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "a: {reference: bob pose: x}\n",
        "a `,` may be missing before `pose:`, or the text holds a "
        "colon and needs quotes. Add the comma, or put the whole "
        'value in quotes: reference: "bob pose: x"',
    ),
    (
        'a: {text: "Hi." prefer: top}\n',
        "a `,` may be missing before `prefer:`, or all of it is one "
        "piece of text: add the comma, or put the whole value in one "
        "pair of quotes",
    ),
    (
        'text: "Hi." prefer: top\n',
        "more text follows the closing quote: put `prefer: top` on a "
        "line of its own, or put the whole value in one pair of "
        "quotes",
    ),
    (
        'text: "Read "Chapter: One" now"\n',
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "text: 'l'homme: oui'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        'a: {text: "Read "Chapter: One" now"}\n',
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: {text: 'l'homme: oui'}\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        'a: {by: "1984" text: "Big Brother is watching."}\n',
        "a `,` may be missing before `text:`, or all of it is one "
        "piece of text: add the comma, or put the whole value in one "
        "pair of quotes",
    ),
    (
        'text: "Hi." prefer: "top"\n',
        'more text follows the closing quote: put `prefer: "top"` on '
        "a line of its own, or put the whole value in one pair of "
        "quotes",
    ),
    (
        'text: "Hi." tone: "loud"\n',
        'more text follows the closing quote: put `tone: "loud"` on '
        "a line of its own, or put the whole value in one pair of "
        "quotes",
    ),
    (
        "text: 'Hi.' prefer: top  # don't\n",
        "more text follows the closing quote: put `prefer: top  # "
        "don't` on a line of its own, or put the whole value in one "
        "pair of quotes",
    ),
    (
        "text: 'It's: fine'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "text: 'l'homme: le #1'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "text: 'It's: number #1'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: {text: 'l'homme: le #1'}\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        'text: "Say "Next: now" #1"\n',
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "text: 'Hi.' prefer: top  # it's\n",
        "more text follows the closing quote: put `prefer: top  # "
        "it's` on a line of its own, or put the whole value in one "
        "pair of quotes",
    ),
    (
        "text: 'Hi.' prefer: top # 'a' #\n",
        "more text follows the closing quote: put `prefer: top # 'a' "
        "#` on a line of its own, or put the whole value in one pair "
        "of quotes",
    ),
    (
        "text: 'a'b: c #d'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: 'x'y: 1 # 'z\n",
        "more text follows the closing quote: put `y: 1 # 'z` on a "
        "line of its own, or put the whole value in one pair of "
        "quotes",
    ),
    (
        "a: {b: 'x' c: 'y'} # n\n",
        "a `,` may be missing before `c:`, or all of it is one piece "
        "of text: add the comma, or put the whole value in one pair "
        "of quotes",
    ),
    (
        "text: 'l'homme: 'oui''\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "text: 'It's: 'quoted' fine'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        'text: "Say "Next: "now"" ok"\n',
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: {text: 'l'homme: 'oui''}\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "text: 'a'b: 'c' d'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "text: 'Hi.' prefer: 'top'\n",
        "more text follows the closing quote: put `prefer: 'top'` on "
        "a line of its own, or put the whole value in one pair of "
        "quotes",
    ),
    (
        "text: 'Hi.' prefer: 'top' # n\n",
        "more text follows the closing quote: put `prefer: 'top' # "
        "n` on a line of its own, or put the whole value in one pair "
        "of quotes",
    ),
    (
        'text: "Hi." prefer: "top" # n\n',
        'more text follows the closing quote: put `prefer: "top" # '
        "n` on a line of its own, or put the whole value in one pair "
        "of quotes",
    ),
    (
        "a: {by: 'x' text: 'y'}\n",
        "a `,` may be missing before `text:`, or all of it is one "
        "piece of text: add the comma, or put the whole value in one "
        "pair of quotes",
    ),
    (
        "title: Staging, spelled: out\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        "of unquoted text. Put the whole value in quotes: title: "
        '"Staging, spelled: out". If what follows the comma is '
        "another key, put it on a line of its own",
    ),
    (
        "a:\n  b: One, two: three\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        'of unquoted text. Put the whole value in quotes: b: "One, '
        'two: three". If what follows the comma is another key, put '
        "it on a line of its own",
    ),
    (
        "title: Hi, there: you, now: go\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        "of unquoted text. Put the whole value in quotes: title: "
        '"Hi, there: you, now: go". If what follows the comma is '
        "another key, put it on a line of its own",
    ),
    (
        "a: {b: c, d: e: f}\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        'of unquoted text. Put the whole value in quotes: d: "e: f"',
    ),
    (
        'a: b\n"c d"\n',
        'line 2 starts with a `"`, which starts a quoted key, and no '
        "`:` follows it: the quote was never closed, or does not "
        'belong there. Remove it, or write `"key": value`; quote the '
        "whole text if it is a value",
    ),
    (
        "a: b\n'c' d\n",
        "line 2 starts with a `'`, which starts a quoted key, and no "
        "`:` follows it: the quote was never closed, or does not "
        'belong there. Remove it, or write `"key": value`; quote the '
        "whole text if it is a value",
    ),
    (
        'a:\n  - x\n  "y"\n',
        'line 3 starts with a `"`, which starts a quoted key, and no '
        "`:` follows it: the quote was never closed, or does not "
        'belong there. Remove it, or write `"key": value`; quote the '
        "whole text if it is a value",
    ),
    (
        'a: b\n"Hi" he said\nc: 1\n',
        'line 2 starts with a `"`, which starts a quoted key, and no '
        "`:` follows it: the quote was never closed, or does not "
        'belong there. Remove it, or write `"key": value`; quote the '
        "whole text if it is a value",
    ),
    (
        "a: b\n'x' 'y'\n",
        "line 2 starts with a `'`, which starts a quoted key, and no "
        "`:` follows it: the quote was never closed, or does not "
        'belong there. Remove it, or write `"key": value`; quote the '
        "whole text if it is a value",
    ),
    (
        "a: b\nc d\n",
        "line 2 has text with no `:` after it. Every line is a `key: "
        "value` pair, or a `- ` list item; quote any text that holds "
        "a `:`",
    ),
    (
        "a: b\nc\n",
        "line 2 has text with no `:` after it. Every line is a `key: "
        "value` pair, or a `- ` list item; quote any text that holds "
        "a `:`",
    ),
    (
        "panel: {size: [420, 560]}\ncast:\n  alice: {reference: "
        "alice}\nscript:\n  - say:\n      by: alice\n      text: Wait: "
        "what?\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        "of unquoted text. Put the whole value in quotes: text: "
        '"Wait: what?"',
    ),
    (
        "panel: {size: [420, 560]}\ncast:\n  alice: {reference: "
        "alice}\nscript:\n  - say: {by: alice, text: Wait: what?}\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        "of unquoted text. Put the whole value in quotes: text: "
        '"Wait: what?"',
    ),
    (
        "panel: {size: [420, 560]}\ncast:\n  alice: {reference: "
        "alice}\nscript:\n  - say: {by: alice, text: Hi\n",
        "the `{` opened at line 5, column 10 is never closed: add the matching `}`",
    ),
    (
        "panel: {size: [420, 560]}\nstaging: [alice left_of bob\n",
        "the `[` opened at line 2, column 10 is never closed: add the matching `]`",
    ),
    (
        "panel: {size: [420, 560]}\ncast:\n  alice: {reference: "
        'alice}\nscript:\n  - say: {by: alice, text: "Hi}\n',
        "the double quote opened at line 5, column 28 is never "
        'closed: end the value with another "',
    ),
    (
        "cast:\n  a: {x: 1}\n   b: {x: 2}\n",
        "line 3 is indented 3 spaces, which matches none of the "
        "blocks that are still open above it. YAML reads what "
        "belongs with what from indentation alone: if it goes with "
        "line 2, indent it 2 spaces",
    ),
    (
        "panel: {size: [420, 560]}\ncast:\n  alice: {reference: "
        "alice}\nscript:\n  - say: {by: alice, text: *told* you}\n",
        "a value that starts with '*' is read by YAML as an alias to "
        "an anchor, so quote the whole value. To stress a word, "
        "write it between underscores instead: _told_",
    ),
    (
        "panel: {size: [1, 1]}\ncast: @alice\n",
        "`@` cannot start unquoted text. Put the whole value in quotes",
    ),
    (
        "panel:\n\tsize: [1, 1]\n",
        "line 2 is indented with a tab, and YAML indents with spaces "
        "only: replace the tab with spaces",
    ),
]

#: document -> its message, for documents a search found.
_FOUND: list[tuple[str, str]] = [
    (
        "[a: b: c, d: e]\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        'of unquoted text. Put the whole value in quotes: a: "b: c"',
    ),
    (
        "a: \\{text\"*: 'l'homme: oui'}\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        "of unquoted text. Put the whole value in quotes: a: "
        "'\\{text\"*: ''l''homme: oui''}'",
    ),
    (
        "a: {#by: 'x' t@ext: 'y'}\n]",
        "this `]` does not match the bracket that is open: a `[` is "
        "closed with `]` and a `{` with `}`",
    ),
    (
        '\na: {\n"y"\n  x: 1\n',
        "this is not valid YAML inside the `{` opened at line 2, "
        "column 4, which is still open here: check that items are "
        "separated by commas, that the `}` comes where it should, "
        "and quote any text that holds a `:` or a `,`",
    ),
    (
        "a,: b: c, d:\n *e]\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        'of unquoted text. Put the whole value in quotes: a,: "b: c, '
        'd:". If what follows the comma is another key, put it on a '
        "line of its own",
    ),
    (
        "{a:: 'x' 'y'\n",
        "a `,` may be missing before `'y'`, or all of it is one "
        "piece of text: add the comma, or put the whole value in one "
        "pair of quotes",
    ),
    (
        "a*: b  c- : d\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        'of unquoted text. Put the whole value in quotes: a*: "b  c- '
        ': d"',
    ),
    (
        "%a: [\n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "a: [ b]:\n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "- a: b\n c d\n",
        "line 2 is indented 1 space, which matches none of the "
        "blocks that are still open above it. YAML reads what "
        "belongs with what from indentation alone: if it goes with "
        "line 1, indent it 2 spaces",
    ),
    (
        "a: {b: c,d: e  : f}\n",
        "a `,` may be missing before `e:`, or the text holds a colon "
        "and needs quotes. Add the comma, or put the whole value in "
        'quotes: b: "c,d: e  : f"',
    ),
    (
        "a: b\n c\n # n\n  x: 1\n",
        "line 4 is indented 2 spaces, which matches none of the "
        "blocks that are still open above it. YAML reads what "
        "belongs with what from indentation alone: if it goes with "
        "line 2, indent it 1 space",
    ),
    (
        " {b\n",
        "the `{` opened at line 1, column 2 is never closed: add the matching `}`",
    ),
    (
        " [,]\n",
        "a value is missing before this `,`: two commas in a row, or one straight after `[` or `{`",
    ),
    (
        "`a b\n",
        '"`" cannot start unquoted text. Put the whole value in quotes',
    ),
    (
        ",: 'x\n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "a: {b]\n",
        "this `]` does not match the `{` opened at line 1, column 4: a `{` is closed with `}`",
    ),
    (
        "[a: -{\n:",
        "this is not valid YAML inside the `[` opened at line 1, "
        "column 1, which is still open here: check that items are "
        "separated by commas, that the `]` comes where it should, "
        "and quote any text that holds a `:` or a `,`",
    ),
    (
        '"y"tex: \n',
        "more text follows the closing quote: put `tex:` on a line "
        "of its own, or put the whole value in one pair of quotes",
    ),
    (
        ": b\n  c d",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        'a": {b: ]}',
        "this `]` does not match the `{` opened at line 1, column 5: a `{` is closed with `}`",
    ),
    (
        "a: {[b, }\n",
        "this `}` does not match the `[` opened at line 1, column 5: a `[` is closed with `]`",
    ),
    (
        "\na: [b , }\n",
        "this `}` does not match the `[` opened at line 2, column 4: a `[` is closed with `]`",
    ),
    (
        "key: a: [,]\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        'of unquoted text. Put the whole value in quotes: key: "a: '
        '[,]"',
    ),
    (
        "a: [[a: b: ]\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        'of unquoted text. Put the whole value in quotes: a: "b:"',
    ),
    (
        "'x'a: 'x' 'y'\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: b', {b: 1}\n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "a: [{b: ]1 2]\n",
        "this `]` does not match the `{` opened at line 1, column 5: a `{` is closed with `}`",
    ),
    (
        'a:\n  - x\n "y"\n',
        "line 3 is indented 1 space, which matches none of the "
        "blocks that are still open above it. YAML reads what "
        "belongs with what from indentation alone: if it goes with "
        "line 1, do not indent it",
    ),
    (
        "a: [a, 'b' c:]\n",
        "a `,` may be missing before `c:`, or all of it is one piece "
        "of text: add the comma, or put the whole value in one pair "
        "of quotes",
    ),
    (
        "a: {b: c d:* e: f\n",
        "a `,` may be missing before `e:`, or the text holds a colon "
        "and needs quotes. Add the comma, or put the whole value in "
        'quotes: b: "c d:* e: f"',
    ),
    (
        "- a: 1key: \n  - b\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        'of unquoted text. Put the whole value in quotes: a: "1key:"',
    ),
    (
        "a: -{b: [1] d}\n # n",
        "this is not valid YAML: check that every quote and bracket "
        "is closed, that each line starts where the lines it belongs "
        "with start, and quote any text that holds a `:`",
    ),
    (
        "text: 'It's: number #1'\t\n",
        "a quoted value ends at its closing quote, and more text "
        "follows it here. To keep a quote inside the text, double it "
        "(`'It''s'` in single quotes) or wrap the value in the other "
        'kind of quote (`"It\'s"`)',
    ),
    (
        "a: {b: c,{ d: e: f}\n\n  x: 1\n\n",
        "this is not valid YAML inside the `{` opened at line 1, "
        "column 10, which is still open here: check that items are "
        "separated by commas, that the `}` comes where it should, "
        "and quote any text that holds a `:` or a `,`",
    ),
    (
        "script:\n  -\n say:\n      text: 'It's fine'\n      by: alice\n",
        "line 3 is indented 1 space, which matches none of the "
        "blocks that are still open above it. YAML reads what "
        "belongs with what from indentation alone: if it goes with "
        "line 1, do not indent it",
    ),
    (
        "panel: {size: [420, 560]}\ncast:\n  alice: {reference: "
        "alice}\nscript:\n  - say: {by: ali', ce, text: Wait: what?}\n",
        "a `:` followed by a space ends a key, so it cannot be part "
        "of unquoted text. Put the whole value in quotes: text: "
        '"Wait: what?"',
    ),
]


def _said(text: str) -> str:
    with pytest.raises(yaml.YAMLError) as caught:
        load(text)
    return describe(caught.value)


class TestEveryMessageWordForWord:
    @pytest.mark.parametrize(
        ("text", "message"), _MESSAGES, ids=[f"{n:03}" for n, _ in enumerate(_MESSAGES)]
    )
    def test_the_message_is_exactly_this(self, text: str, message: str) -> None:
        assert _said(text) == message

    @pytest.mark.parametrize(
        ("text", "message"), _FOUND, ids=[f"{n:03}" for n, _ in enumerate(_FOUND)]
    )
    def test_a_document_broken_in_an_odd_place_is_said_exactly_too(
        self, text: str, message: str
    ) -> None:
        assert _said(text) == message
