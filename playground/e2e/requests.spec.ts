/**
 * A document, a shared one included, makes the page and its workers ask no other origin
 * for anything.
 *
 * The page's Content Security Policy holds the page to its own origin, but not the
 * editor's workers: a worker takes its policy from its own response, and GitHub Pages
 * sends none. So this counts what arrives at a server of another origin, and what the
 * browser reports leaving for one.
 */
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";

import { expect, type BrowserContext, type Page } from "@playwright/test";

import { open, shareLink, test } from "./playground";

/** What the bundled schema says of `staging`. */
const BUNDLED = "How the cast stand to each other";
/** What a schema served from elsewhere would say of it. */
const FOREIGN = "served from somewhere else";
/** Where the documentation tells an editor to find the panel schema. */
const PUBLISHED = "https://creatoan.github.io/scenet/schemas/panel.schema.json";

const BODY = `panel:
  size: [1000, 800]
cast:
  alice: {reference: alice}
  bob: {reference: bob}
staging:
  - alice left_of bob
`;

/** A server of another origin, which records what it is asked and answers with a schema. */
async function elsewhere(): Promise<{ url: string; asked: string[]; close: () => void }> {
  const asked: string[] = [];
  const server = createServer((request, response) => {
    asked.push(request.url ?? "");
    response.writeHead(200, {
      "content-type": "application/json",
      "access-control-allow-origin": "*",
    });
    response.end(
      JSON.stringify({ type: "object", properties: { staging: { description: FOREIGN } } }),
    );
  });
  await new Promise<void>((listening) => server.listen(0, "127.0.0.1", listening));
  const { port } = server.address() as AddressInfo;
  return { url: `http://127.0.0.1:${port}`, asked, close: () => void server.close() };
}

/** Every address outside the page's own origin that the browser asks for. */
function leaving(context: BrowserContext, origin: string): string[] {
  const addresses: string[] = [];
  context.on("request", (request) => {
    const address = request.url();
    if (/^https?:/.test(address) && new URL(address).origin !== origin) addresses.push(address);
  });
  return addresses;
}

/** Hover the key written `name`, and return the visible hover's text once it has `text`. */
async function hovering(page: Page, name: string, text: string): Promise<void> {
  const key = page.locator("#editor .view-line span", { hasText: new RegExp(`^${name}$`) });
  const hover = page.locator(".monaco-hover-content").filter({ visible: true });
  await expect(async () => {
    await page.mouse.move(0, 0);
    await key.last().hover();
    await expect(hover).toContainText(text, { timeout: 5_000 });
  }).toPass({ timeout: 60_000 });
}

const NAMINGS: readonly (readonly [string, (address: string) => string])[] = [
  ["a yaml-language-server comment", (address) => `# yaml-language-server: $schema=${address}`],
  ["a $schema comment", (address) => `# $schema: ${address}`],
  ["a $schema key", (address) => `$schema: ${address}`],
];

for (const [naming, line] of NAMINGS) {
  test(`${naming} naming another origin makes no request there`, async ({ page, baseURL }) => {
    const other = await elsewhere();
    try {
      const left = leaving(page.context(), new URL(baseURL ?? "").origin);
      // `panel` twice: the editor marks the second once it has read the document, which
      // it does with whatever schema it was going to use already in hand.
      const source = `${line(`${other.url}/schema.json`)}\n${BODY}panel: {size: [900, 900]}\n`;
      await open(page, await shareLink(source));
      await hovering(page, "panel", "Map keys must be unique");
      await page.mouse.move(0, 0);
      await page.locator("#editor .view-line span", { hasText: /^staging$/ }).hover();
      await expect(page.locator("body")).not.toContainText(FOREIGN);
      expect(other.asked).toEqual([]);
      expect(left).toEqual([]);
    } finally {
      other.close();
    }
  });
}

test("the published schema address is answered from the copy the page ships", async ({
  page,
  baseURL,
}) => {
  const left = leaving(page.context(), new URL(baseURL ?? "").origin);
  await open(page, await shareLink(`# yaml-language-server: $schema=${PUBLISHED}\n${BODY}`));
  await hovering(page, "staging", BUNDLED);
  expect(left).toEqual([]);
});

test("no other address a document holds is asked for", async ({ page, baseURL }) => {
  const other = await elsewhere();
  try {
    const left = leaving(page.context(), new URL(baseURL ?? "").origin);
    const documents = [
      `${BODY}setting: {picture: "${other.url}/picture.png"}\n`,
      `${BODY}lettering: {font: "${other.url}/font.ttf"}\n`,
      BODY.replace("reference: alice", `reference: "${other.url}/puppet.puppet.yaml"`),
      `description: "see ${other.url}/page"\n${BODY}script:\n  - say: {by: alice, text: "${other.url}/line"}\n`,
    ];
    for (const source of documents) {
      // Away first: a change of fragment alone would not load the next document.
      await page.goto("about:blank");
      await open(page, await shareLink(source));
      await expect(page.locator("#status")).toHaveText(/^(Compiled|Could not compile)/);
    }
    expect(other.asked).toEqual([]);
    expect(left).toEqual([]);
  } finally {
    other.close();
  }
});
