import assert from "node:assert/strict";
import { test } from "node:test";
import { findLuve, type Machine, type Missing, type Program } from "../src/find.ts";

function machine(files: Record<string, string>, env: Record<string, string> = {}, windows = false): Machine {
  return { env, home: "/home/me", windows, isProgram: (file) => files[file] === "program", read: (file) => files[file] };
}

const STORED = "/home/me/.rokit/tool-storage/acme/luve/1.2.0/luve";
const everything = { "/opt/luve": "program", "/bin/luve": "program", "/w/rokit.toml": '[tools]\nluve = "Acme/Luve@1.2.0"\n', [STORED]: "program" };
const PATH = { PATH: "/usr/bin:/bin" };

test("the setting comes first, then the project's tools, then PATH", () => {
  const all = machine(everything, PATH);
  assert.deepEqual(findLuve("/opt/luve", ["/w"], all), { program: "/opt/luve", from: "the setting luve.path" });
  assert.deepEqual(findLuve("", ["/w/src/deep"], all), { program: STORED, from: "/w/rokit.toml" });
  assert.deepEqual(findLuve("", ["/elsewhere"], all), { program: "/bin/luve", from: "PATH" });
});

test("a choice that cannot be used is reported, and nothing else is started", () => {
  const broken = machine({ ...everything, [STORED]: "" }, PATH);
  assert.match((findLuve("/gone/luve", ["/w"], broken) as Missing).missing, /luve\.path names \/gone\/luve/);
  const found = findLuve("", ["/w/src"], broken) as Missing;
  assert.match(found.missing, /\/w\/rokit\.toml asks for luve 1\.2\.0/);
  assert.equal(found.install, "/w");
  assert.match((findLuve("", [], machine({})) as Missing).missing, /not installed/);
});

test("the setting can be relative to the workspace or to the home directory", () => {
  const files = machine({ "/w/bin/luve": "program", "/home/me/luve": "program" });
  assert.equal((findLuve("bin/luve", ["/w"], files) as Program).program, "/w/bin/luve");
  assert.equal((findLuve("~/luve", ["/w"], files) as Program).program, "/home/me/luve");
});

test("PATH never leads into the workspace by a relative entry", () => {
  const files = { "bin/luve": "program", "/bin/luve": "program" };
  assert.deepEqual(findLuve("", [], machine(files, { PATH: "bin:.::/bin" })), { program: "/bin/luve", from: "PATH" });
});

test("only the tool that is called luve counts in rokit.toml", () => {
  for (const line of ['# luve = "a/luve@1.0.0"', 'luve-old = "a/luve@1.0.0"', 'other = "a/luve@1.0.0"']) {
    assert.ok("missing" in findLuve("", ["/w"], machine({ "/w/rokit.toml": line })), line);
  }
  const root = machine({ "/w/rokit.toml": "'luve' = 'a/b@2.0.0-rc.1'", "/r/tool-storage/a/b/2.0.0-rc.1/b": "program" }, { ROKIT_ROOT: "/r" });
  assert.equal((findLuve("", ["/w"], root) as Program).program, "/r/tool-storage/a/b/2.0.0-rc.1/b");
});
