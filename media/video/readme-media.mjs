// The README's four videos, as animated WebP pictures with a still for each, in docs/img/video/.
//
//   node readme-media.mjs                 all four
//   node readme-media.mjs plan audit      some of them
//
// "catch" is the first scenes of the landing page's film (web/landing/media/vord.mp4), cut where
// the binding goes back and check passes; its still is the drawn picture of the same moment,
// docs/img/demo-*.svg, which tools/readme_figures.py draws. The other three are the compositions
// readme-<name>.html, rendered here; "audit" and "coauthor" need the frames capture.mjs takes
// (see README.md). FFmpeg comes from PATH, or from FFMPEG.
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
const GROUND = "0x0f1728";

// Each video: where it comes from, and the second its still is taken at.
const VIDEOS = {
  catch: { film: "../../web/landing/media/vord.mp4", until: 20.8 },
  plan: { composition: "readme-plan.html", still: 27.6 },
  audit: { composition: "readme-audit.html", still: 11.0, captured: true },
  coauthor: { composition: "readme-coauthor.html", still: 5.6, captured: true },
};

function run(command, args) {
  const result = spawnSync(command, args, { cwd: HERE, stdio: "inherit", shell: false });
  if (result.error) throw new Error(`${command} could not be run: ${result.error.message}`);
  if (result.status !== 0) throw new Error(`${command} ${args.join(" ")} exited with ${result.status}`);
}

function webp(input, output, { until } = {}) {
  const filters = [`fps=${FPS}`, `scale=${WIDTH}:-2:flags=lanczos`];
  const head = [];
  if (until) {
    head.push("-t", String(until));
    // Fade to the ground at the cut, as the film fades at its own seam, so the loop does not jump.
    filters.push(`fade=t=out:st=${(until - 0.4).toFixed(2)}:d=0.4:color=${GROUND}`);
  }
  run(FFMPEG, [
    "-y", "-v", "error", ...head, "-i", input, "-an", "-map_metadata", "-1",
    "-vf", filters.join(","), "-c:v", "libwebp_anim", "-lossless", "0",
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
  if (video.film) {
    webp(resolve(HERE, video.film), picture, { until: video.until });
  } else {
    if (video.captured && !existsSync(join(HERE, "captures", "points.js"))) {
      throw new Error(`${name} shows captured pages: run capture.mjs first (README.md says how)`);
    }
    const rendered = join(RENDERS, `readme-${name}.mp4`);
    run(process.execPath, ["cli.mjs", "render", "-c", video.composition, "--fps", String(FPS), "-o", rendered]);
    webp(rendered, picture);
    still(rendered, video.still, join(OUT, `${name}-still.webp`));
  }
  const size = (statSync(picture).size / 1024).toFixed(0);
  process.stdout.write(`wrote ${picture} (${size} KB)\n`);
}

mkdirSync(OUT, { recursive: true });
mkdirSync(RENDERS, { recursive: true });
const names = process.argv.slice(2);
for (const name of names.length ? names : Object.keys(VIDEOS)) make(name);
