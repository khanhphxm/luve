import { execFile } from "node:child_process";
import { accessSync, constants, readFileSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { promisify } from "node:util";
import * as vscode from "vscode";
import { LanguageClient, State } from "vscode-languageclient/node";
import { findLuve, type Machine, type Missing, type Program } from "./find.ts";

/** Extensions that answer for the same files. Only one server should, so luve leaves the language to them. */
const OTHERS = [
  { id: "JohnnyMorganz.luau-lsp", language: "luau" },
  { id: "sumneko.lua", language: "lua" },
];

const SCHEMA = vscode.Uri.parse("luve://schema/luve.schema.json");

const machine: Machine = {
  env: process.env,
  home: homedir(),
  windows: process.platform === "win32",
  isProgram(file) {
    try {
      accessSync(file, constants.X_OK);
      return statSync(file).isFile();
    } catch {
      return false;
    }
  },
  read(file) {
    try {
      return readFileSync(file, "utf8");
    } catch {
      return undefined;
    }
  },
};

let client: LanguageClient | undefined;
/** Starts and stops happen one after the other. */
let turn: Promise<void> = Promise.resolve();

export function activate(context: vscode.ExtensionContext): void {
  const output = vscode.window.createOutputChannel("luve", { log: true });
  const status = vscode.languages.createLanguageStatusItem("luve", [{ language: "luau" }, { language: "lua" }, { pattern: "**/luve.jsonc" }]);
  const schemaChanged = new vscode.EventEmitter<vscode.Uri>();
  let others = enabledOthers();

  function show(severity: vscode.LanguageStatusSeverity, text: string, detail: string, command: vscode.Command): void {
    Object.assign(status, { severity, text, detail, command });
    output.info(`${text}: ${detail}`);
  }

  async function start(): Promise<void> {
    const old = client;
    client = undefined;
    await old?.dispose().catch((error: unknown) => output.warn(String(error)));
    others = enabledOthers();
    const rival = others.find((it) => it.language === "luau");
    if (rival) {
      show(vscode.LanguageStatusSeverity.Warning, "luve is off", `${rival.name} is enabled and serves the same files. Disable it to use luve.`, {
        title: "Show Extension",
        command: "workbench.extensions.search",
        arguments: [`@id:${rival.id}`],
      });
      return;
    }
    const found = find();
    if ("missing" in found) {
      show(vscode.LanguageStatusSeverity.Error, "luve is missing", found.missing, { title: "Try Again", command: "luve.restart" });
      void askForLuve(found);
      return;
    }
    const languages = others.some((it) => it.language === "lua") ? ["luau"] : ["luau", "lua"];
    const next = new LanguageClient("luve", "luve", { command: found.program, args: ["lsp"] }, {
      documentSelector: languages.flatMap((language) => [{ language, scheme: "file" }, { language, scheme: "untitled" }]),
      outputChannel: output,
    });
    const restarts = { title: "Restart", command: "luve.restart" };
    const detail = `${found.program}, from ${found.from}`;
    next.onDidChangeState(({ newState }) => {
      if (client !== next) return;
      status.busy = newState === State.Starting;
      if (newState === State.Running) show(vscode.LanguageStatusSeverity.Information, "luve", detail, restarts);
      if (newState === State.Stopped) show(vscode.LanguageStatusSeverity.Error, "luve has stopped", detail, restarts);
    });
    client = next;
    // Another version may have other settings.
    schemaChanged.fire(SCHEMA);
    // The client shows the user why it cannot start.
    await next.start().catch((error: unknown) => output.error(String(error)));
  }

  const restart = () => (turn = turn.then(start));
  context.subscriptions.push(
    output,
    status,
    schemaChanged,
    vscode.commands.registerCommand("luve.restart", restart),
    vscode.commands.registerCommand("luve.showOutput", () => output.show()),
    // The client first has to tell its server about the change, which it cannot do while it stops.
    vscode.workspace.onDidChangeConfiguration((change) => change.affectsConfiguration("luve.path") && setImmediate(restart)),
    vscode.workspace.onDidGrantWorkspaceTrust(restart),
    vscode.extensions.onDidChange(() => String(enabledOthers().map((it) => it.id)) !== String(others.map((it) => it.id)) && restart()),
    vscode.workspace.registerTextDocumentContentProvider(SCHEMA.scheme, { onDidChange: schemaChanged.event, provideTextDocumentContent: readSchema }),
  );
  void restart();
}

export async function deactivate(): Promise<void> {
  await turn;
  await client?.dispose();
}

function enabledOthers() {
  return OTHERS.flatMap((it) => {
    const extension = vscode.extensions.getExtension(it.id);
    return extension ? [{ ...it, name: String(extension.packageJSON.displayName ?? it.id) }] : [];
  });
}

function find(): Program | Missing {
  const folders = (vscode.workspace.workspaceFolders ?? []).filter((it) => it.uri.scheme === "file").map((it) => it.uri.fsPath);
  return findLuve(vscode.workspace.getConfiguration("luve").get("path", ""), folders, machine);
}

/** The schema of `luve.jsonc` comes from the program itself, so it always fits the version in use. */
async function readSchema(): Promise<string> {
  const found = find();
  if ("missing" in found) return "{}";
  return (await promisify(execFile)(found.program, ["schema"])).stdout;
}

async function askForLuve({ missing, install }: Missing): Promise<void> {
  const fix = install === undefined ? "Open Settings" : "Run rokit install";
  if ((await vscode.window.showErrorMessage(missing, fix)) !== fix) return;
  if (install === undefined) {
    await vscode.commands.executeCommand("workbench.action.openSettings", "luve.path");
  } else {
    const terminal = vscode.window.createTerminal({ name: "rokit install", cwd: install });
    terminal.show();
    terminal.sendText("rokit install");
  }
}
