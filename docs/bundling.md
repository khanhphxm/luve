# Bundling and minifying

## Before you start

`-o` replaces files without asking. `luve minify src -o build` also leaves files in `build` that you've since deleted from `src`, so empty it first:

```sh
rm -rf build
luve minify src -o build
```

luve skips `build` and `dist` at the top of your project. Add any other output folder to `.gitignore`, or to `exclude` in `luve.jsonc`. Otherwise `luve format --write` undoes the minifying.

Minifying removes license comments too. If you have to keep one, add it to the result.

## Removing debug code

`--define` only replaces globals, and doesn't tell you if the name is never used:

```lua
if DEBUG then print("gone") end
if _G.DEBUG then print("gone") end

local DEBUG = true
if DEBUG then print("still here") end
```

```console
$ luve minify main.luau --define DEBUG=false
do print"still here"end
```

Text needs both kinds of quotes: `--define 'MODE="test"'`.

## Leaving modules out

Say `main.luau` and `plugins/add.luau` both require `state.luau`:

```sh
luve bundle main.luau --external './plugins/*' -o build/main.luau
```

- The bundle has its own copy of `state.luau`, so it doesn't see what the plugin changes in it. Add `--external ./state` to share one.
- `require("./plugins/add")` now starts at `build`, so copy what you leave out to there, and everything it requires: `cp -r plugins state.luau build`.

## Roblox scripts

To bundle `require(script.Parent.Shop)`, luve needs your Rojo project or a sourcemap. Without one, the `require` stays in the bundle. luve then prints `Not bundled: script.Parent.Shop`, but still exits with 0.

## Finding the line of an error

Say a bundle fails with `game.luau:4: no save`. Look for the last comment above line 4:

```lua
local save = (function() -- "src/save.luau" after line 1
local M = {}
function M.load()
	error("no save")
end
return M
end)() --[[ "src/game.luau" after line 6 ]]
save.load()
```

`after line 1` means you subtract 1, so the error is on line 3 of `src/save.luau`. Minified bundles don't have these comments.
