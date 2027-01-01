/**
 * Each output tab shows something, and the Print tab's PDF is one `pypdf` reads.
 *
 * On the gallery's opening example, which is a scene of several panels and so exercises
 * every tab; the Files tab on the first entry that ships files beside its document.
 */
import { writeFileSync } from "node:fs";

import { expect, type Page } from "@playwright/test";

import {
  blobBytes,
  exampleLink,
  expectCompiled,
  gallery,
  open,
  openMenu,
  pdfPageCount,
  recordBlobs,
  test,
} from "./playground";

/** The tabs that draw a picture into the stage: the panel, and the exports drawn. */
const PICTURE_TABS = ["tab-panel", "tab-debug", "tab-depth", "tab-mask", "tab-pose", "tab-boxes"] as const;

/** The tabs that show text: the Panel Core, and the semantics export. */
const TEXT_TABS = ["tab-core", "tab-semantics"] as const;

async function select(page: Page, tab: string): Promise<void> {
  await page.locator(`#${tab}`).click();
  await expect(page.locator(`#${tab}`)).toHaveAttribute("aria-selected", "true");
}

test("each output tab shows content", async ({ page }) => {
  await open(page);
  await expectCompiled(page);

  // Each picture differs from the one before: a tab that drew nothing would leave the last
  // tab's picture on the stage, and pass a check for "an svg is there".
  const stage = page.locator("#stage");
  let previous = "";
  for (const tab of PICTURE_TABS) {
    await test.step(tab, async () => {
      await select(page, tab);
      await expect(page.locator("#output")).toBeVisible();
      // Waited for as a whole: a tab may show nothing for a moment while it is drawn.
      await expect
        .poll(async () => {
          const html = await stage.innerHTML();
          return html !== previous && html.includes("<svg") ? "a new picture" : html.slice(0, 200);
        }, { message: tab })
        .toBe("a new picture");
      previous = await stage.innerHTML();
    });
  }

  previous = "";
  for (const tab of TEXT_TABS) {
    await test.step(tab, async () => {
      await select(page, tab);
      const core = page.locator("#core");
      await expect(core).toBeVisible();
      // JSON, under the viewer's line numbers; the semantics' viewer starts out empty.
      await expect
        .poll(async () => {
          const text = (await core.textContent()) ?? "";
          return text !== previous && /"[a-z_$]+":\s/.test(text) ? "new JSON" : text.slice(0, 200);
        }, { message: tab })
        .toBe("new JSON");
      previous = (await core.textContent()) ?? "";
    });
  }

  await test.step("tab-outline", async () => {
    await select(page, "tab-outline");
    await expect(page.locator("#outline")).toBeVisible();
    await expect(page.locator("#outline-list li").first()).not.toBeEmpty();
  });

  await test.step("tab-print", async () => {
    await select(page, "tab-print");
    await expect(page.locator("#print")).toBeVisible();
    await expect(page.locator("#print-frame")).toHaveAttribute("src", /^blob:/);
    await expect(page.locator("#print-notes")).not.toContainText("cannot carry");
  });
});

test("the Print tab keeps no PDF once it is left", async ({ page }) => {
  // Or it would show the last document's pages for a moment when it is opened again.
  await open(page);
  await select(page, "tab-print");
  await expect(page.locator("#print-frame")).toHaveAttribute("src", /^blob:/);
  await select(page, "tab-panel");
  await expect(page.locator("#print-frame")).not.toHaveAttribute("src");
  await expect(page.locator("#print-notes li")).toHaveCount(0);
});

test("the Files tab lists the files beside the document", async ({ page }) => {
  const entry = gallery().entries.find((candidate) => candidate.files.length > 0);
  if (entry === undefined) throw new Error("no gallery entry ships files beside its document");
  await open(page, exampleLink(entry));
  await expectCompiled(page);
  await select(page, "tab-files");
  await expect(page.locator("#files")).toBeVisible();
  for (const file of entry.files) await expect(page.locator("#files-list")).toContainText(file);
});

test("the Print tab yields a PDF that pypdf opens", async ({ page }, testInfo) => {
  await recordBlobs(page);
  await open(page);
  await expectCompiled(page);
  await select(page, "tab-print");
  const frame = page.locator("#print-frame");
  await expect(frame).toHaveAttribute("src", /^blob:/);

  // The very bytes the frame shows: the Blob its `blob:` address was made from, kept by
  // `recordBlobs`. The page's own `fetch` of that address is refused by its
  // Content-Security-Policy (`connect-src 'self'`), as it should be.
  const address = (await frame.getAttribute("src")) ?? "";
  const bytes = await blobBytes(page, address);
  const path = testInfo.outputPath("print.pdf");
  writeFileSync(path, bytes);
  expect(pdfPageCount(path)).toBeGreaterThan(0);

  // The Download menu's Print PDF is the same document, as a file.
  await openMenu(page, "download-menu");
  const [download] = await Promise.all([page.waitForEvent("download"), page.locator("#download-pdf").click()]);
  const saved = testInfo.outputPath(download.suggestedFilename());
  await download.saveAs(saved);
  expect(saved).toMatch(/\.pdf$/);
  expect(pdfPageCount(saved)).toBeGreaterThan(0);
});
