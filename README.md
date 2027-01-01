# luve

luve is a fast [Luau](https://luau.org) language server, linter, formatter, and bundler.

| Milliseconds | luve | [Luck](https://github.com/esoware/luck) | |
|---|---:|---:|---:|
| Type check 1,804 files | **1,060** | 2,507 | [luau-lsp](https://github.com/JohnnyMorganz/luau-lsp): 13,086 |
| Lint them | **37** | 60 | [Selene](https://github.com/Kampfkarren/selene): 278 |
| Check their formatting | **32** | 70 | [StyLua](https://github.com/JohnnyMorganz/StyLua): 1,148 |
| Bundle and minify 1,001 modules | **22** | 32 | [darklua](https://github.com/seaofvoices/darklua): 159 |

Measured on an M3 Pro.

## Install

To build luve you need Linux or a Mac with Apple silicon, Clang 16 or newer, and [Blood](https://github.com/anomalyco/blood) 0.0.26.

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
lava.server.luau:2:6 warning[unknown-property] 'Part' has no member 'Colour'. Did you mean 'Color'?
  2 | part.Colour = Color3.new(255, 0, 0)
    |      ^^^^^^
  help: if the name is right, add `-- luve: ignore` above this line

lava.server.luau:2:26 warning[roblox-incorrect-color3-new-bounds] Color3.new takes numbers from 0 to 1. Use Color3.fromRGB for numbers from 0 to 255.
  2 | part.Colour = Color3.new(255, 0, 0)
    |                          ^^^
```

Roblox and Rojo projects work without any setup. To change the defaults, run `luve init`.

Tab completion, for one of these shells:

```sh
echo 'luve completions fish | source' > ~/.config/fish/completions/luve.fish
echo 'eval "$(luve completions zsh)"' >> ~/.zshrc   # has to come after compinit
echo 'eval "$(luve completions bash)"' >> ~/.bashrc
```

## Editors

**VS Code**

```sh
cd editors/vscode
npm ci
npm run package
code --install-extension luve-0.1.0.vsix
```

**Zed**: install the Luau extension and [Rust](https://rustup.rs), then run `zed: install dev extension` and pick `editors/zed`. Then add this to your Zed settings, or you'll see every problem twice, once from `luau-lsp`:

```json
"languages": {
  "Luau": { "language_servers": ["luve", "!luau-lsp"] }
}
```

**Anything else**: use `luve lsp` as the language server.

## Not there yet

- luve misses some type errors that Luau finds. Here are [the ones we know of](tools/gate/differences.txt).
- Type functions don't run.
- Windows isn't supported.

## Credits

- Tests and standard library types: [Luau](https://github.com/luau-lang/luau)
- API descriptions: adapted from the [Roblox docs](https://create.roblox.com/docs/reference/engine) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/))

[MIT](LICENSE)
