// Records what the landing page's film was rendered from and what it came to, in rendered.json:
// the digest of the composition and of each file it loads from this folder, the HyperFrames and
// GSAP that rendered it, the commands that made it, and the digest of the film and its still.
// tests/test_landing.py holds the committed film to this record and the record to the
// composition, so that a change to the composition (a line of `check`, a caption, a drawing)
// that was never rendered fails there instead of reaching the page.
//
// `npm run build` runs it twice. `node stamp.mjs --begin`, first, notes the sources, versions
// and commands in renders/stamp-begin.json. `node stamp.mjs`, last, writes the record only when
// the render, the film and the still were all made after that note, in that order, and the
// sources, versions and commands are still the ones noted; it then removes the note, so that it
// never records a film it did not see made.
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../..");
const RAW = resolve(here, "renders/vord-raw.mp4");
const BEGUN = resolve(here, "renders/stamp-begin.json");
const FILM = ["web/landing/media/vord.mp4", "web/landing/media/vord-poster.png"];
const TOOLS = ["hyperframes", "gsap"];
const STEPS = ["render", "encode", "poster"];
// A file is loaded by src= or href=, or by url() in a style, quoted or not. GSAP comes from
// node_modules, and the version installed there is noted instead.
const LOADS = /(?:\b(?:src|href)\s*=\s*["']?|\burl\(\s*["']?)([^"'()\s>]+)/g;

const read = (path) => readFileSync(path, "utf8");
const digest = (name) => createHash("sha256").update(readFileSync(resolve(root, name))).digest("hex");
const again = "run `npm run build`, which renders the film and records it";

// What the film is made from and with, as it is now.
function made() {
  const html = read(resolve(here, "index.html"));
  const pkg = JSON.parse(read(resolve(here, "package.json")));
  const loaded = [...html.matchAll(LOADS)]
    .map(([, name]) => name)
    .filter((name) => !/^(node_modules\/|#|data:)/.test(name));
  const sources = [...new Set(["index.html", ...loaded])].sort().map((name) => `media/video/${name}`);
  const installed = (name) =>
    JSON.parse(read(resolve(here, "node_modules", name, "package.json"))).version;
  return {
    sources: Object.fromEntries(sources.map((name) => [name, digest(name)])),
    tools: Object.fromEntries(TOOLS.map((name) => [name, installed(name)])),
    steps: Object.fromEntries(STEPS.map((name) => [name, pkg.scripts[name]])),
  };
}

if (process.argv[2] === "--begin") {
  mkdirSync(dirname(BEGUN), { recursive: true });
  writeFileSync(BEGUN, JSON.stringify(made(), null, 2) + "\n");
} else {
  if (!existsSync(BEGUN)) {
    throw new Error(`no build has begun since the film was last recorded: ${again}`);
  }
  const begun = statSync(BEGUN).mtimeMs;
  if (!existsSync(RAW) || statSync(RAW).mtimeMs < begun) {
    throw new Error(`the film was not rendered after the build began: ${again}`);
  }
  let previous = statSync(RAW).mtimeMs;
  for (const name of FILM) {
    const at = statSync(resolve(root, name)).mtimeMs;
    if (at < previous) {
      throw new Error(`${name} was not made after the step before it: ${again}`);
    }
    previous = at;
  }
  const now = made();
  if (JSON.stringify(now) !== JSON.stringify(JSON.parse(read(BEGUN)))) {
    throw new Error(`the sources, versions or commands changed during the build: ${again}`);
  }
  const stamp = { ...now, film: Object.fromEntries(FILM.map((name) => [name, digest(name)])) };
  const out = resolve(here, "rendered.json");
  writeFileSync(out, JSON.stringify(stamp, null, 2) + "\n");
  rmSync(BEGUN);
  console.log(`${Object.keys(now.sources).length} sources and ${FILM.length} outputs recorded in ${out}`);
}
