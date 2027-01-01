/**
 * The page loads, and every gallery example compiles in it.
 *
 * The Python suite compiles the gallery too, but not in a browser, not under Pyodide's own
 * builds of numpy and shapely, and not through the page that hands the editor's text to
 * the compiler. This walks the gallery as a visitor would, entry by entry, in one page.
 */
import { expect } from "@playwright/test";

import { exampleLink, expectCompiled, gallery, open, opening, settled, test } from "./playground";

const { entries } = gallery();

test("the page loads and compiles the opening example", async ({ page }) => {
  await open(page);
  await expectCompiled(page);
  await expect(page.locator("#summary")).toHaveText(opening().summary);
  await expect(page.locator("#stage svg").first()).toBeVisible();
});

test("a link to an example that has left the gallery opens the opening one, and says so", async ({
  page,
}) => {
  // The tour's id is retired; links to it are out in the world.
  await open(page, "./#example=tour");
  await expect(page.locator("#status")).toHaveText(
    "The gallery has no example called tour, so this opened instead.",
  );
  await expect(page.locator("#summary")).toHaveText(opening().summary);
});

test("every gallery example compiles", async ({ page }) => {
  // One compile each, in a page that has booted once.
  test.setTimeout(20 * 60_000);
  // Each example is known to have opened by its summary, so no two may share one.
  const summaries = entries.map((entry) => entry.summary);
  expect(summaries.filter((summary, index) => summaries.indexOf(summary) !== index)).toEqual([]);
  const [first, ...rest] = entries;
  if (first === undefined) throw new Error("the gallery is empty");
  await open(page, exampleLink(first));
  for (const entry of [first, ...rest]) {
    await test.step(entry.key, async () => {
      if (entry !== first) {
        // Following a link in the address bar changes only the fragment, as pasting one does.
        await page.evaluate((hash) => {
          location.hash = hash;
        }, exampleLink(entry).slice(2));
      }
      // The summary is set as the example opens, in the same task that starts its compile,
      // so once it shows, `busy` is the compile of this example and nothing earlier.
      await expect(page.locator("#summary"), entry.key).toHaveText(entry.summary);
      await settled(page);
      await expectCompiled(page);
      await expect(page.locator("#stage svg").first(), entry.key).toBeVisible();
    });
  }
});
