// What two tabs of a co-author's page can do with an approval, in every order but those named below,
// walked in the browser (checker.mjs runs it). Three rounds of #1393 each found one more order that
// went wrong, by hand.
//
// It runs in a document of the page's origin and opens the page twice, in two frames, which share
// what the browser keeps as two tabs do. From each state the two can be in, it does each thing that
// can be done, and holds the file, its name and every sentence to what was given, filed and taken
// back. The states are few, so an order may be of any length. Not walked, since one of the two then
// knows what the other cannot: two tabs where the browser has stopped keeping anything, and two where
// one was loaded again after the data were cleared, which checker.mjs does by hand. A tab is taken to
// hear what the browser has to tell it before anybody can use it, where the data were cleared.
export async function everyOrder() {
  const PLAIN = "answers.json";
  const AFTER = "answers-no-approval.json";
  const load = () => new Promise((ready) => {
    const frame = document.createElement("iframe");
    frame.onload = () => ready(frame.contentWindow);
    frame.src = "/";
    document.body.append(frame);
  });
  const tabs = [await load(), await load()];
  const element = (tab, id) => tab.document.getElementById(id);
  for (const tab of tabs) {
    tab.eval(`BUNDLE.filename = ${JSON.stringify(PLAIN)}`);
    // Nothing is downloaded or put on the clipboard: only the name a file would have is kept.
    tab.URL.createObjectURL = () => "";
    tab.HTMLAnchorElement.prototype.click = function () { tab.named = this.download; };
    Object.defineProperty(tab.navigator, "clipboard", { value: { writeText: () => {} } });
  }
  const setItem = tabs[0].Storage.prototype.setItem;

  // What is true, whatever the page holds of it: whether the approval is given, whether a file holds
  // this one, whether a file holds one, what each tab last showed on its button, and whether the
  // browser has stopped keeping anything. `kept` is what a page loaded now can know of it.
  const NOTHING = { given: false, saved: false, filed: false };
  let truth;
  let kept;
  // What a tab has yet to hear of the other: the last is enough, since each says all that is kept. A
  // tab that is used hears it right after, before anybody can do more; one left alone may sleep, and
  // where the data are cleared meanwhile, it hears of both as it wakes.
  let unheard;
  let slept;
  const keeps = () => {
    const now = { given: truth.given, saved: truth.saved, filed: truth.filed };
    // What was kept before stands where nothing more is, save an approval since taken back.
    if (!truth.full) kept = now;
    else if (!truth.given && kept.given) kept = NOTHING;
  };
  const reset = () => {
    tabs[0].localStorage.clear();
    truth = { ...NOTHING, shows: [false, false], full: false };
    kept = NOTHING;
    unheard = [null, null];
    slept = [false, false];
    tabs.forEach((tab, at) => {
      tab.Storage.prototype.setItem = function (key, value) {
        setItem.call(this, key, value);
        unheard[1 - at] = { key, newValue: value };
      };
      tab.eval("APPROVAL = null; APPROVAL_KEPT = true; showApproval()");
    });
  };
  const full = () => {
    truth.full = true;
    for (const tab of tabs) tab.Storage.prototype.setItem = () => { throw new Error("refused"); };
  };
  // The browser tells this tab what the other changed.
  const tell = (at, what) => tabs[at].dispatchEvent(new tabs[at].StorageEvent("storage", what));
  const hear = (at) => {
    if (unheard[at]) tell(at, unheard[at]);
    if (slept[at]) tell(at, { key: null });
    unheard[at] = null;
    slept[at] = false;
    truth.shows[at] = truth.given;
  };
  // The page loaded again: its script begins with what the browser kept.
  const reload = (at) => {
    Object.assign(truth, kept);
    unheard[at] = null;
    slept[at] = false;
    tabs[at].eval("APPROVAL = null; APPROVAL_KEPT = true; freshApproval(); showApproval()");
    truth.shows[at] = truth.given;
  };
  const press = (at) => {
    if (slept[at]) hear(at);
    element(tabs[at], "approve").click();
    const giving = !truth.shows[at];
    if (giving !== truth.given) {
      truth.given = giving;
      if (giving) truth.saved = false;
      keeps();
    }
    hear(at);
  };
  const save = (at, by) => {
    if (slept[at]) hear(at);
    tabs[at].named = null;
    element(tabs[at], by).click();
    if (truth.given && !truth.saved) {
      truth.saved = truth.filed = true;
      keeps();
    }
    const file = JSON.parse(element(tabs[at], "blob").value);
    const told = element(tabs[at], "sentwhat").textContent;
    element(tabs[at], "shut").click();
    hear(at);
    const withdrawn = !truth.given && truth.filed;
    const wrong = [];
    if (Boolean(file.approves) !== truth.given) wrong.push(`the file ${file.approves ? "holds" : "lacks"} it`);
    if (told.includes("It holds your approval") !== truth.given ||
      told.includes("does not hold your approval") !== withdrawn) wrong.push(`the dialog: ${told}`);
    const name = withdrawn ? AFTER : PLAIN;
    if (by === "save" && (tabs[at].named !== name || !told.includes(`called ${name};`))) {
      wrong.push(`named ${tabs[at].named}: ${told}`);
    }
    return wrong;
  };
  // Cleared while they are open: those awake hear what the other did, and of this.
  const clear = (awake) => {
    tabs[0].localStorage.clear();
    kept = NOTHING;
    slept = [true, true];
    awake.forEach(hear);
  };
  const shown = (at) => {
    const button = element(tabs[at], "approve").textContent;
    const said = element(tabs[at], "approvesaid").textContent;
    const expected = truth.given ? (truth.saved ? "the answers you saved say so" : "It goes with your answers")
      : truth.filed ? "still holds it" : "";
    return (button === "Take my approval back") === truth.given && (expected ? said.includes(expected) : !said)
      ? [] : [`it shows "${button}" and "${said}"`];
  };
  const acts = {
    clear: () => { clear([0, 1]); return [...shown(0), ...shown(1)]; },
    "clear, 1 awake": () => { clear([0]); return shown(0); },
    "clear, 2 awake": () => { clear([1]); return shown(1); },
    full: () => { full(); return shown(0); },
  };
  for (const at of [0, 1]) {
    acts[`reload ${at + 1}`] = () => { reload(at); return shown(at); };
    acts[`hear ${at + 1}`] = () => { hear(at); return shown(at); };
    acts[`press ${at + 1}`] = () => { press(at); return shown(at); };
    acts[`save ${at + 1}`] = () => [...save(at, "save"), ...shown(at)];
    acts[`copy ${at + 1}`] = () => [...save(at, "copy"), ...shown(at)];
  }
  // All that what comes next can depend on, and how to be there again. Two are one where they differ
  // in the hour of the approval alone.
  const state = () => JSON.stringify([truth, kept, unheard, slept,
    tabs.map((tab) => tab.eval("[APPROVAL, APPROVAL_KEPT]")), Object.entries(tabs[0].localStorage)]);
  const back = (to) => {
    reset();
    let pages;
    let stored;
    [truth, kept, unheard, slept, pages, stored] = JSON.parse(to);
    for (const [key, value] of stored) setItem.call(tabs[0].localStorage, key, value);
    if (truth.full) full();
    tabs.forEach((tab, at) => tab.eval(
      `APPROVAL = ${JSON.stringify(pages[at][0])}; APPROVAL_KEPT = ${pages[at][1]}; showApproval()`));
  };
  const timeless = (one) => one.replace(/\d{4}-\d\d-\d\dT[\d:]+[+-][\d:]+/g, "");
  // Of two tabs, one is loaded again only where it then knows what the other does.
  const knows = () => ["given", "saved", "filed"].every((one) => kept[one] === truth[one]);

  const wrong = [];
  const walk = (names, may = () => true) => {
    reset();
    const met = new Set([timeless(state())]);
    const ahead = [{ order: [], from: state() }];
    for (let next = ahead.shift(); next; next = ahead.shift()) {
      for (const name of names) {
        back(next.from);
        if (!may(name)) continue;
        const found = acts[name]();
        const order = [...next.order, name];
        const now = state();
        if (found.length) wrong.push(`${order.join(", ")}: ${found.join("; ")}`);
        else if (!met.has(timeless(now))) {
          met.add(timeless(now));
          ahead.push({ order, from: now });
        }
      }
    }
    return met.size;
  };
  const states = walk(Object.keys(acts).filter((name) => name !== "full"),
    (name) => !name.startsWith("reload") || knows());
  // One tab, in a browser that may keep nothing from some point on.
  const unkept = walk(["press 1", "save 1", "copy 1", "reload 1", "clear, 1 awake", "full"]);
  reset();
  document.querySelectorAll("iframe").forEach((frame) => frame.remove());
  return { states, unkept, wrong };
}
