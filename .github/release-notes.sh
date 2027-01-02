#!/usr/bin/env bash
set -eu
repository=https://github.com/khanhphxm/luve
files=$repository/releases/download/v$1

if last=$(git describe --tags --abbrev=0 2>/dev/null); then
    for kind in 'feat:New' 'fix:Fixed' 'perf:Faster'; do
        changes=$(git log --reverse --format=%s "$last..HEAD" | sed -nE "s/^${kind%%:*}(\([^)]*\))?!?: /- /p")
        [ -z "$changes" ] || printf '## %s\n\n%s\n\n' "${kind#*:}" "$changes"
    done
else
    cat <<END
luve is a [Luau](https://luau.org) language server, linter, formatter and bundler in one program. This is its first release. Roblox and Rojo projects work without setup.

- **Check**: finds type errors and likely mistakes, in the terminal, in CI and in your editor
- **Edit**: completion, hover, go to definition, references and rename, in VS Code, Zed and other editors
- **Ship**: formats code, minifies it, and bundles a script with the modules it requires

Not there yet: luve misses [some type errors that Luau finds]($repository/blob/v$1/tools/gate/differences.txt), and type functions don't run.

END
fi

cat <<END
## Install

\`\`\`sh
rokit add khanhphxm/luve@$1
\`\`\`

Or with mise: \`mise use github:khanhphxm/luve@$1\`. Or see [all the ways]($repository/tree/v$1#install).

| | |
|---|---|
| macOS 15 or newer, Apple silicon | [luve-macos-aarch64.zip]($files/luve-macos-aarch64.zip) |
| Linux x86-64 | [luve-linux-x86_64.zip]($files/luve-linux-x86_64.zip) |
| Linux arm64 | [luve-linux-aarch64.zip]($files/luve-linux-aarch64.zip) |
| Windows 10 or 11, x86-64 | [luve-windows-x86_64.zip]($files/luve-windows-x86_64.zip) |

Linux needs glibc 2.34, which Ubuntu 22.04, Debian 12 and Fedora 35 have. Alpine and Intel Macs don't work. To check that a file was built here: \`gh attestation verify luve-linux-x86_64.zip --repo khanhphxm/luve\`
END
