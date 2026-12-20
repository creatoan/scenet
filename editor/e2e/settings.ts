/**
 * The settings the end-to-end editor runs with.
 *
 * The YAML extension is pinned (`run.ts`) so a release of it cannot change what the run
 * means. VS Code would still replace it mid-run: it checks the Marketplace shortly after
 * start-up and logs "Auto updating outdated extensions". `--disable-updates` does not stop
 * that, since it is about VS Code itself, and the CLI has no flag for extensions. The
 * setting is the way, and it goes in the run's own user-data directory.
 */

import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

export const EDITOR_SETTINGS: Readonly<Record<string, unknown>> = {
  "extensions.autoUpdate": false,
  "extensions.autoCheckUpdates": false,
};

/** Write the settings where VS Code reads the user's, under `userDataDir`. */
export function writeEditorSettings(userDataDir: string): void {
  const directory = join(userDataDir, "User");
  mkdirSync(directory, { recursive: true });
  writeFileSync(join(directory, "settings.json"), `${JSON.stringify(EDITOR_SETTINGS, null, 2)}\n`);
}
