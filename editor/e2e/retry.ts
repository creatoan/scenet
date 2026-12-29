/**
 * Retry a step that talks to a service outside the repository.
 *
 * The Marketplace once answered "Extension 'redhat.vscode-yaml@1.25.0' not found" for a
 * version it still lists, and the next run found it. A pin stays a pin (the run means the
 * same thing every time), so the answer is to ask again after a pause, and when every
 * attempt fails to say which step it was and why, rather than leave one line of CLI output.
 *
 * The download of VS Code goes the same way. `@vscode/test-electron` retries the archive,
 * but asks which versions exist with a single try, and one connection that timed out there
 * failed a run.
 */

export interface RetryOptions {
  /** How many times the step is tried in all. */
  readonly attempts: number;
  /** The pause, in milliseconds, after the first failure, the second, and so on. */
  readonly pauses: readonly number[];
  /** Added to the final error: where the fault is likely to be. */
  readonly blame?: string;
  /** Replaceable so a test need not wait. */
  readonly sleep?: (milliseconds: number) => Promise<void>;
}

const wait = (milliseconds: number): Promise<void> =>
  new Promise((done) => setTimeout(done, milliseconds));

export async function withRetries<T>(
  what: string,
  step: () => Promise<T>,
  options: RetryOptions,
): Promise<T> {
  const sleep = options.sleep ?? wait;
  let failure: unknown;
  for (let attempt = 1; attempt <= options.attempts; attempt += 1) {
    try {
      return await step();
    } catch (error) {
      failure = error;
      if (attempt < options.attempts) {
        const pause = options.pauses[Math.min(attempt - 1, options.pauses.length - 1)] ?? 0;
        console.warn(`${what} failed (attempt ${attempt} of ${options.attempts}); retrying in ${pause} ms`);
        await sleep(pause);
      }
    }
  }
  const blame = options.blame === undefined ? "" : `; ${options.blame}`;
  throw new Error(`${what} failed ${options.attempts} times${blame}: ${describe(failure)}`, {
    cause: failure,
  });
}

/** One line for a failure. Node's `AggregateError`, for a host no address of which answers,
 * has an empty message and says what happened in `code` alone. */
function describe(failure: unknown): string {
  if (!(failure instanceof Error)) return String(failure);
  return failure.message || (failure as NodeJS.ErrnoException).code || failure.name;
}

/** The pauses between tries, for the Marketplace and for the download alike. */
export const RETRY_PAUSES: readonly number[] = [5_000, 15_000, 45_000];

/** Download VS Code, asking again when the network lets the run down. */
export function downloadEditor(
  version: string,
  download: (version: string) => Promise<string>,
  sleep?: (milliseconds: number) => Promise<void>,
): Promise<string> {
  return withRetries(`downloading VS Code ${version}`, () => download(version), {
    attempts: 4,
    pauses: RETRY_PAUSES,
    blame: "the likely cause is the network or the update server, not the extension",
    ...(sleep === undefined ? {} : { sleep }),
  });
}
