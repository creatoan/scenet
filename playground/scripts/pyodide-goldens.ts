/**
 * Compile the gallery under Pyodide and compare every output with the golden files (#440).
 *
 * The playground runs the compiler in the browser, on the numeric libraries Pyodide builds
 * for WebAssembly: another libm, another GEOS build, and the versions of fontTools, numpy
 * and shapely that Pyodide release carries rather than the ones `uv.lock` names. The
 * promise is the same bytes there as on Linux, macOS and Windows, and nothing else held
 * it. A last-digit difference in a cost, or a fontTools that subsets differently, would
 * have shown in the browser and in no test.
 *
 * So this runs `scripts/update_golden.py --check` itself inside Pyodide, under Node, on the
 * assets `npm run assets` assembled: the same runtime, the same wheels and the same Scenet
 * wheel the page loads. The repository is mounted for the duration, read and write as NODEFS
 * always is; `--check` writes only to its temporary folder, which is in Pyodide's own memory.
 * Every golden -- Core, SVG and PDF digests, findings, what the front ends read -- is checked.
 *
 *     uv build --wheel && npm run assets && npm run goldens
 */

import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { loadPyodide } from "pyodide";

const here = dirname(fileURLToPath(import.meta.url));
const playground = dirname(here);
const repository = dirname(playground);
const assets = join(playground, "public");

/** Where the repository appears inside Pyodide's file system. */
const MOUNT = "/repository";

interface WheelManifest {
  readonly path: string;
}

async function main(): Promise<number> {
  const manifest = JSON.parse(
    await readFile(join(assets, "wheel.json"), "utf8"),
  ) as WheelManifest;
  const fonts = JSON.parse(await readFile(join(assets, "font-wheels.json"), "utf8")) as string[];

  const pyodide = await loadPyodide({ indexURL: `${join(assets, "pyodide")}/` });
  // The same list, and so the same builds, as `bootCompiler` in src/compiler.ts.
  await pyodide.loadPackage(
    ["micropip", "numpy", "pydantic", "kiwisolver", "shapely", "fonttools", "pyyaml"],
    { messageCallback: () => undefined },
  );

  pyodide.FS.mkdirTree(MOUNT);
  pyodide.FS.mount(pyodide.FS.filesystems.NODEFS, { root: repository }, MOUNT);

  pyodide.globals.set(
    "_wheels",
    [
      ...fonts.map((name) => `emfs:${MOUNT}/playground/public/pyodide/${name}`),
      `emfs:${MOUNT}/playground/public/${manifest.path}`,
    ],
  );
  await pyodide.runPythonAsync(`
import micropip
for wheel in _wheels:
    await micropip.install(wheel)
`);

  // What this compared with: printed, so that a red run says which builds disagreed.
  const versions = String(
    await pyodide.runPythonAsync(`
from importlib.metadata import version
import sys
" ".join(
    [f"Python {sys.version.split()[0]} ({sys.platform})"]
    + [f"{name} {version(name)}" for name in (
        "scenet", "fonttools", "numpy", "shapely", "kiwisolver", "pydantic", "pyyaml",
    )]
)
`),
  );
  console.log(versions);

  pyodide.globals.set("_script", `${MOUNT}/scripts/update_golden.py`);
  const status = Number(
    await pyodide.runPythonAsync(`
import os, runpy, sys
os.chdir("${MOUNT}")
sys.argv = [_script, "--check"]
try:
    runpy.run_path(_script, run_name="__main__")
    status = 0
except SystemExit as exit:
    status = exit.code if isinstance(exit.code, int) else 1
status
`),
  );
  console.log(status === 0 ? "Every golden matches under Pyodide." : "Goldens differ under Pyodide.");
  return status;
}

process.exitCode = await main();
