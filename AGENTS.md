# luve

A Luau toolkit written entirely in Blood: language server, analyzer, linter,
formatter, minifier and bundler on one shared core.

## Packages

Each folder in `src` is a package with a `package.blood`, and the compiler refuses what its `deps` do not allow:

| Package | For | May use |
|---|---|---|
| `syntax` | Text, tokens, the parser, the tree, which name means what. Knows no files | - |
| `project` | The files of a project: finding and opening them, settings, what a `require` leads to, sourcemaps | `syntax` |
| `roblox` | What is true of Roblox alone: its API and documentation as data, how its scripts find each other | `project` |
| `analysis` | Types: inference, environments, types of other modules, the problems they show | `project` |
| `lint` | Rules about code that is legal but suspect, and their fixes | `analysis`, `roblox` |
| `format` | The layout of source text | `project` |
| `minify` | The same program in fewer bytes | `syntax` |
| `bundle` | A program and the modules it requires in one file | `project`, `roblox`, `minify` |
| `editor` | The language server | `lint`, `format` |
| `cli` | The `luve` command. Its namespace is `luve` | all |

Each may also use what those it uses may use. New code goes into the lowest package that can do its job, and what two
packages need into the lower one. Make an item `pub` only once another package uses it. A test that needs a higher
package goes into `tests` there, under the path of the code: `editor/tests/analysis/types/aliases_tests.blood`.

## Development

Read the `blood` skill before writing Blood code.
- Iterate with `blood test <file>`. The full suite takes 3 to 4 GB of memory.
- `test process exited with status 0 before returning` means that `/tmp`, or `TMPDIR`, had no room for one more file
  when the test ended. See `df -i /tmp`.
- Before finishing, run `tools/check.sh`, which makes the checks named here. CI runs the same script on macOS
  and Linux, so look at `gh run list` after a push. To ask the language server
  something, use `tools/lsp.py path/to/luve path/to/project 'hover src/a.luau:3:5'`.
- For development builds, use the experimental backend, which compiles faster:
  ```sh
  BLOOD_DEV_BACKEND=<arm64|x64> blood build luve.main --dev -o luve
  ```
- For release builds, use the default optimized build. The experimental backend
  has no optimizer:
  ```sh
  blood build luve.main --release --lto full -o luve
  ```
  Never use a release build to get around a failing development build.
- Measure speed and memory only on the release build.

Checks beyond the tests. Each takes a `luve` you built, and explains itself with `--help`:

- After changing what `analyze` or `lint` report, compare with Luau's own tests:
  ```sh
  cd tools/gate && blood run -- check /absolute/path/to/luve
  ```
- After changing the parser, analysis or formatter, run generated programs:
  ```sh
  python3 tools/fuzz.py path/to/luve
  ```
- After changing a function that calls itself for what is nested, run every command on programs as deep as the
  parser accepts. Give it a development build as well, whose frames are larger:
  ```sh
  python3 tools/depth.py path/to/luve
  ```
- After changing how a `require` resolves or what the language server answers before files move, move files at
  random in the projects that `tools/corpora.py` builds:
  ```sh
  python3 tools/moves.py path/to/luve path/to/project
  python3 tools/border_moves.py path/to/luve path/to/project --rojo path/to/rojo --inside FOLDER FOLDER
  ```
- After changing what the language server remembers between requests, edit real projects and compare
  every answer with a new server and with `luve analyze`. `--latency` measures completion after a keystroke:
  ```sh
  python3 tools/oracle.py path/to/luve path/to/project --seeds 200
  ```
  `tools/check.sh --edit path/to/project` does this for a minute. Use a project that has several
  configurations and modules that require each other, as most of what it found needs them.
- To see which ordinary mistakes `analyze` misses, plant some in a real project and compare with
  `luau-analyze` and Luck. `--show all` prints those that only the others find:
  ```sh
  python3 tools/mistakes.py path/to/luve path/to/project --luck path/to/luck
  ```
- After changing what `analyze` reports, run programs that work and see what it calls wrong in them. `--mark` then shows
  in the diff which false reports are gone:
  ```sh
  python3 tools/false_errors.py path/to/luve
  ```
- After changing what `analyze` says of calls of Luau's library, call all of it with every kind of argument:
  ```sh
  python3 tools/builtin_calls.py path/to/luve
  ```
- To see what `analyze` cannot check because a type got lost on the way, count it. Above all, a member of an object that
  is known should have a type:
  ```sh
  python3 tools/unknowns.py path/to/luve path/to/project
  ```
- After changing how files are opened, written or named, run what differs on Windows. This builds `luve.exe` and runs it
  with Wine:
  ```sh
  tools/windows.py DIR prepare && tools/windows.py DIR build && python3 tools/windows_check.py DIR/luve
  ```
  Wine doesn't show what happens to access rights, files in use, junctions and shares. So before a release, do it on a
  Windows with Blood, Python and the C++ tools of Visual Studio:
  ```sh
  blood build luve.main --release -o luve.exe
  python tools/windows_check.py luve.exe --online
  ```
- After changing what `lint --fix` does, check that programs still do the same:
  ```sh
  python3 tools/fix_check.py path/to/luve path/to/project
  ```
- After a refactor or merge, also run `tools/check.sh --against OLD_LUVE --projects DIR` on the
  real projects that `tools/corpora.py` builds. Diagnostics and types have been lost with every test
  passing. Its step `answers` compares every type that the editor shows; `tools/answers.py --help` tells how
  to judge a difference, and how to accept changes that are wanted.

`src/roblox/api_data.blood` and `doc_data.blood` are generated by `tools/api`.
Do not edit them by hand: what Roblox's sources get wrong or leave out belongs in `tools/api/corrections.blood`.

`luve.schema.json` is what `luve schema` prints. The settings of users link to it, so renew it with every change of a
setting.

## Releasing

1. Take `-dev` off the version in `src/cli/help.blood` and `src/cli/package.blood`, in the last commit before the release.
   `luve init` then writes a link to a tag that is only there once the release is published.
2. When CI has passed on `main`, run `gh workflow run release.yml`. It builds and tests the files and drafts the release.
   Elsewhere, or with `-dev`, it only builds and tests.
3. Read the draft and publish it, which makes the tag.
4. Set the next version, with `-dev`.

## Code quality

- Introduce abstractions when they simplify existing code, not anticipated needs.
- Reuse existing functionality before writing your own.
- Remove dead code and obsolete implementations when replacing them.
- Avoid unnecessary allocations, copies, and repeated work.

## Comments

Almost no code needs a comment. Write it without one. Add one only if the next person
would break something without it:

- The code looks wrong, redundant or oddly ordered, but has to be that way. Say what breaks.
- It depends on a rule you can't see in the code, like something odd that Luau does.

Put it on the line it protects, in one or two lines.

Never say what the code does, what a name means or what changed. No section banners, no
commented-out code, and no `///` just because something is public. If code needs explaining,
rename it, split it or add an assertion.

Bad:  `/// Whether all that a block does is leave the function or the loop.` above `is_jump`
Good: `// tostring(nil) works, but tostring() fails.`

## Command line output

Every line goes through `src/cli/report/messages.blood`. `tools/check.sh` fails if other code prints.

- **Done:** what happened, how many, how long. Capital letter, no period: `Formatted 6 files in 5ms, 2 unchanged`.
- **Wrote one file:** its path and size on the line above: `dist/game.luau  84.2 kB`.
- **Problem:** `error:` or `warning:`, the place, what is wrong. Lowercase, no period: `error: nope doesn't exist`.
- **Fix:** a `help:` line, only if there is something to do: ``help: add `-o <folder>` ``.
- Commands, options and settings go in backticks. Say "folder", "link" and "can't".
- What a command was asked to print goes to standard output, everything else to standard error.

## Writing

A problem in someone's code is told in whole sentences: what is wrong, then what to do. Code goes in backticks, and a
name through `syntax.quoted_word`. `tools/messages.py` checks the rest: `` `x` never gets a value. If that's on purpose, set it to `nil`. ``

For help, settings, messages and docs:

- First ask who needs this. If nobody does, leave it out.
- Ask of every sentence: what would go wrong without it? If nothing, delete it.
- Always keep: what can lose data, what gives wrong results silently,
  and what a command skips when you'd expect it not to.
- Say what you cut, so someone can object.
- Say what it does for the user, then stop.
- Use words you'd say out loud.
- Show an example instead of explaining.
- Edge cases go in the docs, never in help or a setting's description.

Bad: How names that are no paths, as in require("Maid"), lead to modules.
Good: How to find modules required by name, like `require("Maid")`.

## Testing

- Test observable behavior, not implementation details.
- Every test must catch a plausible bug. Skip trivial assertions,
  redundant coverage, and tests written solely to increase coverage.
- For bug fixes and new behavior, demonstrate that the test fails without the change.
- Keep tests in sibling `*_tests.blood` files. Extend existing suites
  before creating new ones.
- Use the smallest input that demonstrates the behavior.
