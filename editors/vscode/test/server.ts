import { spawn } from "node:child_process";
import { createProtocolConnection, StreamMessageReader, StreamMessageWriter, type InitializeResult, type ProtocolConnection } from "vscode-languageserver-protocol/node";

/** The program to test, as the setting `luve.path` would name it. */
export const LUVE = process.env.LUVE;

/** Runs `luve lsp` as VS Code would for the workspace at `root`, a URI, whose settings are `settings`. */
export async function withServer<T>(root: string, settings: unknown, use: (server: ProtocolConnection, started: InitializeResult) => Promise<T>): Promise<T> {
  const child = spawn(LUVE!, ["lsp"], { stdio: ["pipe", "pipe", "inherit"] });
  const server = createProtocolConnection(new StreamMessageReader(child.stdout), new StreamMessageWriter(child.stdin));
  try {
    const asked = new Promise<void>((resolve) => {
      server.onRequest("workspace/configuration", ({ items }: { items: unknown[] }) => {
        // The answer is on its way before the next request is.
        setImmediate(resolve);
        return items.map(() => settings);
      });
    });
    server.onRequest("client/registerCapability", () => null);
    server.listen();
    const started = await server.sendRequest<InitializeResult>("initialize", {
      processId: process.pid,
      rootUri: root,
      workspaceFolders: [{ uri: root, name: "test" }],
      capabilities: {
        workspace: { configuration: true },
        textDocument: { completion: { completionItem: { snippetSupport: true } }, hover: { contentFormat: ["markdown"] } },
      },
    });
    await server.sendNotification("initialized", {});
    await asked;
    return await use(server, started);
  } finally {
    await server.sendRequest("shutdown").catch(() => {});
    await server.sendNotification("exit").catch(() => {});
    server.dispose();
    child.kill();
  }
}
