// The manuscript-guard extension: it starts `manuscript-guard lsp` and shows its findings
// (docs/editor.md). The server does the work; this file finds the program, offers to install
// what is missing, and passes the settings and the commands on.

import * as vscode from "vscode";
import {
  DidChangeConfigurationNotification,
  ExecuteCommandRequest,
  LanguageClient,
  type LanguageClientOptions,
  type ServerOptions,
} from "vscode-languageclient/node";
import { environment, find, type Found } from "./program";

/** The server's command that checks the project of the document it is given. */
const CHECK = "manuscript-guard.check";
/** The settings' section, as the server reads it (`editor/server.py`). */
const SECTION = "manuscriptGuard";
/** The type of the task that installs manuscript-guard (`taskDefinitions` in package.json). */
const TASK_TYPE = "manuscript-guard";

let client: LanguageClient | undefined;
let starting: Promise<void> | undefined;
let output: vscode.LogOutputChannel;

function log(said: string): void {
  output.info(said);
}

function whileTyping(): boolean {
  return vscode.workspace.getConfiguration(SECTION).get<boolean>("checkWhileTyping", true);
}

export function activate(context: vscode.ExtensionContext): void {
  output = vscode.window.createOutputChannel("manuscript-guard", { log: true });
  context.subscriptions.push(
    output,
    vscode.commands.registerCommand("manuscriptGuard.checkNow", checkNow),
    vscode.commands.registerCommand("manuscriptGuard.restart", restart),
    vscode.workspace.onDidChangeConfiguration(configurationChanged),
  );
  void start();
}

export function deactivate(): Promise<void> {
  return stop();
}

function configurationChanged(event: vscode.ConfigurationChangeEvent): void {
  if (event.affectsConfiguration(`${SECTION}.command`)) {
    void restart();
  } else if (event.affectsConfiguration(`${SECTION}.checkWhileTyping`) && client?.isRunning()) {
    void client.sendNotification(DidChangeConfigurationNotification.type, {
      settings: { [SECTION]: { checkWhileTyping: whileTyping() } },
    });
  }
}

/** Starts the server, once: a second call while one starts waits for it. */
function start(): Promise<void> {
  starting ??= launch().finally(() => {
    starting = undefined;
  });
  return starting;
}

async function stop(): Promise<void> {
  const running = client;
  client = undefined;
  if (running !== undefined) {
    await running.dispose();
  }
}

async function restart(): Promise<void> {
  await starting;
  await stop();
  await start();
}

async function launch(): Promise<void> {
  const resource = vscode.window.activeTextEditor?.document.uri
    ?? vscode.workspace.workspaceFolders?.[0]?.uri;
  const found = await find(resource, log);
  if (found.kind === "missing") {
    void offerInstall(found);
    return;
  }
  const { program } = found;
  log(`starting the language server from ${program.from}: ${[program.command, ...program.args].join(" ")} lsp`);
  const serverOptions: ServerOptions = {
    command: program.command,
    args: [...program.args, "lsp", "--stdio"],
    options: { env: environment() },
  };
  const clientOptions: LanguageClientOptions = {
    documentSelector: [
      { scheme: "file", language: "markdown" },
      { scheme: "file", language: "latex" },
    ],
    initializationOptions: { checkWhileTyping: whileTyping() },
    outputChannel: output,
  };
  const started = new LanguageClient(SECTION, "manuscript-guard", serverOptions, clientOptions);
  try {
    await started.start();
    client = started;
  } catch (error) {
    log(`the language server did not start: ${String(error)}`);
    void vscode.window.showErrorMessage(
      "manuscript-guard: the language server did not start. The output panel's manuscript-guard log says why.",
    );
    await started.dispose().catch(() => undefined);
  }
}

/** Checks the project of the document in front, or every project the server holds. */
async function checkNow(): Promise<void> {
  if (client === undefined || !client.isRunning()) {
    await start(); // a server checks a project when it first sees one of its documents
    return;
  }
  const document = vscode.window.activeTextEditor?.document;
  const args = document?.uri.scheme === "file" ? [document.uri.toString()] : [];
  await client.sendRequest(ExecuteCommandRequest.type, { command: CHECK, arguments: args });
}

/** A command line as a terminal shows it. */
function shown(command: string[]): string {
  return command.map((word) => (/\s/.test(word) ? `"${word}"` : word)).join(" ");
}

async function offerInstall(found: Extract<Found, { kind: "missing" }>): Promise<void> {
  log(found.said);
  if (found.install === undefined) {
    const picked = await vscode.window.showWarningMessage(
      `manuscript-guard: ${found.said}. Then run "manuscript-guard: Restart server", or name the program in the setting manuscriptGuard.command.`,
      "Open the setting",
    );
    if (picked !== undefined) {
      await vscode.commands.executeCommand("workbench.action.openSettings", `${SECTION}.command`);
    }
    return;
  }
  const picked = await vscode.window.showWarningMessage(
    `manuscript-guard: ${found.said}. Install it with: ${shown(found.install)}`,
    "Install",
    "Open the setting",
  );
  if (picked === "Install") {
    await install(found.install);
  } else if (picked === "Open the setting") {
    await vscode.commands.executeCommand("workbench.action.openSettings", `${SECTION}.command`);
  }
}

/** Runs `command` in a terminal of its own, and starts the server once it has ended well. */
async function install(command: string[]): Promise<void> {
  const task = new vscode.Task(
    { type: TASK_TYPE, task: "install" },
    vscode.workspace.workspaceFolders?.[0] ?? vscode.TaskScope.Workspace,
    "install",
    "manuscript-guard",
    new vscode.ProcessExecution(command[0], command.slice(1)),
  );
  const ended = new Promise<number | undefined>((resolve) => {
    const listener = vscode.tasks.onDidEndTaskProcess((event) => {
      if (event.execution.task.definition.type === TASK_TYPE) {
        listener.dispose();
        resolve(event.exitCode);
      }
    });
  });
  try {
    await vscode.tasks.executeTask(task);
  } catch (error) {
    log(`the install could not be started: ${String(error)}`);
    void vscode.window.showErrorMessage(
      `manuscript-guard: the install could not be started here. Run it in a terminal: ${shown(command)}`,
    );
    return;
  }
  const code = await ended;
  if (code === 0) {
    log("the install ended well: starting the language server");
    await restart();
  } else {
    void vscode.window.showErrorMessage(
      `manuscript-guard: the install ended with ${code ?? "no exit code"}. Its terminal shows why.`,
    );
  }
}
