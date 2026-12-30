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
