/**
 * Make `monaco-editor` use the DOMPurify that package-lock.json names.
 *
 * Monaco does not import the `dompurify` it declares: `domSanitize.js` imports a copy of
 * it vendored beside itself, so neither a newer package nor an override in package.json
 * reaches what the page serves. This resolves that one import to the package instead. The
 * vendored file is an unmodified build of DOMPurify, and the package's is the same module
 * with the same default export.
 *
 * Both halves fail loudly rather than quietly ship the old copy: a vendored copy that is
 * loaded all the same, because Monaco moved or renamed it, is a build error, and
 * `monaco-dompurify.test.ts` reads the versions in the served files.
 */
import type { Plugin } from "vite";

/** The specifier `monaco-editor/esm/vs/base/browser/domSanitize.js` imports. */
const VENDORED_IMPORT = "./dompurify/dompurify.js";

/** Any file of Monaco's own that looks like a copy of DOMPurify. */
const VENDORED_COPY = /\/node_modules\/monaco-editor\/.*purify[^/]*\.[cm]?js(\?|$)/i;

export function monacoDompurify(): Plugin {
  return {
    name: "scenet:monaco-dompurify",
    enforce: "pre",
    async resolveId(source, importer) {
      const from = importer?.replaceAll("\\", "/");
      if (source !== VENDORED_IMPORT || !from?.includes("/node_modules/monaco-editor/")) {
        return null;
      }
      return await this.resolve("dompurify", importer, { skipSelf: true });
    },
    load(id) {
      if (VENDORED_COPY.test(id.replaceAll("\\", "/"))) {
        this.error(
          `${id} is monaco-editor's own copy of DOMPurify, which nothing updates. ` +
            "Monaco imports it in a way scripts/monaco-dompurify.ts no longer redirects.",
        );
      }
      return null;
    },
  };
}
