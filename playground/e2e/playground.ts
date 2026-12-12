/**
 * What the end-to-end tests share: the gallery as its manifest declares it, share links,
 * and waiting for the page to settle.
 *
 * Every wait is on a condition the page shows -- the status line, the selected example,
 * the address -- never on a clock. Pyodide's boot takes as long as it takes.
 */
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { test as base, expect, type Page } from "@playwright/test";
import { parse } from "yaml";

import { encodeSource } from "../src/persist";

export const REPOSITORY = join(dirname(fileURLToPath(import.meta.url)), "..", "..");

/** One gallery entry, as `examples/gallery/manifest.yaml` declares it. */
export interface Entry {
  /** What `#example=` names it by: its `id:` where it has one, else its file. */
  readonly key: string;
  readonly file: string;
  readonly title: string;
  readonly summary: string;
  readonly files: readonly string[];
}

interface ManifestEntry {
  readonly id?: string;
  readonly file: string;
  readonly title: string;
  readonly summary: string;
  readonly files?: readonly string[];
}

/**
 * The gallery, entry by entry. Tests name an entry by what it is, never by where it sits:
 * the manifest's order is free to change.
 */
export function gallery(): { readonly start: string; readonly entries: readonly Entry[] } {
  const manifest = parse(readFileSync(join(REPOSITORY, "examples", "gallery", "manifest.yaml"), "utf8")) as {
    readonly start: string;
    readonly examples: readonly ManifestEntry[];
  };
  return {
    start: manifest.start,
    entries: manifest.examples.map((entry) => ({
      key: entry.id ?? entry.file,
      file: entry.file,
      title: entry.title,
      summary: entry.summary,
      files: entry.files ?? [],
    })),
  };
}

/** The entry the playground opens on: the manifest's `start:`, by id or by file. */
export function opening(): Entry {
  const { start, entries } = gallery();
  const entry = entries.find((candidate) => candidate.key === start || candidate.file === start);
  if (entry === undefined) throw new Error(`the manifest's start: ${start} is no entry`);
  return entry;
}

/** The address of a share link that opens `source`, relative to the playground. */
export async function shareLink(source: string): Promise<string> {
  return `./#src=${await encodeSource(source)}`;
}

/** The address that opens one gallery entry. */
export function exampleLink(entry: Entry): string {
  return `./#example=${encodeURIComponent(entry.key)}`;
}

/**
 * Wait until the compiler has booted and the last compile has finished.
 *
 * The page names the compiler's version in its title once it has booted, and the status
 * line carries `busy` while a compile runs.
 */
export async function settled(page: Page): Promise<void> {
  await expect(page).toHaveTitle(/^Scenet \S+ playground$/, { timeout: 90_000 });
  await expect(page.locator("#status")).not.toHaveClass(/\bbusy\b/);
}

/**
 * The tests' `test`: every one also fails if the page threw or logged an error, whatever
 * it checked. A Monaco worker that never registers (README, "Pinned dependencies") shows
 * up only there.
 */
export const test = base.extend<{ pageErrors: void }>({
  pageErrors: [
    async ({ page }, use) => {
      const errors: string[] = [];
      page.on("pageerror", (error) => {
        // Monaco cancels a pending worker request when the model it was for is replaced --
        // every time another example opens -- and rejects it with an error named exactly
        // this, which its own error handler ignores. Nothing else is let through.
        if (error.name === "Canceled" && error.message === "Canceled") return;
        errors.push(`uncaught: ${error.name}: ${error.message}`);
      });
      page.on("console", (message) => {
        if (message.type() === "error") errors.push(`console: ${message.text()}`);
      });
      await use();
      expect(errors, "errors the page threw or logged").toEqual([]);
    },
    { auto: true },
  ],
});

/** Open the playground at `address` and wait for its first compile. */
export async function open(page: Page, address = "./"): Promise<void> {
  await page.goto(address);
  await settled(page);
}

/** Assert the document in the editor compiled, with no error shown. */
export async function expectCompiled(page: Page): Promise<void> {
  await expect(page.locator("#status")).toHaveText(/^Compiled\b/);
  await expect(page.locator("#error")).toBeHidden();
}

/** Open the `Output` or `Download` menu, if it is closed. */
export async function openMenu(page: Page, id: "download-menu" | "options-menu"): Promise<void> {
  const menu = page.locator(`#${id}`);
  if ((await menu.getAttribute("open")) === null) await menu.locator("summary").click();
}

/**
 * How many pages `pypdf` reads in the PDF at `path`, run from the repository's own
 * environment: the same library the Python tests check the CLI's PDF with.
 */
export function pdfPageCount(path: string): number {
  const script = "import sys\nfrom pypdf import PdfReader\nprint(len(PdfReader(sys.argv[1]).pages))";
  const output = execFileSync("uv", ["run", "--frozen", "python", "-c", script, path], {
    cwd: REPOSITORY,
    encoding: "utf8",
  });
  return Number.parseInt(output.trim(), 10);
}

declare global {
  interface Window {
    /** Each Blob the page made an address for, by that address: set by `recordBlobs`. */
    __scenetBlobs?: Map<string, Blob>;
  }
}

/**
 * Keep every Blob the page makes a `blob:` address for, so a test can read what such an
 * address shows. Call before the page loads.
 */
export async function recordBlobs(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const blobs = new Map<string, Blob>();
    window.__scenetBlobs = blobs;
    const create = URL.createObjectURL.bind(URL);
    URL.createObjectURL = (object: Blob | MediaSource): string => {
      const address = create(object);
      if (object instanceof Blob) blobs.set(address, object);
      return address;
    };
  });
}

/** The bytes behind a `blob:` address the page made, after `recordBlobs`. */
export async function blobBytes(page: Page, address: string): Promise<Uint8Array> {
  const bytes = await page.evaluate(async (wanted) => {
    const blob = window.__scenetBlobs?.get(wanted);
    if (blob === undefined) throw new Error(`the page made no blob for ${wanted}`);
    return [...new Uint8Array(await blob.arrayBuffer())];
  }, address);
  return Uint8Array.from(bytes);
}
