// Builds the landing page's film and records what it was made from and what it came to, in
// rendered.json: the digest of the composition and of each file it loads from this folder, the
// HyperFrames and GSAP that rendered it, the commands that made it, and the digest of the film and
// its still. tests/test_landing.py holds the committed film to this record and the record to the
// composition, so that a change to the composition (a line of `check`, a caption, a drawing)
// that was never rendered fails there instead of reaching the page.
//
// It notes what the film is made from and with, runs the four steps of package.json (render,
// encode, poster, vtt) one after the other, from a render of its own, and writes the record only
// when each step succeeded and nothing it noted has changed. No record names a film this run did
// not make.
// Usage: node build.mjs   (what `npm run build` runs)
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../..");
const FILM = ["web/landing/media/vord.mp4", "web/landing/media/vord-poster.png"];
// What `render` writes and `encode` reads. It, the film and the still are removed before the
// steps, whatever run left them, so that a step that succeeds and writes nothing leaves the next
// step, and the record, nothing of an earlier run to take.
const RAW = resolve(here, "renders/vord-raw.mp4");
const TOOLS = ["hyperframes", "gsap"];
const STEPS = ["render", "encode", "poster", "vtt"];
// The steps whose commands the record keeps: those that make the film and its still.
const RECORDED = ["render", "encode", "poster"];
// Where the composition names a file it loads: the value of a src, href or srcset attribute, of
// a url() or of an @import, quoted or not. A style sheet's own loads are not followed; the
// composition keeps its style inline. tests/test_landing.py reads them the same way.
const LOADS =
  /\b(src|href|srcset)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))|\burl\(\s*(?:"([^"]*)"|'([^']*)'|([^\s"')]+))\s*\)|@import\s+(?:"([^"]*)"|'([^']*)')/g;

const read = (path) => readFileSync(path, "utf8");
const digest = (name) => createHash("sha256").update(readFileSync(resolve(root, name))).digest("hex");

// The files of this folder the composition loads: each name LOADS finds (each candidate of a
// srcset), without its query or fragment, but for an address with a scheme or a host, and for
// GSAP, which comes from node_modules and whose installed version is noted instead.
function loads(html) {
  const found = new Set();
  for (const match of html.matchAll(LOADS)) {
    const value = match.slice(2).find((group) => group !== undefined);
    const names = match[1] === "srcset"
      ? value.split(",").filter((candidate) => candidate.trim())
        .map((candidate) => candidate.trim().split(/\s+/)[0])
      : [value];
    for (const whole of names) {
      const name = whole.split(/[?#]/)[0];
      if (name && !/^([A-Za-z][A-Za-z0-9+.-]*:|\/\/|node_modules\/)/.test(name)) found.add(name);
    }
  }
  return found;
}

// What the film is made from and with, as it is now.
function made() {
  const pkg = JSON.parse(read(resolve(here, "package.json")));
  const loaded = loads(read(resolve(here, "index.html")));
  const sources = [...new Set(["index.html", ...loaded])].sort().map((name) => `media/video/${name}`);
  const installed = (name) =>
    JSON.parse(read(resolve(here, "node_modules", name, "package.json"))).version;
  return {
    sources: Object.fromEntries(sources.map((name) => [name, digest(name)])),
    tools: Object.fromEntries(TOOLS.map((name) => [name, installed(name)])),
    steps: Object.fromEntries(RECORDED.map((name) => [name, pkg.scripts[name]])),
  };
}

const noted = made();
const scripts = JSON.parse(read(resolve(here, "package.json"))).scripts;
for (const path of [RAW, ...FILM.map((name) => resolve(root, name))]) rmSync(path, { force: true });
for (const step of STEPS) {
  console.log(`> ${step}: ${scripts[step]}`);
  const done = spawnSync(scripts[step], { cwd: here, shell: true, stdio: "inherit" });
  if (done.error) throw done.error;
  if (done.status !== 0) {
    console.error(`${step} failed: nothing is recorded`);
    process.exit(done.status ?? 1);
  }
}
const unwritten = FILM.filter((name) => !existsSync(resolve(root, name)));
if (unwritten.length > 0) {
  throw new Error(`${unwritten.join(" and ")} not written: nothing is recorded`);
}
const now = made();
if (JSON.stringify(now) !== JSON.stringify(noted)) {
  throw new Error("the sources, versions or commands changed during the build: nothing is recorded");
}
const record = { ...now, film: Object.fromEntries(FILM.map((name) => [name, digest(name)])) };
const out = resolve(here, "rendered.json");
writeFileSync(out, JSON.stringify(record, null, 2) + "\n");
console.log(`${Object.keys(now.sources).length} sources and ${FILM.length} outputs recorded in ${out}`);
