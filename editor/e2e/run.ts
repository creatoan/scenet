/**
 * Run the extension end to end, in a real VS Code.
 *
 * The unit tests (`test/`) cover every decision the extension makes, in modules without a
 * `vscode` import. What they cannot cover is the glue: that VS Code activates the
 * extension, that a check runs on open and on save, that its findings land in the
 * Problems list where they should, and that they go when fixed. A run in a real editor
 * found a bug the unit tests could not: the preview ran `scenet` from VS Code's install
 * directory. So this runs one.
 *
 * It downloads the oldest VS Code `engines.vscode` admits -- the one the extension
 * promises to run on -- installs the YAML extension it depends on, and opens the
 * repository with the extension under development. `suite.ts` then runs inside that
 * editor. On Linux CI it runs under `xvfb-run`, so no display is needed. A run is
 * isolated: VS Code, its settings and its extensions live in `.vscode-test/`.
 */

import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

import { downloadAndUnzipVSCode, runTests, runVSCodeCommand } from "@vscode/test-electron";

import { endWhenSettled } from "./exit";
import { RETRY_PAUSES, downloadEditor, withRetries } from "./retry";
import {
  USER_DATA_PREFIX,
  assertSocketPathFits,
  chooseUserDataParent,
  removeUserData,
  writeEditorSettings,
} from "./settings";

/** Pinned, so a release of it cannot change what this run means. */
const YAML_EXTENSION = "redhat.vscode-yaml@1.25.0";

async function main(): Promise<void> {
  const editor = resolve(__dirname, "..");
  const repository = resolve(editor, "..");
  const manifest = JSON.parse(readFileSync(join(editor, "package.json"), "utf8")) as {
    readonly engines: { readonly vscode: string };
  };
  const version = manifest.engines.vscode.replace(/^[\^~>=]+/, "");

  const executable = await downloadEditor(version, (wanted) => downloadAndUnzipVSCode(wanted));
  // The directory `@vscode/test-electron` launches with, written first so the install
  // below and the run both see the settings. See `settings.ts`: without them the pinned
  // YAML extension is auto-updated while the suite runs.
  // It lives in a fresh short directory outside the repository: VS Code puts its IPC socket
  // there, and a socket path over 103 bytes crashes it at start (a worktree path is long
  // enough to do that). Fresh also means no stale `1.10-main.sock` from an earlier run.
  const userData = mkdtempSync(join(chooseUserDataParent(tmpdir(), process.platform), USER_DATA_PREFIX));
  try {
    assertSocketPathFits(userData);
    await run(userData, executable, editor, repository, version);
  } finally {
    await removeUserData(userData);
  }
}

async function run(
  userData: string,
  executable: string,
  editor: string,
  repository: string,
  version: string,
): Promise<void> {
  writeEditorSettings(userData);
  // Into the run's own extensions directory, which is the one `runTests` launches with.
  // The Marketplace is outside our control and has answered "not found" for this pinned
  // version once, so the install is retried; the pin itself is not loosened.
  await withRetries(
    `installing ${YAML_EXTENSION} from the Marketplace`,
    () => runVSCodeCommand(["--install-extension", YAML_EXTENSION, `--user-data-dir=${userData}`], { version }),
    { attempts: 4, pauses: RETRY_PAUSES },
  );

  await runTests({
    vscodeExecutablePath: executable,
    extensionDevelopmentPath: editor,
    extensionTestsPath: join(__dirname, "suite.js"),
    // The repository is the workspace, so `uv run scenet` finds the project and the
    // rule corpus is at hand.
    // (`@vscode/test-electron` itself passes --disable-workspace-trust, --skip-welcome and
    // --skip-release-notes.)
    launchArgs: [repository, `--user-data-dir=${userData}`],
  });
}

endWhenSettled(main());
