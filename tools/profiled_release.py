#!/usr/bin/env python3
"""Makes the release build that is published, for 'tools/check.sh --profiled'.

It builds luve so that it counts what it runs, lets that run every command and the language server on Luau code
from tools/gate and tools/fuzz.py, and builds again with the counts. Then it checks that the result prints and
writes the same as a plain release build.

Exits with 1 if the two builds differ, and 2 if one of them could not be made.
"""
import argparse
import glob
import os
import platform
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import fuzz
import lsp

REPOSITORY = Path(__file__).resolve().parent.parent
BUILD = ['--release', '--lto', 'full']
PROGRAMS = 150
# Counting threads overwrite each other's counts, so a fixed number of them keeps profiles alike.
THREADS = {'BLOOD_THREADS': '4'}
TIME = re.compile(rb' in [0-9.]+m?s(?=,|$)', re.MULTILINE)

ROBLOX = '''--!strict
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local TweenService = game:GetService("TweenService")

export type Entry = { player: Player, joined: number, score: number? }

local Board = {}
Board.__index = Board

function Board.new(parent: Instance)
\tlocal frame = Instance.new("Frame")
\tframe.Size = UDim2.fromScale(1, 0.5)
\tframe.BackgroundColor3 = Color3.fromRGB(20, 20, 20)
\tframe.Parent = parent
\treturn setmetatable({ frame = frame, entries = {} :: { [Player]: Entry } }, Board)
end

function Board:add(player: Player)
\tself.entries[player] = { player = player, joined = os.clock() }
\tlocal character = player.Character or player.CharacterAdded:Wait()
\tlocal humanoid = character:FindFirstChildOfClass("Humanoid")
\tif humanoid then
\t\thumanoid.Died:Connect(function()
\t\t\tlocal goal = { BackgroundTransparency = 1, Position = UDim2.new(0, 10, 0, 10) }
\t\t\tTweenService:Create(self.frame, TweenInfo.new(0.5, Enum.EasingStyle.Quad), goal):Play()
\t\tend)
\tend
end

local remote = ReplicatedStorage:WaitForChild("Scored") :: RemoteEvent
local board = Board.new(script.Parent)
remote.OnServerEvent:Connect(function(player, amount)
\tlocal entry = board.entries[player]
\tif entry then entry.score = (entry.score or 0) + amount end
end)
for _, player in Players:GetPlayers() do board:add(player) end
Players.PlayerAdded:Connect(function(player) board:add(player) end)
return Board
'''


def stop(message):
    print(f'profiled_release.py: {message}', file=sys.stderr)
    sys.exit(2)


def make_project():
    """The files to learn from, by path: Luau's own tests, and generated modules that load each other."""
    files = {'roblox/luve.jsonc': '{ "environment": "roblox" }\n'}
    cases = (REPOSITORY / 'tools/gate/luau-tests.txt').read_text(encoding='utf8')
    for case in cases.split('@@ ')[1:]:
        path, text = case.split('\n', 1)
        files[f'cases/{path}'] = ''.join(line for line in text.splitlines(True) if not line.startswith('@'))
    loads, long = [], []
    for seed in range(PROGRAMS):
        statements = fuzz.make_modules(random.Random(seed))
        for name, text in fuzz.split_files(statements)[0].items():
            files[f'modules/p{seed}/{name}'] = text
            loads.append(f'local p{seed}{name[0]} = require("./p{seed}/{name[0]}")\nprint(p{seed}{name[0]})\n')
        long.append('do\n' + fuzz.one_file(statements)[0]['one.luau'] + 'end\n')
        files[f'roblox/r{seed}.luau'] = ROBLOX.replace('Board', f'Board{seed}')
    # A chunk can have 200 locals.
    files['modules/main.luau'] = ''.join(f'do {load}end\n' for load in loads)
    files['long.luau'] = ''.join(long)
    return files


def edit_files(luve, folder, project):
    """The answers of the language server to someone who opens files, reads, and types."""
    client = lsp.Client(luve, folder)
    answers = []

    def ask(method, file, line=None, column=0, **more):
        where = {} if line is None else {'position': {'line': line, 'character': column}}
        answers.append(client.request(f'textDocument/{method}', {'textDocument': {'uri': client.uri(file)}, **where, **more}))

    typed = [('roblox/r0.luau', 'game:GetService("Players").'), ('roblox/r1.luau', 'workspace:'), ('long.luau', 'string.')]
    typed += [(file, 'A.') for file in project if file.endswith('/B.luau')][::6]
    for file, start in typed:
        text = project[file]
        client.open(file)
        ask('diagnostic', file)
        ask('documentSymbol', file)
        names = [(number, match.start()) for number, line in enumerate(text.split('\n'))
                 for match in re.finditer(r'\b[A-Za-z_]\w*', line)]
        for line, column in names[::max(1, len(names) // 8)]:
            ask('hover', file, line, column)
            ask('references', file, line, column, context={'includeDeclaration': True})
        # Before a `return`, which has to come last.
        lines = text.rstrip('\n').split('\n')
        at = len(lines) - lines[-1].startswith('return')
        for end in range(len(start) - 1, len(start) + 1):
            client.open(file, '\n'.join([*lines[:at], start[:end], *lines[at:]]))
            ask('completion', file, at, end)
            ask('diagnostic', file)
    client.request('shutdown', None)
    client.notify('exit', None)
    if client.server.wait(60) != 0:
        raise OSError(f'the language server ended with status {client.server.returncode}')
    return repr(answers)


def use(luve, folder, project):
    """What `luve` prints and writes when each command runs on `project`, which is put in `folder` first."""
    shutil.rmtree(folder, ignore_errors=True)
    fuzz.write(folder, project)
    said = {}

    def run(*arguments, within='.'):
        done = subprocess.run([luve, *arguments], cwd=os.path.join(folder, within), capture_output=True)
        # 2 says that not every file could be done, which is so for the cases with a syntax error.
        if done.returncode not in ((0, 1, 2) if within == 'cases' else (0, 1)):
            raise OSError(f"'luve {' '.join(arguments)}' ended with status {done.returncode}: {done.stderr.decode(errors='replace')[-600:]}")
        said[f"{len(said) + 1}, luve {' '.join(arguments)} in {within}"] = done.returncode, done.stdout, TIME.sub(b'', done.stderr)

    for within in ('cases', 'modules', 'roblox'):
        run('lint', within=within)
        run('analyze', within=within)
        run('format', '--check', within=within)
    run('lint', '--output-format', 'json', within='modules')
    run('minify', 'long.luau', '-o', 'long.min.luau')
    run('bundle', 'main.luau', '-o', '../bundle.luau', within='modules')
    run('bundle', '--minify', 'main.luau', '-o', '../bundle.min.luau', within='modules')
    said['the language server'] = edit_files(luve, folder, project)
    run('lint', '--fix', within='modules')
    run('format', '--write', 'modules', 'roblox', 'long.luau')
    # Most code that is checked is formatted.
    for within in ('modules', 'roblox'):
        run('format', '--check', within=within)
    run('--version')
    for path in sorted(Path(folder).rglob('*.luau')):
        said[f'the file {path.relative_to(folder)}'] = path.read_bytes()
    return said


def find_profdata(raw, merged):
    """The `llvm-profdata` that reads what the Clang of Blood writes."""
    clangs = [os.environ.get('BLOOD_CC'), *sorted(
        (path for folder in os.environ['PATH'].split(':') for path in glob.glob(f'{folder}/clang-[0-9]*') if path.rsplit('-', 1)[1].isdigit()),
        key=lambda path: -int(path.rsplit('-', 1)[1])), 'clang']
    for clang in filter(None, clangs):
        try:
            tool = subprocess.run([clang, '-print-prog-name=llvm-profdata'], capture_output=True, text=True).stdout.strip()
            if subprocess.run([tool, 'merge', '-o', merged, raw], capture_output=True).returncode == 0:
                return tool
        except OSError:
            continue
    stop("found no llvm-profdata that reads the counts. It comes with LLVM, in the same version as the Clang that Blood uses"
         + ('.' if platform.system() == 'Darwin' else ": for clang-19, 'apt-get install llvm-19'."))


def check_tools(folder):
    """Makes and runs a program of one line first, as the real build needs minutes to find out what is missing."""
    fuzz.write(folder, {'package.blood': 'Package { name: "probe", entry: "probe.main" }\n', 'main.blood': 'namespace probe\n\npub fn main() {}\n'})
    built = subprocess.run(['blood', 'build', *BUILD, '--pgo', 'generate=counts', '-o', 'probe'], cwd=folder, capture_output=True, text=True,
                           env={**os.environ, 'BLOOD_DB': f'{folder}-store'})
    if built.returncode != 0:
        if 'clang_rt.profile' in built.stdout + built.stderr:
            stop('the profile library of Clang is missing. ' + (
                'It comes with Xcode and with its command line tools: xcode-select --install' if platform.system() == 'Darwin' else
                "On Debian and Ubuntu it is in libclang-rt-N-dev, where N is the version of Clang: 'apt-get install libclang-rt-19-dev'."))
        stop(f'Blood cannot build a program that counts what it runs:\n{built.stdout}{built.stderr}')
    subprocess.run([os.path.join(folder, 'probe')], cwd=folder, check=True)
    return find_profdata(os.path.join(folder, 'counts'), os.path.join(folder, 'merged'))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('output', help='where to put the program')
    parser.add_argument('--plain', metavar='BINARY', help='compare with this plain release build of the same source, instead of making one')
    options = parser.parse_args()
    output = os.path.abspath(options.output)
    with tempfile.TemporaryDirectory(prefix='luve-profile.') as made:
        # On macOS a link leads there, which luve does not follow.
        work = os.path.realpath(made)
        place = lambda name: os.path.join(work, name)

        def step(name, action, *arguments):
            began = time.monotonic()
            result = action(*arguments)
            print(f'{name}: {time.monotonic() - began:.0f} s', flush=True)
            return result

        def build(target, *more):
            if subprocess.run(['blood', 'build', 'luve.main', *BUILD, *more, '-o', target], cwd=REPOSITORY).returncode != 0:
                stop('the build failed')

        profdata = step('look for the tools', check_tools, place('probe'))
        plain = options.plain and os.path.abspath(options.plain)
        if not plain:
            plain = place('plain')
            step('plain build', build, plain)
        step('build that counts', build, place('counting'), '--pgo', f"generate={place('counts')}")
        project = make_project()
        os.environ.update(THREADS)
        step('run of everything', use, place('counting'), place('project'), project)
        for name in THREADS:
            del os.environ[name]
        subprocess.run([profdata, 'merge', '-o', place('profile'), place('counts')], check=True)
        step('build with the counts', build, output, '--pgo', f"use={place('profile')}")
        expected = step('run of the plain build', use, plain, place('project'), project)
        got = step('run of the new build', use, output, place('project'), project)
        differ = [name for name in expected | got if expected.get(name) != got.get(name)]
        if differ:
            print(f'{len(differ)} of {len(expected)} results differ from the plain build, such as of {differ[0]}')
            return 1
        print(f'{len(expected)} results are those of the plain build')
        return 0


if __name__ == '__main__':
    sys.exit(main())
