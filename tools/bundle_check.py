#!/usr/bin/env python3
"""Compares what bundles do with what their files do, run by the official luau.

usage: bundle_check.py LUVE LUAU [--cases] [--graphs N] [--seed N] [--lune LUNE] [--lute LUTE]
                       [--conformance DIR] [--corpus DIR]... [--jobs N]

Each entry runs on its own and as a bundle made with every combination of options. The output, the exit status and
the error must be the same, apart from addresses, and from names and lines of chunks. What runs for too long is
stopped, and counted as 'same-so-far' if both wrote the same until then. The entries are:

  --cases         Small programs written by hand, one for each rule that a bundle could break
  --graphs N      N random sets of modules that require each other, also in cycles, late, and under pcall
  --lune LUNE     Programs for Lune, and N random sets for it, run by this program instead of luau
  --lute LUTE     Programs and N random sets for Lute. With --lune also programs for Lute, Lune and luau at once, run by all three
  --conformance   The files of Luau's tests/conformance, each cut into modules at its top-level statements
  --corpus        Every file below DIR with a 'require'. What only runs in Roblox must still compile

With --corpus it also counts why entries are refused. The exit status is 1 if anything differs
or if a case or a graph is refused.
"""
import argparse
import collections
import concurrent.futures
import difflib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

MODES = [(), ('--minify', '--keep-names', '--keep-types'), ('--minify', '--keep-types'), ('--minify',)]
ADDRESS = re.compile(r'0x[0-9a-f]{6,}')
CHUNK = re.compile(r'(?:\[string "[^"]*"\]|[\w./@-]*\.(?:luau|lua)):\d+')
# Lune calls a module by its absolute path without the suffix.
LUNE_CHUNK = re.compile(r'(?:/[\w.@-]+)+:\d+')
# What Lune adds to an error: the calls that led to it, which have the functions of the loader.
LUNE_STACK = re.compile(r'(?ms)^\[Stack Begin\]\n.*?^\[Stack End\]\n|^stack traceback:\n(?:\t[^\n]*\n)*')
# What Lute adds to the text of an error: a line for each call, where a bundle has other functions.
LUTE_CALLS = re.compile(r'(?m)^(?:\[C\]|[\w./-]+\.luau:\d+)(?: function [\w.:]+)?\n')
# Lute names the module as the 'require' does, which the bundle no longer knows.
LUTE_MODULE = re.compile(r'(?<=module )\S+ (?=must return a single value, if)')
# Lune gives this to all but one of the threads that wait for a module. In a bundle all get the module.
INTERRUPTED = 'require process was interrupted'
# Luau cuts an error of a module off here.
MAX_ERROR = 511
# A program that goes on for longer is compared as far as it got.
SECONDS = 10
# How often the files are read at other speeds before a difference is one.
READINGS = 60
# No cycle reaches the limit of C calls before this many lines: each level prints one, and takes two calls at most.
LINES_BEFORE_LIMIT = 80


# How luau ends what needs the globals or the instances of Roblox, or an alias that only Lute has. A bundle finds
# the modules of such a file, and so gets further.
ELSEWHERE = re.compile(r'attempt to (?:index nil|call a nil value)|error requiring module')


def run(command, cwd, seconds=SECONDS):
    """The exit status and both outputs. A command that takes too long has the status 'late', and what it wrote."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as error:
        try:
            status = subprocess.run(command, cwd=cwd, stdout=out, stderr=error, timeout=seconds, stdin=subprocess.DEVNULL).returncode
        except subprocess.TimeoutExpired:
            status = 'late'
        texts = []
        for file in (out, error):
            file.seek(0)
            texts.append(file.read(1 << 24).decode(errors='surrogateescape'))
    return status, *texts


def shown(text):
    """The text without what a bundle cannot keep: addresses, and names and lines of chunks. The table that stands for
    a module which exports values and is not done yet is frozen in Luau, and only locked in a bundle."""
    text = text.replace("'freeze' (table has a protected metatable)", "'freeze' (table is already frozen)")
    return LUNE_CHUNK.sub('CHUNK', CHUNK.sub('CHUNK', ADDRESS.sub('ADDRESS', text)))


def lines_of(result):
    """The lines of both outputs. A stack trace has the functions of the loader, so only what is before it counts."""
    _, out, error = result
    return [LUTE_MODULE.sub('', LUTE_CALLS.sub('', LUNE_STACK.sub('', text))).split('\n') for text in (out, error.split('\nstacktrace:')[0])]


def same_line(alone, bundled):
    """Where a long error is cut off depends on the names of the chunks in it."""
    a, b = shown(alone), shown(bundled)
    if a == b:
        return True
    marker = 'error while running module: '
    if marker not in alone or marker not in bundled or max(len(alone), len(bundled)) < MAX_ERROR:
        return False
    # The last name can be cut in two.
    shorter, longer = sorted((a, b), key=len)
    start = shorter.rfind(marker)
    return shorter.count(marker) > 4 and longer.startswith(shorter[:start])


def equal(alone, bundled, is_cyclic=False):
    """A cycle that is followed at once goes on until Luau has no room for another C call. In a bundle that is one
    call sooner, since pcall then calls a Luau function. What comes long before must still be the same. Of programs
    that were stopped, what both wrote must be, and neither may end before the other got as far.
    `is_cyclic` is for programs that can catch that error and say nothing of it."""
    at_limit = any('C stack overflow' in text or text.count('error while running module:') > 4 for text in (*alone[1:], *bundled[1:]))
    at_limit = at_limit or is_cyclic
    if 'late' not in (alone[0], bundled[0]) and alone[0] != bundled[0]:
        return False
    # Which thread meets the limit decides whether Lute reports it.
    for ours, theirs in list(zip(lines_of(alone), lines_of(bundled)))[:1 if at_limit else 2]:
        count = max(len(ours), len(theirs))
        # The last line of a program that was stopped can be half a line.
        if alone[0] == 'late':
            count = min(count, len(ours) - 1)
        if bundled[0] == 'late':
            count = min(count, len(theirs) - 1)
        if at_limit:
            count = min(count, LINES_BEFORE_LIMIT)
        if len(ours) < count or len(theirs) < count or not all(map(same_line, ours[:count], theirs[:count])):
            return False
    return True


def compare(luve, runtime, directory, entry, options=(), modes=MODES, in_corpus=False, seconds=SECONDS, is_cyclic=False, can_wait=False):
    """'same', 'same-so-far' if it was stopped, 'refused: REASON' or 'DIFFERENT ...', and where modules can wait also
    'interrupted' by the error of Lune for threads that do, or 'timing' if the files print the same as the bundle in
    some of their runs. The bundle is written beside the entry. `runtime` is the command that runs a file."""
    alone = run([*runtime, entry], directory, seconds)
    stopped = alone[0] == 'late'
    stem = os.path.join(os.path.dirname(entry), f'.bundle-{os.getpid()}-{random.randrange(1 << 40):x}.luau')
    try:
        for mode in modes:
            made = run([luve, 'bundle', *mode, *options, entry, '-o', stem], directory)
            if made[0] != 0:
                return 'refused: ' + made[2]
            bundled = run([*runtime, stem], directory, seconds)
            stopped = stopped or bundled[0] == 'late'
            if not equal(alone, bundled, is_cyclic):
                if in_corpus and ELSEWHERE.search(alone[2]) and (bundled[0] == 0 or ELSEWHERE.search(bundled[2])):
                    return 'for another runtime'
                if INTERRUPTED in alone[1] + alone[2]:
                    return 'interrupted'
                if can_wait and can_print(bundled, stem, runtime, directory, entry, seconds, is_cyclic):
                    return 'timing'
                return difference(mode, alone, bundled)
    finally:
        if os.path.exists(os.path.join(directory, stem)):
            os.remove(os.path.join(directory, stem))
    if stopped and not any(len(lines) > 1 for lines in lines_of(alone)):
        return 'late'
    return 'same-so-far' if stopped else 'same'


def can_print(bundled, bundle, runtime, directory, entry, seconds, is_cyclic):
    """Whether the files do what the bundle did if reading them takes other times. Lune reads modules side by side, and
    goes on with what is read first, and timers can end in the same moment. A comment at the end makes that take longer and changes nothing else."""
    runs, bundles = [], [bundled]
    modules = [os.path.join(root, name) for root, _, names in os.walk(directory) for name in names
               if name.endswith('.luau') and not name.startswith('.bundle-') and os.path.join(root, name) != os.path.join(directory, entry)]
    for attempt in range(READINGS):
        with tempfile.TemporaryDirectory() as copy:
            shutil.copytree(directory, copy, dirs_exist_ok=True)
            # The first runs are as they are.
            for path in modules if attempt > 4 else []:
                with open(os.path.join(copy, os.path.relpath(path, directory)), 'a') as file:
                    file.write('\n--' + ' ' * random.choice([0, 0, 0, 200_000, 1_000_000, 4_000_000]))
            runs.append(run([*runtime, entry], copy, seconds))
            if equal(runs[-1], bundled, is_cyclic):
                return True
        if runs[-1][0] == bundled[0] == 'late' and attempt > 4:
            # Neither ends, and runs of the files soon differ among themselves. Until then the bundle must do the same.
            bundles.append(run([*runtime, bundle], directory, seconds))
            lines, made = ([[shown(line) for line in lines_of(result)[0]] for result in results] for results in (runs, bundles))
            agreed = next((i for i, alike in enumerate(zip(*lines)) if len(set(alike)) > 1), 0)
            if agreed > 0 and any(line[:agreed] == lines[0][:agreed] for line in made):
                return True
    return False


def difference(mode, alone, bundled):
    texts = [[str(result[0])] + [shown(line) for lines in lines_of(result) for line in lines[:5000]] for result in (alone, bundled)]
    lines = list(difflib.unified_diff(*texts, 'alone', 'bundled', lineterm='', n=1))
    return f'DIFFERENT {" ".join(mode)}\n' + '\n'.join(ascii(line[:300])[1:-1] for line in lines[:14])


def write(directory, files):
    for name, text in files.items():
        path = os.path.join(directory, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as file:
            file.write(text)


# Programs by the rule that they test. The entry is main.luau unless the name says otherwise.
CASES = {
    'effects happen once, where the require is': {
        'main.luau': 'print(1) local a = require("./a") print(2) local b = require("./b") print(a == require("./a"), a, b.a == a)',
        'a.luau': 'print("a") return "A"', 'b.luau': 'print("b") return { a = require("./a") }'},
    'false is kept and nil is not': {
        'main.luau': 'for _ = 1, 3 do print(require("./f"), require("./n")) end',
        'f.luau': 'print("f") return false', 'n.luau': 'print("n") return nil'},
    'what modules may return': {
        'main.luau': 'for _, load in { function() return require("./a") end, function() return require("./b") end, function() return require("./c") end, '
                     'function() return require("./d") end, function() return require("./e") end, function() return require("./f") end } do print(pcall(load)) end',
        'a.luau': '', 'b.luau': 'return', 'c.luau': 'return 1, 2', 'd.luau': 'error({})', 'e.luau': 'error("text", 0)', 'f.luau': 'coroutine.yield(1) return 1'},
    'an error ends the program': {'main.luau': 'print(1)\nrequire("./a")\nprint(2)', 'a.luau': 'local function f()\n error("deep")\nend\nf()'},
    'an error with a number': {'main.luau': 'print(pcall(require, "./a"))', 'a.luau': 'error(12)'},
    'a module that failed runs again': {'main.luau': 'for _ = 1, 3 do print(pcall(require, "./a")) end', 'a.luau': 'print("run") error("x")'},
    'pcall and xpcall': {
        'main.luau': 'print(pcall(require, "./a")) print(xpcall(require, function(e) return "handled " .. e end, "./b")) print(pcall(require, "./b"))',
        'a.luau': 'return 7', 'b.luau': 'error("b")'},
    'another name for require': {
        'main.luau': 'local load = require local again: any = require print(load("./a"), load "./a", (require :: any)("./a"), again("./a"))', 'a.luau': 'return 7'},
    'a function that is given require': {
        'main.luau': 'local function f(req, x) return req("./a"), x, pcall(req, "./d/b") end local g = function(x, req: any) return req "./a" end '
                     'print(f(require, 1)) print(f(require, 2)) print(g(1, require), (function(req) return req("./a") end)(require))',
        'a.luau': 'print("a") return 7', 'd/b.luau': 'return (function(load) return load("../a") end)(require) + 1'},
    'a path in a local': {'main.luau': 'local path = "./a" local same = path print(require(same), same)', 'a.luau': 'return 7'},
    'more arguments than require takes': {'main.luau': 'print(require("./a", print("argument")))', 'a.luau': 'return select("#", ...)'},
    'a require that is never reached': {'main.luau': 'if _G.x then require("./a") end print("end")', 'a.luau': 'print("ran") error("ran")'},
    'directories, init files and @self': {
        'main.luau': 'print(require("./d"), require("./d/part"))', 'd/init.luau': 'return { require("@self/part"), require("./e") }',
        'd/part.luau': 'print("part") return require("./other")', 'd/other.luau': 'return 1', 'e.luau': 'return 2'},
    'aliases': {
        '.luaurc': '{"aliases":{"lib":"./packages/lib"}}', 'main.luau': 'print(require("@lib/a"), require("@LIB/a"))',
        'packages/lib/a.luau': 'print("once") return require("./b")', 'packages/lib/b.luau': 'return 3'},
    'one name in several directories': {
        'main.luau': 'print(require("./x/m"), require("./y/m"), require("./m"))', 'm.luau': 'return "m"', 'x/m.luau': 'return "x"', 'y/m.luau': 'return "y"'},
    'an alias that several configurations give': {
        '.luaurc': '{"aliases":{"lib":"./one","only":"./only"}}', 'sub/.luaurc': '{"aliases":{"lib":"./two","deep":"@only/more"}}', 'one/.luaurc': '{"aliases":{"lib":"./three"}}',
        'main.luau': 'print(require("@lib/a"), require("./sub/m"), require("./p"))', 'one/a.luau': 'return "one" .. require("@lib/a")', 'one/three/a.luau': 'return "three"',
        'sub/two/a.luau': 'return "two"', 'sub/m.luau': 'return require("@lib/a") .. require("@only/a") .. require("@deep/a") .. require("./in/n")', 'sub/in/n.luau': 'return require("@lib/a")',
        'only/a.luau': 'return "only" .. require("@lib/a")', 'only/more/a.luau': 'return "more"', 'p/.luaurc': '{"aliases":{"lib":"./gone"}}', 'p/init.luau': 'return require("@lib/a")'},
    '@self in paths': {
        '.luaurc': '{"aliases":{"self":"./gone"}}', 'main.luau': 'print(require("./p"))', 'p/init.luau': 'return require("@self/a") .. require("@self/../q") .. require("@SELF/./q")',
        'p/a.luau': 'return "a"', 'p/q.luau': 'return "in"', 'q.luau': 'return "out"'},
    'a file that the Rojo project leaves out': {
        'default.project.json': '{"name":"lib","tree":{"$path":"src"}}', 'main.luau': 'print(require("./src/a"))', 'src/a.luau': 'return require("../test/mock") .. require("./b")',
        'src/b.luau': 'return "b"', 'test/mock.luau': 'return "mock"'},
    'directives': {
        'main.luau': '--!strict\n--!native\n--!optimize 0\nlocal x: number = "a" print(x, require("./a"), require("./b"))', 'a.luau': '--!native\n--!optimize 2\nreturn math.sin(1) / 3',
        'b.luau': '-- b\n--!nonstrict\nreturn 0.1 + 0.2'},
    'almost all registers': {
        'main.luau': ''.join(f'local n{i} = #_VERSION ' for i in range(100)) + 'print(require("./a"), select("#", ' + ', '.join(f'n{i % 100}' for i in range(148)) + '))', 'a.luau': 'return 1'},
    '199 upvalues': {
        'main.luau': ''.join(f'local a{i} = #_VERSION ' for i in range(99)) + 'local function f() ' + ''.join(f'local b{i} = #_VERSION ' for i in range(100)) +
                     'return function() return require("./a") + ' + ' + '.join([f'a{i}' for i in range(99)] + [f'b{i}' for i in range(100)]) + ' end end print(f()())', 'a.luau': 'return 1'},
    'names of the bundle': {
        'main.luau': 'local __bundle_require, modules, loaded = 1, 2, 3 print(require("./a"), __bundle_require, modules, loaded, __bundle_exports)',
        'a.luau': 'return tostring(__bundle_outside) .. tostring(loaded) .. tostring(create)'},
    'a line for the shell': {'main.luau': '#!/usr/bin/env luau\nprint(require("./a"))', 'a.luau': '#!/usr/bin/env luau\nreturn 1'},
    'a line for the shell alone': {'main.luau': '#!/usr/bin/env luau\nprint(1)'},
    'a line comment at the end': {'main.luau': 'print(require("./a")) -- end', 'a.luau': 'return 1 -- end'},
    'an entry that starts with a parenthesis': {'main.luau': '(require("./a"))()', 'a.luau': 'return function() print("called") end'},
    'an entry that returns': {'main.luau': 'print(require("./a")) return 1, 2', 'a.luau': 'return 1'},
    'a cycle that is followed late': {
        'main.luau': 'local a = require("./a") print(a.f(), a.n)', 'a.luau': 'print("a") local b = require("./b") return { f = function() return b.g() end, n = 1 }',
        'b.luau': 'print("b") return { g = function() return require("./a").n end }'},
    'a cycle that is followed at once': {
        'main.luau': 'print(select(2, pcall(require, "./a"))) print(require("./a"))', 'a.luau': 'print("a") return require("./b")', 'b.luau': 'print("b") return require("./a")'},
    'a module that needs itself': {'main.luau': 'require("./a")', 'a.luau': 'print("a") return require("./a")'},
    'a cycle that ends on its own': {
        'main.luau': 'print(require("./a"))',
        'a.luau': 'shared = nil local depth = #debug.traceback() return if depth > 2000 then 1 else 2'},
    'a cycle with the entry': {
        'main.luau': 'print("main") local a = require("./a") a()', 'a.luau': 'local n = 0 return function() n += 1 if n < 2 then print(pcall(require, "./main")) end end'},
    'a library that its modules require': {
        'run.luau': 'local lib = require("./main") print(lib.part().root() == lib)', 'main.luau': 'print("lib") return { part = function() return require("./a") end }',
        'a.luau': 'return { root = function() return require("./main") end }'},
    'exported values': {
        'main.luau': 'local a = require("./a") print(a.v, a.w(), table.isfrozen(a), getmetatable(a)) print(pcall(a.set, 5)) print(a.v, a.w()) for k, v in a do print(k, type(v)) end '
                     'print(pcall(function() (a :: any).z = 1 end))',
        'a.luau': 'export local v = 1\nexport const c, d = 2, 3\nexport function w() return v + c end\nexport function set(x) v = x end\nv += 1\nlocal v = 9\nexport type T = number\nexport local unset'},
    'a module that only exports types': {'main.luau': 'local a = require("./a") print(type(a), next(a), table.isfrozen(a))', 'a.luau': 'print("a") export type T = number'},
    'a module with types that returns from a block': {'main.luau': 'print(pcall(require, "./a"))', 'a.luau': 'export type T = number if _G.x then return 1 end'},
    'a cycle of exported values': {
        'main.luau': 'local a = require("./a") print(a.v, a.h()) print(require("./b").a == a, table.isfrozen(a), getmetatable(a)) for k in a do print(k) end',
        'a.luau': 'export local v = 1 local b = require("./b") export function w() return v end export function h() return b.look() end v += 1',
        'b.luau': 'local a = require("./a") print(getmetatable(a), type(a), next(a)) print(pcall(function() return a.v end)) print(pcall(function() a.v = 2 end)) print(pcall(function() return a[1] end)) '
                  'print(pcall(function() return a[{}] end)) return { look = function() return a.v, a.w() end, a = a }'},
    'an exporting module that fails': {
        'main.luau': 'print(pcall(require, "./a")) local a = require("./a") print(type(a), pcall(function() return a.v end))', 'a.luau': 'export local v = 1 error("no")'},
    'each module has its own globals': {
        'main.luau': 'count = 1 print(require("./a"), count, require("./b"), count) print(pcall(require, "./c"))', 'a.luau': 'local before = count count = 5 return tostring(before) .. count',
        'b.luau': 'return tostring(count)', 'c.luau': 'print = nil count = tostring(print) return count'},
    'functions as globals': {
        'main.luau': 'function helper() return "main" end print(require("./a")(), helper())', 'a.luau': 'function helper() return "a" end return function() return helper() end'},
    'a module that failed starts with new globals': {
        'main.luau': 'seen = "main" print(pcall(require, "./a")) print(pcall(require, "./a"))', 'a.luau': 'local before = seen seen = "a" error(tostring(before))'},
    'getfenv and setfenv': {
        'main.luau': 'value = 1 print(getfenv().value, getfenv(0).value, rawget(getfenv(), "value")) print(require("./a")) print(getfenv(require("./b")).value, value)',
        'a.luau': 'value = 2 local f = setfenv(function() return value end, { value = 3 }) return tostring(getfenv(0).value) .. f() .. value .. tostring(getfenv(1) == getfenv(0))',
        'b.luau': 'value = 4 return function() return value end'},
    'loadstring': {
        'main.luau': 'value = 1 print(loadstring("return value")(), require("./a"))', 'a.luau': 'return tostring(loadstring("return value")())'},
    'loadstring that sets globals': {
        'main.luau': 'print(require("./a"), require("./b"), x)', 'a.luau': 'loadstring("x = 1; print = nil")() return x', 'b.luau': 'return tostring(x) .. tostring(print ~= nil)'},
    'modules that cannot fail': {
        'main.luau': 'local first = require("./a").b local count = 0\nprint(first.name, require("./c")) for _ = 1, 2 do count += require("./number") end print(count, require("./number"))\nprint(require("./types"), table.isfrozen(require("./types")), require("./last")()) error("here")',
        'a.luau': 'print("a") local b = require("./b") b.inner = {} function b.inner.f() return 1 end local t = setmetatable({ b = b }, { __call = print }) return t',
        'b.luau': 'print("b", 1, nil) local m = { name = "b" .. 1 } m["x"] = not m.name return m',
        'c.luau': 'local first = { 1, [2] = 2, x = { y = {} } } first.x.y.z = -1 return first.x.y.z', 'number.luau': 'print("number") return 2', 'types.luau': 'print("types") export type T = number',
        'last.luau': 'local function f() return count, first end return f'},
    'modules that look like they cannot fail': {
        'main.luau': 'for _, name in { "e" } do ' + ' '.join(f'print(pcall(function() return require("./{n}") end)) print(pcall(function() return require("./{n}") end))' for n in 'abcdefghijk') + ' end',
        'a.luau': 'local t = table.freeze({}) t.x = 1 return t', 'b.luau': 'local t = {} t.x.y = 1 return t', 'c.luau': 'local t = { x = 1 } local u = t u.x = nil return -t.x',
        'd.luau': 'local t = setmetatable({}, { __index = function() error("index") end }) local x = t.x return 1', 'e.luau': 'local x return x', 'f.luau': 'local t = { f = nil } return t.f',
        'g.luau': 'return 1, 2', 'h.luau': 'return nil', 'i.luau': 'local t = {} t[0 / 0] = 1 return t', 'j.luau': 'local t = setmetatable({}, { __newindex = error }) t.x = 1 return t', 'k.luau': 'return table.freeze(table.freeze({}))'},
    'modules with loops that cannot fail': {
        'main.luau': 'local crc = require("./crc") print(crc[255], table.isfrozen(crc), require("./sum").n, require("./sum").last[3], require("./crc") == crc)',
        'crc.luau': 'local t = table.create(256) :: { number }\nfor i = 0, 255 do\n local c = i\n for _ = 1, 8 do if bit32.band(c, 1) == 1 then c = bit32.bxor(bit32.rshift(c, 1), 0xEDB88320) else c = bit32.rshift(c, 1) end end\n t[i] = c\nend\ntable.freeze(t) return t',
        'sum.luau': 'local m = { n = 0, last = {} } local n = 0 for i = 10, 1, -3 do n += i n = n + i do local row = {} row[i] = n m.last[i] = row end end m.n = n m.last = {} m.last[3] = "x" return m'},
    'modules with loops that look like they cannot fail': {
        'main.luau': ' '.join(f'for _ = 1, 2 do print(pcall(function() return require("./{n}") end)) end' for n in 'abcdefghijkl'),
        'a.luau': 'local t = { x = {} } for i = 1, 2 do t.x.y = i t.x = nil end return t', 'b.luau': 'local t = {} for i = 1, 2 do t.x = i table.freeze(t) end return t',
        'c.luau': 'local n = 1 for i = 1, 2 do n = n / 0 - n / 0 end local t = {} t[n] = 1 return t', 'd.luau': 'for i = 1, "x" do end return 1',
        'e.luau': 'local t = {} for i = 1, 2 do t.x = i setmetatable(t, { __newindex = function() error("set") end }) t[i] = 1 end return t', 'f.luau': 'local n = 1 for i = 1, 2 do n = "a" .. i end return -n',
        'g.luau': 'for i = 1, 1 do return 1 end', 'h.luau': 'return table.create(-1)', 'i.luau': 'local t = {} if #t == 0 then t.x = {} end t.x.y.z = 1 return t', 'j.luau': 'return { bit32.band({}, 1) }',
        'k.luau': 'local t = { x = {} } for i = 1, 1 do t = { x = 1 } end t.x.y = 1 return t', 'l.luau': 'local t for i = 1, 2 do local u = { n = i } if i == 2 then t.n = 1 end t = u end return t'},
    'many modules of which some are required often': {
        'main.luau': ' '.join(f'print(require("./m{i}"))' for i in range(120)), **{f'm{i}.luau': f'print({i}) return {{ {i}, require("./last") }}' for i in range(119)}, 'm119.luau': 'return require("./last")', 'last.luau': 'print("last") return f and 1 or "last"'},
    'modules that can only run where they are': {
        'main.luau': 'local seen = "main" local function f() return require("./a") end print(f() == f()) local t repeat local n = require("./b") print(n == t) t = n until t print(require("./c")())\nlocal x = print\nrequire("./d").f()\nprint(require("./e").name)',
        'a.luau': 'return {}', 'b.luau': 'return {}', 'c.luau': 'return function() return seen end', 'd.luau': 'return { f = function() print("f") end }', 'e.luau': 'return { name = require("./g") }', 'g.luau': 'return "g"'},
    '200 locals in a module': {'main.luau': 'print(require("./a"))', 'a.luau': ''.join(f'local n{i} = {i} ' for i in range(199)) + 'return require("./b") + n198', 'b.luau': 'return 1'},
    '260 modules in a row': {'main.luau': 'print(pcall(require, "./m0"))', **{f'm{i}.luau': f'return require("./m{i + 1}") + 1' for i in range(260)}, 'm260.luau': 'return 0'},
    '150 modules in a row': {'main.luau': 'print(require("./m0"))', **{f'm{i}.luau': f'return require("./m{i + 1}") + 1' for i in range(150)}, 'm150.luau': 'return 0'},
    '300 modules beside each other': {
        'main.luau': 'local sum = 0 ' + ' '.join(f'sum += require("./m{i}")' for i in range(300)) + ' print(sum)', **{f'm{i}.luau': f'return {i}' for i in range(300)}},
}


def check_case(luve, luau, name):
    with tempfile.TemporaryDirectory() as directory:
        files = CASES[name]
        write(directory, files)
        if 'run.luau' not in files:
            return compare(luve, [luau], directory, 'main.luau')
        # The bundle is a library, so it takes the place of the entry for the program that uses it.
        alone = run([luau, 'run.luau'], directory)
        text = open(os.path.join(directory, 'main.luau')).read()
        for mode in MODES:
            write(directory, {'main.luau': text})
            made = run([luve, 'bundle', *mode, 'main.luau', '-o', 'out.luau'], directory)
            if made[0] != 0:
                return 'refused: ' + made[2]
            os.replace(os.path.join(directory, 'out.luau'), os.path.join(directory, 'main.luau'))
            bundled = run([luau, 'run.luau'], directory)
            if not equal(alone, bundled):
                return difference(mode, alone, bundled)
        return 'same'


# A little of Roblox's scheduler, around the bundle, since there is no official program to compare with there.
SCHEDULER = """
local ready = {}
local function resume(thread, ...)
	local ok, reason = coroutine.resume(thread, ...)
	if not ok then print("uncaught", (string.gsub(tostring(reason), "\\n.*", ""))) end
end
task = {
	spawn = function(f, ...) resume(if type(f) == "thread" then f else coroutine.create(f), ...) end,
	defer = function(thread) table.insert(ready, thread) end,
	wait = function() table.insert(ready, coroutine.running()) coroutine.yield() end,
}
task.spawn(function()
BUNDLE
end)
while #ready > 0 do resume(table.remove(ready, 1)) end
"""

ROBLOX_CASES = {
    'a module that waits': (
        {'main.luau': 'print(1) print(require("./a")) print(2)', 'a.luau': 'print("a") task.wait() return "waited"'}, '1\na\nwaited\n2\n'),
    'threads that need a module that waits': (
        {'main.luau': 'for i = 1, 3 do task.spawn(function() print(i, require("./a").v) end) end print("main")', 'a.luau': 'print("a") task.wait() return { v = "waited" }'},
        'a\nmain\n1\twaited\n2\twaited\n3\twaited\n'),
    'a module that fails runs once': (
        {'main.luau': 'for _ = 1, 2 do print(pcall(require, "./a")) end', 'a.luau': 'print("a") task.wait() error("no")'},
        'a\nuncaught\tCHUNK: no\nfalse\tRequested module experienced an error while loading\nfalse\tRequested module experienced an error while loading\n'),
    'a program that is also for Lune': (
        {'main.luau': 'local wait = (if task then task else require("@lune/task")).wait print(pcall(require, "./a")) print(pcall(require, "./two"))', 'a.luau': 'task.wait() return 1', 'two.luau': 'return 1, 2'},
        'true\t1\nfalse\tModule code did not return exactly one value\n'),
    'a module that needs itself': (
        {'main.luau': 'print(pcall(require, "./a"))', 'a.luau': 'local _ = task print(pcall(require, "./a")) return 1'},
        'false\tRequested module was required recursively\ntrue\t1\n'),
    'what modules may return': (
        {'main.luau': 'local _ = task print(pcall(require, "./none")) print(pcall(require, "./two")) print(pcall(require, "./nil"))', 'none.luau': '', 'two.luau': 'return 1, 2', 'nil.luau': 'return nil'},
        'false\tModule code did not return exactly one value\nfalse\tModule code did not return exactly one value\ntrue\tnil\n'),
    'globals and exports': (
        {'main.luau': 'local _ = task count = 1 local a = require("./a") print(count, a.count, table.isfrozen(a))', 'a.luau': 'count = (count or 0) + 5 export local count = count'},
        '1\t5\ttrue\n'),
}


def check_roblox_case(luve, luau, name):
    files, wanted = ROBLOX_CASES[name]
    with tempfile.TemporaryDirectory() as directory:
        write(directory, files)
        for mode in MODES:
            made = run([luve, 'bundle', *mode, 'main.luau', '-o', 'out.luau'], directory)
            if made[0] != 0:
                return 'refused: ' + made[2]
            with open(os.path.join(directory, 'out.luau')) as file:
                write(directory, {'run.luau': SCHEDULER.replace('BUNDLE', file.read())})
            got = run([luau, 'run.luau'], directory)
            if (got[0], shown(got[1]), got[2]) != (0, wanted, ''):
                return difference(mode, (0, wanted, ''), got)
    return 'same'


LUNE_MODULES = {
    'fails.luau': 'print("fails") error("no")', 'throws.luau': 'print("throws") error({})', 'outer.luau': 'print("outer") require("./fails")',
    'nothing.luau': 'print("nothing")', 'nil.luau': 'print("nil") return nil', 'two.luau': 'print("two") return 1, 2', 'false.luau': 'print("false") return false',
    'slow.luau': 'local task = require("@lune/task") print("slow") task.wait(0.05) return "value"',
    'slowfails.luau': 'local task = require("@lune/task") print("slowfails") task.wait(0.1) error("late")',
    'itself.luau': 'print("itself") print(pcall(require, "./itself")) return 1', 'one.luau': 'print("one") print(pcall(require, "./other")) return 1',
    'other.luau': 'print("other") print(pcall(require, "./one")) return 1', 'yields.luau': 'print("yields") coroutine.yield() return 1',
    'defers.luau': 'local task = require("@lune/task") task.defer(function() print("second") end) return 1',
    **{f'm{i}.luau': f'return require("./m{i + 1}") + 1' for i in range(300)}, 'm300.luau': 'return 0',
    'needs.luau': 'print("needs") print((pcall(require, "./nothing"))) return 1', 'needs_too.luau': 'print("needs too") require("./nothing") print("has it") return 1',
    'goes_on.luau': 'local _ = require("./starts") print("goes on") return 1',
    'starts.luau': 'local task = require("@lune/task") print("starts") task.spawn(function() print("inner", pcall(require, "./starts")) end) return 1',
    'sets.luau': 'print(shared_name) shared_name = "module" print(getfenv().shared_name) return function() return shared_name end',
}
LUNE_HEAD = ('local task = require("@lune/task") local function show(name, ok, v) print(name, ok, typeof(v), (string.split(tostring(v), "\\n")[1])) end '
             'task.defer(function() print("deferred") end)\n')

# What only differs in Lune, where a module runs in a thread of its own. The entry starts with LUNE_HEAD.
LUNE_CASES = {
    'a module that failed runs again': 'for _ = 1, 2 do show("fails", pcall(require, "./fails")) show("throws", pcall(require, "./throws")) show("outer", pcall(require, "./outer")) end',
    'an error ends the program': 'print(1) require("./fails") print(2)',
    'xpcall': 'show("handled", xpcall(require, function(e) return e end, "./fails"))',
    'what modules may return': 'for _ = 1, 2 do show("nothing", pcall(require, "./nothing")) show("nil", pcall(require, "./nil")) show("two", pcall(require, "./two")) show("false", pcall(require, "./false")) end',
    'a module that waits': 'show("slow", pcall(require, "./slow")) show("slow", pcall(require, "./slow")) for _ = 1, 2 do show("slowfails", pcall(require, "./slowfails")) end',
    'threads that need the same module': 'for i = 1, 2 do task.spawn(function() show(i, pcall(require, "./slow")) end) task.spawn(function() show(i, pcall(require, "./slowfails")) end) end print("spawned") task.wait(0.3) show("slow", pcall(require, "./slow"))',
    'a module that needs itself': 'task.spawn(function() print(pcall(require, "./itself")) end) task.wait(0.1) print("main")',
    'a cycle': 'task.spawn(function() print(pcall(require, "./one")) end) task.wait(0.1) print("main")',
    'a module that yields': 'print("main") require("./yields")',
    'all modules have the same globals': 'shared_name = "main" local f = require("./sets") print(shared_name) shared_name = "again" print(f())',
    'threads that a module defers': 'local a = require("./defers") print("first") task.wait(0.1)',
    '300 modules in a row': 'print(require("./m0"))',
    'modules that are required side by side': 'task.defer(function() show("thread", pcall(require, "./needs")) end) show("main", pcall(require, "./needs_too")) show("again", pcall(require, "./needs"))',
    'a thread that a module starts and that needs it': 'show("main", pcall(require, "./goes_on")) task.wait(0.1)',
    'a require in a coroutine': 'local thread = coroutine.create(function() print(require("./two")) end) print(coroutine.resume(thread)) print(coroutine.status(thread)) task.wait(0.1) print(coroutine.status(thread))',
}


# These only show how Lune runs a module.
NOT_FOR_LUTE = ('all modules have the same globals', 'a module that needs itself', 'a cycle', 'a thread that a module starts and that needs it')


def check_waiting_case(luve, runtime, name, case):
    """`case` is one of LUNE_CASES, for the runtime with this name."""
    with tempfile.TemporaryDirectory() as directory:
        files = {**LUNE_MODULES, 'main.luau': LUNE_HEAD + LUNE_CASES[case]}
        write(directory, {path: text.replace('@lune/', f'@{name}/') for path, text in files.items()})
        return compare(luve, runtime, directory, 'main.luau', seconds=2, can_wait=True)


ANY_MODULES = {
    'by_version.luau': 'if string.find(_VERSION, "Lune") then return require("@lune/task") elseif task then return task end local ok, lute = pcall(require, "@lute/task") return if ok then lute else "none"',
    'for_lune.luau': 'print("for Lune") local task = require("@lune/task") task.wait(0.01) return "waited"',
    'types.luau': 'print("types") export type T = number', 'plain.luau': 'return { name = "plain" }', 'fails.luau': 'print("fails") error("no")',
    'counts.luau': 'print(count) count = (count or 0) + 1 return count', 'reads.luau': 'return tostring(count)',
    'finds.luau': 'return function(...) for _, name in { ... } do local ok, found = pcall(require, name) if ok then return name, type(found) end end return "none" end',
}

ANY_CASES = {
    'chosen by pcall': 'local ok, task = pcall(require, "@lune/task") if not ok then ok, task = pcall(require, "@lute/task") end print(ok, type(task)) print(require("./plain").name)',
    'chosen by _VERSION': 'print(type(require("./by_version")), require("./by_version") == require("./by_version"))',
    'a module for one of them': 'print(1) if string.find(_VERSION, "Lune") then print(require("./for_lune")) else print("other", require("./plain").name) end print(2)',
    'names in a list': 'local find = require("./finds") print(find("@lune/fs", "@lute/fs")) print(find("@std/path")) print(find("@LUNE/task", "@Lute/task")) print(find("@gone/a", "@lune/gone"))',
    'names that are put together': 'local load = require for _, name in { "task", "fs" } do print((pcall(load, "@lune/" .. name)), (pcall(load, `@lute/{name}`))) end',
    'the error is where the require is': 'print(1, require("./plain").name) local function f() return require("@lune/gone") end print((string.split(select(2, pcall(f)) :: any, "[C]")[1])) print(2) f() print(3)',
    'an entry for Lune alone': 'print(1, require("./plain").name) local task = require("@lune/task") print(2) task.wait(0.01) print(3)',
    'a require that happens twice': 'local function f() return require("@lune/fs") end local a, b = pcall(f) local c, d = pcall(f) print(a, c, a and b == d) print(require("./plain") == require("./plain"))',
    'a module that only exports types': 'if string.find("", "x") then require("@lune/fs") end print(type(require("./types")), type(require("./types")))',
    'a module that fails': 'if string.find("", "x") then require("@lune/fs") end print((pcall(require, "./fails"))) print((pcall(require, "./fails")))',
    'globals of their own': 'if string.find("", "x") then require("@lune/fs") end count = 5 print(require("./counts"), count, require("./reads"))',
    'environments where there are any': 'if string.find("", "x") then require("@lune/fs") end print(if getfenv then type(getfenv().print) else "none", require("./plain").name)',
}
# In Lute a module must return something, and modules in a bundle share their globals, which luve says at bundling.
NOT_IN_LUTE = ('a module that only exports types', 'globals of their own')


def check_any_case(luve, runtimes, name):
    for runtime in runtimes:
        if 'run' in runtime and 'lute' in os.path.basename(runtime[-2]) and name in NOT_IN_LUTE:
            continue
        with tempfile.TemporaryDirectory() as directory:
            write(directory, {**ANY_MODULES, 'main.luau': ANY_CASES[name]})
            result = compare(luve, runtime, directory, 'main.luau')
        if result != 'same':
            return f'{result}\nin {' '.join(runtime)}'
    return 'same'


class Graph:

    def __init__(self, seed, runtime='luau'):
        self.r = random.Random(seed)
        count = self.r.choice([2, 3, 4, 6, 9, 14])
        names = []
        for i in range(count):
            directory = self.r.choice(['', '', 'x/', 'y/', 'x/z/'])
            name = self.r.choice(['m', 'util', f'f{i}', f'f{i}'])
            if directory + name in names or directory + name in ('x', 'y', 'x/z'):
                name = f'f{i}'
            names.append(directory + name)
        self.names = names
        self.index_files = {n for n in names if self.r.random() < 0.15}
        self.cyclic = self.r.random() < 0.4
        self.exports = {n for n in names if self.r.random() < 0.25}
        self.globals = self.r.random() < 0.5
        self.environments = self.r.random() < 0.15
        self.for_lune, self.for_lute = runtime == 'lune', runtime == 'lute'
        if self.for_lune:
            # Lune 0.11 cannot read exported values.
            self.exports, self.environments = set(), False
        if self.for_lute:
            # Modules in a bundle share their globals there, which luve says at bundling.
            self.globals = self.environments = False
        self.files = {'.luaurc': '{"aliases":{"far":"./x","top":"./"}}'}
        for i, name in enumerate(names):
            path = name + ('/init.luau' if name in self.index_files else '.luau')
            self.files[path] = self.module(i, name)
        self.files['main.luau'] = self.module(-1, 'main')

    def path_to(self, source, target):
        if target.startswith('x/') and self.r.random() < 0.3:
            return '@far/' + target[2:]
        if self.r.random() < 0.2:
            return '@top/' + target
        up = os.path.dirname(source)
        path = os.path.relpath(target, up or '.')
        return path if path.startswith('..') else './' + path

    def call(self, source, target):
        path = self.path_to(source, target)
        return self.r.choice([f'require("{path}")', f"require '{path}'", f'(require)("{path}")', f'(require :: any)("{path}")'])

    def quiet(self, i, name):
        r, known = self.r, ['t']
        lines = [f'print("> {name}")', 'local t = { n = 1, s = "s", inner = {} }']
        for _ in range(r.randrange(6)):
            new, old, key = f'q{len(lines)}', r.choice(known), r.choice(['n', 's', 'inner', 'f', 'gone'])
            kind = r.randrange(14)
            if kind < 3 and self.names[i + 1:]:
                lines.append(f'local {new} = {self.call(name, r.choice(self.names[i + 1:]))}')
            elif kind > 11:
                body = r.choice([f'{old}[i] = n', f'{old}.{key} = i', f'n = bit32.bxor(n, i)', f'n += i', f'{old}.{key} = {{ n = n }}', f'{old}.inner.{key} = i', f'table.freeze({old})', f'n = {old}.{key}', f'if n == i then {old}.{key} = nil else {old}.s = n end', f'local u = {{ {old}, n = i }} u.s = n u[i] = u.n'])
                lines.append(f'do local n = {r.choice([0, 1, 7])} ' + r.choice(['for i = 1, 3 do {} end', 'if n == 1 then local i = n {} end', 'for i = n, 0, -2 do {} end']).replace('{}', body + ' ' + r.choice(['', f'{old}.{key} = n', f'n = n / 0', f'{old}[n] = i'])) + ' end')
                continue
            elif kind < 6:
                lines.append(r.choice([f'{old}.{key} = {{ n = 2 }}', f'function {old}.{key}() return {old} end', f'{old}["{key}"] = nil', f'{old}.inner.{key} = {old}.{key}', f'{old}[{old}.{key}] = 1']))
                continue
            else:
                lines.append(f'local {new} = ' + r.choice([
                    f'{old}', f'{old}.{key}', f'{old}.inner', f'setmetatable({{ n = 3 }}, {old})', f'table.freeze({old})', f'{old}.n + 1', f'-{old}.{key}', f'{old}.s .. {old}.{key}',
                    f'{{ {old}, n = {old}.{key}, inner = {{}} }}', f'not {old}', f'{old}.{key} == nil', f'#{old}.s', f'{old}.{key} or {old}', f'{old}.n < {old}.{key}']))
            known.append(new)
        lines.append(f'return {r.choice(known)}' + r.choice(['', '', '', '.n', '.inner', f', {i}']))
        return '\n'.join(lines) + '\n'

    def module(self, i, name):
        r = self.r
        if i >= 0 and name not in self.exports and r.random() < 0.4:
            return self.quiet(i, name)
        lines = [f'print("> {name}")']
        exports = name in self.exports
        later = self.names if self.cyclic and r.random() < 0.5 else self.names[i + 1:]
        locals_ = []
        if self.globals and r.random() < 0.6:
            lines.append(r.choice([f'flag = (flag or 0) + {i + 2}', 'print("flag", flag)', f'function helper() return "{name}" end print(helper())', 'print("helper", helper)']))
        if self.environments and r.random() < 0.5:
            lines.append(r.choice(['print(getfenv().flag, getfenv(0) == getfenv(1))', 'print(loadstring("return flag")())', 'setfenv(1, setmetatable({ flag = "own" }, { __index = getfenv(1) }))']))
        if self.for_lune or self.for_lute:
            lines.append(f'local task = require("@{"lune" if self.for_lune else "lute"}/task")')
            if r.random() < 0.3:
                # No two modules wait for the same time, since nothing says which would go on first.
                lines.append(f'task.wait({(i + 2) * 0.007:.3f})')
        if exports:
            lines.append(f'export local value = {i + 2}')
            lines.append('export function read() return value end')
            lines.append('export function change() value += 1 return value end')
        for _ in range(r.randrange(4)):
            if not later:
                break
            target = r.choice(later)
            path = self.path_to(name, target)
            kind = r.randrange(10 if self.for_lune or self.for_lute else 9)
            local = f'v{len(lines)}'
            if kind < 3:
                lines.append(f'local {local} = {self.call(name, target)}')
                locals_.append(local)
            elif kind == 3:
                lines.append(f'local _, {local}: any = pcall(require, "{path}")')
                locals_.append(local)
            elif kind == 4:
                lines.append(f'local _, {local} = pcall(function() return {self.call(name, target)} end)')
                locals_.append(local)
            elif kind == 5:
                lines.append(f'local function {local}() return {self.call(name, target)} end')
                lines.append(r.choice([f'print(type({local}()))', f'late = {local}' if self.globals else '', '']))
            elif kind == 6:
                lines.append(f'if {r.choice(["false", "true", "#_VERSION > 99"])} then print("when", show({self.call(name, target)})) end')
            elif kind == 7:
                lines.append(f'local load = require local {local} = load("{path}")')
                locals_.append(local)
            elif kind == 9:
                lines.append(f'task.{r.choice(["spawn", "defer"])}(function() print("thread", pcall(require, "{path}")) end)')
            else:
                lines.append(f'print("error", select(2, xpcall(require, function(e) return "!" .. tostring(e) end, "{path}")))')
        for local in locals_:
            lines.append(r.choice([f'print("{local}", show({local}))', f'print("{local}", show({local}))', f'print(pcall(function() return ({local} :: any).change() end))']))
        head = ('local function show(v) if type(v) ~= "table" then return v end if getmetatable(v) then return "unfinished" end local keys = {} for k in next, v do table.insert(keys, tostring(k)) end '
                'table.sort(keys) return table.concat(keys, " ") .. tostring(table.isfrozen(v)) end')
        body = [head] + [line for line in lines if line]
        if name != 'main' and not exports:
            body.append(f'print("< {name}")')
            deferred = f'late = function() return {self.call(name, r.choice(self.names))} end, ' if self.cyclic else ''
            body.append(r.choice([f'return {{ name = "{name}", {deferred}change = function() return {i} end }}'] * 6 + [
                'return false', 'return nil', f'error("{name} fails")', 'error({})', 'return 1, 2', '', 'export type T = number', 'coroutine.yield()']))
        return '\n'.join(body) + '\n'


def check_graph(luve, runtime, seed, name='luau'):
    can_wait = name != 'luau'
    with tempfile.TemporaryDirectory() as directory:
        graph = Graph(seed, name)
        write(directory, graph.files)
        result = compare(luve, runtime, directory, 'main.luau', seconds=2 if can_wait else SECONDS, is_cyclic=graph.cyclic, can_wait=can_wait)
        if result[0].isupper() or result.startswith('refused'):
            kept = os.path.join(tempfile.gettempdir(), f'bundle-graph-{name}-{seed}')
            shutil.rmtree(kept, ignore_errors=True)
            shutil.copytree(directory, kept)
            result += f'\nseed {seed}, kept in {kept}'
        return result


# These print how often a random sort compared or how many C calls fit, or assert their own line numbers.
UNSTABLE = ('sort', 'errors', 'tmerror')


def check_conformance(luve, luau, path):
    text = open(path, encoding='latin-1').read()
    with tempfile.TemporaryDirectory() as directory:
        files = split_program(text)
        for name, part in files.items():
            with open(os.path.join(directory, name), 'w', encoding='latin-1') as file:
                file.write(part)
        return compare(luve, [luau], directory, 'main.luau')


def split_program(text):
    """The whole test as a module of its own, and each function at its top level that stands alone as another."""
    files, kept, lines, count, i = {}, [], text.split('\n'), 0, 0
    while i < len(lines):
        head = re.match(r'(?:local )?function (\w+)\(', lines[i])
        end = next((j for j in range(i + 1, len(lines)) if lines[j] and not lines[j][0].isspace()), None) if head else None
        if end is None or lines[end] != 'end':
            kept.append(lines[i])
            i += 1
            continue
        body = '\n'.join(lines[i:end + 1])
        if uses_only_globals(body, text):
            files[f'part{count}.luau'] = ('' if body.startswith('local') else 'local ') + body + f'\nreturn {head[1]}\n'
            # The lines stay where they are, since some tests look at them.
            kept.append(('local ' if body.startswith('local') else '') + f'{head[1]} = require("./part{count}")' + '\n' * (end - i))
            count += 1
        else:
            kept.append(body)
        i = end + 1
    files['whole.luau'] = '\n'.join(kept)
    files['main.luau'] = 'print(pcall(require, "./whole"))\nprint("end")'
    return files


def uses_only_globals(body, text):
    """Whether no local or global that the test makes is named in `body`, apart from those it makes itself."""
    made = set(re.findall(r'(?m)^(?:local )?(?:function )?(\w+)', text)) | set(re.findall(r'(?m)^local ([\w, :]+)', text))
    made = {word for group in made for word in re.findall(r'\w+', group)}
    own = set(re.findall(r'^(?:local )?function (\w+)', body))
    inside = set(re.findall(r'\w+', body)) - {'local', 'function', 'end', 'if', 'for', 'do', 'while', 'return', 'print', 'assert', 'repeat'}
    return not (inside & made - own) and 'getfenv' not in body and 'debug' not in body


def reason_of(message):
    message = message.split('\n')[0]
    message = re.sub(r'^error: \S*?(?::\d+)?: ', '', message)
    message = re.sub(r"'@(\w+)[^']*'", r"'@\1'", message)
    return re.sub(r"'[^'@]*[/.][^']*'", "'PATH'", message)[:100]


def check_corpus(luve, luau, root, pool, limit, external):
    options = ('--root', '.', *(part for name in external for part in ('--external', name)))
    entries = []
    for directory, inner, files in os.walk(root):
        inner[:] = sorted(name for name in inner if name not in ('.git', 'node_modules', 'extern', 'templates'))
        for name in sorted(files):
            path = os.path.join(directory, name)
            if name.endswith(('.lua', '.luau')) and not name.startswith('.bundle-') and re.search(r'\brequire\b', open(path, errors='replace').read()):
                entries.append(os.path.relpath(path, root))
    counts, reasons, different = collections.Counter(), collections.Counter(), []
    results = pool.map(lambda entry: compare(luve, [luau], root, entry, options, MODES[:limit], True), entries)
    for entry, result in zip(entries, results):
        kind = result.split(':')[0].split(' ')[0] if result != 'for another runtime' else result
        counts[kind] += 1
        if kind == 'refused':
            reasons[reason_of(result[9:])] += 1
        elif kind == 'DIFFERENT':
            different.append((entry, result))
    print(root, dict(counts))
    for reason, count in reasons.most_common():
        print(f'  {count:5} {reason}')
    return different


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('luve')
    parser.add_argument('luau')
    parser.add_argument('--cases', action='store_true')
    parser.add_argument('--graphs', type=int, default=0)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--lune')
    parser.add_argument('--lute')
    parser.add_argument('--conformance')
    parser.add_argument('--corpus', action='append', default=[])
    parser.add_argument('--corpus-modes', type=int, default=len(MODES), help='how many of the combinations of options to try there')
    parser.add_argument('--external', action='append', default=[], metavar='NAME', help='what to leave for the runtime there, as in luve bundle')
    parser.add_argument('--jobs', type=int, default=1)
    given = parser.parse_args()
    luve, luau = os.path.abspath(given.luve), os.path.abspath(given.luau)
    failed = False
    with concurrent.futures.ThreadPoolExecutor(given.jobs) as pool:
        groups = []
        if given.cases:
            groups.append(('cases', list(CASES), lambda name: check_case(luve, luau, name)))
            groups.append(('Roblox cases', list(ROBLOX_CASES), lambda name: check_roblox_case(luve, luau, name)))
        seeds = range(given.seed, given.seed + given.graphs)
        if given.graphs:
            groups.append(('graphs', seeds, lambda seed: check_graph(luve, [luau], seed)))
        if given.lune:
            lune = os.path.abspath(given.lune)
            groups.append(('Lune cases', list(LUNE_CASES), lambda name: check_waiting_case(luve, [lune, 'run'], 'lune', name)))
            groups.append(('Lune graphs', seeds, lambda seed: check_graph(luve, [lune, 'run'], seed, 'lune')))
        if given.lute:
            lute = [os.path.abspath(given.lute), 'run']
            if shutil.which('stdbuf'):
                # Lute holds back what it printed until it ends, so nothing is known of a program that is stopped.
                lute = ['stdbuf', '-oL', *lute]
            in_lute = [name for name in LUNE_CASES if name not in NOT_FOR_LUTE]
            groups.append(('Lute cases', in_lute, lambda name: check_waiting_case(luve, lute, 'lute', name)))
            groups.append(('Lute graphs', seeds, lambda seed: check_graph(luve, lute, seed, 'lute')))
            if given.lune:
                runtimes = [[lune, 'run'], lute, [luau]]
                groups.append(('cases for any runtime', list(ANY_CASES), lambda name: check_any_case(luve, runtimes, name)))
        if given.conformance:
            tests = sorted(os.path.join(given.conformance, name) for name in os.listdir(given.conformance)
                           if name.endswith(('.lua', '.luau')) and name.split('.')[0] not in UNSTABLE)
            groups.append(('conformance', tests, lambda path: check_conformance(luve, luau, path)))
        for what, items, check in groups:
            counts = collections.Counter()
            for item, result in zip(items, pool.map(check, items)):
                kind = re.split(r'[:\s]', result)[0]
                counts[kind] += 1
                if kind not in ('same', 'same-so-far', 'interrupted', 'timing'):
                    failed = failed or kind == 'DIFFERENT' or kind == 'refused' and what != 'conformance'
                    if counts[kind] <= 8:
                        print(f'{what} {item}: {result}')
            print(what, dict(counts), flush=True)
        for root in given.corpus:
            different = check_corpus(luve, luau, root, pool, given.corpus_modes, given.external)
            failed = failed or bool(different)
            for entry, result in different[:12]:
                print(f'{entry}: {result}')
    return failed


if __name__ == '__main__':
    sys.exit(main())
