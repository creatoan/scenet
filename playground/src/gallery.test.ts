import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  displayOrder,
  docHref,
  exampleHash,
  exampleIndex,
  draftExampleIndex,
  exampleNameFromHash,
  grouped,
  neighbours,
} from "./gallery.ts";
import { tokenFromHash } from "./persist.ts";

/** The manifest's order is free: the tour sits last here and is shown first. */
const gallery = {
  groups: ["Start here", "Staging", "Art"],
  start: 4,
  /** The ids by the position the manifest once had them at: what an old draft remembers. */
  legacy: ["two", "shots", "art", "angles", "tour"],
  examples: [
    { id: "two", file: "01-two.panel.yaml", group: "Start here" },
    { id: "shots", file: "02-shots.scene.yaml", group: "Staging" },
    { id: "art", file: "03-art.scene.yaml", group: "Art" },
    { id: "angles", file: "04-angles.scene.yaml", group: "Staging" },
    { id: "tour", file: "05-tour.scene.yaml", group: "Start here" },
  ],
};

/** The same gallery with its entries in the opposite order, as a maintainer may now leave it. */
const reordered = {
  ...gallery,
  start: 0,
  examples: [...gallery.examples].reverse(),
};

describe("the gallery's groups", () => {
  it("come in the manifest's order, each with its entries in manifest order", () => {
    assert.deepEqual(grouped({ ...gallery, start: -1 }), [
      { name: "Start here", indices: [0, 4] },
      { name: "Staging", indices: [1, 3] },
      { name: "Art", indices: [2] },
    ]);
  });

  it("put the example the playground opens on first in its group", () => {
    assert.deepEqual(grouped(gallery)[0], { name: "Start here", indices: [4, 0] });
  });

  it("leave out a group nothing is in", () => {
    const names = grouped({ ...gallery, groups: [...gallery.groups, "Empty"] }).map((g) => g.name);
    assert.deepEqual(names, ["Start here", "Staging", "Art"]);
  });

  it("still show an entry whose group the manifest does not list, after the others", () => {
    const stray = { ...gallery, examples: [...gallery.examples, { id: "x", file: "06-x", group: "New" }] };
    assert.deepEqual(grouped(stray).at(-1), { name: "New", indices: [5] });
  });
});

describe("walking the gallery", () => {
  const order = displayOrder(gallery);

  it("goes group by group, from the tour", () => {
    assert.deepEqual(order, [4, 0, 1, 3, 2]);
  });

  it("has no previous example before the first, and no next after the last", () => {
    assert.deepEqual(neighbours(order, 4), { previous: undefined, next: 0 });
    assert.deepEqual(neighbours(order, 2), { previous: 3, next: undefined });
  });

  it("steps across a group's edge", () => {
    assert.deepEqual(neighbours(order, 0), { previous: 4, next: 1 });
  });

  it("starts at the first example from a document no example is", () => {
    assert.deepEqual(neighbours(order, -1), { previous: undefined, next: 4 });
    assert.deepEqual(neighbours(order, 99), { previous: undefined, next: 4 });
  });
});

describe("a link to an example by name", () => {
  it("names its file in the fragment", () => {
    assert.equal(exampleHash("tour"), "#example=tour");
  });

  it("is read back from the fragment", () => {
    assert.equal(exampleNameFromHash("#example=tour"), "tour");
    assert.equal(exampleNameFromHash(exampleHash("a b&c.panel.yaml")), "a b&c.panel.yaml");
  });

  it("is not a share link, and a share link is not one", () => {
    assert.equal(tokenFromHash(exampleHash("tour")), undefined);
    assert.equal(exampleNameFromHash("#src=abc"), undefined);
  });

  for (const hash of ["", "#", "#example=", "#other=1"]) {
    it(`is absent from ${JSON.stringify(hash)}`, () => {
      assert.equal(exampleNameFromHash(hash), undefined);
    });
  }

  it("finds the example by its id", () => {
    assert.equal(exampleIndex(gallery.examples, "art"), 2);
    assert.equal(exampleIndex(gallery.examples, "gone"), undefined);
  });

  it("still finds it by its file, so a link written before ids keeps working", () => {
    assert.equal(exampleIndex(gallery.examples, "03-art.scene.yaml"), 2);
    assert.equal(exampleIndex(gallery.examples, "99-gone.panel.yaml"), undefined);
  });

  it("finds the same example after the manifest is reordered", () => {
    assert.equal(exampleIndex(reordered.examples, "art"), 2);
    assert.equal(exampleIndex(reordered.examples, "tour"), 0);
  });
});

describe("a draft's example", () => {
  it("is found by id", () => {
    assert.equal(draftExampleIndex(gallery, { exampleId: "angles", example: -1 }), 3);
  });

  it("is found by its old position through the legacy table, wherever the entry now is", () => {
    // A draft saved when `angles` was the fourth entry (position 3).
    const draft = { exampleId: undefined, example: 3 };
    assert.equal(draftExampleIndex(gallery, draft), 3);
    assert.equal(draftExampleIndex(reordered, draft), 1);
    assert.equal(draftExampleIndex(reordered, { exampleId: undefined, example: 0 }), 4);
  });

  it("is none for a draft that began from no example, or from one that is gone", () => {
    assert.equal(draftExampleIndex(gallery, { exampleId: undefined, example: -1 }), undefined);
    assert.equal(draftExampleIndex(gallery, { exampleId: "gone", example: -1 }), undefined);
    assert.equal(draftExampleIndex(gallery, { exampleId: undefined, example: 99 }), undefined);
  });
});

describe("the documentation an example points to", () => {
  it("is the same version's page, built as HTML, at its heading", () => {
    assert.equal(
      docHref("reference/language/camera.md#camera"),
      "../reference/language/camera.html#camera",
    );
  });

  it("may be a whole page", () => {
    assert.equal(docHref("tutorial/first_panel.md"), "../tutorial/first_panel.html");
  });
});
