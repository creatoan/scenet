/** Stands for the run: it settles while a child it started still waits on its input. */

import { spawn } from "node:child_process";

import { endWhenSettled } from "../../e2e/exit";

async function main(): Promise<void> {
  spawn(process.execPath, ["-e", "process.stdin.resume()"], { stdio: "pipe" });
  if (process.argv[2] === "fail") throw new Error("the run failed");
}

endWhenSettled(main());
