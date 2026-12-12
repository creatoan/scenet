/**
 * What the page does with a document: a broken one shows where it is broken, and a share
 * link carries one to another page and back.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect } from "@playwright/test";

import { decodeSource } from "../src/persist";
import { expectCompiled, open, opening, REPOSITORY, shareLink, test } from "./playground";

test("a broken document shows a located error", async ({ page }) => {
  // The fixture with an actor nobody cast: valid YAML, valid to the schema, and an error
  // only the compiler can find.
  const good = readFileSync(join(import.meta.dirname, "fixtures", "umbrella.panel.yaml"), "utf8");
  const broken = good.replace("- alice left_of bob", "- alice left_of carol");
  expect(broken).not.toBe(good);
  const line = broken.split("\n").findIndex((text) => text.includes("carol")) + 1;

  await open(page, await shareLink(broken));
  await expect(page.locator("#status")).toHaveText(/^Could not compile: \d+ problems?\.$/);
  const error = page.locator("#error");
  await expect(error).toBeVisible();
  const finding = error.locator(".finding").first();
  await expect(finding.locator(".where")).toHaveText(new RegExp(`^${line}:\\d+$`));
  await expect(finding.locator(".message")).toContainText("carol");
  // Nothing compiled before it, so nothing is drawn.
  await expect(page.locator("#stage svg")).toHaveCount(0);
});

test("a share link round-trips", async ({ page, browser }) => {
  const source = readFileSync(join(REPOSITORY, "examples", "gallery", opening().file), "utf8");
  await open(page);
  await expectCompiled(page);
  const drawn = await page.locator("#stage").innerHTML();

  await page.locator("#share").click();
  await expect(page.locator("#status")).toHaveText(/^(Link copied|The link is in the address bar)/);
  const link = new URL(page.url());
  const token = new URLSearchParams(link.hash.slice(1)).get("src");
  expect(token, link.href).not.toBeNull();
  // The link carries the document, byte for byte.
  expect(await decodeSource(token ?? "")).toBe(source);

  // Opened by somebody else -- another browser context, none of this one's storage --
  // it shows the same document, drawn the same way.
  const elsewhere = await browser.newContext();
  const other = await elsewhere.newPage();
  const errors: string[] = [];
  other.on("pageerror", (thrown) => errors.push(`uncaught: ${thrown.message}`));
  other.on("console", (message) => {
    if (message.type() === "error") errors.push(`console: ${message.text()}`);
  });
  await open(other, link.href);
  await expectCompiled(other);
  await expect(other.locator("#blurb")).toHaveText("Opened from a shared link");
  expect(await other.locator("#stage").innerHTML()).toBe(drawn);
  expect(errors).toEqual([]);
  await elsewhere.close();
});
