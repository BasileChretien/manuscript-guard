// Which program runs manuscript-guard, and what installs it where none can (docs/editor.md).
//
// The extension looks in this order: the `manuscriptGuard.command` setting; the Python
// environment chosen in the Python extension or in Positron; `manuscript-guard` on PATH; then
// each place an Install button can put it, uv's tools folder and the Python on PATH, so that
// what a click installs is found by the next search (round 1 of #1141). Each candidate is tried
// by starting `lsp` with its input closed: a copy that has the editor extra ends at once with 0,
// one without it ends with 2 and prints the command that adds it, one too old to have `lsp` is
// refused by argparse, and a Python without manuscript-guard says it has no such module.

import { execFile } from "node:child_process";
import * as path from "node:path";
import * as vscode from "vscode";

/** The extra the server needs, as pip names it. */
export const EXTRA = "manuscript-guard[editor]";
/** The line of `lsp`'s refusal that holds the command adding the extra (`cli_editor.py`). */
const INSTALL_WITH = "install it with: ";
/** How long a try may take: the first start of a copy imports much, on a busy machine. */
const PROBE_LIMIT_MS = 120_000;
const ON_PATH_LIMIT_MS = 15_000;
/** The Pythons looked for on PATH, in order. On Windows, `python` may be the Store's stand-in,
 * which prints a message and fails, and `py` is the launcher python.org installs. */
const PYTHONS = process.platform === "win32" ? ["py", "python"] : ["python3", "python"];

/** A program that runs manuscript-guard, its arguments before `lsp`, where it was found, and,
 * where it is known how it was installed, the command that upgrades it. */
export interface Program {
  command: string;
  args: string[];
  from: string;
  upgrade?: string[];
}

/** A command that installs manuscript-guard, and the program that runs what it installed. */
export interface Installer {
  install: string[];
  program: Program;
}

/** What starting `lsp` with no input said of a copy. */
export type Probe =
  | { kind: "ready" }
  | { kind: "no-extra"; install: string[] }
  | { kind: "too-old" }
  | { kind: "absent" }
  | { kind: "failed"; said?: string; wrote: string; why: string };

/** The program to start, or what is missing and the command that installs it, if any. */
export type Found =
  | { kind: "ready"; program: Program }
  | { kind: "missing"; said: string; install?: string[] };

export interface Ran {
  code: number | null;
  stdout: string;
  stderr: string;
  error?: { code?: string | number | null; message: string };
}

/** The environment every program is started with: UTF-8 out, and no module read from the
 * folder it starts in (`python -m` would put that folder first on the module path). */
export function environment(): NodeJS.ProcessEnv {
  return { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONSAFEPATH: "1" };
}

/** How programs are started: one object, so that the tests can stand in for it. */
export const system = {
  run(command: string, args: string[], limit: number): Promise<Ran> {
    return new Promise((resolve) => {
      const child = execFile(
        command,
        args,
        { timeout: limit, windowsHide: true, encoding: "utf8", env: environment() },
        (error, stdout, stderr) => {
          const code = error === null ? 0 : typeof error.code === "number" ? error.code : null;
          resolve({ code, stdout: String(stdout ?? ""), stderr: String(stderr ?? ""), error: error ?? undefined });
        },
      );
      child.stdin?.end();
    });
  },
};

/** The words of a command line as `lsp` prints it: double quotes around a word with spaces. */
export function words(line: string): string[] {
  return Array.from(line.matchAll(/"([^"]*)"|(\S+)/g), (found) => found[1] ?? found[2]);
}

/** What a copy says when `lsp` starts with its input closed. */
export async function probe(program: Program): Promise<Probe> {
  const ran = await system.run(program.command, [...program.args, "lsp", "--stdio"], PROBE_LIMIT_MS);
  if (ran.code === 0) {
    return { kind: "ready" };
  }
  if (ran.error?.code === "ENOENT" || /No module named '?manuscript_guard'?/.test(ran.stderr)) {
    return { kind: "absent" };
  }
  const lines = ran.stderr.split(/\r?\n/);
  const install = lines.find((line) => line.startsWith(INSTALL_WITH));
  if (ran.code === 2 && install !== undefined) {
    return { kind: "no-extra", install: words(install.slice(INSTALL_WITH.length)) };
  }
  if (/invalid choice: '?lsp'?/.test(ran.stderr)) {
    return { kind: "too-old" };
  }
  // What the copy wrote, error output first; Node's own words are never given as the copy's.
  // Its last line is the error output's, and the output's only where that is empty.
  const wrote = [ran.stderr.trimEnd(), ran.stdout.trimEnd()].filter(Boolean).join("\n");
  const last = (text: string) => text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean).pop();
  const said = last(ran.stderr) ?? last(ran.stdout);
  const why = typeof ran.code === "number" ? `it ended with code ${ran.code}` : (ran.error?.message.split("\n")[0].trim() || "it could not be run");
  return { kind: "failed", said, wrote, why };
}

async function onPath(name: string): Promise<boolean> {
  return (await system.run(name, ["--version"], ON_PATH_LIMIT_MS)).code === 0;
}

/** `python -m manuscript_guard`, upgraded with that Python's pip. */
function inPython(python: string, from: string): Program {
  return { command: python, args: ["-m", "manuscript_guard"], from, upgrade: [python, "-m", "pip", "install", "--upgrade", EXTRA] };
}

/** The folder where uv puts its tools' programs, or nothing where uv is not on PATH. */
async function uvTools(): Promise<string | undefined> {
  const ran = await system.run("uv", ["tool", "dir", "--bin"], ON_PATH_LIMIT_MS);
  const folder = ran.code === 0 ? ran.stdout.trim() : "";
  return folder || undefined;
}

/** Each way to install manuscript-guard here, in the order they are offered: with pip in the
 * chosen environment, with uv, with the Python on PATH. Each comes with the program that runs
 * what it installs, since a program it installs may land in a folder not on PATH: uv's tools,
 * or a Python's Scripts folder (round 1 of #1141). */
export async function installers(python: string | undefined): Promise<Installer[]> {
  const found: Installer[] = [];
  if (python !== undefined) {
    const program = inPython(python, `the Python environment chosen (${python})`);
    found.push({ install: [python, "-m", "pip", "install", EXTRA], program });
  }
  const tools = await uvTools();
  if (tools !== undefined) {
    const name = process.platform === "win32" ? "manuscript-guard.exe" : "manuscript-guard";
    const program = {
      command: path.join(tools, name),
      args: [],
      from: `the manuscript-guard of uv's tools (${tools})`,
      upgrade: ["uv", "tool", "install", "--upgrade", EXTRA],
    };
    found.push({ install: ["uv", "tool", "install", EXTRA], program });
  }
  for (const name of PYTHONS) {
    if (await onPath(name)) {
      found.push({ install: [name, "-m", "pip", "install", EXTRA], program: inPython(name, `the ${name} on PATH`) });
      break;
    }
  }
  return found;
}

/** The programs to try, in order: the chosen environment's, the one on PATH, then where each
 * other install would put one. */
export function candidates(python: string | undefined, offered: Installer[]): Program[] {
  const chosen = python === undefined ? [] : offered.filter((one) => one.program.command === python);
  const others = offered.filter((one) => !chosen.includes(one));
  return [
    ...chosen.map((one) => one.program),
    { command: "manuscript-guard", args: [], from: "the manuscript-guard on PATH" },
    ...others.map((one) => one.program),
  ];
}

/** All a copy that failed wrote, a traceback for instance: the notification sends the author
 * to the log (round 2 of #1141). */
function logFailure(program: Program, probed: Probe, log: (said: string) => void): void {
  if (probed.kind === "failed") {
    log(probed.wrote ? `${program.from} could not run lsp. It wrote:\n${probed.wrote}` : `${program.from} could not run lsp, and wrote nothing (${probed.why})`);
  }
}

/** The first program that is ready, or what is missing. A copy that is there and fails is
 * named with what it said, and no install is offered for it: one would change nothing. */
export async function search(
  programs: Program[],
  install: string[] | undefined,
  log: (said: string) => void,
): Promise<Found> {
  let failed: { program: Program; probed: Probe } | undefined;
  for (const program of programs) {
    const probed = await probe(program);
    switch (probed.kind) {
      case "ready":
        return { kind: "ready", program };
      case "no-extra":
        return { kind: "missing", said: missing(program, probed), install: probed.install };
      case "too-old":
        // Upgraded where it is known how. A copy on PATH may have come from pip, uv or pipx,
        // and `manuscript-guard doctor` names its command (Basile, 2026-12-17).
        return { kind: "missing", said: missing(program, probed), install: program.upgrade };
      case "absent":
        break;
      case "failed":
        logFailure(program, probed, log);
        failed ??= { program, probed };
    }
  }
  if (failed !== undefined) {
    return { kind: "missing", said: missing(failed.program, failed.probed) };
  }
  const said = install === undefined
    ? "no copy of manuscript-guard was found, and no Python or uv to install one with"
    : "no copy of manuscript-guard was found";
  return { kind: "missing", said, install };
}

interface PythonApi {
  environments?: {
    getActiveEnvironmentPath(resource?: vscode.Uri): { path: string };
    resolveEnvironment(
      environment: { path: string },
    ): Promise<{ executable: { uri?: vscode.Uri } } | undefined>;
  };
}

interface PositronApi {
  runtime?: { getPreferredRuntime(languageId: string): Promise<{ runtimePath?: string }> };
}

/** The interpreter of the Python environment chosen in the Python extension, or in Positron. */
export async function chosenPython(
  resource: vscode.Uri | undefined,
  log: (said: string) => void,
): Promise<string | undefined> {
  const extension = vscode.extensions.getExtension<PythonApi>("ms-python.python");
  try {
    const api = extension === undefined
      ? undefined
      : extension.isActive ? extension.exports : await extension.activate();
    if (api?.environments !== undefined) {
      const active = api.environments.getActiveEnvironmentPath(resource);
      const resolved = await api.environments.resolveEnvironment(active);
      const found = resolved?.executable.uri?.fsPath;
      if (found) {
        return found;
      }
    }
    const positron = (globalThis as { acquirePositronApi?: () => PositronApi }).acquirePositronApi;
    const runtime = await positron?.().runtime?.getPreferredRuntime("python");
    return runtime?.runtimePath || undefined;
  } catch (error) {
    log(`the chosen Python environment could not be read: ${String(error)}`);
    return undefined;
  }
}

/** The program to start the server with, or what is missing and what installs it. */
export async function find(
  resource: vscode.Uri | undefined,
  log: (said: string) => void,
): Promise<Found> {
  const configured = vscode.workspace.getConfiguration("manuscriptGuard").get<string[]>("command", []);
  if (configured.length > 0) {
    const program = { command: configured[0], args: configured.slice(1), from: "the program in manuscriptGuard.command" };
    const probed = await probe(program);
    if (probed.kind === "ready") {
      return { kind: "ready", program };
    }
    logFailure(program, probed, log);
    return { kind: "missing", said: missing(program, probed), install: probed.kind === "no-extra" ? probed.install : undefined };
  }
  const python = await chosenPython(resource, log);
  const offered = await installers(python);
  return search(candidates(python, offered), offered[0]?.install, log);
}

function missing(program: Program, probed: Probe): string {
  switch (probed.kind) {
    case "no-extra":
      return `${program.from} lacks the editor extra, which the language server needs`;
    case "too-old":
      return program.upgrade === undefined
        ? `${program.from} is too old to have the language server: \`manuscript-guard doctor\` names the command that updates it`
        : `${program.from} is too old to have the language server`;
    case "absent":
      return `${program.from} is not there`;
    case "failed":
      return probed.said === undefined
        ? `${program.from} could not start the language server, and wrote nothing (${probed.why})`
        : `${program.from} could not start the language server (its last line: ${probed.said}); the output panel's manuscript-guard log has all it wrote`;
    default:
      return `${program.from} is ready`;
  }
}
