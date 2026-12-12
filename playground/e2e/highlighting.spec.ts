/**
 * Script and YAML highlighting, as the editor draws it.
 *
 * `script-language.test.ts` runs the comic-script tokenizer through Monaco's lexer in
 * Node; nothing there shows the theme applied, or the semantic tokens a YAML document
 * gets, or that the page registered either. These read the styles of the spans the
 * editor renders. The script fixtures are the ones the VS Code grammar and the compiler's
 * own reading are held to (`tests/script_highlighting/`): a span per class, line by line.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, type Page } from "@playwright/test";

import { open, REPOSITORY, shareLink, test } from "./playground";

/** How one rendered span looks. */
interface Look {
  readonly color: string;
  readonly bold: boolean;
  readonly italic: boolean;
}

interface Span extends Look {
  readonly text: string;
}

/**
 * Every line of the document the editor renders, as its spans.
 *
 * A long line wraps over several rows, and only the first carries the line's number in the
 * margin: rows are put back together by those numbers, which sit at the same height.
 */
async function renderedLines(page: Page): Promise<Span[][]> {
  return page.locator("#editor .monaco-editor").evaluate((editor) => {
    const top = (element: HTMLElement): number => Number.parseFloat(element.style.top);
    const numbers = new Map<number, number>();
    for (const row of editor.querySelectorAll<HTMLElement>(".margin-view-overlays > div")) {
      const number = Number.parseInt(row.querySelector(".line-numbers")?.textContent ?? "", 10);
      if (!Number.isNaN(number)) numbers.set(top(row), number);
    }
    const lines: Span[][] = [];
    let current: Span[] | undefined;
    const rows = [...editor.querySelectorAll<HTMLElement>(".view-line")].sort((a, b) => top(a) - top(b));
    for (const row of rows) {
      const number = numbers.get(top(row));
      if (number !== undefined) {
        current = [];
        lines[number - 1] = current;
      }
      for (const span of row.querySelectorAll<HTMLElement>(":scope > span > span")) {
        // A wrapped row starts with the wrap's indent, a span of no token: not the text's.
        if (![...span.classList].some((name) => name.startsWith("mtk"))) continue;
        const style = getComputedStyle(span);
        current?.push({
          text: (span.textContent ?? "").replace(/[\u00a0\u202f]/g, " "),
          color: style.color,
          bold: Number.parseInt(style.fontWeight, 10) >= 600,
          italic: style.fontStyle === "italic",
        });
      }
    }
    return lines;
  });
}

/** How the character at `index` of a rendered line looks. */
function lookAt(spans: readonly Span[], index: number): Look | undefined {
  let start = 0;
  for (const span of spans) {
    if (index < start + span.text.length) return span;
    start += span.text.length;
  }
  return undefined;
}

/** How the first `text` at or after `from` in a rendered line looks, and where it ends. */
function find(spans: readonly Span[], text: string, from = 0): { look: Look; end: number } | undefined {
  const line = spans.map((span) => span.text).join("");
  // Monaco renders a space as a no-break space, and so it does a narrow one.
  const wanted = text.replace(/[\u00a0\u202f]/g, " ");
  const at = line.indexOf(wanted, from);
  if (at === -1) return undefined;
  const look = lookAt(spans, at + wanted.search(/\S|$/));
  return look === undefined ? undefined : { look, end: at + wanted.length };
}

const key = (look: Look): string => `${look.color}${look.bold ? " bold" : ""}${look.italic ? " italic" : ""}`;

// What the theme (`scriptThemeRules`) promises, by the fixtures' class names.
const BOLD = new Set(["cue-name", "page-keyword", "panel-keyword", "caption-keyword", "sfx-keyword"]);
const ITALIC = new Set(["prose", "cue-parenthetical", "sfx-parenthetical"]);
const PLAIN = new Set(["dialogue"]);
// Front matter is YAML, coloured by the YAML tokenizer within the line: one class for the
// whole line in the fixture, several colours in the editor. A directive's value is the
// same: `@cast: {HÉLÈNE: {reference: alice}}` is a YAML map.
const NOT_ONE_LOOK = new Set(["front-matter", "front-matter-delimiter", "directive-value"]);

/** Every way a rendered script departs from its fixture; empty once it matches. */
function departures(lines: readonly Span[][], expected: readonly (readonly [string, string])[][]): string[] {
  const problems: string[] = [];
  const looks = new Map<string, string>();
  expected.forEach((tokens, number) => {
    const spans = lines[number] ?? [];
    let cursor = 0;
    for (const [name, text] of tokens) {
      const found = find(spans, text, cursor);
      if (found === undefined) {
        const shown = JSON.stringify(spans.map((span) => span.text).join(""));
        problems.push(`line ${number + 1}: no ${JSON.stringify(text)} (${name}) after column ${cursor} of ${shown}`);
        continue;
      }
      cursor = found.end;
      if (NOT_ONE_LOOK.has(name)) continue;
      const { look } = found;
      const where = `line ${number + 1}, ${name} ${JSON.stringify(text)}`;
      if (BOLD.has(name) && !look.bold) problems.push(`${where}: not bold`);
      if (ITALIC.has(name) && !look.italic) problems.push(`${where}: not italic`);
      if (PLAIN.has(name) && (look.bold || look.italic)) problems.push(`${where}: not plain (${key(look)})`);
      const seen = looks.get(name);
      if (seen === undefined) looks.set(name, key(look));
      else if (seen !== key(look)) problems.push(`${where}: ${key(look)}, elsewhere ${seen}`);
    }
  });
  // What the theme is for: dialogue stands apart from description at a glance.
  const dialogue = looks.get("dialogue");
  if (dialogue !== undefined && dialogue === looks.get("prose")) problems.push("dialogue looks like prose");
  if (dialogue !== undefined && dialogue === looks.get("cue-name")) problems.push("dialogue looks like a cue");
  return problems;
}

const FIXTURES = join(REPOSITORY, "tests", "script_highlighting");
const SCRIPTS = readdirSync(FIXTURES)
  .filter((name) => name.endsWith(".script"))
  .sort();

// A folder emptied or moved would otherwise leave no test here, and nothing failing.
test("the script highlighting fixtures are there", () => {
  expect(SCRIPTS.length, FIXTURES).toBeGreaterThan(0);
});

for (const name of SCRIPTS) {
  test(`script highlighting: ${name}`, async ({ page }) => {
    const source = readFileSync(join(FIXTURES, name), "utf8");
    const expected = readFileSync(join(FIXTURES, name.replace(/\.script$/, ".tokens")), "utf8")
      .replace(/\n$/, "")
      .split("\n")
      .map((line) => JSON.parse(line) as [string, string][]);
    await open(page, await shareLink(source));
    await expect(page.locator("#kind")).toContainText(/script/i);
    // Monaco tokenizes in the background; poll until what it drew matches.
    await expect.poll(async () => departures(await renderedLines(page), expected)).toEqual([]);
  });
}

test("YAML highlighting: keys, values, and the semantic tokens", async ({ page }) => {
  const source = readFileSync(join(import.meta.dirname, "fixtures", "umbrella.panel.yaml"), "utf8");
  await open(page, await shareLink(source));

  // Light theme colours (`documentThemeRules(false)`), as the config asks the browser for.
  const KEY = "rgb(11, 79, 138)";
  const VALUE = "rgb(163, 65, 15)";
  const ACTOR = "rgb(123, 47, 191)";
  const RELATION = "rgb(180, 83, 9)";
  const VERB = "rgb(14, 116, 144)";

  const lookOf = (lines: readonly Span[][], line: string, text: string): string => {
    const spans = lines.find((candidate) => candidate.map((span) => span.text).join("").includes(line));
    const found = spans === undefined ? undefined : find(spans, text, spans.map((s) => s.text).join("").indexOf(line));
    return found === undefined ? `no ${text} in ${line}` : key(found.look);
  };

  // Semantic tokens arrive after the first paint; poll until they have.
  await expect
    .poll(async () => {
      const lines = await renderedLines(page);
      return {
        key: lookOf(lines, "staging:", "staging"),
        value: lookOf(lines, "text: \"You forgot", "\"You forgot"),
        castActor: lookOf(lines, "alice: {reference", "alice"),
        stagedActor: lookOf(lines, "- alice left_of bob", "alice"),
        relation: lookOf(lines, "- alice left_of bob", "left_of"),
        otherActor: lookOf(lines, "- alice left_of bob", "bob"),
        verb: lookOf(lines, "- say:", "say"),
        speaker: lookOf(lines, "by: alice", "alice"),
      };
    })
    .toEqual({
      key: KEY,
      value: VALUE,
      castActor: `${ACTOR} bold`,
      stagedActor: `${ACTOR} bold`,
      relation: `${RELATION} italic`,
      otherActor: `${ACTOR} bold`,
      verb: `${VERB} bold`,
      speaker: `${ACTOR} bold`,
    });
});
