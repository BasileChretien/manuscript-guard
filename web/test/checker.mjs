// A co-author's checker page (`manuscript-guard checker build`, the template
// src/manuscript_guard/checking/checker.html) in a real browser, served over loopback. Its
// storage keeps an answer across a reload, and where storage throws the page still renders
// and answers; Save downloads a file of the name the page carries, holding the answers given;
// Save and Copy each open the dialog with the answers file in its box, and Close shuts it;
// Copy puts that file on the clipboard, and with the clipboard refused or absent the box still
// holds it; each status key records its answer, an arrow moves between items, a key held with
// Ctrl, Alt or Meta records nothing, and a key typed into the note box is the note's. A cited
// work's page is drawn with its passage outlined, its frame opened there, and a work carried as
// its PDF opens from the bytes the page holds, at its page. The page opens on the paper, each
// number marked: one selected says what backs it, the figure is drawn from the page's own data,
// a link to the web opens apart, and no key records an answer until the items are shown; a
// sentence an item asks about opens that item beside it, by a click or by Enter, answered there
// by its buttons and by no key, and the item goes back to the second view with it. Under the
// paper an author approves it: the page says what is open first, the file saved holds when and of
// which version, and it can be taken back at any time. The page asks no host for anything.
//
//   node web/test/checker.mjs <page.html> chrome|firefox [executable]
//
// <page.html> is a page built from the worked example, whose items hold the five groups and
// the methods group's "Code needs changing" (CI's `web` job builds it for "Ada Example").
import { createServer } from "node:http";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import puppeteer from "puppeteer-core";
import { everyOrder } from "./approval-orders.mjs";

const [pagePath, browserName, given] = process.argv.slice(2);
const KNOWN = {
  chrome: ["/usr/bin/google-chrome", "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"],
  firefox: ["/usr/bin/firefox", "C:/Program Files/Mozilla Firefox/firefox.exe",
    "/Applications/Firefox.app/Contents/MacOS/firefox"],
};
if (!pagePath || !KNOWN[browserName]) {
  console.error("usage: node web/test/checker.mjs <page.html> chrome|firefox [executable]");
  process.exit(2);
}
const executable = given || process.env[browserName.toUpperCase()] ||
  KNOWN[browserName].find((path) => existsSync(path));
if (!executable) {
  console.error(`no ${browserName} found: name it as the third argument`);
  process.exit(2);
}

// What the page carries, read out of it as tests/test_checking.py reads it.
const html = readFileSync(pagePath);
const text = html.toString("utf-8");
const start = text.indexOf("const BUNDLE = ") + "const BUNDLE = ".length;
const BUNDLE = JSON.parse(text.slice(start, text.indexOf("\n", start)).trim().replace(/;$/, ""));
const groupOf = (item) => BUNDLE.groups.find((g) => g.id === item.group);
const statusesOf = (item) => (groupOf(item).answers || []).map((a) => a.status);
const coded = BUNDLE.items.findIndex((item) => statusesOf(item).includes("code"));
if (BUNDLE.items.length < 4 || coded < 3) {
  console.error(`the page holds ${BUNDLE.items.length} items and its first item answered with ` +
    `"code" is item ${coded}: build it from the worked example`);
  process.exit(2);
}

// The same page with the pages of cited works on its first item, as a build with poppler and one
// without it carry them: a picture, and a PDF.
const PAPER = "%PDF-1.4 the bytes of a paper";
const PICTURE = "<svg xmlns='http://www.w3.org/2000/svg' width='600' height='2000'>" +
  "<rect width='600' height='2000' fill='white'/></svg>";
const CITED = structuredClone(BUNDLE);
CITED.files = {
  drawn: "data:image/svg+xml;base64," + Buffer.from(PICTURE).toString("base64"),
  paper: "data:application/pdf;base64," + Buffer.from(PAPER).toString("base64"),
};
CITED.items[0].evidence = [
  { kind: "page", of: "a", img: "drawn", caption: "@a, a.pdf, page 2 of the PDF",
    note: "the passage is outlined", boxes: [[10, 80, 50, 1], [10, 81, 20, 1], ["x", 1, 1, 1]] },
  { kind: "page", of: "b", img: "gone", caption: "@b", boxes: [] },
  { kind: "pdf", of: "c", pdf: "paper", page: 4, caption: "@c", note: "No page was drawn." },
];
CITED.items[0].unstored = [
  { key: "d", state: "nothing stored", says: "None.", link: "https://doi.org/10.1/d" },
  { key: "e", state: "nothing stored", says: "None.", link: "javascript:alert(1)" },
];
const cited = text.slice(0, start) + JSON.stringify(CITED).replaceAll("<", "\\u003c") + ";" +
  text.slice(text.indexOf("\n", start));

// The page at /, the other at /cited, and nothing else.
const server = createServer((request, response) => {
  const served = { "/": html, "/cited": cited }[new URL(request.url, "http://x").pathname];
  if (!served) {
    response.writeHead(404).end();
    return;
  }
  response.writeHead(200, { "Content-Type": "text/html; charset=utf-8" }).end(served);
});
await new Promise((ready) => server.listen(0, "127.0.0.1", ready));
const origin = `http://127.0.0.1:${server.address().port}`;

const failures = [];
const fail = (what) => { failures.push(what); console.error(`FAIL ${browserName}: ${what}`); };
const check = (held, what) => { if (!held) fail(what); return held; };
const folders = [];
const folder = () => { const made = mkdtempSync(join(tmpdir(), "mg-checker-")); folders.push(made); return made; };

// As browser.mjs launches them. Firefox reads its clipboard only from a menu the person
// clicks, unless told it is under test, as the web platform's own tests tell it.
const args = browserName === "chrome" && process.env.CI ? ["--no-sandbox"] : [];
const browser = await puppeteer.launch({ browser: browserName, executablePath: executable,
  headless: true, args, extraPrefsFirefox: { "dom.events.testing.asyncClipboard": true } });

// A page of its own context, where downloads go to a folder of their own; `before` runs
// ahead of the page's script. `what` names the case in a failure.
async function open(what, before, at = "/", reading = false) {
  const downloads = folder();
  const context = await browser.createBrowserContext(
    { downloadBehavior: { policy: "allow", downloadPath: downloads } });
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  const errors = [];
  const asked = [];
  page.on("pageerror", (error) => errors.push(String(error.message || error)));
  page.on("request", (request) => asked.push(request.url()));
  if (before) await page.evaluateOnNewDocument(before);
  await page.goto(origin + at, { waitUntil: "load" });
  check(await drawn(page), `${what}: the page draws no item`);
  if (CARRIES_PAPER && !reading) await page.click("#tocheck");
  return { context, page, downloads, errors, asked };
}
// The page as it opens shows the paper, where it carries one: the items are its second view, which
// every case but the paper's own is about.
const CARRIES_PAPER = Boolean((BUNDLE.paper || {}).html);
// The first item drawn; a page whose script stopped draws none, which is a failure, not a crash.
const drawn = (page) => page.waitForSelector("#item .ask").then(() => true, () => false);
// The dialog open or shut, as asked. One left open is shut, so that what follows can run.
const sent = (page, open, what) => page.waitForFunction(
  (open) => document.getElementById("sent").open === open, {}, open).then(() => true, async () => {
  fail(`${what}: the dialog ${open ? "did not open" : "stayed open"}`);
  if (!open) await page.evaluate(() => document.getElementById("sent").close());
  return false;
});

// The page's state, as its script holds it and as it shows it.
const state = (page) => page.evaluate(() => ({
  pos: S.pos,
  id: (S.list[S.pos] || {}).id,
  shown: document.querySelector("#item .title")?.textContent,
  answers: JSON.parse(JSON.stringify(S.answers)),
  progress: document.getElementById("progress").textContent,
  why: !document.getElementById("why").hidden,
  focus: document.activeElement && document.activeElement.id,
  note: document.getElementById("note").value,
  stored: (() => { try { return localStorage.getItem(KEY); } catch (e) { return "refused"; } })(),
}));
// Out of the note box, as a click on the item's question takes a person out of it.
const away = (page) => page.click("#item .ask");
const note = async (page, words) => { await page.click("#note"); await page.keyboard.type(words); };
const dialog = (page) => page.evaluate(() => ({
  open: document.getElementById("sent").open,
  what: document.getElementById("sentwhat").textContent,
  blob: document.getElementById("blob").value,
}));

// The answers a file holds, against the ones given: [id, status, note] for each, and the
// item's digest and title with it.
function differs(file, expected, where) {
  let parsed;
  try { parsed = typeof file === "string" ? JSON.parse(file) : file; } catch (e) {
    return fail(`${where}: not an answers file: ${String(file).slice(0, 80)}`);
  }
  if (!parsed || parsed.schema !== "manuscript-guard/checking-answers/4" ||
      parsed.bundle !== BUNDLE.bundle || parsed.token !== BUNDLE.token || parsed.by !== BUNDLE.by) {
    return fail(`${where}: not this page's answers file: ${JSON.stringify(parsed).slice(0, 200)}`);
  }
  const got = Object.fromEntries((parsed.answers || []).map((a) => [a.id, a]));
  const wrong = Object.keys(expected).filter((id) => {
    const item = BUNDLE.items.find((each) => each.id === id);
    const one = got[id] || {};
    return one.status !== expected[id].status || one.note !== expected[id].note ||
      one.digest !== item.digest || one.title !== item.title;
  });
  const extra = Object.keys(got).filter((id) => !(id in expected));
  if (wrong.length || extra.length) {
    fail(`${where}: answers ${JSON.stringify(parsed.answers)}, given ${JSON.stringify(expected)}`);
  }
}
const recorded = (answers) => Object.fromEntries(
  Object.entries(answers).map(([id, a]) => [id, { status: a.status, note: a.note }]));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// A downloaded file, once the browser has finished writing it.
async function downloaded(where, name) {
  const file = join(where, name);
  const until = Date.now() + 30000;
  while (Date.now() < until) {
    if (existsSync(file)) {
      try { return JSON.parse(readFileSync(file, "utf-8")); } catch (e) { /* still being written */ }
    }
    await new Promise((wait) => setTimeout(wait, 100));
  }
  return null;
}

try {
  const items = BUNDLE.items;
  const one = await open("the page");
  const { page } = one;
  if (browserName === "chrome") {
    await one.context.overridePermissions(origin,
      ["clipboard-read", "clipboard-write", "clipboard-sanitized-write"]);
  }
  let now = await state(page);
  const notice = await page.evaluate(() => [document.getElementById("private").hidden,
    document.getElementById("private").textContent]);
  check(CARRIES_PAPER ? !notice[0] && /holds the paper, not yet published, for your/.test(notice[1])
    : notice[0], `a page that holds no work says "${notice[0] ? "" : notice[1]}"`);
  check(now.id === items[0].id && now.shown === items[0].title && same(now.answers, {}),
    `the page opened on ${now.id} with ${JSON.stringify(now.answers)}`);

  // keyboard: a key with Ctrl, Alt or Meta is the browser's.
  for (const held of ["Control", "Alt", "Meta"]) {
    await page.keyboard.down(held);
    await page.keyboard.press("y");
    await page.keyboard.up(held);
    now = await state(page);
    check(same(now.answers, {}) && now.pos === 0, `${held}+Y recorded ${JSON.stringify(now.answers)}`);
  }
  // N with no note asks for the reason and waits in the note box, the letter not typed there.
  await page.keyboard.press("n");
  now = await state(page);
  check(same(now.answers, {}) && now.why && now.focus === "note" && now.note === "",
    `N with no note: ${JSON.stringify(now)}`);
  // A letter typed into the note box is the note's.
  const reason = "y, n, c and u typed here";
  await page.keyboard.type(reason);
  now = await state(page);
  check(same(now.answers, {}) && now.note === reason, `typed into the note: ${JSON.stringify(now)}`);
  await away(page);
  await page.keyboard.press("n");
  const expected = { [items[0].id]: { status: "wrong", note: reason } };
  now = await state(page);
  check(same(recorded(now.answers), expected) && now.pos === 1, `N after a note: ${JSON.stringify(now)}`);
  // The arrows.
  await page.keyboard.press("ArrowRight");
  now = await state(page);
  check(now.pos === 2 && now.shown === items[2].title, `the right arrow: at ${now.pos}`);
  await page.keyboard.press("ArrowLeft");
  now = await state(page);
  check(now.pos === 1 && now.shown === items[1].title, `the left arrow: at ${now.pos}`);
  await page.keyboard.press("y");
  expected[items[1].id] = { status: "ok", note: "" };
  now = await state(page);
  check(same(recorded(now.answers), expected) && now.pos === 2, `Y: ${JSON.stringify(now.answers)}`);
  await note(page, "the page is hard to read");
  await away(page);
  await page.keyboard.press("u");
  expected[items[2].id] = { status: "unsure", note: "the page is hard to read" };
  now = await state(page);
  check(same(recorded(now.answers), expected) && now.pos === 3, `U: ${JSON.stringify(now.answers)}`);
  for (let at = 3; at < coded; at += 1) await page.keyboard.press("ArrowRight");
  await note(page, "the code drops a row");
  await away(page);
  await page.keyboard.press("c");
  expected[items[coded].id] = { status: "code", note: "the code drops a row" };
  now = await state(page);
  check(same(recorded(now.answers), expected), `C on ${items[coded].id}: ${JSON.stringify(now.answers)}`);
  console.log(`keys: ${Object.keys(now.answers).length} answers recorded, ` +
    `${Object.keys(expected).length} given`);

  // storage: the answers are there after a reload.
  await page.reload({ waitUntil: "load" });
  check(await drawn(page), "after a reload the page draws no item");
  now = await state(page);
  const done = Object.keys(expected).length;
  check(same(recorded(now.answers), expected) && now.progress.startsWith(`${done} of ${items.length} done`),
    `after a reload: ${JSON.stringify(now.answers)}, "${now.progress}"`);
  check(now.stored && same(recorded(JSON.parse(now.stored)), expected), `stored: ${now.stored}`);
  console.log(`storage: ${Object.keys(now.answers).length} answers after a reload`);

  // download and dialog: Save.
  await page.click("#save");
  await sent(page, true, "Save");
  let shown = await dialog(page);
  check(shown.what.includes(`${done} of ${items.length} answered`) && shown.what.includes(BUNDLE.filename),
    `Save's dialog says "${shown.what}"`);
  differs(shown.blob, expected, "Save's box");
  const file = await downloaded(one.downloads, BUNDLE.filename);
  if (check(file, `Save downloaded no ${BUNDLE.filename}`)) differs(file, expected, "the file Save downloaded");
  await page.click("#shut");
  await sent(page, false, "Close");
  console.log(`download: ${file ? BUNDLE.filename : "nothing"}`);

  // clipboard and dialog: Copy. Something else on the clipboard first, so that what is read
  // back is what Copy wrote.
  const clipboard = await page.evaluate(() => navigator.clipboard.writeText("before Copy").then(
    () => "", (error) => String(error)));
  check(!clipboard, `the clipboard could not be written before Copy: ${clipboard}`);
  await page.click("#copy");
  await sent(page, true, "Copy");
  shown = await dialog(page);
  check(/^Copy everything in the box/.test(shown.what), `Copy's dialog says "${shown.what}"`);
  differs(shown.blob, expected, "Copy's box");
  const pasted = await page.waitForFunction(async () => {
    const held = await navigator.clipboard.readText().catch(() => "before Copy");
    return held !== "before Copy" && held;
  }, { polling: 100 }).then((handle) => handle.jsonValue(), (error) => `not read: ${error.message}`);
  differs(pasted, expected, "the clipboard after Copy");
  await page.click("#shut");
  await sent(page, false, "Close");
  console.log(`clipboard: ${pasted.startsWith("{") ? "the answers file" : pasted.slice(0, 60)}`);
  check(!one.errors.length, `the page's script failed: ${one.errors.join("; ")}`);
  // Over the network only, as browser.mjs reads it: a data: or blob: address is no host.
  const elsewhere = one.asked.filter((url) => /^(https?|wss?):/.test(url) &&
    !url.startsWith(origin + "/"));
  check(!elsewhere.length, `the page asked ${elsewhere.join(", ")}`);
  await one.context.close();

  // The paper, as the page opens on it. CI's build has pandoc, so the page carries it.
  if (check(CARRIES_PAPER, "the page built from the example carries no paper")) {
    const reader = await open("the paper", null, "/", true);
    const read = (page) => page.evaluate(() => ({
      reading: document.body.classList.contains("reading") && !document.getElementById("reading").hidden,
      items: getComputedStyle(document.querySelector(".wrap")).display,
      marks: [...document.querySelectorAll("#doc .mg-mark")].map((m) => m.dataset.mark),
      legend: document.getElementById("legend").textContent,
      info: document.getElementById("markinfo").textContent,
      figures: [...document.querySelectorAll("#doc img")].map((img) =>
        [img.src.startsWith("data:image/png;base64,"), img.complete && img.naturalWidth > 0]),
      links: [...document.querySelectorAll("#doc a[href^='http']")].map((a) => [a.target, a.rel]),
      answers: Object.keys(S.answers).length, pos: S.pos,
    }));
    let seen = await read(reader.page);
    const placed = BUNDLE.paper.marks.filter((m) => !m.unmarked).map((m) => m.anchor);
    check(seen.reading && seen.items === "none", `the page opens on ${JSON.stringify(seen)}`);
    check(same([...seen.marks].sort(), [...placed].sort()) && /traced/.test(seen.legend),
      `the paper marks ${seen.marks.length} numbers of ${placed.length}; legend "${seen.legend}"`);
    check(seen.figures.length && seen.figures.every(([data, drawn]) => data && drawn),
      `the figures: ${JSON.stringify(seen.figures)}`);
    check(seen.links.every(([target, rel]) => target === "_blank" && /noopener/.test(rel)),
      `the links: ${JSON.stringify(seen.links)}`);
    const first = BUNDLE.paper.marks.find((m) => m.anchor === seen.marks[0]);
    // In the middle of the window, clear of the header that stays at its top.
    const selector = `#doc .mg-mark[data-mark="${first.anchor}"]`;
    await reader.page.$eval(selector, (mark) => mark.scrollIntoView({ block: "center" }));
    await reader.page.click(selector);
    for (const key of ["y", "n", "u", "c", "ArrowRight"]) await reader.page.keyboard.press(key);
    seen = await read(reader.page);
    check(seen.info.includes(first.shown) && seen.info.includes(first.label),
      `${first.shown} selected shows "${seen.info}"`);
    check(seen.answers === 0 && seen.pos === 0, `keys pressed over the paper: ${JSON.stringify(seen)}`);
    // A sentence an item asks about, alone in its passage, clicked at its first letter.
    const opened = (page) => page.evaluate(() => ({
      beside: document.getElementById("itemhere").contains(document.getElementById("item")) &&
        !document.getElementById("itemhere").hidden,
      title: (document.querySelector("#item .title") || {}).textContent || "",
      answers: Object.keys(S.answers).length, reading: document.body.classList.contains("reading"),
    }));
    const lone = await reader.page.evaluate(() => [...document.querySelectorAll("#doc .mg-said")]
      .filter((el) => !el.querySelector(".mg-said") && !el.parentElement.closest(".mg-said") &&
        el.firstChild && el.firstChild.nodeType === 3 && (ASKED[el.dataset.said] || []).length === 1)
      .map((el) => el.dataset.said));
    if (check(lone.length, "the paper marks no sentence an item asks about")) {
      const at = `#doc .mg-said[data-said="${lone[0]}"]`;
      const id = BUNDLE.paper.asked.find((a) => a.anchor === lone[0]).items[0];
      const item = BUNDLE.items.find((it) => String(it.id) === id);
      await reader.page.$eval(at, (el) => el.scrollIntoView({ block: "center" }));
      const box = await reader.page.$eval(at, (el) => {
        const r = el.getClientRects()[0];
        return { x: r.left + 3, y: r.top + r.height / 2 };
      });
      await reader.page.mouse.click(box.x, box.y);
      for (const key of ["y", "n", "u", "c"]) await reader.page.keyboard.press(key);
      let now = await opened(reader.page);
      check(now.beside && now.title === item.title && now.answers === 0,
        `${item.title} opened from its sentence: ${JSON.stringify(now)}`);
      await reader.page.click("#answers button.yes");
      now = await opened(reader.page);
      const done = await reader.page.$eval(at, (el) => el.classList.contains("done"));
      check(now.beside && now.reading && now.answers === 1 && done &&
        (await reader.page.evaluate((one) => (S.answers[one] || {}).status, id)) === "ok",
        `answered beside its sentence: ${JSON.stringify(now)}, done ${done}`);
      // Another, opened by Enter, which the second view then shows.
      const other = BUNDLE.paper.asked.find((a) => a.anchor !== lone[0] && a.items[0] !== id &&
        BUNDLE.items.some((it) => String(it.id) === a.items[0]));
      const next = BUNDLE.items.find((it) => String(it.id) === other.items[0]);
      await reader.page.$eval(`#doc .mg-said[data-said="${other.anchor}"]`, (el) => el.focus());
      await reader.page.keyboard.press("Enter");
      now = await opened(reader.page);
      check(now.beside && now.title === next.title, `Enter opened ${JSON.stringify(now)}`);
    }
    const before = await reader.page.evaluate(() => Object.keys(S.answers).length);
    await reader.page.click("#tocheck");
    await reader.page.keyboard.press("y");
    seen = await read(reader.page);
    const back = await reader.page.evaluate(() =>
      document.querySelector(".wrap main").contains(document.getElementById("item")));
    check(!seen.reading && back && seen.answers === before + 1,
      `Y once the items are shown: ${JSON.stringify(seen)}, the item back ${back}`);
    check(!reader.errors.length, `the paper's script failed: ${reader.errors.join("; ")}`);
    const outside = reader.asked.filter((url) => /^(https?|wss?):/.test(url) && !url.startsWith(origin + "/"));
    check(!outside.length, `the paper asked ${outside.join(", ")}`);
    console.log(`the paper: ${seen.marks.length} numbers marked, ${seen.figures.length} figure(s)`);
    await reader.context.close();

    // Notes on the paper (notes.py): one on words selected in a paragraph, one on a heading with
    // nothing selected; both in the file saved, kept across a reload, and one deleted.
    const noting = await open("notes on the paper", null, "/", true);
    // Wide enough for the margin the buttons stand in. At the default 800 pixels the page is
    // one column, and the panel a note opens stands over the text below it.
    await noting.page.setViewport({ width: 1400, height: 900 });
    const saved = async (page) => {
      await page.click("#save");
      await sent(page, true, "Save my answers, with notes");
      const file = JSON.parse(await page.$eval("#blob", (box) => box.value));
      await page.click("#shut");
      await sent(page, false, "Close, with notes");
      return file;
    };
    const write = async (page, selector, words, select) => {
      await page.$eval(selector, (el) => el.scrollIntoView({ block: "center" }));
      if (select) {
        await page.$eval(selector, (el, count) => {
          const text = [...el.childNodes].find((n) => n.nodeType === 3 && n.textContent.trim().length > count);
          const range = document.createRange();
          range.setStart(text, 0);
          range.setEnd(text, count);
          getSelection().removeAllRanges();
          getSelection().addRange(range);
        }, 12);
      }
      const button = await page.evaluateHandle((at) => document.querySelector(at).previousElementSibling, selector);
      await button.click();
      await page.waitForSelector("#notetext");
      await page.keyboard.type(words);
      await page.click("#notesave");
    };
    const para = await noting.page.evaluate(() => {
      const tag = [...document.querySelectorAll("#doc p > .mg-para")].find((t) =>
        [...t.parentElement.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length > 12));
      tag.parentElement.id = "noted-paragraph";
      return { where: tag.dataset.para, words: [...tag.parentElement.childNodes]
        .find((n) => n.nodeType === 3 && n.textContent.trim().length > 12).textContent.slice(0, 12) };
    });
    const heading = await noting.page.evaluate(() => {
      const h = document.querySelector("#doc article h2, #doc article h1");
      h.id = "noted-heading";
      return h.textContent.replace(/\s+/g, " ").trim();
    });
    await write(noting.page, "#noted-paragraph", "Before or after the exclusions?", true);
    await write(noting.page, "#noted-heading", "Rename this section.", false);
    let file = await saved(noting.page);
    const byText = Object.fromEntries((file.notes || []).map((n) => [n.text, n]));
    const onWords = byText["Before or after the exclusions?"] || {};
    const onHeading = byText["Rename this section."] || {};
    check(file.schema === "manuscript-guard/checking-answers/4" && file.approves === null &&
      file.built_from === BUNDLE.paper.notes.built_from &&
      same(Object.keys(file.paragraphs).sort(), Object.keys(BUNDLE.paper.notes.paragraphs).sort()),
      `the file's record of the paper: ${JSON.stringify({ schema: file.schema, built_from: file.built_from })}`);
    check(onWords.block === "paragraph" && onWords.where === para.where &&
      onWords.anchored === para.words.replace(/\s+/g, " ").trim() && onWords.document === "manuscript" &&
      /^[0-9a-f]{32}$/.test(onWords.id) && onWords.built_from === file.built_from,
      `the note on the paragraph's words: ${JSON.stringify(onWords)}, selected ${JSON.stringify(para)}`);
    check(onHeading.block === "heading" && onHeading.where === "" && onHeading.anchored === heading,
      `the note on the heading: ${JSON.stringify(onHeading)}, heading "${heading}"`);
    await noting.page.reload({ waitUntil: "load" });
    const kept = await noting.page.evaluate(() => [...document.querySelectorAll("#doc .mg-note-add.has")]
      .map((b) => [b.textContent, b.nextElementSibling.tagName]));
    check(kept.length === 2 && kept.every(([text]) => text === "1 note"),
      `the notes after a reload: ${JSON.stringify(kept)}`);
    const headingButton = await noting.page.evaluateHandle(() =>
      document.querySelector("#doc article h2, #doc article h1").previousElementSibling);
    await headingButton.click();
    await noting.page.click("#markwhat [data-drop]");
    file = await saved(noting.page);
    check(file.notes.length === 1 && file.notes[0].text === "Before or after the exclusions?",
      `after deleting the heading's note: ${JSON.stringify(file.notes)}`);
    check(!noting.errors.length, `the notes' script failed: ${noting.errors.join("; ")}`);
    console.log(`notes: ${file.notes.length} kept after one deleted`);
    await noting.context.close();

    // The approval of the paper (approving.py), on the page of an author, which this one is: what
    // is printed in the authors' names, what is open said before the button and kept up to date,
    // the approval kept across a reload, taken back, and in the file saved. Taken back after that, no
    // later file holds it, and the page says that the one before does (round 2 of #1393). A page of
    // another version has none of it.
    if (check(BUNDLE.approves, "the page of an author asks for no approval")) {
      const signing = await open("the approval", null, "/", true);
      const shown = (page) => page.evaluate(() => ({
        there: !document.getElementById("approving").hidden,
        parts: [...document.querySelectorAll("#front > div")].map((one) => one.textContent.trim().length > 0),
        open: document.getElementById("approvebefore").textContent,
        button: document.getElementById("approve").hidden ? "" : document.getElementById("approve").textContent,
        said: document.getElementById("approvesaid").textContent,
      }));
      let told = await shown(signing.page);
      check(told.there && told.parts.length && told.parts.every(Boolean) && !told.said &&
        told.button === "I have read this version, and it may be sent" &&
        told.open.includes(`${items.length} questions of this page have no answer yet.`),
        `before the approval: ${JSON.stringify(told)}`);
      check((await saved(signing.page)).approves === null, "a file saved before the button was pressed approves");
      await signing.page.click("#approve");
      await signing.page.reload({ waitUntil: "load" });
      told = await shown(signing.page);
      check(told.button === "Take my approval back" && /^You approved this version on /.test(told.said),
        `the approval after a reload: ${JSON.stringify(told)}`);
      await signing.page.click("#approve");
      check((await saved(signing.page)).approves === null, "an approval taken back is in the file");
      await signing.page.click("#tocheck");
      await signing.page.keyboard.press("y");
      await signing.page.click("#toread");
      told = await shown(signing.page);
      check(told.open.includes(`${items.length - 1} questions`), `after one answer: ${told.open}`);
      await signing.page.click("#approve");
      const given = (await saved(signing.page)).approves || {};
      check(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$/.test(given.at) &&
        JSON.stringify(given.of) === JSON.stringify(BUNDLE.approves.of) &&
        /^[0-9a-f]{64}$/.test(given.of.document_sha256) && Object.keys(given).length === 2,
        `the approval in the file: ${JSON.stringify(given)}`);
      told = await shown(signing.page);
      check(told.button === "Take my approval back" && told.said.includes("the answers you saved say so"),
        `once it is saved: ${JSON.stringify(told)}`);
      await signing.page.click("#approve");
      await signing.page.reload({ waitUntil: "load" });
      told = await shown(signing.page);
      check(told.button === "I have read this version, and it may be sent" &&
        /^You took your approval back\. .*still holds it: write to /.test(told.said),
        `taken back once it is saved: ${JSON.stringify(told)}`);
      check((await saved(signing.page)).approves === null, "a file saved after an approval was taken back holds it");
      // The browser may have numbered it after the first file, which holds one: it has a name of its
      // own (round 3 of #1393).
      const what = await signing.page.$eval("#sentwhat", (p) => p.textContent);
      check(what.includes("does not hold your approval") && what.includes("-no-approval.json"),
        `the dialog of a file saved after that: ${what}`);
      told = await shown(signing.page);
      check(/^You took your approval back\. /.test(told.said), `and after that file: ${JSON.stringify(told)}`);
      // Given again and taken back before it is saved: the first file still holds one.
      await signing.page.click("#approve");
      await signing.page.click("#approve");
      told = await shown(signing.page);
      check(told.said.includes("still holds it"), `given again and taken back: ${JSON.stringify(told)}`);
      await signing.page.click("#approve");
      const again = (await saved(signing.page)).approves || {};
      check(again.at >= given.at, `given again: ${JSON.stringify(again)}`);
      // The page open twice: what one does, the other knows before it saves. The other orders of
      // what the two can do are walked below.
      const second = await signing.context.newPage();
      await second.goto(origin + "/", { waitUntil: "load" });
      await signing.page.bringToFront();
      await signing.page.click("#approve");
      await second.bringToFront();
      check((await saved(second)).approves === null, "a second tab saves an approval taken back in the first");
      await second.click("#approve");
      await signing.page.bringToFront();
      check(((await saved(signing.page)).approves || {}).at, "an approval given in a second tab is not in the first's file");
      await second.bringToFront();
      await second.click("#approve");
      told = await shown(second);
      check(told.said.includes("still holds it"), `taken back in a second tab: ${JSON.stringify(told)}`);
      await second.close();
      await signing.page.bringToFront();
      await signing.page.click("#approve");
      await signing.page.evaluate(() => localStorage.setItem(APPROVED_KEY, JSON.stringify(
        { ...JSON.parse(localStorage.getItem(APPROVED_KEY)), version: "another" })));
      await signing.page.reload({ waitUntil: "load" });
      told = await shown(signing.page);
      check(!told.said && (await saved(signing.page)).approves === null,
        `an approval of another version: ${JSON.stringify(told)}`);
      check(!signing.errors.length, `the approval's script failed: ${signing.errors.join("; ")}`);
      console.log(`the approval: ${told.parts.length} parts shown, given and taken back`);
      await signing.context.close();
      // The browser's data cleared, and the page opened a second time, which then knows of no approval.
      // Given and taken back there, it is taken back in the first too, which knows that a file holds
      // one (round 5 of #1393).
      const cleared = await open("an approval, and the data cleared", null, "/", true);
      await cleared.page.click("#approve");
      check((await saved(cleared.page)).approves, "the file saved before the data were cleared lacks the approval");
      await cleared.page.evaluate(() => localStorage.clear());
      const later = await cleared.context.newPage();
      await later.goto(origin + "/", { waitUntil: "load" });
      told = await shown(later);
      check(!told.said, `a page opened after the data were cleared: ${JSON.stringify(told)}`);
      await later.click("#approve");
      await later.click("#approve");
      await later.close();
      await cleared.page.bringToFront();
      check((await saved(cleared.page)).approves === null, "the first tab saves an approval taken back in the second");
      const named = await cleared.page.$eval("#sentwhat", (p) => p.textContent);
      check(named.includes("-no-approval.json"), `the first tab forgot that a file holds one: ${named}`);
      check(!cleared.errors.length, `the script failed once the data were cleared: ${cleared.errors.join("; ")}`);
      await cleared.context.close();
      const orders = await open("the orders of an approval", null, "/", true);
      const walked = await orders.page.evaluate(everyOrder);
      check(!walked.wrong.length,
        `${walked.wrong.length} orders go wrong, such as: ${walked.wrong.slice(0, 5).join("\n  ")}`);
      check(walked.states > 200 && walked.unkept > 120, `the walk met few states: ${JSON.stringify(walked)}`);
      console.log(`the orders of an approval: ${walked.states} states of two tabs, ${walked.unkept} of one whose browser may stop keeping it`);
      check(!orders.errors.length, `the walk's script failed: ${orders.errors.join("; ")}`);
      await orders.context.close();
    }

    // A note kept under an earlier key (`notes_earlier`: another page the register records, or
    // the place a page of #1176 kept them under): shown, among the notes on text that has
    // changed, sent, and kept under this page's key too; and left under the earlier one, for a
    // page that keeps it there still (Basile, 2026-12-18, round 1 of #1179).
    const earlierKeys = BUNDLE.notes_earlier || [];
    if (check(earlierKeys.length > 0 && !earlierKeys.includes(BUNDLE.notes),
      "the page names no earlier key to read the notes under: build it twice at the same file")) {
      const earlierKey = "mg-notes-" + earlierKeys[0];
      const carried = { id: "c0ffee".repeat(5) + "00", document: "manuscript", block: "paragraph",
        where: "mg-p-gone-1", anchored: "words no longer there", text: "Carried over.",
        at: "2026-12-18T10:00:00+09:00", built_from: "ab".repeat(32), hash: "",
        seen: "words no longer there", index: 0 };
      const added = { ...carried, id: "decade".repeat(5) + "00", text: "Added on the old page." };
      const seeded = (notes) => `localStorage.setItem(${JSON.stringify(earlierKey)}, ` +
        `${JSON.stringify(JSON.stringify(notes))});`;
      const stored = (page, key) => page.evaluate((k) => Object.keys(JSON.parse(
        localStorage.getItem(k) || "{}")), key);
      const sentIds = (file) => (file.notes || []).map((n) => n.id);
      const earlier = await open("notes kept under an earlier key",
        seeded({ [carried.id]: carried }), "/", true);
      const listed = await earlier.page.$eval("#notesgone", (el) => el.textContent);
      const nowKept = await stored(earlier.page, "mg-notes-" + BUNDLE.notes);
      const leftThere = await stored(earlier.page, earlierKey);
      const carriedFile = await saved(earlier.page);
      check(listed.includes("Carried over.") && same(nowKept, [carried.id]) &&
        same(leftThere, [carried.id]) && (carriedFile.notes || []).some((n) => n.id === carried.id &&
          n.built_from === carried.built_from && n.text === "Carried over."),
        `a note under an earlier key: shown "${listed}", kept ${JSON.stringify(nowKept)}, left ` +
        `${JSON.stringify(leftThere)}, sent ${JSON.stringify(carriedFile.notes)}`);
      // Deleted, it stays deleted, though the earlier key still holds it: the page opened again
      // in the same browser neither lists it nor sends it (round 1 of #1179). A note added under
      // the earlier key since, by a page that keeps them there, is taken.
      await earlier.page.click(`#notesgone [data-drop="${carried.id}"]`);
      await earlier.page.evaluate((key, value) => localStorage.setItem(key, value), earlierKey,
        JSON.stringify({ [carried.id]: carried, [added.id]: added }));
      const reopened = await earlier.context.newPage();
      reopened.setDefaultTimeout(30000);
      const reopenedErrors = [];
      reopened.on("pageerror", (error) => reopenedErrors.push(String(error.message || error)));
      await reopened.goto(origin + "/", { waitUntil: "load" });
      check(await drawn(reopened), "the page opened again draws no item");
      const listedAgain = await reopened.$eval("#notesgone", (el) => el.textContent);
      const sentAgain = sentIds(await saved(reopened));
      check(!listedAgain.includes("Carried over.") && !sentAgain.includes(carried.id) &&
        listedAgain.includes("Added on the old page.") && sentAgain.includes(added.id),
        `a carried note deleted and another added under the earlier key, then the page opened ` +
        `again: shown "${listedAgain}", sent ${JSON.stringify(sentAgain)}`);
      check(!earlier.errors.length && !reopenedErrors.length, "the carried notes' script " +
        `failed: ${[...earlier.errors, ...reopenedErrors].join("; ")}`);
      await earlier.context.close();

      // The page opened, then opened again after `between` changed the storage in the same
      // browser: whether it lists and sends the note, and what it keeps of it under its own key.
      const twice = async (what, seed, between) => {
        const first = await open(what, seeded(seed), "/", true);
        await between(first.page);
        const again = await first.context.newPage();
        again.setDefaultTimeout(30000);
        const errors = [...first.errors];
        again.on("pageerror", (error) => errors.push(String(error.message || error)));
        await again.goto(origin + "/", { waitUntil: "load" });
        check(await drawn(again), `${what}: the page opened again draws no item`);
        const shown = (await again.$eval("#notesgone", (el) => el.textContent)).includes("Carried over.");
        const sent = sentIds(await saved(again)).includes(carried.id);
        const kept = (await stored(again, "mg-notes-" + BUNDLE.notes)).includes(carried.id);
        check(!errors.length, `${what}: the page failed: ${errors.join("; ")}`);
        await first.context.close();
        return { shown, sent, kept };
      };
      // Deleted on the page that kept it there, after this page took it, it is deleted here too
      // (Basile, 2026-12-18, round 1 of #1180).
      const deletedThere = await twice("a carried note deleted where it was taken from",
        { [carried.id]: carried }, (page) => page.evaluate((key) => localStorage.setItem(key, "{}"),
          earlierKey));
      check(!deletedThere.shown && !deletedThere.sent && !deletedThere.kept,
        `a carried note deleted where it was taken from: ${JSON.stringify(deletedThere)}`);
      // Taken away with the whole key, as a page of #1179 moved them, it was not deleted.
      const movedAway = await twice("a carried note whose key was taken away",
        { [carried.id]: carried }, (page) => page.evaluate((key) => localStorage.removeItem(key),
          earlierKey));
      check(movedAway.shown && movedAway.sent && movedAway.kept,
        `a carried note whose key was taken away: ${JSON.stringify(movedAway)}`);
      // Taken by the page of another earlier key and deleted there, it is not taken again from a
      // third: the anchor moved when two clones' registers were merged (round 1 of #1180).
      if (check(earlierKeys.length > 1,
        "the page names one earlier key, and two are wanted: build it three times at the same file")) {
        const other = "mg-notes-" + earlierKeys[1];
        const deletedElsewhere = await open("a note deleted on the page of another earlier key",
          `localStorage.setItem(${JSON.stringify(earlierKey)}, "{}"); ` +
          `localStorage.setItem(${JSON.stringify(earlierKey + "-taken")}, ` +
          `${JSON.stringify(JSON.stringify([carried.id]))}); localStorage.setItem(` +
          `${JSON.stringify(other)}, ${JSON.stringify(JSON.stringify({ [carried.id]: carried }))});`,
          "/", true);
        const shownElsewhere = await deletedElsewhere.page.$eval("#notesgone", (el) => el.textContent);
        const sentElsewhere = sentIds(await saved(deletedElsewhere.page));
        check(!shownElsewhere.includes("Carried over.") && !sentElsewhere.includes(carried.id),
          `a note deleted on the page of another earlier key: shown "${shownElsewhere}", sent ` +
          `${JSON.stringify(sentElsewhere)}`);
        check(!deletedElsewhere.errors.length,
          `the page failed: ${deletedElsewhere.errors.join("; ")}`);
        await deletedElsewhere.context.close();
      }

      // A browser that refuses to keep anything still shows the note under the earlier key and
      // sends it.
      const refused = await open("notes under an earlier key, storage refused",
        seeded({ [carried.id]: carried }) + " Storage.prototype.setItem = function () { " +
        "throw new DOMException('refused', 'QuotaExceededError'); };", "/", true);
      const listedRefused = await refused.page.$eval("#notesgone", (el) => el.textContent);
      const sentRefused = sentIds(await saved(refused.page));
      check(listedRefused.includes("Carried over.") && sentRefused.includes(carried.id),
        `a note under an earlier key, storage refused: shown "${listedRefused}", sent ` +
        `${JSON.stringify(sentRefused)}`);
      check(!refused.errors.length, `the page failed with storage refused: ${refused.errors.join("; ")}`);
      await refused.context.close();
    }
  }

  // C answers only where the item's group lists it: on a literature item, with a note, it
  // records nothing.
  const plain = items.findIndex((item) => item.group === "literature");
  if (check(plain >= 0 && !statusesOf(items[plain]).includes("code"),
    "the page holds no literature item answered without C: C was not tried outside the methods")) {
    const other = await open("C outside the methods");
    for (let at = 0; at < plain; at += 1) await other.page.keyboard.press("ArrowRight");
    await note(other.page, "the source is not this one");
    await away(other.page);
    await other.page.keyboard.press("c");
    now = await state(other.page);
    check(now.id === items[plain].id && same(now.answers, {}),
      `C on ${now.id}, a literature item: ${JSON.stringify(now.answers)}`);
    console.log(`C on a literature item: ${Object.keys(now.answers).length} answers recorded`);
    await other.context.close();
  }

  // The pages of cited works: the passage outlined and its frame opened there; a picture that did
  // not travel said; the PDF opened from the bytes the page holds, at its page.
  const works = await open("the pages of cited works", () => {
    window.opened = [];
    window.open = (url) => { window.opened.push(url); };
  }, "/cited");
  const seen = await works.page.waitForFunction(() => {
    const frame = document.querySelector(".sheet")?.closest(".evbody");
    return frame && frame.scrollTop > 0 && {
      boxes: [...document.querySelectorAll(".sheet i")].map((box) => [box.style.left, box.style.top]),
      inside: frame.scrollHeight > frame.clientHeight,
      links: [...document.querySelectorAll("#item a")].map((link) => link.href),
      warned: document.querySelector("#item .warn")?.textContent,
      private: !document.getElementById("private").hidden,
    };
  }).then((handle) => handle.jsonValue(), (error) => ({ failed: String(error) }));
  check(same(seen.links, ["https://doi.org/10.1/d"]), `the links: ${JSON.stringify(seen.links)}`);
  check(same(seen.boxes, [["10%", "80%"], ["10%", "81%"]]) && seen.inside && seen.private &&
    /did not travel/.test(seen.warned || ""), `a cited work's page: ${JSON.stringify(seen)}`);
  await works.page.click("[data-pdf]");
  const opened = await works.page.evaluate(async () => ({
    urls: window.opened,
    bytes: window.opened.length ? await (await fetch(window.opened[0].split("#")[0])).text() : "",
  }));
  check(opened.urls.length === 1 && /^blob:.*#page=4$/.test(opened.urls[0]) &&
    opened.bytes === PAPER, `the PDF opened: ${JSON.stringify(opened)}`);
  check(!works.errors.length, `the page's script failed: ${works.errors.join("; ")}`);
  console.log(`cited works: ${seen.boxes?.length} boxes, ${opened.urls.length} PDF opened`);
  await works.context.close();

  // The clipboard refused, and absent: the box holds the file all the same. Chrome refuses it
  // by its permission; Firefox writes on a click whatever its permissions say, so there a
  // refusal is the one a browser gives, stood in for.
  const refusals = {
    refused: browserName === "chrome" ? null : () => {
      navigator.clipboard.writeText = () => Promise.reject(new DOMException("refused", "NotAllowedError"));
    },
    absent: () => Object.defineProperty(Navigator.prototype, "clipboard",
      { get: () => undefined, configurable: true }),
  };
  for (const [how, before] of Object.entries(refusals)) {
    const other = await open(`the clipboard ${how}`, before);
    if (!before) await other.context.overridePermissions(origin, []);
    // The refusal is one: a clipboard the page could write would prove nothing here.
    const writes = await other.page.evaluate(() => (navigator.clipboard
      ? navigator.clipboard.writeText("x").then(() => "written", () => "refused") : "absent"));
    check(writes === how, `the clipboard stood in as ${how} is ${writes}`);
    await other.page.keyboard.press("y");
    await other.page.click("#copy");
    await sent(other.page, true, `Copy with the clipboard ${how}`);
    shown = await dialog(other.page);
    differs(shown.blob, { [items[0].id]: { status: "ok", note: "" } }, `Copy with the clipboard ${how}`);
    console.log(`clipboard ${how}: the box holds ${shown.blob.length} characters` +
      (other.errors.length ? `; the page's script reported ${other.errors.join("; ")}` : ""));
    await other.context.close();
  }

  // storage throws: the page renders, answers, and saves.
  const refused = await open("storage refused", () => Object.defineProperty(window, "localStorage", {
    get() { throw new DOMException("The operation is insecure.", "SecurityError"); },
    configurable: true,
  }));
  now = await state(refused.page);
  check(now.stored === "refused", `the stand-in did not refuse storage: ${now.stored}`);
  check(now.shown === items[0].title && now.progress.startsWith(`0 of ${items.length} done`),
    `with storage refused the page shows "${now.shown}", "${now.progress}"`);
  await refused.page.keyboard.press("y");
  now = await state(refused.page);
  const first = { [items[0].id]: { status: "ok", note: "" } };
  check(same(recorded(now.answers), first) && now.pos === 1,
    `with storage refused Y recorded ${JSON.stringify(now.answers)}`);
  await refused.page.click("#save");
  await sent(refused.page, true, "Save with storage refused");
  differs((await dialog(refused.page)).blob, first, "Save's box with storage refused");
  const kept = await downloaded(refused.downloads, BUNDLE.filename);
  if (check(kept, "with storage refused Save downloaded nothing")) {
    differs(kept, first, "the file Save downloaded with storage refused");
  }
  check(!refused.errors.length, `with storage refused the page's script failed: ${refused.errors.join("; ")}`);
  console.log(`storage refused: the page answers and saves (${refused.errors.length} errors)`);
  await refused.context.close();
} finally {
  await browser.close();
  server.close();
  for (const made of folders) rmSync(made, { recursive: true, force: true });
}
console.log(failures.length ? `${failures.length} failure(s) in ${browserName}` : `${browserName}: all held`);
process.exit(failures.length ? 1 : 0);
