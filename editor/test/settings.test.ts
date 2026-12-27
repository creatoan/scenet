/**
 * The end-to-end editor must not replace the YAML extension it pinned: VS Code logged
 * "Auto updating outdated extensions. redhat.vscode-yaml" during the suite.
 */

import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { existsSync, mkdirSync, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import { EDITOR_SETTINGS, removeUserData, writeEditorSettings } from "../e2e/settings";

test("the run turns extension auto-update and auto-check off", () => {
  assert.equal(EDITOR_SETTINGS["extensions.autoUpdate"], false);
  assert.equal(EDITOR_SETTINGS["extensions.autoCheckUpdates"], false);
});

test("the settings land in the user settings of the given user-data directory", () => {
  const directory = mkdtempSync(join(tmpdir(), "scenet-e2e-"));
  writeEditorSettings(directory);
  const written = JSON.parse(readFileSync(join(directory, "User", "settings.json"), "utf8"));
  assert.deepEqual(written, EDITOR_SETTINGS);
});

import {
  SOCKET_NAME,
  SOCKET_PATH_LIMIT,
  assertSocketPathFits,
  chooseUserDataParent,
  socketPathFor,
} from "../e2e/settings";

test("the socket path is the user-data directory plus VS Code's main socket name", () => {
  assert.equal(socketPathFor("/tmp/x"), `/tmp/x/${SOCKET_NAME}`);
});

test("a socket path of exactly the limit fits, one byte more does not", () => {
  const room = SOCKET_PATH_LIMIT - SOCKET_NAME.length - 1;
  assert.doesNotThrow(() => assertSocketPathFits("/".padEnd(room, "a")));
  assert.throws(() => assertSocketPathFits("/".padEnd(room + 1, "a")), /103/);
});

test("the error names the path, its length and the limit", () => {
  const long = `/${"a".repeat(120)}`;
  assert.throws(() => assertSocketPathFits(long), (error: Error) => {
    assert.ok(error.message.includes(long));
    assert.ok(error.message.includes(String(socketPathFor(long).length)));
    return true;
  });
});

test("a short temp directory is kept", () => {
  assert.equal(chooseUserDataParent("/tmp", "linux"), "/tmp");
  assert.equal(chooseUserDataParent("/var/folders/ab/cdef/T", "darwin"), "/var/folders/ab/cdef/T");
});

test("a temp directory too long for the socket falls back to /tmp on POSIX", () => {
  const long = `/var/folders/${"a".repeat(80)}/T`;
  assert.equal(chooseUserDataParent(long, "darwin"), "/tmp");
  assert.equal(chooseUserDataParent(long, "linux"), "/tmp");
});

test("on Windows the temp directory is kept whatever its length", () => {
  const long = `C:\\Users\\${"a".repeat(80)}\\Temp`;
  assert.equal(chooseUserDataParent(long, "win32"), long);
});

test("a directory still held for a moment after the editor exits is removed", async () => {
  // VS Code's extension host holds its log files that way. Windows does not remove the
  // working directory of a running process; elsewhere this one goes at once.
  const directory = mkdtempSync(join(tmpdir(), "scenet-e2e-"));
  const logs = join(directory, "logs");
  mkdirSync(logs);
  const script = "process.stdout.write('up'); setTimeout(() => {}, 500)";
  const holder = spawn(process.execPath, ["-e", script], { cwd: logs });
  await once(holder.stdout, "data");
  const warnings: string[] = [];
  await removeUserData(directory, { warn: (message) => warnings.push(message) });
  assert.deepEqual(warnings, []);
  assert.equal(existsSync(directory), false);
});

test("a directory that cannot be removed is named in a warning, and nothing is thrown", async () => {
  const warnings: string[] = [];
  await removeUserData("held", {
    remove: async () => {
      throw new Error("EPERM, Permission denied");
    },
    warn: (message) => warnings.push(message),
  });
  assert.deepEqual(warnings, ["could not remove held, left behind: EPERM, Permission denied"]);
});
