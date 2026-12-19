// Films the two real pages the README's videos show, as a reader sees them, and writes the
// frames the compositions are made from: captures/audit-*.png from the audit page, run on the
// invented paper of docs/showcase/ against its outputs, and captures/coauthor-*.png from a
// co-author's page of the worked example. captures/points.js gives each place a video points
// at or frames, in the page's own pixels, so that the compositions follow the pages.
//
//   node capture.mjs <site> <co-author page>
//
// <site> is what web/build.py writes (the audit page in audit/); <co-author page> is a file
// `manuscript-guard checker build --all` writes in a copy of example/. README.md says how to
// make both. Chrome is found where it is usually installed, or named by CHROME.
import { createServer } from "node:http";
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname, extname, join, normalize, resolve, sep } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import puppeteer from "puppeteer-core";

const here = dirname(fileURLToPath(import.meta.url));
const SHOWCASE = resolve(here, "../../docs/showcase");
const OUT = join(here, "captures");
const [site, coauthorPage] = process.argv.slice(2);
if (!site || !coauthorPage) {
  console.error("usage: node capture.mjs <site> <co-author page>");
  process.exit(2);
}
const CHROMES = [process.env.CHROME, "/usr/bin/google-chrome",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"];
const chrome = CHROMES.find((path) => path && existsSync(path));
if (!chrome) throw new Error("no Chrome found; name it with CHROME");

// The size a reader's window is drawn at, and how many pixels each CSS pixel gets, so that a
// composition can frame a place at half again its size with no blur.
const VIEW = { width: 1280, height: 720, deviceScaleFactor: 1.5 };
// What the showcase's report was made with (docs/showcase.md), but --lookup: the page asks no
// registry here, and the video says nothing is sent.
const PAPER = "paper/submitted.docx";
const OUTPUTS = ["effects.csv", "flow.csv", "outcomes.csv", "substudy.csv", "table1.csv", "tests.csv"]
  .map((name) => "results/" + name);
const WHOLE_NUMBERS = "Adherence score";

const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".mjs": "text/javascript",
  ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".svg": "image/svg+xml",
  ".png": "image/png", ".woff2": "font/woff2" };
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

// The site as GitHub Pages serves it, and the showcase's files under /__cases__/.
function serve(root) {
  return createServer((request, response) => {
    const path = decodeURIComponent(new URL(request.url, "http://here").pathname);
    const [base, rest] = path.startsWith("/__cases__/") ? [SHOWCASE, path.slice(11)] : [root, path];
    let file = normalize(join(base, rest));
    if (!file.startsWith(normalize(base) + sep) && file !== normalize(base)) {
      response.writeHead(403).end();
      return;
    }
    if (existsSync(file) && statSync(file).isDirectory()) file = join(file, "index.html");
    if (!existsSync(file)) {
      response.writeHead(404).end();
      return;
    }
    response.writeHead(200, { "Content-Type": TYPES[extname(file)] ?? "application/octet-stream" });
    response.end(readFileSync(file));
  });
}

// An element's box in the page's CSS pixels, as the frame shows it: by its selector, or the
// element itself.
const rect = (element) => element.evaluate((one) => {
  const { x, y, width, height } = one.getBoundingClientRect();
  return { x: Math.round(x), y: Math.round(y), w: Math.round(width), h: Math.round(height) };
});
const box = async (page, selector) => rect(await page.$(selector));

async function audit(browser, points) {
  const server = serve(resolve(site));
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  const page = await browser.newPage();
  page.setDefaultTimeout(600000);
  await page.setViewport(VIEW);
  await page.goto(`http://127.0.0.1:${server.address().port}/audit/`);
  await page.waitForFunction("window.mgReady || /could not start/.test(document.getElementById('status').textContent)");
  const status = await page.$eval("#status", (element) => element.textContent);
  if (!status.startsWith("Ready")) throw new Error(`the audit page did not start: ${status}`);
  await page.screenshot({ path: join(OUT, "audit-1.png") });
  points.audit = { promise: await box(page, "p.private") };

  // The paper and the outputs chosen, as a reader chooses them, and the drop zone in view.
  await page.evaluate(async (paper, outputs, whole) => {
    const put = async (id, names) => {
      const files = new DataTransfer();
      for (const name of names) {
        const blob = await (await fetch("/__cases__/" + name)).blob();
        files.items.add(new File([blob], name.split("/").pop()));
      }
      document.getElementById(id).files = files.files;
      document.getElementById(id).dispatchEvent(new Event("change", { bubbles: true }));
    };
    await put("paper", [paper]);
    await put("against", outputs);
    const box = document.getElementById("wholenumbers");
    box.value = whole;
    box.dispatchEvent(new Event("change", { bubbles: true }));
    document.querySelector("label.drop").scrollIntoView({ block: "center" });
  }, PAPER, OUTPUTS, WHOLE_NUMBERS);
  await pause(400);
  await page.screenshot({ path: join(OUT, "audit-2.png") });
  points.audit.chosen = await box(page, "#chosen");
  points.audit.drop = await box(page, "label.drop");

  // The run; the page scrolls to its report on its own, and Chrome draws the report's PDF.
  await page.evaluate(() => {
    window.mgLast = null;
    document.getElementById("run").click();
  });
  await page.waitForFunction("window.mgLast");
  const last = await page.evaluate(() => ({ error: window.mgLast.error, code: window.mgLast.code }));
  if (last.error) throw new Error(`the audit did not run: ${last.error}`);
  await page.waitForFunction(() => window.scrollY > 0 && !document.getElementById("pdfbox").hidden);
  await pause(3000);
  await page.screenshot({ path: join(OUT, "audit-3.png") });
  points.audit.summary = await box(page, "#done");
  points.audit.commented = await box(page, "#savecommented");
  points.audit.pdf = await box(page, "#pdfview");

  // The report's PDF itself, in a tab of its own, with no toolbar or side panel. Chrome's PDF
  // viewer draws at one pixel for each CSS pixel whatever the ratio asked, so this tab is made
  // as large as the frames are, in pixels, at a ratio of one.
  const report = await page.$eval("#pdfview", (frame) => frame.getAttribute("src"));
  const own = await browser.newPage();
  await own.setViewport({ width: VIEW.width * VIEW.deviceScaleFactor,
    height: VIEW.height * VIEW.deviceScaleFactor, deviceScaleFactor: 1 });
  await own.goto(report.split("#")[0] + "#toolbar=0&navpanes=0&view=FitH");
  await pause(3000);
  await own.screenshot({ path: join(OUT, "audit-4.png") });
  await own.close();
  await page.close();
  server.close();
}

async function coauthor(browser, points) {
  const page = await browser.newPage();
  await page.setViewport(VIEW);
  await page.goto(pathToFileURL(resolve(coauthorPage)).href);
  await pause(800);
  await page.screenshot({ path: join(OUT, "coauthor-1.png") });

  // A number of the abstract: what backs it.
  const number = await page.evaluateHandle(() =>
    [...document.querySelectorAll(".mg-mark")].find((mark) => mark.textContent.trim() === "3.84"));
  points.coauthor = { number: await rect(number) };
  await number.click();
  await pause(500);
  await page.screenshot({ path: join(OUT, "coauthor-2.png") });
  points.coauthor.backs = await box(page, "#markinfo");

  // The first sentence the page asks about, in view; then its question, beside the text.
  const said = '[data-said="mgsaid1"]';
  await page.$eval(said, (element) => element.scrollIntoView({ block: "center" }));
  await pause(300);
  await page.screenshot({ path: join(OUT, "coauthor-3.png") });
  points.coauthor.sentence = await box(page, said);
  await page.click(said);
  await pause(700);
  await page.screenshot({ path: join(OUT, "coauthor-4.png") });
  points.coauthor.question = await box(page, "#markinfo");

  // Answered: it matches.
  const matches = await page.evaluateHandle(() =>
    [...document.querySelectorAll("button")].find((button) => /^Matches\b/.test(button.textContent.trim())));
  points.coauthor.matches = await rect(matches);
  await matches.click();
  await pause(700);
  await page.screenshot({ path: join(OUT, "coauthor-5.png") });
  points.coauthor.progress = await box(page, "#progress");
  await page.close();
}

mkdirSync(OUT, { recursive: true });
const browser = await puppeteer.launch({ executablePath: chrome, headless: true,
  args: ["--hide-scrollbars", "--force-color-profile=srgb"] });
const points = {};
try {
  await audit(browser, points);
  await coauthor(browser, points);
} finally {
  await browser.close();
}
writeFileSync(join(OUT, "points.js"),
  "// Written by capture.mjs: the places the README's videos point at, in CSS pixels.\n" +
  `window.POINTS = ${JSON.stringify(points, null, 2)};\n`);
console.log(`wrote ${OUT}: 9 frames and points.js`);
