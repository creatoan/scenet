/**
 * The notes the preview shows, read from what `scenet build` printed.
 */

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { notesOf } from "../src/notes";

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
