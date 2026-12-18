import assert from "node:assert/strict";
import { mkdtemp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { ASSET_MANIFEST, MAX_RELEASES, retainPreviousAssets } from "./retain-previous-assets.mjs";

test("uses a manifest filename that the Pages artifact packager retains", () => {
  assert.equal(ASSET_MANIFEST.startsWith("."), false);
});

async function fixture() {
  const root = await mkdtemp(path.join(os.tmpdir(), "wtp-pages-assets-"));
  const current = path.join(root, "current");
  const previous = path.join(root, "previous");
  await mkdir(path.join(current, "assets"), { recursive: true });
  await mkdir(path.join(previous, "assets"), { recursive: true });
  return { root, current, previous };
}

test("records the current release when no previous artifact exists", async () => {
  const { root, current } = await fixture();
  try {
    await writeFile(path.join(current, "assets", "index-new.js"), "new");
    const result = await retainPreviousAssets(current);
    const manifest = JSON.parse(await readFile(path.join(current, ASSET_MANIFEST), "utf8"));

    assert.deepEqual(result, { current: 1, retained: 0 });
    assert.deepEqual(manifest.assets, ["assets/index-new.js"]);
    assert.deepEqual(manifest.releases[0].assets, ["assets/index-new.js"]);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test("keeps a legacy artifact's hashed assets without replacing the new build", async () => {
  const { root, current, previous } = await fixture();
  try {
    await writeFile(path.join(current, "assets", "index-new.js"), "new");
    await writeFile(path.join(previous, "assets", "index-old.js"), "old");
    await writeFile(path.join(previous, "index.html"), "old html must not be copied");

    const result = await retainPreviousAssets(current, previous);

    assert.deepEqual(result, { current: 1, retained: 1 });
    assert.equal(await readFile(path.join(current, "assets", "index-new.js"), "utf8"), "new");
    assert.equal(await readFile(path.join(current, "assets", "index-old.js"), "utf8"), "old");
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test("uses the prior manifest and caps the retained release window", async () => {
  const { root, current, previous } = await fixture();
  try {
    await writeFile(path.join(current, "assets", "index-new.js"), "new");
    const releases = [];
    for (let index = 0; index < MAX_RELEASES + 2; index += 1) {
      const name = `assets/index-${index}.js`;
      await writeFile(path.join(previous, "assets", `index-${index}.js`), String(index));
      releases.push({ generatedAt: `release-${index}`, assets: [name] });
    }
    await writeFile(
      path.join(previous, ASSET_MANIFEST),
      JSON.stringify({ version: 2, releases }),
    );

    const result = await retainPreviousAssets(current, previous);

    assert.deepEqual(result, { current: 1, retained: MAX_RELEASES - 1 });
    await assert.rejects(
      readFile(path.join(current, "assets", `index-${MAX_RELEASES - 1}.js`)),
      { code: "ENOENT" },
    );
    const manifest = JSON.parse(await readFile(path.join(current, ASSET_MANIFEST), "utf8"));
    assert.deepEqual(manifest.assets, ["assets/index-new.js"]);
    assert.equal(manifest.releases.length, MAX_RELEASES);
    assert.deepEqual(manifest.releases[1].assets, ["assets/index-0.js"]);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
