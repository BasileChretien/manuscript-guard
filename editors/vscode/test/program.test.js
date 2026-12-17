// The extension's search for the program, run against the compiled `out/program.js` with
// `vscode` stood in for: `npm test`, after `npm run compile`. Each copy of manuscript-guard is
// played by Node itself, `node -e <script>`, which ignores the `lsp --stdio` put after it.

const { test } = require("node:test");
const assert = require("node:assert/strict");
const Module = require("node:module");

const settings = {};
const load = Module._load;
Module._load = function (request, ...rest) {
  if (request === "vscode") {
    return {
      workspace: { getConfiguration: () => ({ get: (key, fallback) => settings[key] ?? fallback }) },
      extensions: { getExtension: () => undefined },
    };
  }
  return load.call(this, request, ...rest);
};
const program = require("../out/program.js");

const NODE = process.execPath;

function copy(script, from, upgrade) {
  return { command: NODE, args: ["-e", script], from, upgrade };
}

function says(lines, code) {
  return `process.stderr.write(${JSON.stringify(lines.join("\n") + "\n")}); process.exit(${code});`;
}

const READY = "process.exit(0)";
const ignore = () => undefined;

test("a copy that is there and fails is named with what it said, and no install is offered", async () => {
  const broken = copy(says(["Traceback (most recent call last):", '  File "x.py", line 1', "ImportError: cannot import name 'x'"], 1), "the manuscript-guard on PATH");
  const logged = [];
  const found = await program.search([broken], ["uv", "tool", "install", program.EXTRA], (said) => logged.push(said));
  assert.equal(found.kind, "missing");
  assert.match(found.said, /^the manuscript-guard on PATH could not start the language server \(its last line: ImportError: cannot import name 'x'\)/);
  assert.equal(found.install, undefined);
  // The notification sends the author to the log, which holds all the copy wrote (round 2 of #1141).
  assert.match(found.said, /the output panel's manuscript-guard log has all it wrote/);
  assert.ok(logged.some((said) => said.includes("Traceback (most recent call last):") && said.includes('File "x.py", line 1')), logged.join("\n"));
});

test("the program the setting names, failing, is named and its output logged", async (t) => {
  t.after(() => { delete settings.command; });
  settings.command = [NODE, "-e", says(["Traceback (most recent call last):", "RuntimeError: no"], 1)];
  const logged = [];
  const found = await program.find(undefined, (said) => logged.push(said));
  assert.match(found.said, /^the program in manuscriptGuard\.command could not start the language server \(its last line: RuntimeError: no\)/);
  assert.ok(logged.some((said) => said.includes("Traceback (most recent call last):")), logged.join("\n"));
});

test("what a failing copy is said to have written is what it wrote, and nothing else", async () => {
  // Round 3 of #1141: with nothing on its error output, Node's own words were given as the
  // copy's last line, and a copy that wrote its error to its output had it in no log.
  const out = copy("process.stdout.write('boom\\n'); process.exit(1)", "a wrapper");
  const silent = copy("process.exit(3)", "a silent copy");
  const logged = [];
  const wrapped = await program.search([out], undefined, (said) => logged.push(said));
  assert.match(wrapped.said, /^a wrapper could not start the language server \(its last line: boom\)/);
  assert.ok(logged.some((said) => said.includes("boom")), logged.join("\n"));
  // Round 4: a banner on its output does not hide the last line of its error output.
  const both = copy("process.stdout.write('banner\\n'); process.stderr.write('ImportError: x\\n'); process.exit(1)", "a copy with a banner");
  const bannered = await program.search([both], undefined, ignore);
  assert.match(bannered.said, /\(its last line: ImportError: x\)/);
  const quiet = await program.search([silent], undefined, ignore);
  assert.equal(quiet.said, "a silent copy could not start the language server, and wrote nothing (it ended with code 3)");
});

test("a Python without manuscript-guard, or a program not there, is no copy, and the search goes on", async () => {
  const bare = copy(says(["/usr/bin/python3: No module named manuscript_guard"], 1), "a Python");
  const nowhere = { command: "no-such-program-for-manuscript-guard-tests", args: [], from: "nowhere" };
  const ready = copy(READY, "the copy that works");
  const found = await program.search([bare, nowhere, ready], undefined, ignore);
  assert.deepEqual(found, { kind: "ready", program: ready });
  const none = await program.search([bare, nowhere], ["py", "-m", "pip", "install", program.EXTRA], ignore);
  assert.deepEqual(none, { kind: "missing", said: "no copy of manuscript-guard was found", install: ["py", "-m", "pip", "install", program.EXTRA] });
});

test("a copy without the extra offers the command lsp printed for it", async () => {
  const lacking = copy(says(["manuscript-guard: `lsp` needs the editor extra.", 'install it with: "C:\\A B\\python.exe" -m pip install "pygls>=2.1,<4"'], 2), "a copy");
  const found = await program.search([lacking], undefined, ignore);
  assert.deepEqual(found.install, ["C:\\A B\\python.exe", "-m", "pip", "install", "pygls>=2.1,<4"]);
});

test("a copy too old to have lsp is upgraded where it is known how, and otherwise doctor is named", async () => {
  const refusal = says(["usage: manuscript-guard [-h] {check} ...", "manuscript-guard: error: argument command: invalid choice: 'lsp'"], 2);
  const known = await program.search([copy(refusal, "a Python", ["py", "-m", "pip", "install", "--upgrade", program.EXTRA])], undefined, ignore);
  assert.deepEqual(known.install, ["py", "-m", "pip", "install", "--upgrade", program.EXTRA]);
  const unknown = await program.search([copy(refusal, "the manuscript-guard on PATH")], undefined, ignore);
  assert.equal(unknown.install, undefined);
  assert.match(unknown.said, /`manuscript-guard doctor` names the command that updates it/);
});

test("what each install offered puts somewhere is a program the search tries", async (t) => {
  // uv's tools folder and a Python's Scripts folder are often not on PATH: a copy installed
  // there was never found again, and the same notification came back (round 1 of #1141).
  const run = program.system.run;
  t.after(() => { program.system.run = run; });
  program.system.run = async (command, args) => {
    if (command === "uv" && args.join(" ") === "tool dir --bin") {
      return { code: 0, stdout: "/home/a/.local/bin\n", stderr: "" };
    }
    if (args.join(" ") === "--version") {
      return { code: 0, stdout: "Python 3.12.0\n", stderr: "" };
    }
    return { code: 1, stdout: "", stderr: "" };
  };
  for (const python of [undefined, "/env/bin/python"]) {
    const offered = await program.installers(python);
    assert.equal(offered.length, python === undefined ? 2 : 3);
    const tried = program.candidates(python, offered);
    for (const one of offered) {
      assert.ok(tried.includes(one.program), `${one.install.join(" ")} installs where nothing looks`);
    }
    assert.equal(tried[python === undefined ? 0 : 1].from, "the manuscript-guard on PATH");
  }
  const [uv, pip] = await program.installers(undefined);
  assert.deepEqual(uv.install, ["uv", "tool", "install", program.EXTRA]);
  assert.match(uv.program.command, /[\\/]\.local[\\/]bin[\\/]manuscript-guard(\.exe)?$/);
  assert.deepEqual(pip.program.args, ["-m", "manuscript_guard"]);
  assert.equal(pip.program.command, pip.install[0]);
});
