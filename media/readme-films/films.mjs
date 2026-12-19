// Renders the README's three films and records what they were made from and what they came to,
// in rendered.json: the digest of every file the films load from this folder, the HyperFrames
// and GSAP that rendered them, the commands that made them, and the digest of each film and its
// poster. tests/test_videos.py holds the record to the folder, so that a change to a film's
// source that was never rendered fails there; and the README to the record: each film there is
// an address on GitHub with the digest of the file uploaded to it, so that a film rendered again
// is uploaded again.
//
// Each film is one scene of index.html, rendered from its own stretch of the timeline: its
// host's data-start and data-duration. The films go to renders/ (not committed), to be uploaded
// to GitHub; the posters, which PyPI shows in their place, to docs/img/video/.
//
// It notes what the films are made from and with, runs the steps for each film from a render of
// its own, and writes the record only when every step succeeded, every film fits, and nothing it
// noted has changed. No record names a film this run did not make.
// Usage: node films.mjs   (what `npm run films` runs)
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../..");
const TOOLS = ["hyperframes", "gsap"];
// GitHub plays an attached video of up to 10 MB on every plan.
const MOST = 10 * 1024 * 1024;
// The second of each film its poster is taken from: a frame that says the most, once every
// counter and tick in it has landed.
const POSTER_AT = { idea: 81.2, audit: 45.6, coauthor: 8.6 };
// The three steps, by their commands in package.json's `filmSteps`, with {film}, {start}, {end}
// and {at} filled in for each film.
const STEPS = ["render", "encode", "poster"];

const read = (path) => readFileSync(path, "utf8");
// A file a step was to write, which the record may name only if the step wrote it.
const written = (path) => {
  if (!existsSync(path)) throw new Error(`${name(path)} not written: nothing is recorded`);
  return path;
};
const digest = (path) => createHash("sha256").update(readFileSync(path)).digest("hex");
const name = (path) => relative(root, path).split(sep).join("/");

// The films, in order: each scene host of index.html with its stretch of the timeline.
function films() {
  const html = read(join(here, "index.html"));
  const hosts = [...html.matchAll(/<div\s+id="(\w+)"\s+data-composition-id="\1"\s+data-composition-src="([^"]+)"\s+data-start="([\d.]+)"\s+data-duration="([\d.]+)"/g)];
  if (hosts.length !== 3) throw new Error(`index.html mounts ${hosts.length} films, not 3`);
  return hosts.map(([, film, src, start, duration]) => ({
    film, src, start: Number(start), end: Number((Number(start) + Number(duration)).toFixed(3)),
  }));
}

// Every file the films are made from: the root, the style sheet, the scenes and the folders of
// what they load (fonts, emblem, captures, music, sounds). Everything under assets/ counts,
// loaded or not, so that nothing the films could load escapes the record.
function sources() {
  const walk = (folder) => readdirSync(folder).flatMap((entry) => {
    const path = join(folder, entry);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
  const paths = ["index.html", "films.css"].map((file) => join(here, file))
    .concat(walk(join(here, "compositions")), walk(join(here, "assets")));
  return Object.fromEntries(paths.map((path) => [name(path), digest(path)]).sort(([a], [b]) => a.localeCompare(b)));
}

function made() {
  const installed = (tool) => JSON.parse(read(join(here, "node_modules", tool, "package.json"))).version;
  const steps = JSON.parse(read(join(here, "package.json"))).filmSteps ?? {};
  const missing = STEPS.filter((step) => typeof steps[step] !== "string");
  if (missing.length > 0) throw new Error(`package.json's filmSteps lacks ${missing.join(", ")}`);
  return {
    sources: sources(),
    tools: Object.fromEntries(TOOLS.map((tool) => [tool, installed(tool)])),
    steps: Object.fromEntries(STEPS.map((step) => [step, steps[step]])),
  };
}

function run(template, values) {
  const command = template.replace(/\{(\w+)\}/g, (_, key) => String(values[key]));
  console.log(`> ${command}`);
  const done = spawnSync(command, { cwd: here, shell: true, stdio: "inherit",
    env: { ...process.env, HYPERFRAMES_NO_UPDATE_CHECK: "1", HYPERFRAMES_SKIP_SKILLS: "1" } });
  if (done.error) throw done.error;
  if (done.status !== 0) throw new Error(`failed (${done.status}): nothing is recorded`);
}

const noted = made();
const record = { ...noted, films: {} };
for (const { film, start, end } of films()) {
  if (!(film in POSTER_AT)) throw new Error(`no second is set for ${film}'s poster`);
  const outputs = [`renders/${film}-raw.mp4`, `renders/${film}.mp4`, `../../docs/img/video/${film}.webp`]
    .map((path) => resolve(here, path));
  for (const path of outputs) rmSync(path, { force: true });
  run(noted.steps.render, { film, start, end });
  run(noted.steps.encode, { film });
  const size = statSync(written(outputs[1])).size;
  if (size > MOST) throw new Error(`${film}.mp4 is ${size} bytes, over GitHub's ${MOST}: nothing is recorded`);
  run(noted.steps.poster, { film, at: POSTER_AT[film] });
  written(outputs[2]);
  record.films[film] = {
    start, end, mp4: digest(outputs[1]), bytes: size,
    poster: name(outputs[2]), poster_at: POSTER_AT[film], poster_sha256: digest(outputs[2]),
  };
}
if (JSON.stringify(made()) !== JSON.stringify(noted)) {
  throw new Error("the sources, versions or commands changed during the render: nothing is recorded");
}
writeFileSync(join(here, "rendered.json"), JSON.stringify(record, null, 2) + "\n");
console.log(`${Object.keys(record.sources).length} sources and ${Object.keys(record.films).length} films recorded in rendered.json`);
