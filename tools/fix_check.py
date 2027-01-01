#!/usr/bin/env python3
"""Checks that `luve lint --fix` never changes what Luau does. Needs luau and luau-compile, 0.751 or later.

usage: fix_check.py LUVE [--count N] [--seed N] [--show] [DIR]...

Every DIR is copied and fixed, first without the rule for unused variables and that for UDim2, and then with all
rules. The official compiler must make the same bytecode of each file after the first. What only the second
changes is counted, and shown with --show, as less code can only be compared by reading or running it.

Then N random programs with every kind of binding, used or not, conditions in parentheses, @native and UDim2 run
before and after, and must print the same. A seed always gives the same programs. The fixes may remove no function
and no comment.

For every tenth of them, the language server is asked for its code actions at each binding, for some random ranges
and for the whole file. What each makes of the program must print the same too. A corrected name and a shorter call
of UDim2, which are for the user to judge, must only be valid Luau.

Fixing a second time must change nothing. The exit status is 1 if anything is wrong.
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
import sys
import tempfile

from lsp import CAPABILITIES, Client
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

    def binding(self, *values):
        """A condition that declares a variable, and a statement that uses it or not."""
        name = self.fresh()
        condition = f'{self.pick("local", "const")} {name}{self.pick("", ": any")} = {self.pick(*values)}'
        return self.pick(condition, condition, f'{condition} --[[ it ]]'), self.pick('', f'print({name})\n', f'local function g{name}() return {name} end\n')

    def bound(self, depth, end):
        """A statement with variables that are not declared by a statement of their own."""
        value = ('1', 'nil', '{}', 'DEV', '"text"', 'n + 1', 'say(n)', 'two(n)', 'function() return 1 end', '(...)')
        kind = self.r.randrange(7)
        if kind == 0:
            (one, use), (other, other_use) = self.binding(*value), self.binding(*value)
            return f'if {one} then\n{use}{self.block(depth)}elseif {other} then {other_use} else print(1) end{end}'
        if kind == 1:
            condition, use = self.binding(*value)
            return f'while {condition} do\n{use}{self.block(depth)}break\nend{end}'
        if kind == 2:
            (one, use), (other, _) = self.binding(*value), self.binding(*value)
            used = self.pick('1', re.search(r'\b(?:local|const) (\w+)', one)[1])
            return f'print(if {one} then {used} elseif {other} then 2 else 3){end}'
        a, b = self.fresh(), self.fresh()
        if kind == 3:
            return f'for {a}, {b} in {{ n, 2 }} do {self.pick("", f"print({a})", f"print({b})")} end{end}'
        if kind == 4:
            return f'for {a} = 1, {self.pick("2", "n", "0")} do {self.pick("", f"print({a})")} local {b} = 1 end{end}'
        if kind == 5:
            return f'repeat {self.pick("local", "const")} {a} = {self.pick(*value)} local {b} = 1 until {self.pick("true", f"({a} or true)", f"not DEV or {b}")}{end}'
        return f'const {a} = {self.pick(*value)}{end}const function {b}({self.fresh()}, ...) return {self.pick("1", "...", a)} end{end}'

    def statement(self, depth=0):
        kind = self.r.randrange(11)
        if kind > 8 and depth < 3:
            return self.bound(depth, self.pick('\n', ';\n', ' '))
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


def printed(name, text, scratch):
    path = os.path.join(scratch, name)
    with open(path, 'w') as file:
        file.write(HOST + text)
    made = run('luau', path)
    return made.returncode, re.sub(rb'0x[0-9a-f]+', b'', made.stdout), re.sub(rb'.*?:\d+: ', b'', made.stderr.split(b'\n')[0])


def written(text):
    """What no fix may remove: functions and comments."""
    return [len(re.findall(rf'(?<!\w){word}', text)) for word in (r'function\b', '--')]


def check_programs(luve, seeds, scratch):
    root = os.path.join(scratch, 'programs')
    os.mkdir(root)
    before = {f'{seed}.luau': Messy(random.Random(seed)).text() for seed in seeds}
    for name, text in before.items():
        with open(os.path.join(root, name), 'w') as file:
            file.write(text)
    actions = offered(luve, root, {name: before[name] for name in list(before)[::10]})
    after, fixed = fix(luve, root, PLAIN | LESS, {})

    def check(name):
        then, now = printed(name, before[name], scratch), printed(name, after[name].decode(), scratch)
        if then[0]:
            return f'BROKEN GENERATOR, {name}: {then[2]}\n{before[name]}'
        if then != now:
            return f'DIFFERENT, {name}: {now[2]}\n{before[name]}\n---\n{after[name].decode()}'
        if written(before[name]) != written(after[name].decode()):
            return f'REMOVED, {name}\n{before[name]}\n---\n{after[name].decode()}'
        return ''

    def check_action(numbered):
        number, (name, title, text) = numbered
        made = printed(f'{number}-{name}', text, scratch)
        compiled = run('luau-compile', '--null', os.path.join(scratch, f'{number}-{name}')).returncode == 0
        if title.startswith(('Change ', 'Use UDim2.')) and compiled or made == printed(f'{number}-{name}', before[name], scratch):
            return ''
        return f'DIFFERENT, {name} after "{title}": {made[2]}\n{before[name]}\n---\n{text}'

    with concurrent.futures.ThreadPoolExecutor(8) as workers:
        wrong = [result for result in workers.map(check, before) if result]
        wrong_actions = [result for result in workers.map(check_action, enumerate(actions)) if result]
    print(f'programs {fixed} {len(before) - len(wrong)} of {len(before)} print the same')
    kinds = collections.Counter(re.split("['0-9]", title)[0].strip() for _, title, _ in actions)
    print(f'actions {dict(kinds)} {len(actions) - len(wrong_actions)} of {len(actions)} print the same')
    print(*wrong[:3], *wrong_actions[:3], sep='\n')
    return bool(wrong or wrong_actions)


def offered(luve, root, programs):
    """Each program after each action that changes it: its name, the title of the action, and the text."""
    with open(os.path.join(root, 'luve.jsonc'), 'w') as file:
        file.write(settings(PLAIN | LESS, {}))
    capabilities = CAPABILITIES | {'workspace': {'workspaceEdit': {'documentChanges': True}}}
    client = Client(luve, root, capabilities)
    found = {}
    for name, text in programs.items():
        client.open(name, text)
        rnd = random.Random(name)
        bindings = [match.start(1) for match in re.finditer(r'\b(?:local|const|for)(?: function)? (\w)', text)]
        tokens = [match.span() for match in re.finditer(r'\w+|[^\s\w]', text)]
        ranges = [(at, at) for at in bindings] + [(0, len(text))]
        for _ in range(30):
            first = rnd.randrange(len(tokens))
            ranges.append((tokens[first][0], tokens[min(first + rnd.randrange(12), len(tokens) - 1)][1]))
        for start, end in ranges:
            kinds = ['quickfix', 'refactor', 'source.fixAll'] if start == 0 else ['quickfix', 'refactor']
            answer = client.request('textDocument/codeAction', {
                'textDocument': {'uri': client.uri(name)}, 'range': {'start': position(text, start), 'end': position(text, end)},
                'context': {'diagnostics': [], 'only': kinds},
            })
            for action in answer['result']:
                edits = [edit for change in action['edit']['documentChanges'] for edit in change['edits']]
                found[name, edited(text, edits)] = action['title']
    return [(name, title, text) for (name, text), title in found.items()]


def position(text, at):
    return {'line': text.count('\n', 0, at), 'character': at - (text.rfind('\n', 0, at) + 1)}


def edited(text, edits):
    """The text, which is ASCII, after edits that do not overlap."""
    starts = [0] + [match.end() for match in re.finditer('\n', text)]
    places = [[starts[edit['range'][end]['line']] + edit['range'][end]['character'] for end in ('start', 'end')] for edit in edits]
    for (start, end), edit in sorted(zip(places, edits), key=lambda item: item[0], reverse=True):
        text = text[:start] + edit['newText'] + text[end:]
    return text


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
