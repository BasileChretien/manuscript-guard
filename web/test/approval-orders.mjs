// Every order of what two tabs of a co-author's page can do with an approval, walked in the browser
// (checker.mjs runs it). Three rounds of #1393 each found one more order that went wrong, by hand.
//
// It runs in a document of the page's origin and opens the page twice, in two frames, which share
// what the browser keeps as two tabs do. From each state the two can be in, it does each thing that
// can be done, and holds the file, its name and every sentence to what was given, filed and taken
// back. The states are few, so this is every order of any length, with one exception: a page loaded
// again after the browser's data were cleared, which has forgotten the approval and says none.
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
  // browser has stopped keeping anything.
  let truth;
  const reset = () => {
    tabs[0].localStorage.clear();
    truth = { given: false, saved: false, filed: false, shows: [false, false], full: false };
    for (const tab of tabs) {
      tab.Storage.prototype.setItem = setItem;
      tab.eval("APPROVAL = null; APPROVAL_KEPT = true; showApproval()");
    }
  };
  const full = () => {
    truth.full = true;
    for (const tab of tabs) tab.Storage.prototype.setItem = () => { throw new Error("refused"); };
  };
  // Another tab changed something, or the data were cleared: the browser tells this one.
  const hear = (at) => {
    tabs[at].dispatchEvent(new tabs[at].StorageEvent("storage", { key: null }));
    truth.shows[at] = truth.given;
  };
  const press = (at) => {
    element(tabs[at], "approve").click();
    const giving = !truth.shows[at];
    if (giving !== truth.given) {
      truth.given = giving;
      if (giving) truth.saved = false;
    }
    truth.shows[at] = truth.given;
  };
  const save = (at, by) => {
    tabs[at].named = null;
    element(tabs[at], by).click();
    if (truth.given) truth.saved = truth.filed = true;
    truth.shows[at] = truth.given;
    const file = JSON.parse(element(tabs[at], "blob").value);
    const told = element(tabs[at], "sentwhat").textContent;
    element(tabs[at], "shut").click();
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
  // Cleared while both are open, after each has heard of what the other did.
  const clear = () => {
    hear(0);
    hear(1);
    tabs[0].localStorage.clear();
    hear(0);
    hear(1);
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
    clear: () => { clear(); return [...shown(0), ...shown(1)]; },
    full: () => { full(); return shown(0); },
  };
  for (const at of [0, 1]) {
    acts[`hear ${at + 1}`] = () => { hear(at); return shown(at); };
    acts[`press ${at + 1}`] = () => { press(at); return shown(at); };
    acts[`save ${at + 1}`] = () => [...save(at, "save"), ...shown(at)];
    acts[`copy ${at + 1}`] = () => [...save(at, "copy"), ...shown(at)];
  }
  // All that what comes next can depend on, without the hour of the approval.
  const state = () => JSON.stringify([truth, tabs.map((tab) => tab.eval("[APPROVAL, APPROVAL_KEPT]")),
    Object.entries(tabs[0].localStorage)]).replace(/\d{4}-\d\d-\d\dT[\d:]+[+-][\d:]+/g, "");

  const wrong = [];
  const walk = (names) => {
    reset();
    const met = new Set([state()]);
    const paths = [[]];
    for (let path = paths.shift(); path; path = paths.shift()) {
      for (const name of names) {
        reset();
        path.forEach((one) => acts[one]());
        const found = acts[name]();
        const order = [...path, name];
        if (found.length) wrong.push(`${order.join(", ")}: ${found.join("; ")}`);
        else if (!met.has(state())) {
          met.add(state());
          paths.push(order);
        }
      }
    }
    return met.size;
  };
  const states = walk(Object.keys(acts).filter((name) => name !== "full"));
  // A browser that keeps nothing from some point on: one tab, since two cannot know of each other.
  const unkept = walk(["press 1", "save 1", "copy 1", "full"]);
  reset();
  document.querySelectorAll("iframe").forEach((frame) => frame.remove());
  return { states, unkept, wrong };
}
