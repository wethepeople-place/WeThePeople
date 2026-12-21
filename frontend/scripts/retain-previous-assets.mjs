import { copyFile, mkdir, readFile, readdir, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

// GitHub Pages' artifact packager omits dot-prefixed files. Keep this public
// filename so the next workflow run can recover the bounded release history.
export const ASSET_MANIFEST = "wtp-release-assets.json";
export const MAX_RELEASES = 5;

async function listFiles(root, relative = "") {
  const directory = path.join(root, relative);
  let entries;
  try {
    entries = await readdir(directory, { withFileTypes: true });
  } catch (error) {
    if (error?.code === "ENOENT") return [];
    throw error;
  }

  const files = [];
  for (const entry of entries) {
    const child = path.posix.join(relative.replaceAll("\\", "/"), entry.name);
    if (entry.isDirectory()) files.push(...await listFiles(root, child));
    if (entry.isFile()) files.push(child);
  }
  return files.sort();
}

function safeAssetPath(candidate) {
  if (typeof candidate !== "string") return null;
  const normalized = path.posix.normalize(candidate.replaceAll("\\", "/"));
  if (!normalized.startsWith("assets/") || normalized.includes("../")) return null;
  return normalized;
}

async function previousReleases(previousDist) {
  const manifestPath = path.join(previousDist, ASSET_MANIFEST);
  try {
    const manifest = JSON.parse(await readFile(manifestPath, "utf8"));
    if (manifest?.version === 2 && Array.isArray(manifest.releases)) {
      return manifest.releases
        .map((release) => ({
          generatedAt: release?.generatedAt,
          assets: Array.isArray(release?.assets)
            ? release.assets.map(safeAssetPath).filter(Boolean)
            : [],
        }))
        .filter((release) => release.assets.length > 0)
        .slice(0, MAX_RELEASES - 1);
    }
    if (manifest?.version === 1 && Array.isArray(manifest.assets)) {
      return [{
        generatedAt: manifest.generatedAt,
        assets: manifest.assets.map(safeAssetPath).filter(Boolean),
      }];
    }
  } catch (error) {
    if (error?.code !== "ENOENT" && !(error instanceof SyntaxError)) throw error;
  }
  return [{ generatedAt: undefined, assets: await listFiles(previousDist, "assets") }];
}

export async function retainPreviousAssets(currentDist, previousDist) {
  const currentAssets = await listFiles(currentDist, "assets");
  if (currentAssets.length === 0) {
    throw new Error(`No built assets found under ${path.join(currentDist, "assets")}`);
  }

  const generatedAt = new Date().toISOString();
  const priorReleases = previousDist ? await previousReleases(previousDist) : [];

  let retained = 0;
  if (previousDist) {
    for (const relative of new Set(priorReleases.flatMap((release) => release.assets))) {
      const source = path.join(previousDist, ...relative.split("/"));
      const destination = path.join(currentDist, ...relative.split("/"));
      try {
        if (!(await stat(source)).isFile()) continue;
        await stat(destination);
      } catch (error) {
        if (error?.code !== "ENOENT") throw error;
        await mkdir(path.dirname(destination), { recursive: true });
        await copyFile(source, destination);
        retained += 1;
      }
    }
  }

  const manifest = {
    version: 2,
    generatedAt,
    assets: currentAssets,
    releases: [
      { generatedAt, assets: currentAssets },
      ...priorReleases,
    ].slice(0, MAX_RELEASES),
  };
  await writeFile(
    path.join(currentDist, ASSET_MANIFEST),
    `${JSON.stringify(manifest, null, 2)}\n`,
    "utf8",
  );

  return { current: currentAssets.length, retained };
}

async function main() {
  const [, , currentDist, previousDist] = process.argv;
  if (!currentDist) {
    throw new Error("Usage: node retain-previous-assets.mjs <current-dist> [previous-dist]");
  }
  const result = await retainPreviousAssets(currentDist, previousDist);
  console.log(`Current assets: ${result.current}; retained previous assets: ${result.retained}`);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  await main();
}
