import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, test } from "node:test";
import { pathToFileURL } from "node:url";
import { LUVE, withServer } from "./server.ts";

interface Setting {
  default: unknown;
  enum?: string[];
}

const manifest = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));
// These two change no answer.
const { "luve.path": _path, "luve.performance.mode": _mode, ...settings }: Record<string, Setting> = manifest.contributes.configuration.properties;

const SOURCE = `local Module = require("./Module")
local part = Instance.new("Part")
local function add(first: number, second)
	return string.rep(second, first)
end
local sum = add(1, part.Name)
local text = "some text"
part:
ad
Repl
Othe
wh
Module.each()
local quoted = "a {"
if sum then

`;

/** Requests whose answers, taken together, depend on every setting. */
const REQUESTS: [method: string, line: number, character: number, more?: object][] = [
  ["hover", 1, 7],
  ["hover", 6, 16],
  ["signatureHelp", 5, 16],
  ["completion", 7, 5],
  ["completion", 8, 2],
  ["completion", 9, 4],
  ["completion", 10, 4],
  ["completion", 11, 2],
  ["completion", 12, 12],
  ["inlayHint", 0, 0, { range: { start: { line: 0, character: 0 }, end: { line: 17, character: 0 } } }],
  ["onTypeFormatting", 13, 19, { ch: "{", options: {} }],
  ["onTypeFormatting", 15, 0, { ch: "\n", options: {} }],
];

const root = mkdtempSync(join(tmpdir(), "luve-"));
after(() => rmSync(root, { recursive: true }));
writeFileSync(join(root, "luve.jsonc"), '{ "environment": "roblox", "roblox": { "sourcemap": { "path": "place.json" } } }');
writeFileSync(join(root, "Module.luau"), "return { each = function(visit: (item: number) -> ()) end }");
writeFileSync(join(root, "Other.luau"), "return {}");
const modules = ["main", "Module", "Other"].map((name) => ({ name, className: "ModuleScript", filePaths: [`${name}.luau`] }));
const storage = { name: "ReplicatedStorage", className: "ReplicatedStorage", children: modules };
writeFileSync(join(root, "place.json"), JSON.stringify({ name: "Game", className: "DataModel", children: [storage] }));

function answers(settings: object | null): Promise<string[]> {
  const uri = pathToFileURL(join(root, "main.luau")).href;
  return withServer(pathToFileURL(root).href, settings, async (server) => {
    await server.sendNotification("textDocument/didOpen", { textDocument: { uri, languageId: "luau", version: 1, text: SOURCE } });
    const found: string[] = [];
    for (const [method, line, character, more] of REQUESTS) {
      const answer = await server.sendRequest(`textDocument/${method}`, { textDocument: { uri }, position: { line, character }, ...more });
      found.push(JSON.stringify(answer));
    }
    const files = [{ oldUri: pathToFileURL(join(root, "Module.luau")).href, newUri: pathToFileURL(join(root, "Moved.luau")).href }];
    found.push(JSON.stringify(await server.sendRequest("workspace/willRenameFiles", { files })));
    return found;
  });
}

/** `{ a: { b: value } }` for the setting `luve.a.b`, as VS Code sends it. */
function nested(name: string, value: unknown): object {
  return name.split(".").slice(1).reduceRight<object>((inner, key) => ({ [key]: inner }), value as object);
}

test("the server obeys each setting, and has the defaults that VS Code shows", { skip: !LUVE && "LUVE names no program" }, async (t) => {
  const usual = await answers(null);
  for (const [name, setting] of Object.entries(settings)) {
    await t.test(name, async () => {
      assert.deepEqual(await answers(nested(name, setting.default)), usual);
      for (const value of setting.enum?.filter((it) => it !== setting.default) ?? [!setting.default]) {
        assert.notDeepEqual(await answers(nested(name, value)), usual, `${value} changes nothing`);
      }
    });
  }
});

// VS Code only downloads a schema that is trusted, and one that an extension names is. The pattern fits no file, so that
// settings without a link get the schema of the program.
test("VS Code trusts the schema that luve init links to", { skip: !LUVE && "LUVE names no program" }, (t) => {
  const folder = mkdtempSync(join(tmpdir(), "luve-init-"));
  t.after(() => rmSync(folder, { recursive: true }));
  execFileSync(LUVE!, ["init"], { cwd: folder });
  const link = /"\$schema": "(.*)"/.exec(readFileSync(join(folder, "luve.jsonc"), "utf8"))?.[1];
  const named = manifest.contributes.jsonValidation.find((it: { url: string }) => it.url === link);
  assert.equal(named?.fileMatch, "!luve.jsonc", `package.json has no jsonValidation for ${link}`);
});
