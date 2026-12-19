// Records what the landing page's film was rendered from and what it came to, in rendered.json:
// the digest of the composition and of each file it loads from this folder, the HyperFrames and
// GSAP that rendered it, the commands that made it, and the digest of the film and its still.
// tests/test_landing.py holds the committed film to this record and the record to the
// composition, so that a change to the composition (a line of `check`, a caption, a drawing)
// that was never rendered fails there instead of reaching the page.
// Usage: node stamp.mjs   (the last step of `npm run build`, after render, encode and poster)
import { createHash } from "node:crypto";
import { existsSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../..");
const require = createRequire(import.meta.url);
const html = readFileSync(resolve(here, "index.html"), "utf8");
const pkg = JSON.parse(readFileSync(resolve(here, "package.json"), "utf8"));
const raw = resolve(here, "renders/vord-raw.mp4");
const FILM = ["web/landing/media/vord.mp4", "web/landing/media/vord-poster.png"];

// The files the composition loads from this folder: its drawings and its fonts. GSAP comes from
// node_modules, and the version installed there is recorded below.
const loaded = [...html.matchAll(/(?:\bsrc="|\burl\(")([^"]+)"/g)]
  .map(([, name]) => name)
  .filter((name) => !name.startsWith("node_modules/"));
const sources = [...new Set(["index.html", ...loaded])].sort().map((name) => `media/video/${name}`);

// A record is only true of a film rendered after its sources last changed, and encoded after
// that render: refuse to write one otherwise.
if (!existsSync(raw)) {
  throw new Error("no renders/vord-raw.mp4: run `npm run build`, which renders the film first");
}
const rendered = statSync(raw).mtimeMs;
for (const name of sources) {
  if (statSync(resolve(root, name)).mtimeMs > rendered) {
    throw new Error(`${name} changed after the film was rendered: run \`npm run build\``);
  }
}
for (const name of FILM) {
  if (statSync(resolve(root, name)).mtimeMs < rendered) {
    throw new Error(`${name} is older than the render: run \`npm run build\``);
  }
}

const digest = (name) => createHash("sha256").update(readFileSync(resolve(root, name))).digest("hex");
const record = (names) => Object.fromEntries(names.map((name) => [name, digest(name)]));
const installed = (name) => require(`${name}/package.json`).version;

const stamp = {
  sources: record(sources),
  tools: { hyperframes: installed("hyperframes"), gsap: installed("gsap") },
  steps: { render: pkg.scripts.render, encode: pkg.scripts.encode, poster: pkg.scripts.poster },
  film: record(FILM),
};
const out = resolve(here, "rendered.json");
writeFileSync(out, JSON.stringify(stamp, null, 2) + "\n");
console.log(`${sources.length} sources and ${FILM.length} outputs recorded in ${out}`);
