/**
 * What `scenet build` says beside the files it wrote, for the preview to show.
 *
 * No `vscode` import: this is tested on its own.
 */

/** A line of stderr that is a note on the document, once its file's name is taken off. */
const ON_THE_DOCUMENT = /^:(?:\d+:\d+:)? note: (.*)$/;

/** What starts a line about the files written, and every note before Scenet 0.18. */
const PLAIN = "note: ";

/**
 * The notes of a build, without the name of the file, which the preview's title gives.
 *
 * Since Scenet 0.18 they are on stderr, one on the document as `scenet check` prints it:
 * `FILE:LINE:COLUMN: note: RULE: MESSAGE`. An older one prints `note: MESSAGE` on stdout,
 * and the extension runs whichever is installed.
 */
export function notesOf(file: string, stdout: string, stderr: string): readonly string[] {
  return `${stdout}\n${stderr}`.split(/\r?\n/).flatMap((line) => {
    if (line.startsWith(PLAIN)) return [line.slice(PLAIN.length)];
    if (!line.startsWith(file)) return [];
    const said = ON_THE_DOCUMENT.exec(line.slice(file.length))?.[1];
    return said === undefined ? [] : [said];
  });
}

/** What the CLI starts each message about a failure with. */
const PROGRAM = "scenet: ";

/** A place in the document, once its file's name is taken off: `:LINE:COLUMN: MESSAGE`. */
const PLACED = /^:(\d+):(\d+): (.*)$/;

/**
 * Why a build failed, in Scenet's words: not the command that was run, which names a
 * temporary folder, and a line and column of the document where Scenet gave them.
 *
 * `error` is what `execFile` rejected with: it holds the process's `stderr`, and `code`
 * is a string, such as `ENOENT`, when the process never ran.
 */
export function saidOnFailure(file: string, scratch: string, executable: string, error: unknown): string {
  const { stderr, code, message } = error as { stderr?: string; code?: unknown; message?: string };
  const said = (stderr ?? "").trim();
  if (said === "") {
    if (typeof code === "string") {
      return `Could not run '${executable}' (${code}). Install scenet, or set scenet.executable.`;
    }
    return message ?? String(error);
  }
  return said
    .split(/\r?\n/)
    .map((line) => {
      let text = line.startsWith(PROGRAM) ? line.slice(PROGRAM.length) : line;
      text = text.replaceAll(`${scratch}/`, "").replaceAll(`${scratch}\\`, "");
      if (!text.startsWith(`${file}:`)) return text;
      const rest = text.slice(file.length);
      const placed = PLACED.exec(rest);
      return placed === null ? rest.slice(1).trim() : `line ${placed[1]}, column ${placed[2]}: ${placed[3]}`;
    })
    .join("\n");
}
