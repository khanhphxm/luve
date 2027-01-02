# Checking your code

## Type errors

`luve analyze` finds nothing wrong with this file:

```lua
local function pay(coins: number)
	print(100 - coins)
end

pay("five")
```

Most type errors only show in strict mode. Put `--!strict` at the top of the file, or turn it on everywhere in `.luaurc`:

```json
{ "languageMode": "strict" }
```

## Hiding problems

Above a function, `-- luve: ignore` hides every problem in the whole function. Name the rule to keep seeing the others:

```lua
-- luve: ignore unused-variable
local function load()
	local unused = 1
	print(missing) -- still an error
end

load()
```

To hide a rule in a whole file, put `--!nolint unused-variable` at the top. This works for every lint rule, also luve's own, but not for type errors. Hide those with `-- luve: ignore`:

```lua
--!strict
-- luve: ignore type-mismatch
local coins: number = "five"
print(coins)
```

## Skipping files

`exclude` skips files when you check a folder, but not when you name them. With `"exclude": ["generated"]` in `luve.jsonc`:

```sh
luve format --write                       # skips generated/
luve format --write generated/types.luau  # formats it
```

So a Git hook that passes the changed files to luve changes those too.

With `--root src`, luve doesn't read a `luve.jsonc` above `src`.

## In CI

```sh
luve format --check
luve analyze --max-warnings 0 --output-format github
```

Without `--max-warnings 0`, warnings don't fail the job.

Run luve at the top of the repository, or GitHub can't tell which files the problems are in. GitHub shows only 10 errors and 10 warnings per step. The log has all of them.

If you write your own script:

- luve exits with 1 if it found problems, and with 2 if something couldn't be checked.
- With `--output-format json`, lines and columns start at 0.

## Downloaded type files

luve downloads the links in `types.definitions` and `types.documentation` once. After that it uses the copies in `.luve/cache`, even if the files behind the links change. To update them, run `luve fetch`.

Commit `.luve/cache`, or CI may check your code with newer files than you have.
