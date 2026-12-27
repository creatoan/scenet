/**
 * The end-to-end run once sat until CI cancelled it, its tests all passed: the VS Code
 * download had been aborted and retried, and the `tar` of the first attempt, its input
 * never ended, kept node alive. The run ends itself once its work has settled.
 */

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { join } from "node:path";
import { describe, test } from "node:test";

/** A run that does not end is stopped at the limit, and has no exit status. */
const end = (outcome: "pass" | "fail") =>
  spawnSync(process.execPath, ["--import", "tsx", join(__dirname, "fixtures", "left-open.ts"), outcome], {
    encoding: "utf8",
    timeout: 60_000,
  });

describe("endWhenSettled", () => {
  test("a run that passed ends with 0, though a child it left is still waiting", () => {
    assert.equal(end("pass").status, 0);
  });

  test("a run that failed ends with 1 and says why", () => {
    const failed = end("fail");
    assert.equal(failed.status, 1);
    assert.match(failed.stderr, /the run failed/);
  });
});
