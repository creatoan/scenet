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
import { rm } from "node:fs/promises";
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

/** The longest a Unix socket path may be, in bytes: `sun_path` is 104 with its NUL. */
export const SOCKET_PATH_LIMIT = 103;
/** The socket VS Code creates in its user-data directory (`<version>-main.sock`). */
export const SOCKET_NAME = "1.10-main.sock";
/** The prefix of the run's directory; `mkdtemp` adds six characters. */
export const USER_DATA_PREFIX = "scenet-vsc-";

export function socketPathFor(userDataDir: string): string {
  return `${userDataDir}/${SOCKET_NAME}`;
}

/** Fail before VS Code starts, with a message, rather than let it crash at launch. */
export function assertSocketPathFits(userDataDir: string): void {
  const path = socketPathFor(userDataDir);
  const length = Buffer.byteLength(path);
  if (length > SOCKET_PATH_LIMIT) {
    throw new Error(
      `VS Code's IPC socket path would be ${length} bytes, over the ${SOCKET_PATH_LIMIT}-byte ` +
        `Unix socket limit, and VS Code would crash at start: ${path}`,
    );
  }
}

/**
 * The directory to create the run's user-data directory in: the OS temp directory, or
 * `/tmp` on POSIX when that one is too long (macOS temp directories can be).
 */
export function chooseUserDataParent(temp: string, platform: string): string {
  if (platform === "win32") return temp;
  const created = `${temp}/${USER_DATA_PREFIX}${"x".repeat(6)}`;
  return Buffer.byteLength(socketPathFor(created)) <= SOCKET_PATH_LIMIT ? temp : "/tmp";
}

export interface RemoveOptions {
  /** Replaceable so a test can make the removal fail. */
  readonly remove?: typeof rm;
  readonly warn?: (message: string) => void;
}

/**
 * Remove the run's user-data directory, waiting for VS Code to let it go.
 *
 * On Windows the extension host still holds its log files a moment after the editor has
 * exited, and removing them then fails. Node's asynchronous `rm` tries again while a file
 * is held; `rmSync` fails at once, whatever `maxRetries` says (seen on Node 24). What still
 * cannot go is left behind with a warning, so the run keeps its own outcome.
 */
export async function removeUserData(path: string, options: RemoveOptions = {}): Promise<void> {
  const remove = options.remove ?? rm;
  const warn = options.warn ?? console.warn;
  try {
    await remove(path, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  } catch (error) {
    warn(`could not remove ${path}, left behind: ${error instanceof Error ? error.message : String(error)}`);
  }
}
