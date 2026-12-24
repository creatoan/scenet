/**
 * The page starts without a file the build puts beside it that cannot be had, and says so
 * in the console, rather than stopping at "Loading the compiler…".
 *
 * These use Playwright's own `test`: the browser logs the failed request these tests
 * cause as an error, which the shared one would count.
 */
import { expect, test, type Page } from "@playwright/test";

import { expectCompiled, open, shareLink } from "./playground";

const PANEL = `panel:
  size: [1000, 800]
cast:
  alice: {reference: alice}
  bob: {reference: bob}
staging:
  - alice left_of bob
`;

/** How a request for the file can fail: refused, or answered with something else. */
const REFUSED = { status: 503, body: "Service Unavailable" };
const NOT_JSON = { status: 200, contentType: "text/html", body: "<!doctype html>" };

/** What the page threw, what it logged as an error of its own, and what it warned of. */
function watching(page: Page): { errors: string[]; warnings: string[] } {
  const errors: string[] = [];
  const warnings: string[] = [];
  page.on("pageerror", (error) => {
    if (error.message !== "Canceled") errors.push(error.message);
  });
  page.on("console", (message) => {
    if (message.type() === "warning") warnings.push(message.text());
    if (message.type() !== "error") return;
    if (!message.text().startsWith("Failed to load resource")) errors.push(message.text());
  });
  return { errors, warnings };
}

for (const [how, answer] of [
  ["refused", REFUSED],
  ["not JSON", NOT_JSON],
] as const) {
  test(`a panel schema that is ${how} leaves the page compiling`, async ({ page }) => {
    const { errors, warnings } = watching(page);
    await page.route("**/schemas/panel.schema.json", (route) => route.fulfill(answer));
    await open(page, await shareLink(PANEL));
    await expectCompiled(page);
    await expect(page.locator("#editor .view-line").first()).toContainText("panel:");
    expect(warnings.join("\n")).toContain("schemas/panel.schema.json");
    expect(errors).toEqual([]);
  });
}

test("the schema that did load is still used when the other did not", async ({ page }) => {
  const { errors, warnings } = watching(page);
  await page.route("**/schemas/scene.schema.json", (route) => route.fulfill(REFUSED));
  await open(page, await shareLink(PANEL));
  const hover = page.locator(".monaco-hover-content").filter({ visible: true });
  await expect(async () => {
    await page.mouse.move(0, 0);
    await page.locator("#editor .view-line span", { hasText: /^staging$/ }).hover();
    await expect(hover).toContainText("How the cast stand to each other", { timeout: 5_000 });
  }).toPass({ timeout: 60_000 });
  expect(warnings.join("\n")).toContain("schemas/scene.schema.json");
  expect(errors).toEqual([]);
});

for (const [how, answer] of [
  ["refused", REFUSED],
  ["not JSON", NOT_JSON],
] as const) {
  test(`a list of examples that is ${how} leaves the page compiling`, async ({ page }) => {
    const { errors, warnings } = watching(page);
    await page.route("**/examples.json", (route) => route.fulfill(answer));
    await open(page, await shareLink(PANEL));
    await expectCompiled(page);
    await expect(page.locator("#examples option")).toHaveCount(0);
    expect(warnings.join("\n")).toContain("examples.json");
    expect(errors).toEqual([]);
  });
}
