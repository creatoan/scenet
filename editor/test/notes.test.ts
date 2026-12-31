/**
 * The notes the preview shows, read from what `scenet build` printed.
 */

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { notesOf, saidOnFailure } from "../src/notes";

const FILE = "/comic/duel.panel.yaml";

describe("the notes of a build", () => {
  test("on stderr, with a place or without one, less the file's name", () => {
    const stderr = [
      `${FILE}:9:13: note: word-limit: this balloon holds 34 words`,
      `${FILE}: note: camera-retreated: camera retreated to 34%`,
      "note: art/street.png is linked, so it was copied beside the SVG",
      "",
    ].join("\n");
    assert.deepEqual(notesOf(FILE, "wrote /tmp/preview.svg\n", stderr), [
      "word-limit: this balloon holds 34 words",
      "camera-retreated: camera retreated to 34%",
      "art/street.png is linked, so it was copied beside the SVG",
    ]);
  });

  test("on stdout, as Scenet 0.17 and older print them", () => {
    assert.deepEqual(
      notesOf(FILE, "wrote /tmp/preview.svg\r\nnote: camera retreated to 34%\r\n", ""),
      ["camera retreated to 34%"],
    );
  });

  test("a file on a Windows drive, whose name holds a colon", () => {
    const file = "C:\\comic\\duel.panel.yaml";
    assert.deepEqual(notesOf(file, "", `${file}:9:13: note: word-limit: long\r\n`), [
      "word-limit: long",
    ]);
  });

  test("nothing else on stderr is a note", () => {
    const stderr = `replaced art/street.png\n${FILE}:1:1: file-read: a note: of sorts\n`;
    assert.deepEqual(notesOf(FILE, "", stderr), []);
  });
});

describe("what a failed build says", () => {
  const SCRATCH = "/tmp/scenet-preview-Ab12";
  const command = `Command failed: scenet build ${FILE} -o ${SCRATCH}/preview.svg`;
  const failed = (stderr: string, code: number | string = 1): Error =>
    Object.assign(new Error(`${command}\n${stderr}`), { code, stderr });
  const said = (stderr: string, code?: number | string): string =>
    saidOnFailure(FILE, SCRATCH, "scenet", failed(stderr, code));

  test("is Scenet's words, without the command or the program's name", () => {
    assert.equal(
      said("scenet: puppet 'alice' has no pose 'flying'\n"),
      "puppet 'alice' has no pose 'flying'",
    );
  });

  test("keeps the line and column, less the file's name", () => {
    assert.equal(
      said(`scenet: ${FILE}:7:5: invalid-field: not a mapping\r\n`),
      "line 7, column 5: invalid-field: not a mapping",
    );
    assert.equal(said(`scenet: ${FILE}: unsupported extension`), "unsupported extension");
    assert.equal(said("scenet: /comic/cast.puppet.yaml:2:1: puppet-file: wrong"),
      "/comic/cast.puppet.yaml:2:1: puppet-file: wrong");
  });

  test("names no temporary file", () => {
    assert.equal(
      said(`scenet: ${SCRATCH}/preview.svg: Permission denied`),
      "preview.svg: Permission denied",
    );
  });

  test("says why when nothing was said", () => {
    assert.equal(
      said("", "ENOENT"),
      "Could not run 'scenet' (ENOENT). Install scenet, or set scenet.executable.",
    );
    assert.equal(
      saidOnFailure(FILE, SCRATCH, "scenet", new Error("disk full")),
      "disk full",
    );
  });
});
