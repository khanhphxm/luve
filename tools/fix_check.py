#!/usr/bin/env python3
"""Checks that `luve lint --fix` never changes what Luau does. Needs luau and luau-compile, 0.751 or later.

usage: fix_check.py LUVE [--count N] [--seed N] [--show] [DIR]...

Every DIR is copied and fixed, first without the rule for unused variables and that for UDim2, and then with all
rules. The official compiler must make the same bytecode of each file after the first. What only the second
changes is counted, and shown with --show, as less code can only be compared by reading or running it.

Then N random programs with unused code, conditions in parentheses, @native and UDim2 run before and after, and must
print the same. A seed always gives the same programs.

Fixing a second time must change nothing. The exit status is 1 if anything is wrong.
"""
import argparse
import concurrent.futures
import difflib
import json
import os
import random
import re
import shutil
import sys
import tempfile

from minify_check import Program, run

PLAIN = {'parenthese-conditions': 'warning', 'redundant-native-attribute': 'warning'}
LESS = {'unused-variable': 'warning', 'roblox-manual-fromscale-or-fromoffset': 'warning'}
# Shows each argument that gets there, as the real one could not run here.
HOST = '''local function size(...) return table.concat({ ... }, " ") end
UDim2 = { new = function(a, b, c, d, ...) return size(a * 1, b * 1, c * 1, d * 1, ...) end,
    fromScale = function(a, c, ...) return size(a * 1, 0, c * 1, 0, ...) end,
    fromOffset = function(b, d, ...) return size(0, b * 1, 0, d * 1, ...) end }
DEV, MODE, LEVEL = false, "test", 2
_G = { DEV = DEV, LEVEL = LEVEL }
'''


class Messy(Program):
    def inert(self, depth=0):
        return self.pick(
            lambda: self.r.choice(self.names), lambda: str(self.r.randrange(9)), lambda: '"text"', lambda: 'nil', lambda: '...', lambda: 'math.huge',
            lambda: 'function() print("never") end', lambda: f'{{ {self.inert(depth + 1)}, a = {self.inert(depth + 1)} }}' if depth < 2 else '{}',
            lambda: f'not {self.inert(depth + 1)}' if depth < 2 else 'true', lambda: f'say({self.number(2)})', lambda: f'(two({self.number(2)}))',
        )()

    def condition(self):
        text = self.constant()
        return self.pick(f'({text})', f'(({text}))', f'( {text}{self.pick(" ", " -- why", "")}\n)', f'(\n\t{text}\n)', text)

    def unused_code(self):
        """Statements with locals that nothing uses, or only each other."""
        a, b, c = self.fresh(), self.fresh(), self.fresh()
        end = self.pick('\n', '\n', ';', '; ', ' -- about it\n', ' --[[ it ]] ')
        before = self.pick('', '', '', '-- about it\n', '--[[ it ]] ')
        return before + self.pick(
            f'local {a} = {self.inert()}{end}',
            f'local {a}, {b} = {self.inert()}, {self.inert()}{end}print({b}){end}',
            f'local {a}, {b}, {c} = {self.inert()}, {self.inert()}{end}print({a}){end}',
            f'local {a}, {b} = {self.inert()}{end}',
            f'local {a}: number?, {b}\n(say :: any)(1){end}',
            f'local {a} = {self.pick("1", "{}", "nil", "...")}\n(say)(1){end}',
            f'local function {a}(...) local {b} = 1 if ({b} == 1) then return {a}(...) end end{end}',
            f'local function {a}() return 1 end local function {b}(...) return {a}() end{end}',
        )

    def statement(self, depth=0):
        kind = self.r.randrange(9)
        if kind > 4 or depth > 2:
            return super().statement(depth)
        end = self.pick('\n', ';\n')
        if kind == 0:
            condition = self.condition()
            space = self.pick('', ' ') if condition[0] == '(' else ' '
            return f'if{space}{condition}{space}then\n{self.block(depth)}elseif {self.condition()} then print(1) end{end}'
        if kind == 1:
            return f'repeat\n{self.block(depth)}until {self.pick("(true)", "(not DEV)", "(n :: any)")}{self.pick(";(say)(1)", "")}\n'
        if kind == 2:
            values = [self.pick('1', 'n / 2', '-n', '(n)', 'n', 'two(1)'), '0', self.pick('2', 'n * 2', '#{ n }', 'say(n)', 'two(n)'), '0']
            if self.r.random() < .5:
                values = [values[1], values[0], values[3], values[2]]
            return f'print(UDim2.new({self.pick(", ", ",", ", --[[ then ]] ").join(values)})){end}'
        if kind == 3:
            name = self.fresh()
            native = self.pick('@native ', '@native\n', '@[native] ', '@[native, checked]\n', '@[checked, native] ', '@native -- hot\n')
            return f'{native}local function {name}(...) {self.unused_code()} return 1 end{end}print({name}(), {native}function() return 2 end){end}'
        return self.unused_code()

    def text(self):
        return '--!native\n' + super().text()


def settings(rules, known):
    chosen = {name: 'off' for name in LESS} | rules
    known.setdefault('diagnostics', {}).setdefault('severity', {}).update(chosen)
    return json.dumps({'environment': 'roblox'} | known)


def sources(root):
    found = {}
    for path, _, names in os.walk(root):
        for name in names:
            if name.endswith(('.lua', '.luau')):
                with open(os.path.join(path, name), 'rb') as file:
                    found[os.path.relpath(os.path.join(path, name), root)] = file.read()
    return found


def fix(luve, root, rules, known):
    """The sources after the fixes, and what luve says of them."""
    with open(os.path.join(root, 'luve.jsonc'), 'w') as file:
        file.write(settings(rules, known))
    made = run(luve, 'lint', '--offline', '--fix', '--output-format', 'json', '--root', root, root)
    if made.returncode not in (0, 1, 2) or not made.stdout:
        sys.exit(f'luve failed: {made.stderr.decode()}')
    after = sources(root)
    again = run(luve, 'lint', '--offline', '--fix', '--output-format', 'json', '--root', root, root)
    if json.loads(again.stdout)['summary']['fixed']['files'] or sources(root) != after:
        sys.exit(f'fixing {root} again changed something')
    return after, json.loads(made.stdout)['summary']['fixed']


def bytecode(text, path):
    with open(path, 'wb') as file:
        file.write(text)
    made = run('luau-compile', '--binary', '-g0', '-O1', path)
    return made.stdout if made.returncode == 0 else made.stderr.replace(path.encode(), b'')


def check_directory(luve, directory, scratch, show):
    root = os.path.join(scratch, 'copy')
    shutil.copytree(directory, root)
    known = {}
    if os.path.exists(os.path.join(root, 'luve.jsonc')):
        with open(os.path.join(root, 'luve.jsonc')) as file:
            known = json.load(file)
    before = sources(root)
    plain, fixed = fix(luve, root, PLAIN, known)
    changed = [path for path in before if before[path] != plain[path]]
    wrong = [path for path in changed
             if bytecode(before[path], f'{scratch}/a.luau') != bytecode(plain[path], f'{scratch}/a.luau')]
    print(directory, 'plain', fixed, f'{len(changed) - len(wrong)} of {len(changed)} files have the same bytecode', *wrong)
    less, fixed = fix(luve, root, PLAIN | LESS, known)
    changed = [path for path in before if plain[path] != less[path]]
    same = [path for path in changed
            if bytecode(plain[path], f'{scratch}/a.luau') == bytecode(less[path], f'{scratch}/a.luau')]
    print(directory, 'all', fixed, f'{len(same)} of {len(changed)} files have the same bytecode')
    for path in changed if show else []:
        print(path, 'same bytecode' if path in same else 'other bytecode')
        lines = [text.decode(errors='replace').splitlines() for text in (plain[path], less[path])]
        print('\n'.join(list(difflib.unified_diff(*lines, lineterm='', n=1))[2:]))
    shutil.rmtree(root)
    return bool(wrong)


def check_programs(luve, seeds, scratch):
    root = os.path.join(scratch, 'programs')
    os.mkdir(root)
    before = {f'{seed}.luau': Messy(random.Random(seed)).text() for seed in seeds}
    for name, text in before.items():
        with open(os.path.join(root, name), 'w') as file:
            file.write(text)
    after, fixed = fix(luve, root, PLAIN | LESS, {})

    def printed(name, text):
        path = os.path.join(scratch, name)
        with open(path, 'w') as file:
            file.write(HOST + text)
        made = run('luau', path)
        return made.returncode, re.sub(rb'0x[0-9a-f]+', b'', made.stdout), re.sub(rb'.*?:\d+: ', b'', made.stderr.split(b'\n')[0])

    def check(name):
        then, now = printed(name, before[name]), printed(name, after[name].decode())
        if then[0]:
            return f'BROKEN GENERATOR, {name}: {then[2]}\n{before[name]}'
        return '' if then == now else f'DIFFERENT, {name}: {now[2]}\n{before[name]}\n---\n{after[name].decode()}'

    with concurrent.futures.ThreadPoolExecutor(4) as workers:
        wrong = [result for result in workers.map(check, before) if result]
    print(f'programs {fixed} {len(before) - len(wrong)} of {len(before)} print the same')
    print(*wrong[:3], sep='\n')
    return bool(wrong)


def main():
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument('luve')
    parser.add_argument('--count', type=int, default=500)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--show', action='store_true')
    parser.add_argument('directories', nargs='*')
    given = parser.parse_args()
    luve = os.path.abspath(given.luve)
    with tempfile.TemporaryDirectory() as scratch:
        scratch = os.path.realpath(scratch)
        wrong = [check_directory(luve, directory, scratch, given.show) for directory in given.directories]
        return any(wrong) | check_programs(luve, range(given.seed, given.seed + given.count), scratch)


if __name__ == '__main__':
    sys.exit(main())
