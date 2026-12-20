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
