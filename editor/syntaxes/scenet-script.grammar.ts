/**
 * The comic-script TextMate grammar, built from named line shapes.
 *
 * Each kind of line the script frontend (`src/scenet/frontends/script_front.py`) tells
 * apart is written here once, in two forms: one that captures its parts for colouring,
 * and one that only recognises it, for the lookaheads that end a speech. A line that ends
 * a speech has to be spelled out again inside those lookaheads, and hand-written copies
 * drifted; composing them from one definition cannot.
 *
 * `npm run grammar` writes `scenet-script.tmLanguage.json` from this module, and
 * `test/grammar-source.test.ts` fails when the committed file is not what it builds.
 * Every pattern is the frontend's, with the leading whitespace it strips made explicit.
 */

const raw = String.raw;

/** What a TextMate rule looks like, as far as this grammar uses one. */
interface Rule {
  readonly comment?: string;
  readonly name?: string;
  readonly contentName?: string;
  readonly match?: string;
  readonly begin?: string;
  readonly end?: string;
  readonly captures?: Captures;
  readonly beginCaptures?: Captures;
  readonly endCaptures?: Captures;
  readonly patterns?: readonly Rule[];
  readonly include?: string;
}

type Captures = Readonly<Record<string, { readonly name: string }>>;

/** A line shape: the pattern that captures its parts, and the one that only tests for it. */
interface Shape {
  readonly capture: string;
  readonly test: string;
}

/** Scope names all end in the grammar's own suffix, so no embedded scope can match one. */
const scope = (name: string): { readonly name: string } => ({ name: `${name}.scenet-script` });

/** Numbered captures, from scope names (without the suffix) in group order. */
function captures(...names: readonly string[]): Captures {
  return Object.fromEntries(names.map((name, index) => [String(index + 1), scope(name)]));
}

/** An optional parenthetical, `(whisper)`, as three groups: open, contents, close. */
const PARENTHETICAL = { capture: raw`(?:(\()([^)]*)(\)))?`, test: raw`(?:\([^)]*\))?` } as const;

/**
 * Markdown a writer may put around a heading, `## ` before it or `**` around it. The
 * frontend strips it and reads the heading; the markers are coloured as what they are.
 */
const MARKDOWN = {
  open: raw`((?:#{1,6}[ \t\x{00A0}\x{202F}]+)?(?:\*\*|__)?)`,
  openTest: raw`(?:#{1,6}[ \t\x{00A0}\x{202F}]+)?(?:\*\*|__)?`,
  close: raw`((?:\*\*|__)?)`,
  closeTest: raw`(?:\*\*|__)?`,
} as const;

const UNITS = "zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen";
const ONE_TO_NINE = "one|two|three|four|five|six|seven|eight|nine";
const TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety";
/** French numbers to twenty, for `PLANCHE UNE` and `CASE DEUX`. */
const FRENCH = "z[eé]ro|une?|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|treize|quatorze|quinze|seize|vingt";

/** A page number in words, `ONE` to `NINETY-NINE`, however they are joined. */
const NUMBER_PHRASE = raw`(?i:(?:${TENS})(?:[ \t-]+(?:${ONE_TO_NINE}))?|${UNITS})`;

/** A Roman numeral, well formed and in capitals: `IV`, never `MIX` in `Page mix`. */
const ROMAN = raw`(?=[MDCLXVI])M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})(?![\p{L}\p{N}_])`;

/** A page's number where nothing else may stand in its place: `1`, `TWENTY ONE`, `DIX-SEPT`. */
const PAGE_NUMBER = raw`(?:\d+|${NUMBER_PHRASE}|(?i:dix[ \t-]+(?:sept|huit|neuf)|${FRENCH})(?!\p{L}))`;

/**
 * A label a panel heading with a description on its line may have: digits, digits and a
 * letter, one letter, or a number in a word -- so `Panel shows Alice.` stays prose.
 */
const NUMBER_LIKE = raw`(?:\d+\p{L}?|(?i:${TENS}|${UNITS}|${FRENCH})(?!\p{L})|\p{L}(?!\p{L})|${ROMAN})`;

/** What may follow a heading's label, for a lookahead: a parenthetical, a mark, the line's end. */
const LABEL_ENDS = raw`(?=[ \t\x{00A0}\x{202F}]*(?:\(|[.:]?[ \t\x{00A0}\x{202F}]*(?:\*\*|__)?[ \t\x{00A0}\x{202F}]*$))`;

/** Two page numbers in one word, `2-3`, `TWO-THREE`, `4-9`: one page, named by both. */
const JOINED = raw`(?!(?i:vingt)-)${PAGE_NUMBER}[-–—&]${PAGE_NUMBER}`;

/** Not two single digits that go down, `3-2`. Longer numbers, and words, are not compared. */
const RISING = raw`(?!(?:${Array.from({ length: 10 }, (_, digit) => raw`${digit}\D+[0-${digit}]`).join("|")})(?!\d))`;

/**
 * Whether a page's label is one: any word after `PAGE` in capitals, `PAGE ALPHA`, but only a
 * number after `Page`, since `Page turn.` is prose, or after `PLANCHE`.
 */
const PAGE_READS = raw`(?=PAGE[ \t\x{00A0}\x{202F}]|(?i:page)[ \t\x{00A0}\x{202F}]+(?:${JOINED}|${PAGE_NUMBER}|${NUMBER_LIKE}|[^\s:()]*\d[^\s:()]*?)${LABEL_ENDS}|(?i:planche)[ \t\x{00A0}\x{202F}]+(?:${RISING}${JOINED}|${PAGE_NUMBER}|${NUMBER_LIKE})${LABEL_ENDS})`;

/** The same of a panel alone on its line: `PANEL ALPHA`, `Panel 2`, and not `Panel shows.` */
const PANEL_READS = raw`(?=PANEL[ \t\x{00A0}\x{202F}]|(?i:panel)[ \t\x{00A0}\x{202F}]+(?:${NUMBER_PHRASE}|${NUMBER_LIKE}|[^\s:()]*\d[^\s:()]*?)${LABEL_ENDS})`;

/** A number of two words, `TWENTY ONE` or `DIX-SEPT`. */
const COMPOUND = raw`(?i:(?:${TENS})[ \t-]+(?:${ONE_TO_NINE})|dix[ \t-]+(?:sept|huit|neuf))(?!\p{L})`;

/**
 * Dark Horse's `PAGE ONE (five panels)`. A label of several words is a number in words,
 * `PAGE TWENTY ONE`; the parenthetical states the count, or is a note.
 */
const PAGE: Shape = {
  capture: raw`${MARKDOWN.open}(${PAGE_READS}(?i:page|planche))[ \t\x{00A0}\x{202F}]+(${COMPOUND}|${NUMBER_PHRASE}(?=[ \t\x{00A0}\x{202F}]*(?:\(|[.:*_]|$))|[^\s:()]+?)[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.capture}[ \t\x{00A0}\x{202F}]*([.:]?)[ \t\x{00A0}\x{202F}]*${MARKDOWN.close}[ \t\x{00A0}\x{202F}]*$`,
  test: raw`${MARKDOWN.openTest}${PAGE_READS}(?i:page|planche)[ \t\x{00A0}\x{202F}]+(?:${COMPOUND}|${NUMBER_PHRASE}(?=[ \t\x{00A0}\x{202F}]*(?:\(|[.:*_]|$))|[^\s:()]+?)[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.test}[ \t\x{00A0}\x{202F}]*[.:]?[ \t\x{00A0}\x{202F}]*${MARKDOWN.closeTest}[ \t\x{00A0}\x{202F}]*$`,
};

/** `PAGES TWO-THREE (double-page spread)`, `PLANCHES 2-3`: a spread, read as one page. */
const SPREAD_LABEL = raw`${PAGE_NUMBER}(?:[ \t\x{00A0}\x{202F}]*[-–—/&,][ \t\x{00A0}\x{202F}]*|[ \t\x{00A0}\x{202F}]+(?i:and|to|et|à)[ \t\x{00A0}\x{202F}]+)${PAGE_NUMBER}`;
/**
 * With a capital, as every heading of more than a word and a number is read: `pages 4 and 5.`
 * is how a wrapped sentence goes on.
 */
const PAGES_WORD = raw`P(?i:ages|lanches)`;
const PANEL_WORD = raw`P(?i:anel)|C(?i:ase)|V(?i:ignette)`;
/**
 * Digits only of two pages in a row, `2-3`: `Pages 1-22` is how long a script is. Pages in
 * words are not compared, but `TWENTY-ONE` is one number.
 */
const IN_A_ROW = raw`(?!${COMPOUND}${LABEL_ENDS})(?!(?!(?:${Array.from({ length: 100 }, (_, page) => raw`0*${page}\D+0*${page + 1}`).join("|")})(?!\d))\d{1,2}\D+\d)`;
const SPREAD: Shape = {
  capture: raw`${MARKDOWN.open}((?:${PAGES_WORD}))[ \t\x{00A0}\x{202F}]+(${IN_A_ROW}${SPREAD_LABEL})[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.capture}[ \t\x{00A0}\x{202F}]*([.:]?)[ \t\x{00A0}\x{202F}]*${MARKDOWN.close}[ \t\x{00A0}\x{202F}]*$`,
  test: raw`${MARKDOWN.openTest}(?:${PAGES_WORD})[ \t\x{00A0}\x{202F}]+${IN_A_ROW}${SPREAD_LABEL}[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.test}[ \t\x{00A0}\x{202F}]*[.:]?[ \t\x{00A0}\x{202F}]*${MARKDOWN.closeTest}[ \t\x{00A0}\x{202F}]*$`,
};

/** `PAGE 2 AND 3`, `PAGE 4 - 9`: one page, named by both numbers. */
const PAGE_JOINED: Shape = {
  capture: raw`${MARKDOWN.open}(P(?i:age|lanche))[ \t\x{00A0}\x{202F}]+(${RISING}${PAGE_NUMBER}(?:[ \t\x{00A0}\x{202F}]*[-–—&][ \t\x{00A0}\x{202F}]*|[ \t\x{00A0}\x{202F}]+(?i:and|to|et|à)[ \t\x{00A0}\x{202F}]+)${PAGE_NUMBER})[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.capture}[ \t\x{00A0}\x{202F}]*([.:]?)[ \t\x{00A0}\x{202F}]*${MARKDOWN.close}[ \t\x{00A0}\x{202F}]*$`,
  test: raw`${MARKDOWN.openTest}P(?i:age|lanche)[ \t\x{00A0}\x{202F}]+${RISING}${PAGE_NUMBER}(?:[ \t\x{00A0}\x{202F}]*[-–—&][ \t\x{00A0}\x{202F}]*|[ \t\x{00A0}\x{202F}]+(?i:and|to|et|à)[ \t\x{00A0}\x{202F}]+)${PAGE_NUMBER}[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.test}[ \t\x{00A0}\x{202F}]*[.:]?[ \t\x{00A0}\x{202F}]*${MARKDOWN.closeTest}[ \t\x{00A0}\x{202F}]*$`,
};

/** A panel's number: `1`, `4B`, `C`, `TWENTY ONE`. */
const PANEL_NUMBER = raw`(?:${NUMBER_PHRASE}(?!\p{L})|(?i:dix[ \t-]+(?:sept|huit|neuf))(?!\p{L})|${NUMBER_LIKE})`;
/** `(wide)`, or `(wide). Maya waits.`: a note after a panel's number, which opens its description. */
const NOTED = raw`\([^)]*\)(?:[ \t\x{00A0}\x{202F}]*[.:—–-][ \t\x{00A0}\x{202F}]*\S.*)?`;

/** `PANEL 1 (wide)`: a panel heading with a note after its number. */
const PANEL_NOTED: Shape = {
  capture: raw`${MARKDOWN.open}((?:${PANEL_WORD}))[ \t\x{00A0}\x{202F}]+(${PANEL_NUMBER})[ \t\x{00A0}\x{202F}]*(${NOTED})[ \t\x{00A0}\x{202F}]*([.:]?)[ \t\x{00A0}\x{202F}]*$`,
  test: raw`${MARKDOWN.openTest}(?:${PANEL_WORD})[ \t\x{00A0}\x{202F}]+${PANEL_NUMBER}[ \t\x{00A0}\x{202F}]*${NOTED}[ \t\x{00A0}\x{202F}]*[.:]?[ \t\x{00A0}\x{202F}]*$`,
};

/** `PAGE 1, PANEL 1`: both headings on one line, the panel's in any of its forms. */
const PAGE_AND_PANEL: Shape = {
  capture: raw`${MARKDOWN.open}((?:P(?i:age|lanche)))[ \t\x{00A0}\x{202F}]+(${JOINED}|${PAGE_NUMBER}|${NUMBER_LIKE})[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.capture}[ \t\x{00A0}\x{202F}]*([,.:;—–-]?)[ \t\x{00A0}\x{202F}]*((?:${PANEL_WORD}))[ \t\x{00A0}\x{202F}]+(${PANEL_NUMBER})[ \t\x{00A0}\x{202F}]*(?:(${NOTED})[ \t\x{00A0}\x{202F}]*[.:]?[ \t\x{00A0}\x{202F}]*|([.:]?)[ \t\x{00A0}\x{202F}]*${MARKDOWN.close}[ \t\x{00A0}\x{202F}]*|([.:—–]|[ \t\x{00A0}\x{202F}]-)[ \t\x{00A0}\x{202F}]*(\S.*))$`,
  test: raw`${MARKDOWN.openTest}(?:P(?i:age|lanche))[ \t\x{00A0}\x{202F}]+(?:${JOINED}|${PAGE_NUMBER}|${NUMBER_LIKE})[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.test}[ \t\x{00A0}\x{202F}]*[,.:;—–-]?[ \t\x{00A0}\x{202F}]*(?:${PANEL_WORD})[ \t\x{00A0}\x{202F}]+${PANEL_NUMBER}[ \t\x{00A0}\x{202F}]*(?:${NOTED}[ \t\x{00A0}\x{202F}]*[.:]?[ \t\x{00A0}\x{202F}]*|[.:]?[ \t\x{00A0}\x{202F}]*${MARKDOWN.closeTest}[ \t\x{00A0}\x{202F}]*|(?:[.:—–]|[ \t\x{00A0}\x{202F}]-)[ \t\x{00A0}\x{202F}]*\S.*)$`,
};

/** `PANEL 1`, `Panel One:`: a panel heading alone on its line. */
const PANEL: Shape = {
  capture: raw`${MARKDOWN.open}(${PANEL_READS}(?:(?i:panel)))[ \t\x{00A0}\x{202F}]+([^\s:()]+?)[ \t\x{00A0}\x{202F}]*([.:]?)[ \t\x{00A0}\x{202F}]*${MARKDOWN.close}[ \t\x{00A0}\x{202F}]*$`,
  test: raw`${MARKDOWN.openTest}${PANEL_READS}(?:(?i:panel))[ \t\x{00A0}\x{202F}]+(?:[^\s:()]+?)[ \t\x{00A0}\x{202F}]*[.:]?[ \t\x{00A0}\x{202F}]*${MARKDOWN.closeTest}[ \t\x{00A0}\x{202F}]*$`,
};

/** `CASE 2`, `VIGNETTE 3`: French panel headings, alone on their line, with a number. */
const FRENCH_PANEL: Shape = {
  capture: raw`${MARKDOWN.open}((?:(?i:case|vignette)))[ \t\x{00A0}\x{202F}]+((?i:(?:${TENS})-(?:${ONE_TO_NINE})|dix-(?:sept|huit|neuf))(?!\p{L})|${NUMBER_LIKE})[ \t\x{00A0}\x{202F}]*([.:]?)[ \t\x{00A0}\x{202F}]*${MARKDOWN.close}[ \t\x{00A0}\x{202F}]*$`,
  test: raw`${MARKDOWN.openTest}(?:(?i:case|vignette))[ \t\x{00A0}\x{202F}]+(?:(?i:(?:${TENS})-(?:${ONE_TO_NINE})|dix-(?:sept|huit|neuf))(?!\p{L})|${NUMBER_LIKE})[ \t\x{00A0}\x{202F}]*[.:]?[ \t\x{00A0}\x{202F}]*${MARKDOWN.closeTest}[ \t\x{00A0}\x{202F}]*$`,
};

/** Dark Horse's `Panel 1. Alice and Bob on a corner.`, the description on the same line. */
const PANEL_DESCRIBED: Shape = {
  capture: raw`${MARKDOWN.open}((?:(?i:panel|case|vignette)))[ \t\x{00A0}\x{202F}]+(${NUMBER_LIKE})[ \t\x{00A0}\x{202F}]*([.:—–]|[ \t\x{00A0}\x{202F}]-)[ \t\x{00A0}\x{202F}]*(\S.*)$`,
  test: raw`${MARKDOWN.openTest}(?:(?i:panel|case|vignette))[ \t\x{00A0}\x{202F}]+(?:${NUMBER_LIKE})[ \t\x{00A0}\x{202F}]*(?:[.:—–]|[ \t\x{00A0}\x{202F}]-)[ \t\x{00A0}\x{202F}]*\S`,
};

/** `PANEL TWENTY ONE`: a number of two words, alone on its line. */
const PANEL_COMPOUND: Shape = {
  capture: raw`${MARKDOWN.open}((?:${PANEL_WORD}))[ \t\x{00A0}\x{202F}]+(${COMPOUND})[ \t\x{00A0}\x{202F}]*([.:]?)[ \t\x{00A0}\x{202F}]*${MARKDOWN.close}[ \t\x{00A0}\x{202F}]*$`,
  test: raw`${MARKDOWN.openTest}(?:${PANEL_WORD})[ \t\x{00A0}\x{202F}]+(?:${COMPOUND})[ \t\x{00A0}\x{202F}]*[.:]?[ \t\x{00A0}\x{202F}]*${MARKDOWN.closeTest}[ \t\x{00A0}\x{202F}]*$`,
};

/** `PANEL TWENTY ONE. The harbour.`: the same, with its description. */
const PANEL_COMPOUND_DESCRIBED: Shape = {
  capture: raw`${MARKDOWN.open}((?:${PANEL_WORD}))[ \t\x{00A0}\x{202F}]+(${COMPOUND})[ \t\x{00A0}\x{202F}]*([.:—–]|[ \t\x{00A0}\x{202F}]-)[ \t\x{00A0}\x{202F}]*(\S.*)$`,
  test: raw`${MARKDOWN.openTest}(?:${PANEL_WORD})[ \t\x{00A0}\x{202F}]+(?:${COMPOUND})[ \t\x{00A0}\x{202F}]*(?:[.:—–]|[ \t\x{00A0}\x{202F}]-)[ \t\x{00A0}\x{202F}]*\S`,
};

/** A Markdown horizontal rule, `---` or `* * *`, which the frontend reads as a blank line. */
const RULE: Shape = {
  capture: raw`(-(?:[ \t\x{00A0}\x{202F}]*-){2,}|\*(?:[ \t\x{00A0}\x{202F}]*\*){2,}|_(?:[ \t\x{00A0}\x{202F}]*_){2,})[ \t\x{00A0}\x{202F}]*$`,
  test: raw`(?:-(?:[ \t\x{00A0}\x{202F}]*-){2,}|\*(?:[ \t\x{00A0}\x{202F}]*\*){2,}|_(?:[ \t\x{00A0}\x{202F}]*_){2,})[ \t\x{00A0}\x{202F}]*$`,
};

/**
 * Any number of parentheticals, `(OP) (whisper)` or `(OP, whisper)`, as three groups: the
 * first opening bracket, everything to the last closing one, and that bracket.
 */
const PARENTHETICALS = {
  capture: raw`(?:(\()([^)]*(?:\)[ \t\x{00A0}\x{202F}]*\([^)]*)*)(\)))?`,
  test: raw`(?:\([^)]*\)[ \t\x{00A0}\x{202F}]*)*`,
} as const;

/** Blambot's numbered lettering items, `1.` or `2)` before a label. */
const NUMBERED = { capture: raw`(\d+[.)]?[ \t\x{00A0}\x{202F}]+)?`, test: raw`(?:\d+[.)]?[ \t\x{00A0}\x{202F}]+)?` } as const;

/** Markdown bold around a label, `**ALICE:**`. */
const BOLD = { capture: raw`((?:\*\*|__)?)`, test: raw`(?:\*\*|__)?` } as const;

/** `SFX: BLAM`: a label with its text on the same line. */
function labelWithText(keyword: string): Shape {
  return {
    capture: raw`${NUMBERED.capture}(${keyword})[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.capture}[ \t\x{00A0}\x{202F}]*(:)[ \t\x{00A0}\x{202F}]*(.+)$`,
    test: raw`${NUMBERED.test}${keyword}[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.test}[ \t\x{00A0}\x{202F}]*:[ \t\x{00A0}\x{202F}]*\S`,
  };
}

/** Dark Horse's `SFX:` on a line of its own, the text on the next. */
function labelAlone(keyword: string): Shape {
  return {
    capture: raw`${NUMBERED.capture}(${keyword})[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.capture}[ \t\x{00A0}\x{202F}]*(:?)[ \t\x{00A0}\x{202F}]*$`,
    test: raw`${NUMBERED.test}${keyword}[ \t\x{00A0}\x{202F}]*${PARENTHETICAL.test}[ \t\x{00A0}\x{202F}]*:?[ \t\x{00A0}\x{202F}]*$`,
  };
}

/**
 * Other words for `CAPTION` and `SFX`, `NARRATION:` and `FX:`: a label in any case with its
 * colon, and alone on its line only in capitals, since `sound` may end a line of prose.
 */
const otherLabel = (words: string): string => raw`(?i:${words})(?=[^:]*:)|${words.toUpperCase()}`;

/** `CAP`, `CAPTION`, never `CAPTAIN`. */
const CAPTION_KEYWORD = raw`(?:(?i:caption|cap|r[eé]citatif|narratif|cartouche)|${otherLabel("narration")})(?![\p{L}\p{N}_])`;
const SFX_KEYWORD = raw`(?:(?i:sfx|onomatop[eé]e)|${otherLabel("fx|sound")})(?![\p{L}\p{N}_])`;

/** Dark Horse's `CAP/CHARACTER`: who speaks a caption, after a slash. */
const CAPTION_SPEAKER = {
  capture: raw`(?:(/)[ \t\x{00A0}\x{202F}]*([^():/]+?)[ \t\x{00A0}\x{202F}]*)?`,
  test: raw`(?:/[ \t\x{00A0}\x{202F}]*[^():/]+?[ \t\x{00A0}\x{202F}]*)?`,
} as const;

/** `CAP: Later.`, `CAPTION (monologue): ...`, `CAP/ALICE: "..."`: a caption with its text. */
const CAPTION_LINE: Shape = {
  capture: raw`${NUMBERED.capture}${BOLD.capture}(${CAPTION_KEYWORD})[ \t\x{00A0}\x{202F}]*${CAPTION_SPEAKER.capture}${PARENTHETICALS.capture}[ \t\x{00A0}\x{202F}]*(:)${BOLD.capture}[ \t\x{00A0}\x{202F}]*(\S.*)$`,
  test: raw`${NUMBERED.test}${BOLD.test}${CAPTION_KEYWORD}[ \t\x{00A0}\x{202F}]*${CAPTION_SPEAKER.test}${PARENTHETICALS.test}[ \t\x{00A0}\x{202F}]*:${BOLD.test}[ \t\x{00A0}\x{202F}]*\S`,
};

/** `CAP:`, `CAPTION`, `CAP/ALICE` alone: its text runs on the lines under it. */
const CAPTION_ALONE: Shape = {
  capture: raw`${NUMBERED.capture}${BOLD.capture}(${CAPTION_KEYWORD})[ \t\x{00A0}\x{202F}]*${CAPTION_SPEAKER.capture}${PARENTHETICALS.capture}[ \t\x{00A0}\x{202F}]*(:?)${BOLD.capture}[ \t\x{00A0}\x{202F}]*$`,
  test: raw`${NUMBERED.test}${BOLD.test}${CAPTION_KEYWORD}[ \t\x{00A0}\x{202F}]*${CAPTION_SPEAKER.test}${PARENTHETICALS.test}[ \t\x{00A0}\x{202F}]*:?${BOLD.test}[ \t\x{00A0}\x{202F}]*$`,
};

/** The frontend's forty-character limit on a cue, once trimmed. */
const SHORT_LINE = raw`(?=\S(?:.{0,38}\S)?[ \t\x{00A0}\x{202F}]*$)`;
/**
 * A name in capitals: only the name is tested, not the parenthetical. Any capital letter
 * counts, `HÉLÈNE`'s as well as `ALICE`'s, and so does a combining accent, since the
 * compiler composes `E` and `◌́` into `É` before it reads a line.
 */
const CUE_NAME = raw`\p{Lu}[\p{Lu}\p{M}\p{Nd} _'.\-]*?`;

/**
 * How a line opens that is set like a heading, `PANEL 2 (wide)` or `PAGE 2: The coast.`: where
 * it is not read as one, it is nobody's cue either, but speech or prose.
 */
const OPENS_LIKE_A_HEADING = raw`(?:PAGES?|PLANCHES?|PANEL|CASE|VIGNETTE)[ \t\x{00A0}\x{202F}]+#?(?:\d|${PAGE_NUMBER}|(?!\p{L}(?!\p{L}))${ROMAN})`;

/**
 * `(whispering)` alone on its line in a speech: how it is said, or a word to the artist, which
 * is not lettered. One that is a whole sentence, `(He's lying.)`, is said; `(V.O.)` is not one.
 */
const ASIDE = raw`(\()((?:[^()]*[^()\s.!?…]|[^()]*\p{L}\.\p{L}\.)[ \t\x{00A0}\x{202F}]*)(\))[ \t\x{00A0}\x{202F}]*$`;
const ASIDE_TEST = raw`\((?:[^()]*[^()\s.!?…]|[^()]*\p{L}\.\p{L}\.)[ \t\x{00A0}\x{202F}]*\)[ \t\x{00A0}\x{202F}]*$`;

/** `NO COPY`, `SILENT.`: words that would be a cue, and say that a panel letters nothing. */
const SILENCE = raw`(?:NO (?:COPY|DIALOGUE|DIALOG)|SILENT(?: PANEL)?|(?:CASE )?MUETTE|SANS (?:TEXTE|PAROLES))\.?[ \t\x{00A0}\x{202F}]*$`;

const SHAPES = {
  rule: RULE,
  pageAndPanel: PAGE_AND_PANEL,
  spread: SPREAD,
  page: PAGE,
  pageJoined: PAGE_JOINED,
  panel: PANEL,
  frenchPanel: FRENCH_PANEL,
  panelCompound: PANEL_COMPOUND,
  panelCompoundDescribed: PANEL_COMPOUND_DESCRIBED,
  panelNoted: PANEL_NOTED,
  panelDescribed: PANEL_DESCRIBED,
  directive: { capture: raw`(@)(\w+)[ \t\x{00A0}\x{202F}]*(:)[ \t\x{00A0}\x{202F}]*(.+)$`, test: raw`@\w+[ \t\x{00A0}\x{202F}]*:[ \t\x{00A0}\x{202F}]*\S` },
  captionLine: CAPTION_LINE,
  captionAlone: CAPTION_ALONE,
  sfxLine: labelWithText(SFX_KEYWORD),
  sfxCue: labelAlone(SFX_KEYWORD),
  silence: { capture: `(${SILENCE})`, test: SILENCE },
  /** `ALICE: Hello.`: a cue with its line after the colon. */
  inlineCue: {
    capture: raw`${NUMBERED.capture}${BOLD.capture}(?!${OPENS_LIKE_A_HEADING})(${CUE_NAME})[ \t\x{00A0}\x{202F}]*${PARENTHETICALS.capture}[ \t\x{00A0}\x{202F}]*(:)${BOLD.capture}[ \t\x{00A0}\x{202F}]*(\S.*)$`,
    test: raw`${NUMBERED.test}${BOLD.test}(?!${OPENS_LIKE_A_HEADING})${CUE_NAME}[ \t\x{00A0}\x{202F}]*${PARENTHETICALS.test}[ \t\x{00A0}\x{202F}]*:${BOLD.test}[ \t\x{00A0}\x{202F}]*\S`,
  },
  cue: {
    capture: raw`${NUMBERED.capture}(?!${OPENS_LIKE_A_HEADING})${SHORT_LINE}(${CUE_NAME})[ \t\x{00A0}\x{202F}]*${PARENTHETICALS.capture}[ \t\x{00A0}\x{202F}]*(:?)[ \t\x{00A0}\x{202F}]*$`,
    test: raw`${NUMBERED.test}(?!${OPENS_LIKE_A_HEADING})${SHORT_LINE}${CUE_NAME}[ \t\x{00A0}\x{202F}]*${PARENTHETICALS.test}[ \t\x{00A0}\x{202F}]*:?[ \t\x{00A0}\x{202F}]*$`,
  },
} as const satisfies Record<string, Shape>;

/** The frontend strips a line before reading it. */
const LEAD = raw`[ \t\x{00A0}\x{202F}]*`;
const BLANK = raw`[ \t\x{00A0}\x{202F}]*$`;

/**
 * Lines that end a speech even before its first line: the first line under a cue is
 * speech whatever it looks like, except these. A heading of more than a word and a number,
 * `Case six (the empty one).`, is a line of the speech too: a blank line ends it first.
 */
const INTERRUPTS: readonly Shape[] = [
  SHAPES.rule,
  SHAPES.page,
  SHAPES.panel,
  SHAPES.frenchPanel,
  SHAPES.panelDescribed,
  SHAPES.captionLine,
  SHAPES.captionAlone,
  SHAPES.sfxLine,
  SHAPES.sfxCue,
  // The highlighter cannot see the cast, so every `NAME: text` in capitals is a cue here;
  // the compiler reads one whose name is not in the cast as prose, and notes it.
  SHAPES.inlineCue,
];

/** A speech also ends at a directive, `SILENT` and the next cue, once its first line is read. */
const ENDS_A_SPEECH: readonly Shape[] = [...INTERRUPTS, SHAPES.directive, SHAPES.silence, SHAPES.cue];

/** `^(?=` one of `lines`, after leading whitespace, or a blank line `)`. */
function startOfAnyOf(lines: readonly Shape[]): string {
  return `^(?=${[BLANK, ...lines.map((line) => LEAD + line.test)].join("|")})`;
}

/** A whole line, `^` and the whitespace the frontend strips included. */
const line = (pattern: string): string => `^${LEAD}${pattern}`;

const PARENTHETICAL_SCOPES = (kind: string): readonly string[] => [
  `punctuation.definition.${kind}.begin`,
  `markup.italic.${kind}`,
  `punctuation.definition.${kind}.end`,
];

/** The groups of a PAGE heading, up to the mark after it. */
const PAGE_SCOPES: readonly string[] = [
  "punctuation.definition.markdown",
  "keyword.control.page",
  "entity.name.section.page",
  "punctuation.definition.page-count.begin",
  "markup.italic.page-count",
  "punctuation.definition.page-count.end",
  "punctuation.separator",
];

export const grammar = {
  $schema: "https://raw.githubusercontent.com/martinring/tmlanguage/master/tmlanguage.json",
  name: "Scenet comic script",
  scopeName: "source.scenet-script",
  comment:
    "Generated from scenet-script.grammar.ts by `npm run grammar`: edit that, not this. Follows the script frontend (src/scenet/frontends/script_front.py) line for line, as the playground's Monarch tokenizer does. Both are tested against tests/script_highlighting/, which tests/test_script_highlighting.py holds to the frontend. Each pattern is the frontend's, with the leading whitespace it strips made explicit.",
  patterns: [{ include: "#preamble" }, { include: "#body" }],
  repository: {
    preamble: {
      comment:
        "Blank lines before anything else, where front matter may open. Begins only on a first line that is blank or a fence, and ends at the first other non-blank line, so a later --- is prose.",
      begin: raw`\A(?=[ \t\x{00A0}\x{202F}]*(?:---[ \t\x{00A0}\x{202F}]*)?$)`,
      end: raw`^(?=[ \t\x{00A0}\x{202F}]*\S)(?![ \t\x{00A0}\x{202F}]*---[ \t\x{00A0}\x{202F}]*$)`,
      patterns: [{ include: "#front-matter" }],
    },
    "front-matter": {
      name: "meta.frontmatter.scenet-script",
      contentName: "meta.embedded.block.frontmatter",
      begin: raw`^[ \t\x{00A0}\x{202F}]*(---)[ \t\x{00A0}\x{202F}]*$`,
      beginCaptures: captures("punctuation.separator.frontmatter"),
      end: raw`^(---)[ \t\x{00A0}\x{202F}]*$`,
      endCaptures: captures("punctuation.separator.frontmatter"),
      patterns: [{ include: "source.yaml" }],
    },
    body: {
      patterns: [
        { include: "#rule" },
        { include: "#page" },
        { include: "#panel" },
        { include: "#directive" },
        { include: "#caption" },
        { include: "#sfx" },
        { include: "#inline-speech" },
        { include: "#silence" },
        { include: "#speech" },
        { include: "#prose" },
      ],
    },
    rule: {
      comment: "A Markdown horizontal rule, which the frontend reads as the blank line it looks like.",
      match: line(SHAPES.rule.capture),
      captures: captures("punctuation.definition.markdown"),
    },
    page: {
      comment: "`PAGE 1, PANEL 1` on one line, a spread, `PAGES 2-3`, or a page.",
      patterns: [
        {
          match: line(SHAPES.pageAndPanel.capture),
          captures: captures(
            ...PAGE_SCOPES,
            "keyword.control.panel",
            "entity.name.section.panel",
            "comment.line.prose",
            "punctuation.separator",
            "punctuation.definition.markdown",
            "punctuation.separator",
            "comment.line.prose",
          ),
        },
        {
          match: line(SHAPES.spread.capture),
          captures: captures(...PAGE_SCOPES, "punctuation.definition.markdown"),
        },
        {
          match: line(SHAPES.page.capture),
          captures: captures(...PAGE_SCOPES, "punctuation.definition.markdown"),
        },
        {
          match: line(SHAPES.pageJoined.capture),
          captures: captures(...PAGE_SCOPES, "punctuation.definition.markdown"),
        },
      ],
    },
    panel: {
      comment: "`PANEL 1` alone, or Dark Horse's `Panel 1. Alice and Bob on a corner.`",
      patterns: [
        {
          match: line(SHAPES.panel.capture),
          captures: captures(
            "punctuation.definition.markdown",
            "keyword.control.panel",
            "entity.name.section.panel",
            "punctuation.separator",
            "punctuation.definition.markdown",
          ),
        },
        {
          match: line(SHAPES.frenchPanel.capture),
          captures: captures(
            "punctuation.definition.markdown",
            "keyword.control.panel",
            "entity.name.section.panel",
            "punctuation.separator",
            "punctuation.definition.markdown",
          ),
        },
        {
          match: line(SHAPES.panelCompound.capture),
          captures: captures(
            "punctuation.definition.markdown",
            "keyword.control.panel",
            "entity.name.section.panel",
            "punctuation.separator",
            "punctuation.definition.markdown",
          ),
        },
        {
          match: line(SHAPES.panelCompoundDescribed.capture),
          captures: captures(
            "punctuation.definition.markdown",
            "keyword.control.panel",
            "entity.name.section.panel",
            "punctuation.separator",
            "comment.line.prose",
          ),
        },
        {
          match: line(SHAPES.panelNoted.capture),
          captures: captures(
            "punctuation.definition.markdown",
            "keyword.control.panel",
            "entity.name.section.panel",
            "comment.line.prose",
            "punctuation.separator",
          ),
        },
        {
          match: line(SHAPES.panelDescribed.capture),
          captures: captures(
            "punctuation.definition.markdown",
            "keyword.control.panel",
            "entity.name.section.panel",
            "punctuation.separator",
            "comment.line.prose",
          ),
        },
      ],
    },
    directive: {
      match: line(SHAPES.directive.capture),
      captures: captures(
        "punctuation.definition.directive",
        "entity.other.attribute-name.directive",
        "punctuation.separator.key-value",
        "string.unquoted.directive",
      ),
    },
    caption: {
      comment:
        "A caption: `CAP: Later.` with its text on the line, or `CAP:`, `CAPTION` or Dark Horse's `CAP/ALICE` with the text on the lines under it. Checked before cues, as the compiler checks it.",
      patterns: [{ include: "#caption-line" }, { include: "#caption-block" }],
    },
    "caption-line": {
      match: line(SHAPES.captionLine.capture),
      captures: captures(
        "constant.numeric.balloon-number",
        "punctuation.definition.markdown",
        "keyword.other.caption",
        "punctuation.separator",
        "entity.name.type.caption-speaker",
        ...PARENTHETICAL_SCOPES("caption-kind"),
        "punctuation.separator",
        "punctuation.definition.markdown",
        "string.unquoted.caption",
      ),
    },
    "caption-block": {
      name: "meta.caption.scenet-script",
      begin: line(SHAPES.captionAlone.capture),
      beginCaptures: captures(
        "constant.numeric.balloon-number",
        "punctuation.definition.markdown",
        "keyword.other.caption",
        "punctuation.separator",
        "entity.name.type.caption-speaker",
        ...PARENTHETICAL_SCOPES("caption-kind"),
        "punctuation.separator",
        "punctuation.definition.markdown",
      ),
      end: startOfAnyOf(ENDS_A_SPEECH),
      patterns: [
        { include: "#caption-pending" },
        { match: raw`^[ \t\x{00A0}\x{202F}]*(\S.*)$`, captures: captures("string.unquoted.caption") },
      ],
    },
    "caption-pending": {
      comment: "The first line under a caption label is its text, whatever it looks like.",
      begin: raw`\G`,
      end: `${startOfAnyOf(INTERRUPTS)}|^${LEAD}(?!${SHAPES.directive.test})(\\S.*)$`,
      endCaptures: captures("string.unquoted.caption"),
      patterns: [{ include: "#directive" }],
    },
    sfx: {
      comment:
        "A sound effect: `SFX: BLAM`, `SFX (BOB, large): KRAK`, or Dark Horse's bare `SFX:` cue with the sound on the next line. Checked before cues, as the compiler checks it: `SFX` is a perfectly good name in capitals.",
      patterns: [{ include: "#sfx-line" }, { include: "#sfx-cue" }],
    },
    "sfx-line": {
      match: line(SHAPES.sfxLine.capture),
      captures: captures(
        "constant.numeric.balloon-number",
        "keyword.other.sfx",
        ...PARENTHETICAL_SCOPES("sfx-parenthetical"),
        "punctuation.separator",
        "string.unquoted.sfx",
      ),
    },
    "sfx-cue": {
      comment: "The next line is the sound, whatever it looks like: `BLAM` is in capitals too.",
      name: "meta.sfx.scenet-script",
      begin: line(SHAPES.sfxCue.capture),
      beginCaptures: captures(
        "constant.numeric.balloon-number",
        "keyword.other.sfx",
        ...PARENTHETICAL_SCOPES("sfx-parenthetical"),
        "punctuation.separator",
      ),
      end: raw`^(?=[ \t\x{00A0}\x{202F}]*$)|^[ \t\x{00A0}\x{202F}]*(\S.*)$`,
      endCaptures: captures("string.unquoted.sfx"),
    },
    "inline-speech": {
      comment:
        "`ALICE: Hello.`, a cue with its line after the colon, and the lines it wraps onto.",
      name: "meta.speech.scenet-script",
      begin: line(SHAPES.inlineCue.capture),
      beginCaptures: captures(
        "constant.numeric.balloon-number",
        "punctuation.definition.markdown",
        "entity.name.type.cue",
        ...PARENTHETICAL_SCOPES("parenthetical"),
        "punctuation.separator",
        "punctuation.definition.markdown",
        "string.unquoted.dialogue",
      ),
      end: startOfAnyOf(ENDS_A_SPEECH),
      patterns: [
        { include: "#aside" },
        { match: raw`^[ \t\x{00A0}\x{202F}]*(\S.*)$`, captures: captures("string.unquoted.dialogue") },
      ],
    },
    speech: {
      comment:
        "A cue -- a name in capitals, an optional parenthetical and colon, at most forty characters once trimmed -- and the speech under it. The speech ends at a blank line, a heading, a caption, a directive or the next cue. Its first line is handled by #pending.",
      name: "meta.speech.scenet-script",
      begin: line(SHAPES.cue.capture),
      beginCaptures: captures(
        "constant.numeric.balloon-number",
        "entity.name.type.cue",
        ...PARENTHETICAL_SCOPES("parenthetical"),
        "punctuation.separator",
      ),
      end: startOfAnyOf(ENDS_A_SPEECH),
      patterns: [
        { include: "#pending" },
        { include: "#aside" },
        { match: raw`^[ \t\x{00A0}\x{202F}]*(\S.*)$`, captures: captures("string.unquoted.dialogue") },
      ],
    },
    pending: {
      comment:
        "From the end of the cue line to the end of the first line of speech. While it is open, the speech's end is not tested, so the first line is speech whatever it looks like: `OK.` is spoken, not a cue. A directive leaves the cue waiting, and so does a parenthetical alone on its line.",
      begin: raw`\G`,
      end: `${startOfAnyOf(INTERRUPTS)}|^${LEAD}(?!${SHAPES.directive.test}|${ASIDE_TEST})(\\S.*)$`,
      endCaptures: captures("string.unquoted.dialogue"),
      patterns: [{ include: "#directive" }, { include: "#aside" }],
    },
    aside: {
      comment:
        "`(whispering)` alone on its line in a speech: how it is said, or a word to the artist. The compiler letters one with nothing said under it, which one line cannot show.",
      match: line(ASIDE),
      captures: captures(...PARENTHETICAL_SCOPES("parenthetical")),
    },
    silence: {
      comment: "`NO COPY`, `SILENT`: the panel letters nothing, on purpose. Description, not a cue.",
      match: line(SHAPES.silence.capture),
      captures: captures("comment.line.prose"),
    },
    prose: {
      comment: "Everything else. Preserved by the compiler, interpreted by nothing.",
      match: raw`^[ \t\x{00A0}\x{202F}]*(\S.*)$`,
      captures: captures("comment.line.prose"),
    },
  },
} as const satisfies Rule & {
  readonly $schema: string;
  readonly scopeName: string;
  readonly repository: Readonly<Record<string, Rule>>;
};

/** The grammar as the committed file holds it. */
export function serialise(value: unknown): string {
  return `${JSON.stringify(value, null, 2)}\n`;
}
