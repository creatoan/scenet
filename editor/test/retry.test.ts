/**
 * The end-to-end run installs the YAML extension from the Marketplace, and the Marketplace
 * once answered "not found" for a version it still lists, failing the run before any test.
 * An install is retried with a growing pause, and when it still fails the error names the
 * pinned extension, not just the CLI's one line.
 *
 * The download of VS Code itself failed the same way once, on a connection that timed out.
 */

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { downloadEditor, withRetries } from "../e2e/retry";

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

  test("hands back what the step returned", async () => {
    let calls = 0;
    const result = await withRetries(
      "download",
      async () => {
        calls += 1;
        if (calls < 2) throw new Error("reset");
        return "the path";
      },
      { attempts: 2, pauses: [], sleep: async () => undefined },
    );
    assert.equal(result, "the path");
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

describe("downloadEditor", () => {
  /** What Node throws when no address of a host answers: the message is empty. */
  const timedOut = (): Error =>
    Object.assign(new AggregateError([new Error("connect ETIMEDOUT")], ""), { code: "ETIMEDOUT" });

  test("asks again after a connection that timed out, and returns the executable", async () => {
    const asked: string[] = [];
    const executable = await downloadEditor(
      "1.100.0",
      async (version) => {
        asked.push(version);
        if (asked.length < 3) throw timedOut();
        return "/tmp/code";
      },
      async () => undefined,
    );
    assert.equal(executable, "/tmp/code");
    assert.deepEqual(asked, ["1.100.0", "1.100.0", "1.100.0"]);
  });

  test("says the network is the cause when every try fails", async () => {
    const pauses: number[] = [];
    await assert.rejects(
      downloadEditor(
        "1.100.0",
        async () => {
          throw timedOut();
        },
        async (ms) => void pauses.push(ms),
      ),
      (error: Error) => {
        assert.match(error.message, /downloading VS Code 1\.100\.0 failed 4 times/);
        assert.match(error.message, /the network/);
        assert.match(error.message, /ETIMEDOUT/);
        return true;
      },
    );
    assert.deepEqual(pauses, [5_000, 15_000, 45_000]);
  });
});
