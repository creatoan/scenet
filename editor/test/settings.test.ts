/**
 * The end-to-end editor must not replace the YAML extension it pinned: VS Code logged
 * "Auto updating outdated extensions. redhat.vscode-yaml" during the suite.
 */

import assert from "node:assert/strict";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import { EDITOR_SETTINGS, writeEditorSettings } from "../e2e/settings";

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
