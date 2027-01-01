#!/usr/bin/env python3
"""Checks that minified Luau does what its source does. Needs luau and luau-compile, 0.751 or later.

usage: minify_check.py LUVE [--count N] [--seed N] [DIR]...

Every Luau file below each DIR is minified on its own, and the official compiler must make the same bytecode of
the result at -O1, and with --keep-types at -O2, but for:

  what goes                   locals and functions that nothing uses, so there can be fewer instructions
  a faster spelling           `t["a"]` and `(f)(x)` keep Luau from using what it knows of globals, and `{["a"] = 1}`
                              from copying a template. So there the result may have other instructions of these
                              kinds, but never more of them
  without --keep-types        statements that are put together, as long as no more instructions come of it, and what
                              types tell the compiler: the notes on registers, the sizes of new tables, and
                              the order of a constant and a number in + and *

Then N random programs with casts, several values, constants, literals, parentheses and branches run before and
after --define, and must print the same. A seed always gives the same programs.

The exit status is 1 if anything differs. Files that luau-compile refuses are only counted.
"""
import argparse
import collections
import filecmp
import concurrent.futures
import os
import random
import re
import subprocess
import sys
import tempfile

NOTES = re.compile(rb'^[RU]\d+: .*\n|^REMARK .*\n', re.M)
TABLE_SIZE = re.compile(rb'(NEWTABLE R\d+) \d+')
CONSTANT_LAST = re.compile(rb'^((?:L\d+: )?)(ADD|MUL)K (R\d+) (R\d+) K\d+ \[(.*)\]\n', re.M)
CONSTANT_FIRST = re.compile(
    rb'^((?:L\d+: )?)LOAD(?:N (R\d+) (.*)|K (R\d+) K\d+ \[(.*)\])\n(ADD|MUL) (R\d+) (R\d+) (R\d+)\n', re.M)
DEFINED = {'DEV': 'false', 'MODE': '"test"', 'LEVEL': '2', 'NONE': 'nil'}


def run(*command):
    try:
        return subprocess.run(command, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, -1, b'', b'took over 60 seconds')


def bytecode(path, level):
    made = run('luau-compile', '--text', '-g0', level, path)
    return made.stdout if made.returncode == 0 else None


def without_type_hints(listing):
    """The listing, with `number + constant` and `constant + number` spelled the same and all other operands as
    they are. Types let the compiler swap those two, which takes one register less."""
    def constant_first(match):
        label, small, number, large, text, operator, to, left, right = match.groups()
        if left != (small or large):
            return match[0]
        return b'%s%s %s = %s and %s\n' % (label, operator, to, right, number or text)
    listing = TABLE_SIZE.sub(rb'\1', NOTES.sub(b'', listing))
    return CONSTANT_FIRST.sub(constant_first, CONSTANT_LAST.sub(rb'\1\2 \3 = \4 and \5\n', listing))


INSTRUCTION = re.compile(rb'^(?:L\d+: )?([A-Z][A-Z0-9]+) ', re.M)
FASTER = {b'GETTABLEKS', b'GETIMPORT', b'SETTABLEKS', b'LOADK', b'LOADN', b'LOADB', b'NEWTABLE', b'DUPTABLE', b'MOVE', b'GETUPVAL',
          b'FASTCALL', b'FASTCALL1', b'FASTCALL2', b'FASTCALL2K', b'FASTCALL3', b'FASTPCALL', b'CALL', b'CALLFB'}


def is_faster(before, after, kinds=FASTER):
    """Whether there are more instructions only of these kinds, or of any, and no more in all."""
    old, new = (collections.Counter(INSTRUCTION.findall(NOTES.sub(b'', listing))) for listing in (before, after))
    changed = {name for name in new if new[name] > old[name]}
    skipped = sum(new[name] - old[name] for name in changed if name.startswith(b'FAST'))
    return (kinds is None or changed <= kinds) and new.total() - skipped <= old.total()


def check_file(luve, path, scratch):
    source = {level: bytecode(path, level) for level in ('-O1', '-O2')}
    if source['-O1'] is None:
        return 'refused by luau-compile'
    faster = False
    # At -O2 the types also tell the compiler what to inline.
    for options, levels in (['--keep-types'], ('-O1', '-O2')), ([], ('-O1',)):
        out = os.path.join(scratch, re.sub(r'\W', '_', path) + '.luau')
        made = run(luve, 'minify', *options, '-o', out, path)
        if made.returncode:
            return f'FAILED {options}: {made.stderr.decode()}'
        for level in levels:
            before = source[level]
            after = bytecode(out, level)
            if after == before:
                continue
            if after is None:
                return f'BROKEN {options} {level}'
            if not options:
                before, after = without_type_hints(before), without_type_hints(after)
            if before != after:
                if not is_faster(before, after, FASTER if options else None):
                    return f'DIFFERENT {options} {level}'
                faster = True
        if bytecode(out, '-O0') is None and bytecode(path, '-O0') is not None:
            return f'BROKEN {options} -O0'
        again = run(luve, 'minify', *options, '-o', out + '.again', out)
        # What one rule leaves can be something for another, but with types no such rule is there.
        if again.returncode or os.path.getsize(out + '.again') > os.path.getsize(out):
            return f'LONGER {options} by minifying it again'
        if options and not filecmp.cmp(out, out + '.again', shallow=False):
            return f'CHANGED {options} by minifying it again'
        os.remove(out)
        os.remove(out + '.again')
    return 'faster' if faster else 'same'


class Program:
    """`names` are the variables in scope, all numbers. Every function returns two values."""

    def __init__(self, rnd):
        self.r = rnd
        self.names = ['n']
        self.count = 0

    def pick(self, *options):
        return self.r.choice(options)

    def fresh(self):
        self.count += 1
        return f'{self.pick("value", "item", "x", "T")}{self.count}'

    def constant(self):
        return self.pick('DEV', 'not DEV', 'MODE == "test"', '_G.LEVEL == 2', 'LEVEL ~= 2 or DEV', 'NONE', 'local_dev',
                         'not local_dev and MODE == "live"', '(DEV :: any)', 'say(n) > 0 and DEV', 'LEVEL < 3')

    def note(self):
        """A comment that must stay, even inside types and branches that go."""
        return self.pick(' ', ' ', ' ', ' -- Copyright\n', ' --[[ Copyright ]] ')

    def cast(self, text):
        return f'{text} ::{self.note()}{self.pick("number", "any", "typeof(n)", "{ [string]: (number) -> ...any }")}' if self.r.random() < .5 else text

    def number(self, depth=0):
        if depth > 2:
            return self.pick(*self.names, '1', '2.5', 'LEVEL')
        return self.pick(
            lambda: self.r.choice(self.names),
            lambda: str(self.r.randrange(9)),
            lambda: f'({self.cast(self.number(depth + 1))})',
            lambda: f'{self.number(3)} {self.pick("+", "-", "*")} {self.number(depth + 1)}',
            lambda: f'({self.choice(depth + 1)})',
            lambda: f'say({self.number(depth + 1)})',
            lambda: f'select("#", {self.many(depth + 1)})',
            lambda: f'#{{ {self.many(depth + 1)} }}',
            lambda: f'LEVEL ^ 2',
        )()

    def choice(self, depth):
        middle = f' elseif {self.constant()} then {self.number(depth)}' if self.r.random() < .4 else ''
        return f'if {self.constant()} then {self.number(depth)}{middle} else {self.number(depth)}'

    def many(self, depth=0):
        """What can be several values, with the last maybe cut down to one."""
        last = self.pick(f'two({self.number(depth + 1)})', '...', self.number(depth + 1), f'object:two<<number>>({self.number(3)})',
                         f'two<<{self.note()}number>>({self.number(3)})')
        return self.pick('', f'{self.number(depth + 1)}, ') + self.cast(last)

    def literal(self):
        return self.pick('1000000', '0x1F', '0.50', '0b101', '12_000', '1.5e-7', '0xffffffffffff', '100', '9007199254740993', '5.',
                         "'a'", '"b"', "'it\\'s'", "'\\065\\x42\\u{43}'", "'\\n\\n\\n\\n\\n'", '[[x\ny]]', "'\\0001'", "'\\z   q\\t'",
                         '[==[]]]==]', "'\\255'", 'true', 'false', 'nil',
                         "'a text that is long enough to be shared'", '"a text that is long enough to be shared"')

    def known(self, depth=0):
        """An expression that may be known from its literals, but cannot fail."""
        number = lambda: self.pick('1', '2', '10', '0.5', '(3)', '-4', '0', '(1 + 2)', '(7 // 2)', '100')
        if depth > 2:
            return self.pick(self.literal(), number())
        return self.pick(
            lambda: f'{number()} {self.pick(*"+-*/%", "//", "^", "<", "<=", ">", ">=", "==", "~=")} {number()}',
            lambda: f'not {self.pick("", "not ")}({self.known(depth + 1)})',
            lambda: f'({self.known(depth + 1)}) {self.pick("==", "~=", "and", "or")} ({self.known(depth + 1)})',
            lambda: f'{self.literal()} {self.pick("and", "or")} {self.spelled(depth + 1)}',
            lambda: f'if {self.literal()} then {self.spelled(depth + 1)} else {self.spelled(depth + 1)}',
            lambda: f'-({number()})',
        )()

    def grouped(self, depth=0):
        """Numbers with parentheses, where each can change what is added up first."""
        if depth > 3:
            return self.pick(*self.names, '3', '(0.1)', '-2')
        inner = lambda: self.grouped(depth + 1)
        return self.pick(
            lambda: f'({inner()} {self.pick(*"+-*/", "^")} {inner()})',
            lambda: f'({inner()}) {self.pick(*"+-*/", "^")} {inner()}',
            lambda: f'(-({inner()}))', lambda: f'-({inner()})', lambda: f'({inner()})',
            lambda: f'(if {self.pick(*self.names)} > 2 then {inner()} else {inner()})',
            lambda: f'(two({inner()}))', lambda: f'(#(tostring({inner()})))')()

    def spelled(self, depth=0):
        if depth > 2:
            return self.pick(self.literal(), self.pick(*self.names))
        inner = lambda: self.spelled(depth + 1)
        return self.pick(
            self.literal, lambda: self.known(depth + 1), self.grouped, lambda: f'({inner()})', lambda: f'(two({inner()}))',
            lambda: f'(two)({inner()})', lambda: f'(tostring({inner()}) .. (tostring({inner()}) .. "s"))',
            lambda: f'show({{ {self.fields(depth)} }})', lambda: 'show({})', lambda: "two('text')",
            lambda: f"(object)['{self.pick('kind', 'end', 'type', 'a b')}']",
            lambda: f'(({inner()}) == ({inner()}) and (({inner()}) or {inner()}))')()

    def fields(self, depth):
        names = self.r.sample(['name', 'size', 'end', 'type', 'a b', 'kind', 'left', 'top', 'color', 'id'], self.r.randrange(1, 7))
        entry = lambda name: self.pick(f"['{name}'] = ", f"[('{name}')] = ", f'["{name}"] = ') + self.spelled(depth + 1)
        return ', '.join([entry(name) for name in names] + self.pick([], [], ['x = 1'], ['(two(1))'], ['two(2)', '(two(3)),']))

    def block(self, depth):
        kept = list(self.names)
        text = ''.join(self.statement(depth + 1) for _ in range(self.r.randrange(4)))
        self.names = kept
        return text

    def statement(self, depth=0):
        kind = self.r.randrange(18 if depth < 3 else 5)
        end = self.pick('\n', '\n', ';\n')
        if kind == 0:
            name = self.fresh()
            text = f'local {name}: number = {self.cast(self.number())}{end}'
            self.names.append(name)
            return text
        if kind == 1:
            return f'print({self.many()}){end}'
        if kind == 2:
            return f'n = {self.cast(self.number())}{end}(say :: any)({self.number()}){end}' if end != '\n' else f'n = {self.number()} :: any\n(say)(n)\n'
        if kind == 3:
            return f'type {self.fresh()}<K> ={self.note()}{{ [K]: typeof(n) }}{end}'
        if kind == 4:
            a, b = self.fresh(), self.fresh()
            return f'local {a}, {b}: any = {self.many()}{end}print({a}, {b}){end}'
        if kind == 5:
            text = f'if {self.constant()}{self.note()}then\n{self.block(depth)}'
            for _ in range(self.r.randrange(3)):
                text += f'elseif {self.constant()} then\n{self.block(depth)}'
            return text + self.pick('', f'else\n{self.block(depth)}') + f'end{end}'
        if kind == 6:
            return f'while {self.pick("DEV", "NONE", "local_dev")} do\n{self.block(depth)}end{end}'
        if kind == 7:
            name = self.fresh()
            kept = self.names
            self.names = ['n', name]
            text = f'local function f{name}<T>({name}: number, ...: T): ...any\n{self.block(depth)}return {self.many()}\nend{end}'
            self.names = kept
            return text + f'print(f{name}({self.number()}, 7, 8)){end}'
        if kind == 8:
            name = self.fresh()
            kept = list(self.names)
            self.names.append(name)
            text = f'for {name}: number = 1, {self.r.randrange(3)} do\n{self.block(depth)}end{end}'
            self.names = kept
            return text
        if kind in (10, 11, 12):
            return f'print({self.pick("", "1, ")}{self.spelled()}){end}'
        if kind == 13:
            return f'if {self.known()} then\n{self.block(depth)}' + self.pick('', f'else\n{self.block(depth)}',
                f'elseif {self.known()} then\n{self.block(depth)}') + f'end{self.pick(end, ";")}(print or say)({self.spelled()}){end}'
        if kind == 14:
            return f'while {self.pick("true", "(true)", "1 > 2", "not nil")} do\n{self.block(depth)}break end{end}'
        if kind in (15, 16):
            return self.unused(depth) + end
        if kind == 17:
            name = self.fresh()
            kept = self.names
            self.names = ['n', 'self.at', 'self.at', name]
            inner = self.pick('', 'local function inner() return self.at end print(inner())\n',
                              'local other = { at = 1 } function other:get() return self.at + self.at, self end print((other:get()))\n')
            text = f'function object:m{name}({name}{self.pick(": number, ...: any", ", ...")})\n{inner}{self.block(depth)}return self.at, {name}\nend{end}'
            self.names = kept
            return text + f'print(object:m{name}({self.number()}, 1)){end}'
        return f'do\n{self.block(depth)}end{end}'

    def unused(self, depth):
        """Declarations that nothing names, or only one of the others."""
        a, b, c = self.fresh(), self.fresh(), self.fresh()
        value = lambda: self.pick(self.literal(), self.spelled(depth), f'say({self.number()})', f'(two({self.number()}))', 'object.two', 'n', '{ n, k = n }',
                                  f'not {self.pick(*self.names)}', f'function(...) return {self.number()} end', 'missing_global', f'n == {self.literal()}')
        return self.pick(
            lambda: f'local {a} = {value()}',
            lambda: f'local {a}, {b} = {value()}, {value()}',
            lambda: f'local {a}; local {b} = {value()};(print or say)({self.number()})',
            lambda: f'local function {a}() return {a}() end local function {b}(...) {self.block(depth)}return {a}, {b} end local {c} = {{ {b} }}',
            lambda: f'local {a} = {{}} local function {b}() {a}.x = 1 end {a}.y = {self.number()} for k in {a} do print(k) end',
        )()

    def text(self):
        head = ('local local_dev: boolean = _G.DEV == true\nlocal n = 3\n'
                 'local function say(x: number): number print("say", x) return x end\n'
                 'local function two(x: any): (any, any) return x, "second" end\n'
                 'local function show(t) local r = {} for k, v in t do r[#r + 1] = tostring(k) .. "=" .. tostring(v) end return table.concat(r, ",") end\n'
                 'local object = { at = 7 } function object:two<T>(x: T): (T, T) return x, x end\n')
        return head + ''.join(self.statement() for _ in range(12)) + 'print(n, ...)\n'


def run_defined(path):
    """Runs a program where the globals have the values that --define gives them. It may not set them itself."""
    with open(path) as file:
        text = file.read()
    setup = ''.join(f'{name} = {value}\n' for name, value in DEFINED.items()) + '_G = { DEV = DEV, LEVEL = LEVEL }\n'
    with open(path + '.run.luau', 'w') as file:
        file.write(setup + text)
    return run('luau', path + '.run.luau')


def check_program(luve, seed, scratch):
    path = os.path.join(scratch, f'{seed}.luau')
    text = Program(random.Random(seed)).text()
    with open(path, 'w') as file:
        file.write(text)
    before = run_defined(path)
    if before.returncode:
        return f'BROKEN GENERATOR, seed {seed}: {before.stderr.decode()[:300]}\n{text}'
    out = os.path.join(scratch, f'{seed}.min.luau')
    options = [part for name, value in DEFINED.items() for part in ('--define', f'{name}={value}')]
    made = run(luve, 'minify', *options, '-o', out, path)
    if made.returncode:
        return f'FAILED, seed {seed}: {made.stderr.decode()}\n{text}'
    after = run_defined(out)
    if (after.returncode, after.stdout) != (0, before.stdout):
        return f'DIFFERENT, seed {seed}: {after.stderr.decode()[:300]}\n{text}'
    with open(out) as file:
        if file.read().count('Copyright') != text.count('Copyright'):
            return f'LOST A NOTICE, seed {seed}\n{text}'
    return 'same'


def main():
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument('luve')
    parser.add_argument('--count', type=int, default=500)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('directories', nargs='*')
    given = parser.parse_args()
    luve = os.path.abspath(given.luve)
    files = [os.path.join(path, name) for directory in given.directories for path, _, names in os.walk(directory)
             for name in sorted(names) if name.endswith(('.lua', '.luau')) and not name.endswith('.d.luau')]
    failed = False
    with tempfile.TemporaryDirectory() as scratch, concurrent.futures.ThreadPoolExecutor(2) as workers:
        for what, results in (
            ('files', zip(files, workers.map(lambda path: check_file(luve, path, scratch), files))),
            ('programs', ((seed, check_program(luve, seed, scratch)) for seed in range(given.seed, given.seed + given.count))),
        ):
            counts = collections.Counter()
            for name, result in results:
                counts[result.split(',')[0].split(':')[0]] += 1
                if result != 'same' and result[0].isupper():
                    failed = True
                    if sum(counts.values()) - counts['same'] - counts['faster'] <= 5:
                        print(name, result)
            print(what, dict(counts))
    return failed


if __name__ == '__main__':
    sys.exit(main())
