// The README's four videos, as animated WebP pictures in docs/img/video/, each with a still for a
// reader who turns motion off.
//
//   node readme-media.mjs                 all four
//   node readme-media.mjs plan audit      some of them
//
// Each is the composition readme-<name>.html, rendered here. "agent" has no still of its own: the
// README shows the drawn picture of its last two scenes, docs/img/demo-*.svg, which
// tools/readme_figures.py draws. "audit" and "coauthor" need the frames capture.mjs takes (see
// README.md). FFmpeg comes from PATH, or from FFMPEG.
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = resolve(HERE, "../../docs/img/video");
const RENDERS = join(HERE, "renders");
const FFMPEG = process.env.FFMPEG || "ffmpeg";

// Width in pixels and frames a second of every picture: the README's column is about 860
// pixels wide, and fifteen frames a second keeps a twenty-second loop under a megabyte.
const WIDTH = 860;
const FPS = 15;
const QUALITY = 70;

// Each video: its composition, the second its still is taken at, and whether it shows pages
// capture.mjs filmed.
const VIDEOS = {
  agent: { composition: "readme-agent.html" },
  plan: { composition: "readme-plan.html", still: 11.8 },
  audit: { composition: "readme-audit.html", still: 8.5, captured: true },
  coauthor: { composition: "readme-coauthor.html", still: 3.0, captured: true },
};

function run(command, args) {
  const result = spawnSync(command, args, { cwd: HERE, stdio: "inherit", shell: false });
  if (result.error) throw new Error(`${command} could not be run: ${result.error.message}`);
  if (result.status !== 0) throw new Error(`${command} ${args.join(" ")} exited with ${result.status}`);
}

function webp(input, output) {
  run(FFMPEG, [
    "-y", "-v", "error", "-i", input, "-an", "-map_metadata", "-1",
    "-vf", `fps=${FPS},scale=${WIDTH}:-2:flags=lanczos`, "-c:v", "libwebp_anim", "-lossless", "0",
    "-quality", String(QUALITY), "-compression_level", "6", "-loop", "0", output,
  ]);
}

function still(input, at, output) {
  run(FFMPEG, [
    "-y", "-v", "error", "-ss", String(at), "-i", input, "-frames:v", "1", "-map_metadata", "-1",
    "-vf", `scale=${WIDTH}:-2:flags=lanczos`, "-c:v", "libwebp", "-quality", "82", output,
  ]);
}

function make(name) {
  const video = VIDEOS[name];
  if (!video) throw new Error(`no video called ${name}: ${Object.keys(VIDEOS).join(", ")}`);
  const picture = join(OUT, `${name}.webp`);
  if (video.captured && !existsSync(join(HERE, "captures", "points.js"))) {
    throw new Error(`${name} shows captured pages: run capture.mjs first (README.md says how)`);
  }
  const rendered = join(RENDERS, `readme-${name}.mp4`);
  run(process.execPath, ["cli.mjs", "render", "-c", video.composition, "--fps", String(FPS), "-o", rendered]);
  webp(rendered, picture);
  if (video.still !== undefined) still(rendered, video.still, join(OUT, `${name}-still.webp`));
  const size = (statSync(picture).size / 1024).toFixed(0);
  process.stdout.write(`wrote ${picture} (${size} KB)\n`);
}

mkdirSync(OUT, { recursive: true });
mkdirSync(RENDERS, { recursive: true });
const names = process.argv.slice(2);
for (const name of names.length ? names : Object.keys(VIDEOS)) make(name);
