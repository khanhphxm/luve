#!/usr/bin/env python3
"""Runs every command on programs that nest as deep as the parser accepts, with less stack than they get.

  tools/depth.py path/to/luve

All threads of luve have 8 MB of stack: the workers because Blood gives them that, and the main thread because that is
the default of Linux and macOS. Here it gets 6 MB, so that a walk that comes near the end fails before it does for a
user. Workers keep their 8 MB, but what they do for one of several files is what the main thread does for a single one.

A frame that grew is mostly one that keeps the values of all branches of a `match`, or a copy of a large struct. Builds
without an optimizer are the worst, so this is for development builds as well. The exit status is 1 if anything fails.
"""
import argparse
import concurrent.futures
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from lsp import Client

NAMES = 'local a, b, c, t, f = nil :: any, 1, "x", {} :: any, nil\nlocal function g(x) return x end\n'
CLASS = 'local C = {}\nC.__index = C\nfunction C.new(x) return setmetatable({x = x}, C) end\n'
VALUE, TYPE, CHAIN = NAMES + 'local x = ', 'local x: ', NAMES + 'local x = '
# What comes before, what opens a level, what is innermost, what closes a level, and what comes after.
FORMS = [
    *[(VALUE, opens, inner, closes, '') for opens, inner, closes in [
        ('(', '1', ')'), ('{', '1', '}'), ('{a = ', '1', '}'), ('{[', '1', '] = 1}'), ('{[1] = ', '1', '}'),
        ('not ', 'a', ''), ('- ', 'b', ''), ('#', 'c', ''), ('c .. ', 'c', ''), ('b ^ ', 'b', ''), ('b + (', 'b', ')'),
        ('a and (', 'b', ')'), ('a or (', 'b', ')'), ('a == (', 'b', ')'), ('a and b or (', 'b', ')'),
        ('f(', '1', ')'), ('f{', '1', '}'), ('f(1, ', '1', ')'), ('g(', '1', ')'), ('g{', '1', '}'), ('nope(', '1', ')'), ('a:m(', '1', ')'),
        ('setmetatable(', '{}', ', {})'), ('setmetatable({}, ', '{}', ')'), ('setmetatable({}, {__index = ', '{}', '})'),
        ('assert(', 'a', ')'), ('pcall(g, ', 'a', ')'), ('type(', 'a', ')'), ('select(1, ', 'a', ')'), ('table.unpack(', 't', ')'),
        ('table.freeze({', '1', '})'), ('require(', '"./other"', ')'), ('t[', '1', ']'), ('`{', '1', '}`'),
        ('if a then ', '1', ' else 2'), ('if a then 1 else ', '1', ''), ('if ', 'a', ' then 1 else 2'),
        ('function() return ', '1', ' end'), ('f(function() return ', '1', ' end)'), ('a.b:m(function(p) return ', '1', ' end)'),
        ('(', '1', ' :: any)'), ('({', '1', '} :: any)'), ('f({a = g(', '1', ')})'),
    ]],
    *[(CHAIN + first, link, '', '', after) for first, link, after in [
        ('b', ' + b', ''), ('a', ' and a', ''), ('a', ' or a', ''), ('a', '.b', ''), ('a', '[1]', ''), ('a', ':m()', ''),
        ('f', '()', ''), ('f', '""', ''), ('g(g)', '(g)', ''), ('if a then 1', ' elseif b then 1', ' else 3'),
    ]],
    *[(NAMES, opens, 'f()', closes, '') for opens, closes in [
        ('do ', ' end'), ('while a do ', ' end'), ('repeat ', ' until a'), ('if a then ', ' end'), ('if a then f() else ', ' end'),
        ('for i = 1, 2 do ', ' end'), ('for k, v in t do ', ' end'), ('local function f() ', ' end'), ('function h() ', ' end'),
        ('return function() ', ' end'), ('f(function() ', ' end)'), ('f(', ')'),
    ]],
    (NAMES + 'if a then', ' elseif b then', '', '', ' end'), (NAMES + 'function t', '.b', '', '', '() end'), (NAMES, 't[', '1', ']', ' = 1'),
    *[(TYPE, opens, 'number', closes, ' = nil :: any') for opens, closes in [
        ('(', ')'), ('{', '}'), ('{a: ', '}'), ('{a: ', '}?'), ('() -> ', ''), ('(', ') -> ()'), ('(', ')?'), ('(string | ', ')'), ('({} & ', ')'),
    ]],
    (TYPE, 'typeof(', '1', ')', ' = nil :: any'),
    ('type T<X> = {v: X}\n' + TYPE, 'T<', 'number', '>', ' = nil :: any'), ('type T<X> = X\n' + TYPE, 'T<', 'number', '>', ' = nil :: any'),
    ('type T = ', '{a: ', 'number', '}', '\nlocal x: T = nil :: any\nlocal y: number = x'), ('local x: number = ', '{a = ', '1', '}', ''),
    *[('local function n(f) return ', opens, '1', closes, ' end') for opens, closes in [('f(', ')'), ('f{', '}'), ('f:m(', ')')]],
    (CLASS + 'local x = ', 'C.new(', '1', ')', ''),
    ('local function i<T>(x: T): {v: T} return {v = x} end\nlocal x = ', 'i(', '1', ')', ''),
    ('local function i<T>(x: () -> T): T return x() end\nlocal x = ', 'i(function() return ', '1', ' end)', ''),
]
COMMANDS = [
    ['analyze', 'deep.luau'], ['lint', 'deep.luau'], ['lint', '--fix', 'fixed.luau'], ['format', 'deep.luau'], ['minify', 'deep.luau'],
    ['bundle', 'main.luau'], ['bundle', '--minify', 'main.luau'],
]
# The bundler puts a module into a function of a table, and counts that as well.
LEVELS_OF_BUNDLE = 12
AT_FILE = ['diagnostic', 'documentSymbol', 'foldingRange', 'documentColor', 'documentLink', 'semanticTokens/full', 'inlayHint', 'codeAction', 'formatting', 'rangeFormatting']
AT_POINT = ['hover', 'completion', 'signatureHelp', 'definition', 'typeDefinition', 'references', 'documentHighlight', 'prepareRename', 'rename', 'selectionRange',
            'prepareCallHierarchy', 'codeAction']


def program(form, levels):
    before, opens, inner, closes, after = form
    return f'--!strict\n{before}{opens * levels}{inner}{closes * levels}{after}\n'


def deepest(luve, form):
    """How many levels of `form` the parser accepts."""
    few, many = 1, 1100
    while few + 1 < many:
        middle = (few + many) // 2
        made = subprocess.run([luve, 'format'], input=program(form, middle), capture_output=True, text=True, timeout=60)
        if made.returncode < 0 or made.returncode > 2:
            return middle
        few, many = (few, middle) if 'recursion depth' in made.stderr else (middle, many)
    return few


def ask_server(luve, folder, source, deep):
    """Sends the requests for the innermost level and for the whole file."""
    def place(offset):
        line = source.count('\n', 0, offset)
        return {'line': line, 'character': offset - source.rfind('\n', 0, offset) - 1}
    client, point = Client(luve, folder, timeout=120), place(deep)
    client.open('deep.luau')
    whole, innermost = {'start': place(0), 'end': place(len(source))}, {'start': point, 'end': point}
    for methods, place_asked in ((AT_FILE, whole), (AT_POINT, innermost)):
        for method in methods:
            client.request('textDocument/' + method, {
                'textDocument': {'uri': client.uri('deep.luau')}, 'position': point, 'positions': [point], 'range': place_asked, 'newName': 'renamed',
                'options': {'tabSize': 4, 'insertSpaces': False}, 'context': {'diagnostics': [], 'includeDeclaration': True},
            })
    client.request('shutdown', None)
    client.notify('exit', None)


def failures(luve, form):
    levels = deepest(luve, form)
    source, found = program(form, levels), []
    with tempfile.TemporaryDirectory() as folder:
        files = {'deep.luau': source, 'fixed.luau': source, 'inner.luau': program(form, max(levels - LEVELS_OF_BUNDLE, 1)), 'other.luau': 'return 1\n',
                 'main.luau': 'require("./inner")\n', 'luve.jsonc': '{}'}
        for name, text in files.items():
            Path(folder, name).write_text(text)
        for words in COMMANDS:
            try:
                ended = subprocess.run([luve, *words], cwd=folder, capture_output=True, timeout=120).returncode
            except subprocess.TimeoutExpired:
                ended = 'no end'
            if ended not in (0, 1, 2):
                found.append(f'{" ".join(words)} ({ended})')
        try:
            ask_server(luve, folder, source, source.index(form[0]) + len(form[0]) + len(form[1]) * levels)
        except (EOFError, TimeoutError) as stopped:
            found.append(f'lsp: {stopped}')
    return levels, found


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('luve')
    parser.add_argument('--stack', type=int, default=6144, metavar='KB', help='the stack of the main thread, 6144 by default')
    parser.add_argument('--jobs', type=int, default=os.cpu_count(), help='how many programs at the same time')
    options = parser.parse_args()
    luve = os.path.abspath(options.luve)
    failed = 0
    with tempfile.TemporaryDirectory() as folder:
        # A shell sets the limit, because macOS refuses it to a program with a stack of its own size, as some builds of Python.
        limited = Path(folder, 'luve')
        limited.write_text(f'#!/bin/bash\nulimit -S -s {options.stack} && exec {shlex.quote(luve)} "$@"\n')
        limited.chmod(0o755)
        with concurrent.futures.ThreadPoolExecutor(options.jobs) as pool:
            for form, (levels, found) in zip(FORMS, pool.map(lambda form: failures(str(limited), form), FORMS)):
                failed += bool(found)
                for failure in found:
                    print(f'{levels} levels of {form[1] + "..." + form[3]!r}: {failure}')
    print(f'{len(FORMS)} programs, {failed} of them fail with {options.stack} KB of stack')
    return failed > 0


if __name__ == '__main__':
    sys.exit(main())
