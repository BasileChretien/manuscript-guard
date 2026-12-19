// Writes the films' few sound effects to assets/sfx/: two takes of a click and two of a
// whoosh, made from seeded noise, so the same bytes come out on every machine and the
// repository holds no one else's recordings. Run: node sfx.mjs
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const RATE = 48000;
const OUT = join(import.meta.dirname, "assets", "sfx");

// mulberry32: a small seeded generator, so each take is the same noise on every run.
function noise(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return (((t ^ (t >>> 14)) >>> 0) / 4294967296) * 2 - 1;
  };
}

// A band-pass filter (the cookbook's constant 0 dB peak form) whose centre may move.
function bandpass(q) {
  let x1 = 0, x2 = 0, y1 = 0, y2 = 0;
  return (x, centre) => {
    const w = (2 * Math.PI * centre) / RATE;
    const alpha = Math.sin(w) / (2 * q);
    const a0 = 1 + alpha;
    const y = ((alpha * x) - (alpha * x2) + (2 * Math.cos(w) * y1) - ((1 - alpha) * y2)) / a0;
    x2 = x1; x1 = x; y2 = y1; y1 = y;
    return y;
  };
}

// Scales every channel so the loudest sample sits at `peak` (a fraction of full scale).
function normalise(channels, peak) {
  const most = Math.max(...channels.flatMap((one) => one.map(Math.abs)));
  return channels.map((one) => one.map((v) => (v / most) * peak));
}

function wav(channels) {
  const frames = channels[0].length;
  const data = Buffer.alloc(frames * channels.length * 2);
  for (let i = 0; i < frames; i += 1) {
    channels.forEach((one, c) => {
      const v = Math.max(-1, Math.min(1, one[i]));
      data.writeInt16LE(Math.round(v * 32767), (i * channels.length + c) * 2);
    });
  }
  const head = Buffer.alloc(44);
  head.write("RIFF", 0);
  head.writeUInt32LE(36 + data.length, 4);
  head.write("WAVEfmt ", 8);
  head.writeUInt32LE(16, 16);
  head.writeUInt16LE(1, 20);
  head.writeUInt16LE(channels.length, 22);
  head.writeUInt32LE(RATE, 24);
  head.writeUInt32LE(RATE * channels.length * 2, 28);
  head.writeUInt16LE(channels.length * 2, 32);
  head.writeUInt16LE(16, 34);
  head.write("data", 36);
  head.writeUInt32LE(data.length, 40);
  return Buffer.concat([head, data]);
}

// A click: a few milliseconds of bright noise over a short low knock, as a trackpad makes.
function click(seed, centre, knock) {
  const random = noise(seed);
  const band = bandpass(1.4);
  const out = [];
  for (let i = 0; i < RATE * 0.06; i += 1) {
    const t = i / RATE;
    const tick = band(random(), centre) * Math.exp(-t / 0.0022);
    const body = Math.sin(2 * Math.PI * knock * t) * Math.exp(-t / 0.009) * 0.3;
    out.push(tick + body);
  }
  return normalise([out], 0.5);
}

// A whoosh: noise whose band sweeps up and back down, swelling to its middle and panning
// across, from `from` to `to` (-1 left, 1 right).
function whoosh(seed, seconds, low, high, from, to) {
  const random = noise(seed);
  const band = bandpass(0.9);
  const left = [];
  const right = [];
  const frames = Math.round(RATE * seconds);
  for (let i = 0; i < frames; i += 1) {
    const s = i / frames;
    const rise = s < 0.62 ? s / 0.62 : (1 - s) / 0.38;
    const centre = low * (high / low) ** Math.sin(Math.PI * Math.min(1, s / 0.62) / 2) * (s < 0.62 ? 1 : 1 - 0.45 * (s - 0.62) / 0.38);
    const v = band(random(), centre) * rise ** 2.2;
    const pan = (from + (to - from) * s + 1) / 2;
    left.push(v * Math.cos((pan * Math.PI) / 2));
    right.push(v * Math.sin((pan * Math.PI) / 2));
  }
  return normalise([left, right], 0.32);
}

mkdirSync(OUT, { recursive: true });
const takes = {
  "click-a.wav": click(11, 3200, 210),
  "click-b.wav": click(23, 2600, 180),
  "whoosh-a.wav": whoosh(37, 0.55, 380, 2600, -0.6, 0.6),
  "whoosh-b.wav": whoosh(41, 0.5, 300, 2000, 0.5, -0.5),
};
for (const [name, channels] of Object.entries(takes)) writeFileSync(join(OUT, name), wav(channels));
console.log(`wrote ${Object.keys(takes).join(", ")}`);
