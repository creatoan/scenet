/**
 * The end-to-end run installs the YAML extension from the Marketplace, and the Marketplace
 * once answered "not found" for a version it still lists, failing the run before any test.
 * An install is retried with a growing pause, and when it still fails the error names the
 * pinned extension, not just the CLI's one line.
 */

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { withRetries } from "../e2e/retry";

describe("withRetries", () => {
  test("returns at once when the first attempt works", async () => {
    let calls = 0;
    await withRetries("install", async () => {
      calls += 1;
    }, { attempts: 3, pauses: [] });
    assert.equal(calls, 1);
  });

  test("retries a failure, pausing longer each time, and stops at the first success", async () => {
    let calls = 0;
    const pauses: number[] = [];
    await withRetries(
      "install",
      async () => {
        calls += 1;
        if (calls < 3) throw new Error("not found");
      },
      { attempts: 4, pauses: [10, 20, 40], sleep: async (ms) => void pauses.push(ms) },
    );
    assert.equal(calls, 3);
    assert.deepEqual(pauses, [10, 20]);
  });

  test("gives up after the last attempt, naming the task, the count and the cause", async () => {
    let calls = 0;
    await assert.rejects(
      withRetries(
        "install redhat.vscode-yaml@1.25.0",
        async () => {
          calls += 1;
          throw new Error("Extension not found");
        },
        { attempts: 3, pauses: [1, 2], sleep: async () => undefined },
      ),
      (error: Error) => {
        assert.match(error.message, /install redhat\.vscode-yaml@1\.25\.0 failed 3 times/);
        assert.match(error.message, /Extension not found/);
        return true;
      },
    );
    assert.equal(calls, 3);
  });
});
