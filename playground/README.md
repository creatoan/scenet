# Playground


## ⚠️ AI-generated

**This project is deliberately AI-generated.** Its architecture, code, tests and documentation
are almost entirely written by AI, under human direction, checked by automated tests and AI
review. It is a personal training ground for learning to work with AI coding tools, so treat it
accordingly.

---

The Scenet compiler running in a browser, published to GitHub Pages with the documentation.

**What it does, button by button, is in
[Use the playground](https://creatoan.github.io/scenet/howto/use_the_playground.html).** This
README is for building it.

The TypeScript here only moves strings across the boundary: the page runs the real compiler
under [Pyodide](https://pyodide.org/), which ships `shapely`, `geos`, `numpy`, `pydantic` and
`kiwisolver` compiled to WebAssembly, while `fontTools`, `pyyaml` and the font packages are pure
Python. Nothing is rebuilt or transformed for the browser; the guide's
[The compiler it runs](https://creatoan.github.io/scenet/howto/use_the_playground.html#the-compiler-it-runs)
says why that matters. The groups of the example menu, the opening example, the summaries and the
links all come from `examples/gallery/manifest.yaml`; `src/outline.ts` builds the Screen reader
tab and `src/maps.ts` the Output menu's layouts.

## Building

```bash
uv build --wheel        # from the repository root
cd playground
npm ci
npm run build           # writes dist/
```

`npm run assets` assembles what is not built from source into `public/` — Pyodide, the
wheels, the schemas, the gallery — and `vite build` writes the site, `public/` included,
to `dist/`. Serve `dist/` over HTTP — `file://` will not work, because Pyodide and
micropip both need real requests.

```bash
python -m http.server 8123 --directory dist
```

## End-to-end tests

`e2e/` runs the built site in Chromium with [Playwright](https://playwright.dev/): the page
loads, every gallery example compiles, each output tab shows something, the Print tab's PDF
is one `pypdf` reads, script and YAML highlighting look as the theme says, a broken document
shows where it is broken, and a share link round-trips. They test `dist/`, so build first.

```bash
uv sync                               # pypdf, which reads the PDF back
uv build --wheel && cd playground && npm ci && npm run build
npx playwright install chromium       # once, at the version package-lock.json pins
npm run e2e
```

They walk the gallery by `examples/gallery/manifest.yaml`, an entry at a time, never by
position, and wait on what the page shows rather than on a clock. A failed test keeps its
trace under `node_modules/.cache/playwright/test-results/`; `npx playwright show-trace` opens
it. `.github/workflows/playground-e2e.yml` runs them on every pull request that touches
`playground/`, `src/` or `examples/`.

## Pinned dependencies, and why

**`monaco-editor` is pinned to exactly 0.54.0.** Version 0.55 replaced its wildcard
exports map, so `monaco-editor/esm/vs/...` no longer resolves, and 0.56 changed the worker
`initialize` contract. `monaco-worker-manager` — a transitive dependency of `monaco-yaml`
— still uses the old path and the old contract, so on 0.55 or later the YAML worker never
registers a handler.

The two breaks fail differently. The exports map is loud: the worker imports stop
resolving and the build fails. CI builds the playground for exactly that reason — 0.57
was merged while every check passed, and only the Pages deploy noticed. The `initialize`
contract is quiet: the page loads and the editor appears, but schema validation,
completion and hover are gone, and the console fills with
`Missing requestHandler or method: doValidation` on every keystroke. The build and the
unit tests pass; `e2e/assistance.spec.ts` fails, since it hovers and completes in a real
browser. It runs in `Playground end to end`, which is not a required check, so read it
before merging a monaco-editor update.

`monaco-yaml` declares `monaco-editor: >=0.36`, a range written before any of this. The
fix has to come from `monaco-yaml` shipping an updated worker manager, so that is the
dependency to watch. Dependabot is told to ignore every monaco-editor from 0.55.0 on
(`>=0.55.0`): naming each minor let 0.58 through, and it failed the build the same way. Once
`monaco-yaml` ships the fix, raise monaco-editor by hand and drop that rule.

**`dompurify` is overridden forward to ^3.5.0, and the build puts it in Monaco's place.**
monaco-editor 0.54.0 asks for 3.1.7 exactly, and imports neither that nor what an override
installs: it imports a copy vendored among its own files. So `package.json`'s override says
which DOMPurify is locked, and `scripts/monaco-dompurify.ts` makes the page, its workers and
`npm run dev` import that one. A vendored copy loaded all the same is a build error, and
`scripts/monaco-dompurify.test.ts` reads the version in the served files, so a Monaco update
that changes how it imports the copy fails rather than shipping it.

Dependabot reads the lock file, not the bundle. Its security update for dompurify also fails
as `update_not_possible`, because the only path it finds downgrades monaco-editor, so a new
DOMPurify advisory means raising the floor here by hand, the lockfile with it.
