/**
 * The editor's hover and completion, which show the schema's descriptions.
 *
 * Both are Markdown that Monaco renders and passes through DOMPurify, the only copy of it
 * the page serves being the lock file's (`scripts/monaco-dompurify.ts`). A sanitiser
 * Monaco could not call would leave these empty, or log an error, which fails the test.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, type Page } from "@playwright/test";

import { open, shareLink, test } from "./playground";

const SOURCE = readFileSync(join(import.meta.dirname, "fixtures", "umbrella.panel.yaml"), "utf8");

/** A key of the document in the source editor. */
function key(page: Page, name: string) {
  return page.locator("#editor .view-line span", { hasText: new RegExp(`^${name}$`) }).first();
}

test("hovering a key shows what the schema says of it", async ({ page }) => {
  await open(page, await shareLink(SOURCE));
  const hover = page.locator(".monaco-hover-content").filter({ visible: true });
  // The YAML worker answers once it has the schema; hover again until it has.
  await expect(async () => {
    await page.mouse.move(0, 0);
    await key(page, "staging").hover();
    await expect(hover).toContainText("How the cast stand to each other", { timeout: 5_000 });
  }).toPass();
  // Markdown rendered and sanitised, not the source of it: `alice left_of bob` is code.
  await expect(hover.locator(".rendered-markdown code").first()).toHaveText("alice left_of bob");
});

test("completion offers a key and shows its description", async ({ page }) => {
  await open(page, await shareLink(SOURCE));
  // A new top-level key, at the end of the document.
  await key(page, "staging").click();
  await page.keyboard.press("ControlOrMeta+End");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Home");
  await page.keyboard.type("palet");

  const suggestions = page.locator("#editor .suggest-widget");
  const row = suggestions.locator(".monaco-list-row", { hasText: "palette" });
  const details = page.locator(".suggest-details");
  await expect(async () => {
    await page.keyboard.press("Escape");
    await page.keyboard.press("Control+Space");
    await expect(row).toBeVisible({ timeout: 5_000 });
  }).toPass();
  // The details panel, opened from the list, holds the description.
  await expect(async () => {
    if (!(await details.isVisible())) await page.keyboard.press("Control+Space");
    await expect(details).toContainText("What the panel is drawn in", { timeout: 5_000 });
  }).toPass();
});
