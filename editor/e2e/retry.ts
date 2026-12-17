/**
 * Retry a step that talks to a service outside the repository.
 *
 * The Marketplace once answered "Extension 'redhat.vscode-yaml@1.25.0' not found" for a
 * version it still lists, and the next run found it. A pin stays a pin (the run means the
 * same thing every time), so the answer is to ask again after a pause, and when every
 * attempt fails to say which step it was and why, rather than leave one line of CLI output.
 */

export interface RetryOptions {
  /** How many times the step is tried in all. */
  readonly attempts: number;
  /** The pause, in milliseconds, after the first failure, the second, and so on. */
  readonly pauses: readonly number[];
  /** Replaceable so a test need not wait. */
  readonly sleep?: (milliseconds: number) => Promise<void>;
}

const wait = (milliseconds: number): Promise<void> =>
  new Promise((done) => setTimeout(done, milliseconds));

export async function withRetries(
  what: string,
  step: () => Promise<void>,
  options: RetryOptions,
): Promise<void> {
  const sleep = options.sleep ?? wait;
  let failure: unknown;
  for (let attempt = 1; attempt <= options.attempts; attempt += 1) {
    try {
      await step();
      return;
    } catch (error) {
      failure = error;
      if (attempt < options.attempts) {
        const pause = options.pauses[Math.min(attempt - 1, options.pauses.length - 1)] ?? 0;
        console.warn(`${what} failed (attempt ${attempt} of ${options.attempts}); retrying in ${pause} ms`);
        await sleep(pause);
      }
    }
  }
  const cause = failure instanceof Error ? failure.message : String(failure);
  throw new Error(`${what} failed ${options.attempts} times: ${cause}`, { cause: failure });
}
