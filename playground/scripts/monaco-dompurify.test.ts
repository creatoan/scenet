/**
 * The DOMPurify the playground ships is the one the lock file names.
 *
 * `monaco-editor` imports a copy of DOMPurify vendored in its own files, not the package it
 * declares, so an override in package.json moved the lock file and left the bundle as it
 * was: Dependabot called the alerts fixed while the page still served 3.1.7. So this reads
 * what is served, both as `vite build` writes it and as `npm run dev` pre-bundles it, and
 * takes no version's word for it from package.json.
 */
import assert from "node:assert/strict";
import { mkdtemp, readFile, readdir, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, before, describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import { build, createServer } from "vite";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");

/**
 * The version of each DOMPurify in one file's text.
 *
 * DOMPurify sets `version` and then `removed` on itself, under whatever name a minifier
 * gives it, with its doc comment between them when unminified. No other library in the
 * bundle does both.
 */
const DOMPURIFY_VERSION =
  // The comment is matched as runs of non-stars and stars, which has one way to match and
  // so never backtracks over the comments it has passed.
  /(?<![\w$])([\w$]+)\.version\s*=\s*[`"']([\d.]+)[`"']\s*[;,]\s*(?:\/\*[^*]*\*+(?:[^/*][^*]*\*+)*\/\s*)*\1\.removed\s*=\s*\[\]/g;

async function versionsUnder(directory: string): Promise<string[]> {
  const found: string[] = [];
  for (const entry of await readdir(directory, { recursive: true, withFileTypes: true })) {
    if (!entry.isFile() || !entry.name.endsWith(".js")) continue;
    const text = await readFile(join(entry.parentPath, entry.name), "utf8");
    for (const match of text.matchAll(DOMPURIFY_VERSION)) found.push(match[2] ?? "");
  }
  return found;
}

async function lockedVersion(): Promise<string> {
  const lock = JSON.parse(await readFile(join(ROOT, "package-lock.json"), "utf8")) as {
    packages: Record<string, { version: string }>;
  };
  const found = lock.packages["node_modules/dompurify"];
  assert.ok(found, "package-lock.json holds no dompurify");
  return found.version;
}

describe("the DOMPurify the playground ships", () => {
  let temporary = "";
  before(async () => {
    temporary = await mkdtemp(join(tmpdir(), "scenet-playground-"));
  });
  after(async () => {
    await rm(temporary, { recursive: true, force: true });
  });

  it("is the locked one, alone, in the built bundle, workers included", async () => {
    const outDir = join(temporary, "dist");
    // The project's own config. `public/` is left out: it holds no code of the page's, and
    // Pyodide and its wheels once `npm run assets` has run.
    await build({
      root: ROOT,
      logLevel: "silent",
      publicDir: false,
      build: { outDir, emptyOutDir: true },
    });
    assert.deepEqual(await versionsUnder(outDir), [await lockedVersion()]);
  });

  it("cannot be Monaco's own copy, however that file comes to be imported", async () => {
    // What a Monaco that imported it by another path would do: load the file itself.
    const vendored = "node_modules/monaco-editor/esm/vs/base/browser/dompurify/dompurify.js";
    await assert.rejects(
      build({
        root: ROOT,
        logLevel: "silent",
        publicDir: false,
        build: { write: false, rolldownOptions: { input: join(ROOT, vendored) } },
      }),
      /monaco-editor's own copy of DOMPurify/,
    );
  });

  it("is the locked one, alone, in what npm run dev pre-bundles", async (t) => {
    const cacheDir = join(temporary, "cache");
    const server = await createServer({
      root: ROOT,
      cacheDir,
      logLevel: "silent",
      server: { host: "127.0.0.1", port: 0 },
    });
    // Closed by a hook, not a `finally`: a pre-bundle that fails rejects where nothing awaits
    // it, so node:test fails this test while the request below still waits for the file.
    // Closing the server is what ends that wait, and lets the run exit and say why.
    t.after(() => server.close());
    await server.listen();
    const client = server.environments.client;
    await client.depsOptimizer?.scanProcessing;
    // The pre-bundle is written while the first request for it waits.
    const main = await client.transformRequest("/src/main.ts");
    const monaco = main?.code.match(/"([^"]*\/deps\/monaco-editor\.js[^"]*)"/)?.[1];
    assert.ok(monaco, "src/main.ts no longer imports a pre-bundled monaco-editor");
    const address = server.resolvedUrls?.local[0];
    assert.ok(address);
    const served = await fetch(new URL(monaco, address));
    assert.equal(served.status, 200);
    await served.arrayBuffer();
    assert.deepEqual(await versionsUnder(join(cacheDir, "deps")), [await lockedVersion()]);
  });
});
