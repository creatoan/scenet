/**
 * End the end-to-end run when its work has settled, whatever is still open.
 *
 * Node ends on its own only once nothing is left open, and `@vscode/test-electron` can
 * leave something: when the VS Code download is aborted it tries again, but the `tar` of
 * the failed attempt is never given the end of its input, nor stopped. That child kept
 * node alive, and a run whose tests had all passed sat until CI's time limit cancelled it.
 */
export function endWhenSettled(main: Promise<void>): void {
  main.then(
    () => process.exit(0),
    (error: unknown) => {
      console.error(error);
      process.exit(1);
    },
  );
}
