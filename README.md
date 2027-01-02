# luve

luve is a fast [Luau](https://luau.org) language server, linter, formatter, and bundler.

| Milliseconds | luve | [Luck](https://github.com/esoware/luck) | |
|---|---:|---:|---:|
| Type check 1,804 files | **471** | 2,389 | [luau-lsp](https://github.com/JohnnyMorganz/luau-lsp): 13,090 |
| Lint them | **36** | 63 | [Selene](https://github.com/Kampfkarren/selene): 237 |
| Check their formatting | **32** | 69 | [StyLua](https://github.com/JohnnyMorganz/StyLua): 1,158 |
| Bundle and minify 1,001 modules | **31** | 35 | [darklua](https://github.com/seaofvoices/darklua): 161 |

Measured on an M3 Pro.

## Install

To build luve you need Linux, a Mac with Apple silicon, or Windows 10 or 11 on x64. You also need Clang 16 or newer, on Windows with the C++ tools of Visual Studio, and [Blood](https://github.com/anomalyco/blood) 0.0.26.

```sh
git clone https://github.com/khanhphxm/luve
cd luve
blood build luve.main --release --lto full -o luve
```

## Use

```sh
luve analyze                        # type check and lint
luve lint --fix                     # lint, and fix what's safe
luve format --write                 # format files in place
luve minify src -o build            # shorten names, strip types and comments
luve bundle main.luau -o out.luau   # bundle a script and the modules it requires
```

```console
$ luve analyze
lava.server.luau:2:6 warning[unknown-property] `Part` has no member `Colour`. Did you mean `Color`?
  2 | part.Colour = Color3.new(255, 0, 0)
    |      ^^^^^^
  help: if the name is right, add `-- luve: ignore` above this line

lava.server.luau:2:26 warning[roblox-incorrect-color3-new-bounds] `Color3.new` takes numbers from 0 to 1. Use `Color3.fromRGB` for numbers from 0 to 255.
  2 | part.Colour = Color3.new(255, 0, 0)
    |                          ^^^

Checked 1 file in 6ms, 2 warnings
```

Rojo projects work without any setup. Without a `luve.jsonc`, luve also uses the type files that `.vscode/settings.json` names for Luau Language Server. For other Roblox code, or to change the defaults, run `luve init`.

More on [checking your code](docs/checking.md), also in CI, and on [bundling and minifying](docs/bundling.md).

Tab completion, for one of these shells:

```sh
echo 'luve completions fish | source' > ~/.config/fish/completions/luve.fish
echo 'eval "$(luve completions zsh)"' >> ~/.zshrc   # has to come after compinit
echo 'eval "$(luve completions bash)"' >> ~/.bashrc
```

## Editors

**VS Code**: install [Luau Language Server](https://marketplace.visualstudio.com/items?itemName=JohnnyMorganz.luau-lsp), then add this to your settings:

```json
"luau-lsp.server.path": "/path/to/luve",
"luau-lsp.sourcemap.autogenerate": false,
"luau-lsp.fflags.sync": false,
"json.schemaDownload.trustedDomains": { "https://raw.githubusercontent.com/khanhphxm/luve/": true }
```

On Windows, write the path with `/`: `"C:/path/to/luve.exe"`.

The second and third line turn off what luve doesn't need: Rojo writing a `sourcemap.json`, and a download at every start. The last one is for completion in `luve.jsonc`.

**Zed**: install the Luau extension, then add this to your settings:

```json
"lsp": {
  "luau-lsp": {
    "binary": { "path": "/path/to/luve", "arguments": ["lsp"] }
  }
}
```

**Any other editor**: run `luve lsp` as the language server.

## Not there yet

- luve misses some type errors that Luau finds. Here are [the ones we know of](tools/gate/reports.txt).
- Type functions don't run.

## License

[MIT](LICENSE). Parts come from Luau, luau-lsp, Blood and Roblox's documentation: see [NOTICE](NOTICE).
