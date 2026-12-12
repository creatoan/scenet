/**
 * The order the gallery is shown and walked in, and links to an example by name.
 *
 * Every example has a stable `id`, which links, drafts (`./persist`) and the documentation
 * name it by, so the manifest's order is free. The order a reader meets them in is set by
 * the manifest's `groups:` and each entry's `group:`, with the example the playground opens
 * on (`start:`) first in its group. The menu, and Previous and Next, follow that order; an
 * index into the loaded list is what the menu's options carry, within one page load only.
 *
 * A draft saved before ids remembered its example by position in the manifest of the day.
 * That list of ids, frozen, is the manifest's `legacy:` table.
 */

/** The fragment key a link to a gallery example uses: `#example=<id>`. */
const EXAMPLE_KEY = "example";

/** What ordering needs of an entry. */
export interface Grouped {
  readonly id: string;
  readonly file: string;
  readonly group: string;
}

/** The gallery as `examples.json` carries it: its themes, its opening example, its entries. */
export interface Gallery<Entry extends Grouped = Grouped> {
  readonly groups: readonly string[];
  /** The index of the example the playground opens on, or -1 for none. */
  readonly start: number;
  /** The ids in the order of the manifest as it was before ids: a draft's old position. */
  readonly legacy: readonly string[];
  readonly examples: readonly Entry[];
}

/** One theme of the menu: its name, and its entries' indices in the order shown. */
export interface Group {
  readonly name: string;
  readonly indices: readonly number[];
}

/**
 * The menu's groups, in the manifest's order, each holding at least one entry.
 *
 * An entry whose group the manifest does not list is still shown, in a group of its own
 * after the others: an example the menu dropped would be an example nobody can open.
 */
export function grouped(gallery: Gallery): Group[] {
  const names = [...gallery.groups];
  for (const example of gallery.examples) {
    if (!names.includes(example.group)) names.push(example.group);
  }
  const groups = names.map((name) => {
    const indices: number[] = [];
    gallery.examples.forEach((example, index) => {
      if (example.group === name) indices.push(index);
    });
    const first = indices.indexOf(gallery.start);
    if (first > 0) indices.unshift(...indices.splice(first, 1));
    return { name, indices };
  });
  return groups.filter((group) => group.indices.length > 0);
}

/** Every example's index, in the order the menu shows them. */
export function displayOrder(gallery: Gallery): number[] {
  return grouped(gallery).flatMap((group) => group.indices);
}

/**
 * The examples before and after `current` in the order shown, where there are any.
 *
 * From a document that is no example -- a shared link, a draft of your own -- there is
 * nothing before it, and the next is the first.
 */
export function neighbours(
  order: readonly number[],
  current: number,
): { previous: number | undefined; next: number | undefined } {
  const at = order.indexOf(current);
  if (at === -1) return { previous: undefined, next: order[0] };
  return { previous: order[at - 1], next: order[at + 1] };
}

/** The fragment that opens a gallery example by its id. */
export function exampleHash(id: string): string {
  return `#${new URLSearchParams({ [EXAMPLE_KEY]: id }).toString()}`;
}

/** The id (or, in a link written before ids, the file) a `#example=` fragment names. */
export function exampleNameFromHash(hash: string): string | undefined {
  const name = new URLSearchParams(hash.replace(/^#/, "")).get(EXAMPLE_KEY);
  return name === null || name === "" ? undefined : name;
}

/**
 * The index of the example with this id, if the gallery has it.
 *
 * A link written before ids named the file, so a file name finds its entry too.
 */
export function exampleIndex(
  examples: readonly { readonly id: string; readonly file: string }[],
  name: string,
): number | undefined {
  let index = examples.findIndex((example) => example.id === name);
  if (index === -1) index = examples.findIndex((example) => example.file === name);
  return index === -1 ? undefined : index;
}

/**
 * The index of the example a saved draft started from, if it started from one the gallery has.
 *
 * By its id, or, for a draft saved when the manifest's position was what a draft kept, by that
 * position read through the `legacy:` table.
 */
export function draftExampleIndex(
  gallery: Pick<Gallery, "legacy" | "examples">,
  draft: { readonly exampleId: string | undefined; readonly example: number },
): number | undefined {
  const id = draft.exampleId ?? gallery.legacy[draft.example];
  return id === undefined ? undefined : exampleIndex(gallery.examples, id);
}

/**
 * Where an entry's `doc:` is on the site: the same version's documentation, built.
 *
 * `doc:` names a page of `docs/` as written, `reference/language/camera.md#camera`. Every
 * version's playground sits at `playground/` inside that version's documentation, which
 * Sphinx builds page for page into HTML -- so the header's own Documentation link is `../`.
 */
export function docHref(doc: string): string {
  const [page = "", anchor] = doc.split("#", 2);
  const built = `../${page.replace(/\.md$/, ".html")}`;
  return anchor === undefined || anchor === "" ? built : `${built}#${anchor}`;
}
