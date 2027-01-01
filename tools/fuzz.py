#!/usr/bin/env python3
"""Makes small valid programs, and checks what must hold for any program.

The same seed always gives the same program. For each:

  analyze  does not crash or hang, reports the same for the program in one file and split over several that
           require each other, and the same whichever files are named and in whichever order
  format   accepts the program, gives text that it leaves alone when run again, and keeps every token but
           separators, each at one of several line widths

A failure is shrunk and printed, and the exit status is then 1.
"""
import argparse
import collections
import json
import os
import random
import re
import subprocess
import sys
import tempfile

BATCH = 250
TIMEOUT = 20
SHOWN = 5
LINE_WIDTHS = [20, 40, 60, 80, 100, 100]

# ---- Programs that mean something, as statements that belong to modules ----


class Statement:
    """`text` refers to a type T of module M as `M:T`, and `name` is what other statements need it for. Each line
    between the first and the last can go if it is `loose`."""

    def __init__(self, module, text, name=None, needs=(), loose=False):
        self.module, self.text, self.name, self.needs, self.loose = module, text, name, set(needs), loose


# Each has a line that only reports something while the type of the function is known. No caller can change that.
OPEN = {
    'wrap': '(x)\n\treturn { value = x }\nend\nlocal _NAME: never = NAME',
    'same': '(x)\n\treturn x\nend\nlocal _NAME: never = NAME',
    'apply': '(g, x)\n\treturn g(x)\nend',
    'first': '(a, _b)\n\treturn a\nend\nlocal _NAME: never = NAME',
}
OPEN_CALL = re.compile(rf'\b[ABC]\.((?:{"|".join(OPEN)})\d+)\(')


class Library:

    def __init__(self, rnd):
        self.r = rnd
        self.statements = []
        self.functions = []  # (module, name, parameter types, whether the last repeats)
        self.classes = []  # (module, name, value type, methods as (name, parameter type))
        self.records = []  # (module, name, field names and types)
        self.users = []  # (module, name) of functions whose parameter has no type
        self.open = {kind: [] for kind in OPEN}  # (module, name) of functions without any types
        self.kept = {}  # The name of each module's table that its functions fill
        self.count = 0

    def fresh(self, prefix):
        self.count += 1
        return f'{prefix}{self.count}'

    def add(self, module, text, name=None, needs=(), loose=False):
        self.statements.append(Statement(module, text, name, needs, loose))

    def value(self, kind):
        return {
            'number': self.r.choice(['1', '2.5', '#"abc"', '3 + 4']),
            'string': self.r.choice(['"a"', '`b{1}`', '"c" .. "d"']),
            'boolean': self.r.choice(['true', '1 < 2']),
            '{number}': '{ 1, 2 }',
            'number?': self.r.choice(['nil', '7']),
            '(number) -> string': 'function(n: number): string return "x" end',
        }[kind]

    def kind(self):
        return self.r.choice(['number', 'string', 'boolean', '{number}', 'number?', '(number) -> string'])

    def define(self, m):
        shape = self.r.randrange(7)
        if shape > 4:
            kind = self.r.choice(list(OPEN))
            name = self.fresh(kind)
            self.add(m, f'local function {name}{OPEN[kind].replace("NAME", name)}\n{m}.{name} = {name}', name)
            self.open[kind].append((m, name))
        elif shape == 0:
            self.define_class(m)
        elif shape == 1:
            name = self.fresh('Record')
            fields = {f'f{i}': self.kind() for i in range(self.r.randrange(1, 4))}
            body = ', '.join(f'{field}: {kind}' for field, kind in fields.items())
            self.add(m, f'export type {m}:{name} = {{ {body} }}', name)
            self.records.append((m, name, fields))
        elif shape == 2:
            name = self.fresh('generic')
            self.add(m, f'function {m}.{name}<T>(x: T, y: T): {{T}}\n\treturn {{ x, y }}\nend', name)
            self.functions.append((m, name, ['number', 'number'], False))
        elif shape == 3 and self.records:
            owner, record, fields = self.r.choice(self.records)
            name = self.fresh('take')
            self.add(m, f'function {m}.{name}(r: {owner}:{record})\n\treturn r.{self.r.choice(list(fields))}\nend', name, [record])
        else:
            name = self.fresh('f')
            kinds = [self.kind() for _ in range(self.r.randrange(4))]
            repeats = self.r.random() < 0.2
            parameters = [f'p{i}: {kind}' for i, kind in enumerate(kinds)] + (['...: string'] if repeats else [])
            result = 'p0' if kinds else '...' if repeats else '0'
            self.add(m, f'function {m}.{name}({", ".join(parameters)})\n\treturn {result}\nend', name)
            self.functions.append((m, name, kinds, repeats))

    def define_class(self, m):
        name = self.fresh('Class')
        generic = self.r.random() < 0.6
        kind = 'T' if generic else self.kind()
        head = '<T>' if generic else ''
        lines = [f'local {name} = {{}}',
                 f'export type {m}:{name}{head} = typeof(setmetatable({{}} :: {{ value: {kind} }}, {{}} :: typeof({{ __index = {name} }})))',
                 f'function {name}.new{head}(v: {kind}): {m}:{name}{head}', '\treturn nil :: any', 'end',
                 f'{m}.{name} = {name}']
        self.add(m, '\n'.join(lines), name)
        methods = []
        for _ in range(self.r.randrange(1, 4)):
            method, parameter = self.fresh('m'), self.r.choice([kind, 'number'])
            result = self.r.choice(['', '\treturn self.value\n', '\treturn v\n'])
            self.add(m, f'function {name}.{method}{head}(self: {m}:{name}{head}, v: {parameter})\n{result}end', method, [name])
            methods.append((method, 'number' if parameter == 'T' else parameter))
        self.classes.append((m, name, 'number' if generic else kind, methods))

    def argument(self, kind):
        """Mostly right, sometimes wrong, and sometimes what is known only of a parameter without a type."""
        dice = self.r.random()
        if dice < 0.25:
            return 'p:GetValue()'
        if dice < 0.35:
            return 'p.field'
        return self.value(self.kind() if dice < 0.5 else kind)

    def result(self, needs, item):
        """A value that went through functions without types. What is kept is of one kind, as two kinds make the table one of any."""
        value = self.r.choice([item, '1'])
        for _ in range(self.r.randrange(1, 3)):
            kind = self.r.choice([kind for kind, known in self.open.items() if known] or [None])
            if not kind:
                return value
            owner, name = self.r.choice(self.open[kind])
            needs.append(name)
            value = {
                'wrap': f'{owner}.{name}({value}).value',
                'same': f'{owner}.{name}({value})',
                'apply': f'{owner}.{name}(function(_z) return {value} end, {value})',
                'first': f'{owner}.{name}({value}, {item})',
            }[kind]
        return value

    def fill(self, m, lines, needs):
        if m not in self.kept:
            self.kept[m] = self.fresh('kept')
            self.add(m, f'local {self.kept[m]} = {{}}', self.kept[m])
        table = self.kept[m]
        needs.append(self.kept[m])
        shape = self.r.randrange(4)
        if shape == 0:
            lines.append(f'{table}.k{self.r.randrange(3)} = {self.result(needs, "1")}')
        elif shape == 1:
            lines.append(f'table.insert({table}, {self.result(needs, "1")})')
        else:
            lines.append(f'for _, i in {table} do local _ = {self.result(needs, "i")} end')

    def use(self, m):
        lines, needs = [], []
        for _ in range(self.r.randrange(1, 5)):
            shape = self.r.randrange(8)
            if shape == 7:
                field = self.r.choice(['field', 'other'])
                lines.append(f'p.{field} = {self.r.choice(["{}", "1"])}')
                for _ in range(self.r.randrange(1, 4)):
                    lines.append(f'p.{field} = {self.r.choice(["p.make()", "p.more", "1"])} {self.r.choice(["or", "and"])} p.{field}')
            elif shape > 4:
                self.fill(m, lines, needs)
            elif shape == 0 and self.functions:
                owner, name, kinds, repeats = self.r.choice(self.functions)
                given = [self.argument(kind) for kind in kinds]
                change = self.r.random()
                if change < 0.25:
                    given += ['8', '9']
                elif change < 0.35:
                    given = given[:-1]
                lines.append(f'{owner}.{name}({", ".join(given)})')
                needs.append(name)
            elif shape == 1 and self.classes:
                owner, name, kind, methods = self.r.choice(self.classes)
                method, parameter = self.r.choice(methods)
                made = f'{owner}.{name}.new({self.value(kind)})'
                lines.append(f'{made}:{method}({self.argument(parameter)})')
                needs += [name, method]
            elif shape == 2 and self.records:
                owner, name, fields = self.r.choice(self.records)
                body = ', '.join(f'{field} = {self.value(self.kind() if self.r.random() < 0.1 else kind)}' for field, kind in fields.items())
                local = self.fresh('_r')
                lines.append(f'local {local}: {owner}:{name} = {{ {body} }}')
                if self.r.random() < 0.6:
                    lines.append(f'local _{local} = {local}.{self.r.choice(list(fields) + ["missing"])}')
                needs.append(name)
            elif shape == 3 and self.classes:
                owner, name, kind, _ = self.r.choice(self.classes)
                local = self.fresh('_c')
                lines.append(f'local {local} = {owner}.{name}.new({self.value(kind)})')
                lines.append(f'if {local}.value then {local}.value = {self.value(kind)} end')
                needs.append(name)
            elif shape == 4 and self.users:
                owner, name = self.r.choice(self.users)
                kind = self.kind()
                method = f'function(self: any): {kind} return {self.value(kind)} end'
                given = f'{{ field = {self.value(self.kind())}, GetValue = {method} }}'
                lines.append(f'{owner}.{name}({given if self.r.random() < 0.8 else ""})')
                needs.append(name)
        if lines:
            chance = self.r.choice([0, 0.5, 1])
            # A line with a local has to stay visible to the next one.
            body = ''.join(f'\tif p then {line} end\n' if 'local' not in line and ' then ' not in line and self.r.random() < chance
                           else f'\t{line}\n' for line in lines)
            name = self.fresh('use')
            self.add(m, f'function {m}.{name}(p)\n{body}end', name, needs, loose=True)
            # Whether a call misses a field of such a parameter still depends on where the function is.
            if 'p.field = ' not in body and 'p.other = ' not in body:
                self.users.append((m, name))


def make_modules(rnd):
    library = Library(rnd)
    names = ['A', 'B', 'C'][:rnd.randrange(2, 4)]
    for index, module in enumerate(names):
        for _ in range(rnd.randrange(1, 4) if index < len(names) - 1 else rnd.randrange(2)):
            library.define(module)
        for _ in range(rnd.randrange(1, 3) if index else 0):
            library.use(module)
    return library.statements


TYPE_NAME = re.compile(r'\b([ABC]):([A-Z]\w+)')


def one_file(statements):
    """The text, and which statement and line of it each line is."""
    lines, places, seen = ['--!strict'], [None], []
    for number, statement in enumerate(statements):
        if statement.module not in seen:
            seen.append(statement.module)
            lines.append(f'local {statement.module} = {{}}')
            places.append(None)
        # Inference follows a local function further than one that a field holds.
        text = OPEN_CALL.sub(r'\1(', statement.text)
        for at, line in enumerate(TYPE_NAME.sub(r'\1_\2', text).replace('export type', 'type').split('\n')):
            lines.append(line)
            places.append((number, at))
    return {'one.luau': '\n'.join(lines) + '\n'}, {'one.luau': places}


def split_files(statements):
    files, places = {}, {}
    for module in sorted({statement.module for statement in statements}):
        own = [(number, s) for number, s in enumerate(statements) if s.module == module]
        text = '\n'.join(s.text for _, s in own)
        lines, where = ['--!strict'], [None]
        for other in 'ABC':
            if other != module and re.search(rf'\b{other}[.:]', text):
                lines.append(f'local {other} = require("./{other}")')
        lines.append(f'local {module} = {{}}')
        where += [None] * (len(lines) - 1)
        for number, statement in own:
            def named(match):
                return match[2] if match[1] == module else f'{match[1]}.{match[2]}'
            for at, line in enumerate(TYPE_NAME.sub(named, statement.text).split('\n')):
                lines.append(line)
                where.append((number, at))
        files[f'{module}.luau'] = '\n'.join(lines + [f'return {module}']) + '\n'
        places[f'{module}.luau'] = where
    return files, places


# ---- Text that only has to parse, with every token spaced at random ----

# A mark for any space between tokens, and marks around the hole of an interpolated string.
ANY, HOLE, END = '\x00', '\x01', '\x02'


def spaced(*parts):
    return ANY.join(part for part in parts if part)


class Syntax:
    def __init__(self, rnd):
        self.r = rnd

    def pick(self, *choices):
        return self.r.choice(choices)

    def name(self):
        return self.pick('a', 'b', 'value', 'self', 'callback', 'instance', 'n' + 'x' * self.r.randrange(24))

    def items(self, make, most, separator=','):
        return f'{ANY}{separator}{ANY}'.join(make() for _ in range(self.r.randrange(most + 1)))

    def access(self):
        return self.pick('', '', 'read', 'write')

    def type(self, depth):
        if depth <= 0 or self.r.random() < 0.3:
            return self.pick('number', 'string', 'any', 'nil', '"lit"', 'A.B', 'T?')
        shape = self.r.randrange(7)
        if shape < 2:
            operator = self.pick('|', '&')
            first = operator if self.r.random() < 0.4 else ''
            members = [self.pick('A', 'B', 'number', 'nil', f'{{ {self.name()}: T }}') for _ in range(self.r.randrange(1 if first else 2, 5))]
            return spaced(first, f'{ANY}{operator}{ANY}'.join(members))
        if shape == 2:
            return spaced('(', self.items(lambda: self.type(depth - 1), 3), ')', '->', self.pick('()', 'T', '(A, B)'))
        if shape == 3:
            key = lambda: spaced(self.access(), self.pick(self.name(), self.name(), '["key"]'))
            return spaced('{', self.items(lambda: spaced(key(), ':', self.type(depth - 1)), 3, self.pick(',', ';')), '}')
        if shape == 4:
            return spaced('Foo', '<', self.type(depth - 1), '>')
        if shape == 5:
            key = self.pick('', '', spaced('[', self.type(depth - 1), ']', ':'))
            return spaced('{', self.access(), key, self.type(depth - 1), '}')
        return spaced('(', self.type(depth - 1), ')')

    def expression(self, depth):
        if depth <= 0 or self.r.random() < 0.2:
            return self.pick(self.name(), '42', '0xff', "'s'", '"a\\nb"', '[[long]]', 'nil', 'true')
        less = depth - 1
        shape = self.r.randrange(11)
        if shape == 0:
            return spaced(self.expression(less), self.pick('+', '..', '==', 'and', 'or', '<', '//', '^'), self.expression(less))
        if shape == 1:
            return spaced(self.pick('not', '-', '#'), self.pick(self.name(), '(' + ANY + self.expression(less) + ANY + ')'))
        if shape == 2:
            return spaced('{', self.items(lambda: self.field(less), 4, self.pick(',', ';')), '}')
        if shape == 3:
            return self.function(less)
        if shape == 4:
            return spaced('if', self.expression(less), 'then', self.expression(less), 'else', self.expression(less))
        if shape == 5:
            return spaced('(', self.name(), '::', self.type(2), ')')
        if shape in (6, 7):
            hole = self.pick(self.name(), f'{self.name()} :: {self.type(2)}', f'f<<{self.type(2)}>>()', self.expression(less))
            return f'`text {{{HOLE}{hole}{END}}} more`'
        return self.call(less)

    def field(self, depth):
        value = self.expression(depth)
        return self.pick(value, spaced(self.name(), '=', value), spaced('[', self.name(), ']', '=', value))

    def call(self, depth):
        target = self.name() + ''.join(self.pick('.', ':m().') + self.name() for _ in range(self.r.randrange(4)))
        return f'{target}({ANY}{self.items(lambda: self.expression(depth), 4)}{ANY})'

    def function(self, depth, name=''):
        parameter = lambda: self.pick(self.name(), spaced(self.name(), ':', self.type(depth)))
        result = spaced(':', self.type(1)) if self.r.random() < 0.2 else ''
        return spaced('function', name, '(', self.items(parameter, 3), ')', result, self.block(depth), 'end')

    def block(self, depth):
        return ANY.join(self.statement(depth) for _ in range(self.r.randrange(3)))

    def statement(self, depth):
        shape, less = self.r.randrange(9), depth - 1
        if shape == 0:
            return spaced('local', self.name(), ':', self.type(3), '=', self.expression(depth)) + ';'
        if shape == 1:
            return spaced('type', 'T' + self.name(), '=', self.type(3)) + ';'
        if shape == 2:
            return spaced(self.name(), self.pick('=', '+=', '..='), self.expression(depth)) + ';'
        if depth <= 0 or shape < 5:
            return self.call(depth) + ';'
        if shape == 5:
            return spaced('if', self.expression(less), 'then', self.block(less), self.pick('', spaced('else', self.block(less))), 'end')
        if shape == 6:
            return spaced('for', 'i', ',', 'v', 'in', self.expression(less), 'do', self.block(less), 'end')
        if shape == 7:
            return spaced('while', self.expression(less), 'do', self.block(less), 'end')
        return spaced('local', self.function(less, 'f'))


def make_layout(rnd):
    syntax = Syntax(rnd)
    noise = rnd.choice([0, 0.02, 0.08, 0.3])
    comment = lambda: f'--[[{"c" * rnd.choice([1, 1, rnd.randrange(1, 40)])}]]'
    pieces = []
    for statement in [syntax.statement(3) for _ in range(rnd.randrange(1, 4))]:
        depth = 0
        for part in re.split(f'([{ANY}{HOLE}{END}])', statement) + ['\n']:
            if part == HOLE:
                depth += 1
                pieces.append(rnd.choice([' ', '']))
            elif part == END:
                depth -= 1
            elif part != ANY:
                # Two braces in a row are an error in a string.
                if pieces and pieces[-1] == '' and part.startswith('{'):
                    pieces[-1] = ' '
                pieces.append(part)
            else:
                dice = rnd.random()
                # Holes are few and short, and spaced by rules of their own, so they get more comments.
                if dice < (noise * 4 if depth else noise):
                    pieces.append(f' {comment()} ' if depth or dice < noise * 0.7 else ' -- c\n')
                else:
                    pieces.append(rnd.choice([' ', ' ', '  '] if depth else [' ', ' ', ' ', '  ', '\n']))
    return pieces


# ---- Running and checking ----

class Failure(Exception):
    """`kind` is what stays the same while the program is shrunk."""

    def __init__(self, kind, detail):
        super().__init__(kind)
        self.kind, self.detail = kind, detail


def write(root, files):
    for path, text in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w', encoding='utf8', newline='') as file:
            file.write(text)


def run(command, cwd):
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Failure('hang', f'{command[1]} did not finish in {TIMEOUT} s')
    return done


def analyze(binary, cwd, paths):
    """What is reported about each path, as (line, code, message)."""
    done = run([binary, 'analyze', '--output-format', 'json', *paths], cwd)
    if done.returncode not in (0, 1):
        first = done.stderr.strip().split('\n')[0]
        raise Failure('crash: ' + re.sub(r'\d+', 'N', first), f'exit status {done.returncode}\n{done.stderr[:1500]}')
    found = {path: [] for path in paths}
    for file in json.loads(done.stdout)['files']:
        for report in file['diagnostics']:
            if report['code'] == 'incomplete-analysis':
                # Programs as small as these never reach a limit, so inference has left something unsolved.
                raise Failure('incomplete-analysis', f'{file["path"]}: {report["message"]}')
            found[file['path']].append((report['range']['start']['line'], report['code'], report['message']))
    return {path: sorted(reports) for path, reports in found.items()}


def luau_analyze(oracle, cwd, paths):
    done = run([oracle, '--formatter=gnu', *(os.path.join(cwd, path) for path in paths)], cwd)
    found = {path: set() for path in paths}
    for path, line, code, message in re.findall(r'^(.+?\.luau):(\d+)\.[\d.-]+: (\w+): (.*)$', done.stdout + done.stderr, re.M):
        found[os.path.relpath(path, cwd)].add((int(line) - 1, code, message))
    return found


def by_statement(reports, places, folder):
    """Reports as (statement, line in it, code). Those about the lines that join modules have no counterpart."""
    found = collections.Counter()
    for path, where in places.items():
        for line, code, _ in reports[f'{folder}/{path}']:
            if line < len(where) and where[line]:
                found[(*where[line], code)] += 1
    return found


def check_modules(binary, oracle, batch, root):
    """The failures in a batch of {seed: statements}. Raises one that could be of any program."""
    texts, forms = {}, {}
    for seed, statements in batch.items():
        one, split = one_file(statements), split_files(statements)
        forms[seed] = one, split
        for files, _ in (one, split):
            texts.update({f'{seed}/{path}': text for path, text in files.items()})
    write(root, texts)
    failed = {}
    together = analyze(binary, root, list(texts))
    backwards = analyze(binary, root, list(reversed(texts)))
    for letter in 'ABC':
        alone = [path for path in texts if path.endswith(f'/{letter}.luau')]
        for path, reports in (analyze(binary, root, alone) if alone else {}).items():
            if not reports == together[path] == backwards[path]:
                failed[int(path.split('/')[0])] = Failure('order', f'{path} alone: {reports}\nwith all others: {together[path]}\nin the opposite order: {backwards[path]}')
    for seed, ((_, one), (_, split)) in forms.items():
        a, b = by_statement(together, one, seed), by_statement(together, split, seed)
        if a == b:
            continue
        if oracle:
            theirs = luau_analyze(oracle, root, [path for path in texts if path.startswith(f'{seed}/')])
            if by_statement(theirs, one, seed) != by_statement(theirs, split, seed):
                continue
        lines = [f'{what}: {code} in line {at + 1} of {batch[seed][number].text!r}'
                 for what, extra in (('only in one file', a - b), ('only when split', b - a)) for number, at, code in extra]
        codes = sorted({code for extra in (a - b, b - a) for _, _, code in extra})
        failed[seed] = Failure(f'split: {codes[0]}', '\n'.join(lines))
    return failed


TOKEN = re.compile(r'--\[\[.*?\]\]|--[^\n]*|\[\[.*?\]\]|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|\w+|\S', re.S)


def tokens(text):
    """All but the separators and leading | and & that the formatter may add or drop."""
    return [token.rstrip() for token in TOKEN.findall(text) if token not in (',', ';', '|', '&')]


def check_format(binary, batch, root):
    """The failures in a batch of {seed: text}. Raises one that could be of any program."""
    paths = {f'{random.Random(seed).choice(LINE_WIDTHS)}/{seed}.luau': seed for seed in batch}
    write(root, {f'{width}/luve.jsonc': json.dumps({'format': {'lineWidth': width}}) for width in LINE_WIDTHS})
    write(root, {path: batch[seed] for path, seed in paths.items()})
    failed = {}
    done = run([binary, 'format', '--write', *paths], root)
    for path, reason in re.findall(r'^error: (\d+/\d+\.luau)[:\d]*:? (.*)', done.stderr, re.M):
        if path in paths:
            failed[paths.pop(path)] = Failure('format: ' + reason, done.stderr)
    if done.returncode != (2 if failed else 0):
        raise Failure('format: ' + re.sub(r'\d+', 'N', done.stderr.split('\n')[0]), done.stderr[:1500])
    if not paths:
        return failed
    unstable = run([binary, 'format', '--check', *paths], root)
    if unstable.returncode not in (0, 1):
        raise Failure('format: refuses its own output', unstable.stderr)
    for path, seed in paths.items():
        with open(os.path.join(root, path), encoding='utf8', newline='') as file:
            after = file.read()
        if path in unstable.stdout.split('\n'):
            failed[seed] = Failure('format: not stable', f'{path} became:\n{after}')
        elif tokens(batch[seed]) != tokens(after):
            failed[seed] = Failure('format: tokens changed', f'{path} became:\n{after}')
    return failed


def failures(check, batch):
    """{seed: failure}. Halves the batch if it is not known which program failed."""
    with tempfile.TemporaryDirectory(prefix='luau-fuzz') as root:
        try:
            return check(batch, os.path.realpath(root))
        except Failure as failure:
            whole = failure
    seeds = list(batch)
    if len(seeds) == 1:
        return {seeds[0]: whole}
    middle = len(seeds) // 2
    found = {}
    for half in (seeds[:middle], seeds[middle:]):
        found.update(failures(check, {seed: batch[seed] for seed in half}))
    if not found:
        whole.kind += ' (only together)'
        found[f'{seeds[0]} to {seeds[-1]}'] = whole
    return found


def shrink(pieces, still_fails, without):
    size = max(len(pieces) // 2, 1)
    while True:
        at, dropped = 0, False
        while at < len(pieces):
            fewer = without(pieces, at, size)
            if fewer and len(fewer) < len(pieces) and still_fails(fewer):
                pieces, dropped = fewer, True
            else:
                at += size
        if size == 1 and not dropped:
            return pieces
        size = max(size // 2, 1)


def without_statements(statements, at, size):
    """Also drops the statements that need those dropped, so that the program stays valid."""
    dropped = {s.name for s in statements[at:at + size]} - {None}
    kept = []
    for index, statement in enumerate(statements):
        if at <= index < at + size or statement.needs & dropped:
            dropped |= {statement.name} - {None}
        else:
            kept.append(statement)
    return kept


def without_lines(statements, at, size):
    """The lines of code that uses other modules can go one by one. `at` counts them over all statements."""
    kept, count = [], 0
    for statement in statements:
        lines = statement.text.split('\n')
        if statement.loose:
            inner = [line for i, line in enumerate(lines[1:-1], count) if not at <= i < at + size]
            count += len(lines) - 2
            lines = [lines[0], *inner, lines[-1]]
        kept.append(Statement(statement.module, '\n'.join(lines), statement.name, statement.needs, statement.loose))
    return kept


def shrink_modules(statements, still_fails):
    statements = shrink(statements, still_fails, without_statements)
    at = 0
    while at < sum(s.text.count('\n') - 1 for s in statements if s.loose):
        fewer = without_lines(statements, at, 1)
        if still_fails(fewer):
            statements = fewer
        else:
            at += 1
    return shrink(statements, still_fails, without_statements)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('binary', help='a build of luve')
    parser.add_argument('--seed', type=int, default=0, help='the first seed')
    parser.add_argument('--count', type=int, default=500, help='how many programs of each sort')
    parser.add_argument('--oracle', metavar='LUAU_ANALYZE', help='excuse what Luau itself reports differently when split')
    options = parser.parse_args()
    binary = os.path.realpath(options.binary)
    oracle = options.oracle and os.path.realpath(options.oracle)

    def modules_check(batch, root):
        return check_modules(binary, oracle, batch, root)

    def format_check(batch, root):
        return check_format(binary, {seed: text if isinstance(text, str) else ''.join(text) for seed, text in batch.items()}, root)

    kinds = collections.defaultdict(list)
    for start in range(options.seed, options.seed + options.count, BATCH):
        seeds = range(start, min(start + BATCH, options.seed + options.count))
        programs = {seed: make_modules(random.Random(seed)) for seed in seeds}
        layouts = {seed: make_layout(random.Random(seed)) for seed in seeds}
        for seed, failure in failures(modules_check, programs).items():
            kinds[failure.kind].append((seed, failure, programs.get(seed), modules_check))
        for seed, failure in failures(format_check, layouts).items():
            kinds[failure.kind].append((seed, failure, layouts.get(seed), format_check))
        for seed, failure in failures(format_check, {seed: one_file(s)[0]['one.luau'] for seed, s in programs.items()}).items():
            kinds[failure.kind].append((seed, failure, None, format_check))

    for kind, found in kinds.items():
        seeds = ', '.join(str(seed) for seed, *_ in found[:SHOWN])
        print(f'\n{kind}\n  {len(found)} programs, seeds {seeds}{" ..." if len(found) > SHOWN else ""}')
        seed, failure, pieces, check = found[0]
        if pieces:
            def still_fails(fewer):
                other = failures(check, {seed: fewer}).get(seed)
                return other is not None and other.kind == kind
            if check is modules_check:
                pieces = shrink_modules(pieces, still_fails)
                for path, text in {**one_file(pieces)[0], **split_files(pieces)[0]}.items():
                    print(f'-- {path}\n{text}', end='')
            else:
                print(''.join(shrink(pieces, still_fails, lambda all, at, size: all[:at] + all[at + size:])))
            failure = failures(check, {seed: pieces})[seed]
        print(failure.detail)
    if kinds:
        return 1
    print(f'{options.count} programs: no failure')
    return 0


if __name__ == '__main__':
    sys.exit(main())
