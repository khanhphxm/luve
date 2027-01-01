#!/usr/bin/env python3
"""Checks that minified Luau does everything in the order of its source. Needs luau and luau-compile, 0.751 or later.

usage: minify_order_check.py LUVE [--rule once|guard|join|literal]... [--count N] [--seed N]

For each rule, runs N random programs before and after minifying, at -O1 and -O2. They are aimed at the code that
the rule changes, and every step shows: a read, a write, a call, an operator and a comparison each print, can yield,
can fail, and can change the variables and tables that the code around them uses. Both must print the same, and
print the same errors but for their line. No result may have more instructions than its source at -O1. At -O2, Luau
can copy a function that got shorter to where it is called, or a loop that did, which is more code but not more to
run. Such programs are counted as "copied".

The exit status is 1 if anything differs. A seed always gives the same programs.
"""
import argparse
import collections
import concurrent.futures
import os
import random
import re
import subprocess
import sys
import tempfile

RULES = 'once', 'guard', 'join', 'literal'
INSTRUCTION = re.compile(r'^(?:L\d+: )?([A-Z][A-Z0-9]+) ', re.M)
NOTES = re.compile(r'^(?:[RU]\d+: |REMARK ).*\n', re.M)
PLACE = re.compile(r'[^\s:]*\.luau:\d+|0x[0-9a-f]+')

HEAD = '''local steps = 0
local hook = nil
local function step(...)
    print(...)
    steps += 1
    if hook then hook(steps) end
    if steps % 3 == 0 and coroutine.isyieldable() then coroutine.yield(steps) end
    if steps > 400 then error("enough", 0) end
end
local object
local function name(x) return if type(x) == "table" then (if type(rawget(x, 1)) == "string" then rawget(x, 1) else "table") elseif type(x) == "function" then "function" else tostring(x) end
local meta = {}
function meta.__index(t, k)
    step("get", name(t), name(k))
    if k == "none" then return nil elseif k == "off" then return false elseif k == "count" then return steps elseif k == "text" then return "text" .. steps end
    if k == "bad" then error("bad " .. name(t), 0) end
    if k == "nan" then return 0 / 0 end
    return object(name(t) .. "." .. name(k))
end
function meta.__newindex(t, k, v) step("set", name(t), name(k), name(v)) end
function meta.__call(t, ...)
    step("call", name(t), select("#", ...), name((...)))
    return object(name(t) .. "()"), steps, "third"
end
for _, k in { "add", "sub", "mul", "div", "concat", "mod", "pow", "idiv" } do
    meta["__" .. k] = function(a, b) step(k, name(a), name(b)) return object("(" .. k .. ")") end
end
function meta.__unm(a) step("unm", name(a)) return object("-" .. name(a)) end
function meta.__tostring(a) step("tostring", name(a)) return name(a) end
function meta.__len(a) step("len", name(a)) return steps end
function meta.__eq(a, b) step("eq", name(a), name(b)) return steps % 2 == 0 end
function meta.__lt(a, b) step("lt", name(a), name(b)) return steps % 2 == 0 end
function meta.__le(a, b) step("le", name(a), name(b)) return steps % 2 == 1 end
function meta.__iter(a) step("iter", name(a)) local i = 0 return function() i += 1 if i < 3 then step("next") return i, object("item" .. i) end return nil end end
function object(n) return setmetatable({ n }, meta) end
outer = object("outer")
math_like = { floor = math.floor, deep = { x = 1 } }
local shared = object("shared")
local plain = { x = { y = 5 }, f = function(...) step("f", select("#", ...)) return ..., steps end }
function plain:method(...) step("method", self == plain, select("#", ...)) return self, 2 end
local function two(x) step("two", name(x)) return x, "second" end
local function change() step("change") shared = object("shared" .. steps) outer = object("outer" .. steps) plain.x = { y = steps } return shared end
local function run(f, ...)
    local thread = coroutine.create(f)
    local result = table.pack(coroutine.resume(thread, ...))
    while coroutine.status(thread) ~= "dead" do result = table.pack(coroutine.resume(thread)) end
    for i = 1, result.n do result[i] = name(result[i]) end
    print("result", result.n, table.concat(result, " "))
end
'''


class Program:
    def __init__(self, rule, seed, attempt):
        self.rule = rule
        self.r = random.Random(f'{rule} {seed} {attempt}')
        self.names = ['p', 'q', 'shared']
        self.count = 0
        self.depth = 0
        self.in_loop = False

    def pick(self, *options):
        return self.r.choice(options)

    def often(self, chance):
        return self.r.random() < chance

    def fresh(self):
        self.count += 1
        return f'v{self.count}'

    def field(self):
        return self.pick('x', 'y', 'z', 'x', 'none', 'off', 'count', 'text', 'bad', 'nan') if self.often(.6) else self.pick('x', 'y')

    def simple(self):
        return self.pick(*self.names, *self.names, 'outer', '1', '2', '"s"', 'nil', 'true', 'false', '...')

    def chain(self, base=None, depth=0):
        """Something that starts with a name: a variable, a field, a call or a method."""
        text = base or self.pick(*self.names, 'outer', 'plain', 'change()', 'two(p)', 'shared', 'math_like.deep')
        for _ in range(self.r.randrange(0 if base else 1, 3)):
            text += self.pick(
                lambda: f'.{self.field()}', lambda: f'.{self.field()}', lambda: f'[{self.value(depth + 1)}]',
                lambda: f'({self.values(depth + 1)})', lambda: f':{self.pick("x", "method")}({self.values(depth + 1)})',
                lambda: '"text"', lambda: '{}')()
        return text

    def value(self, depth=0):
        if depth > 2 or self.often(.3):
            return self.simple().replace('...', '(...)')
        return self.pick(
            lambda: self.chain(None, depth), lambda: self.chain(None, depth), lambda: f'({self.chain(None, depth)})',
            lambda: f'{self.chain(None, depth)} {self.pick("+", "-", "..", "==", "~=", "<", "<=", "and", "or")} {self.value(3)}',
            lambda: f'{self.pick("not ", "-", "#")}{self.chain(None, depth)}',
            lambda: f'if {self.value(3)} then {self.value(3)} else {self.value(3)}',
            lambda: f'function(...) return {self.values(3)} end',
            lambda: f'{{ {self.values(depth + 1)} }}',
            lambda: f'`{{{self.chain(None, 2)}}} text`')()

    def values(self, depth=0):
        return ', '.join(self.value(depth) for _ in range(self.r.randrange(3))) + self.pick('', '', '') or self.pick('', '...')

    def one_or_more(self, first):
        return first + ''.join(f', {self.value(2)}' for _ in range(self.pick(0, 0, 0, 1, 2)))

    def using(self, name):
        """A value that has the variable `name`, mostly as what it evaluates first."""
        start = self.chain(name, 1) if self.often(.7) else name
        start = self.pick(start, start, start, f'({start})', f'not {start}', f'#{start}', f'-{start}')
        if self.often(.3):
            start += f' {self.pick("+", "..", "==", "~=", "<", "and", "or")} {self.value(3)}'
        if self.often(.15):
            start = f'{self.value(3)} {self.pick("+", "..", "==", "<", "and", "or")} {start}'
        return start

    def use(self, name):
        """A statement that has the variable `name`."""
        v = self.using(name)
        new = self.fresh()
        options = [
            f'return {self.one_or_more(v)}', f'local {new} = {v}', f'local {new} = {v}', f'local {new}, {new}b = {self.one_or_more(v)}',
            f'if local {new}c = {v} then step(name({new}c)) end', f'if {v} then {self.pick("step(1)", "return 1", "step(1) else step(2)")} end',
            f'{name}.{self.field()} = {self.value(1)}', f'{name}.x.y = {self.value(1)}', f'{name}[{self.value(2)}] = {self.value(1)}',
            f'{self.pick("shared", "outer", "plain")}.x = {v}', f'{self.pick("p", "shared", "outer")} = {v}', f'{name}({self.values(1)})',
            f'{name}:{self.pick("x", "method")}({self.values(1)})', f'{name}.x({self.values(1)})', f'two({v})',
            f'for k, item in {v} do step("loop", name(k)) end', f'for i = 1, {name}.count % 3 do step(i) end',
            f'plain.x.y, {name}.x = {self.value(2)}, {self.value(2)}', f'while {v} do step("while") break end',
            f'run(function() return {v} end)', f'{name}.x += 1', f'(two or {name})({name})',
        ]
        statement = self.r.choice(options)
        if f'local {new}' in statement:
            self.names.append(new)
            self.last = new
        if statement.startswith('return'):
            self.ended = True
        return statement

    def once(self):
        """A variable whose value the next statement uses."""
        out = []
        self.ended = False
        name = self.fresh()
        out.append(f'local {name} = {self.pick(self.chain, self.chain, self.chain, self.value)()}')
        for _ in range(self.pick(1, 1, 2, 3)):
            if self.ended:
                break
            self.last = None
            out.append(self.use(name))
            if self.last is None:
                break
            name = self.last
        if not self.ended and self.often(.4):
            out.append(f'step(name({self.pick(*self.names)}))')
        return out

    def condition(self):
        return self.pick(
            self.chain, self.chain, lambda: f'not {self.chain()}', lambda: f'not ({self.chain()} {self.pick("and", "or", "==", "<")} {self.value(3)})',
            lambda: f'{self.chain()} {self.pick("==", "~=")} {self.value(3)}', lambda: f'{self.chain()} {self.pick("<", ">", "<=", ">=")} {self.pick("1", "3", "p.count")}',
            lambda: f'{self.chain()} {self.pick("and", "and", "or")} {self.value(2)}', lambda: self.pick(*self.names), lambda: self.pick('true', 'nil', 'known'),
            lambda: f'(if {self.value(3)} then {self.value(3)} else {self.value(3)})', lambda: f'({self.chain()})',
            lambda: f'local {self.fresh()} = {self.value(1)}')()

    def guard(self):
        """Statements that leave a function or a loop early, and ones that need their variables after it."""
        out = []
        kept = list(self.names)
        for _ in range(self.r.randrange(1, 5)):
            leave = 'continue' if self.in_loop and self.often(.8) else self.pick('return', 'return', 'return', 'return nil', 'return 1, 2')
            out.append(f'if {self.condition()} then {leave}{self.pick("", ";")} end{self.pick("", "", ";")}')
            kind = self.r.randrange(8)
            name = self.fresh()
            if kind == 0:
                out.append(f'local {name} = {self.value(1)}')
                self.names.append(name)
            elif kind == 1:
                out.append(f'local {name} = steps local function f{name}() {name} += 1 return {name} end step(f{name}(), {name})')
            elif kind == 2:
                out.append(f'step(name({self.value(1)}))')
            elif kind == 3:
                out.append(f'(two or step)({self.value(1)})')
            elif kind == 4 and self.depth < 3:
                out.append(self.loop())
            elif kind == 5:
                out.append(f'hooks[#hooks + 1] = function() step("kept", name({self.pick(*self.names)})) end')
            elif kind == 6:
                out.append(f'local {name} = {self.chain()} if {self.pick("", "not ")}{name} then {leave} end')
        if self.often(.3):
            out.append(f'return {self.values(1)}')
        self.names = kept
        return out

    def loop(self):
        was, self.in_loop = self.in_loop, True
        self.depth += 1
        name = self.fresh()
        head, tail = self.pick(('for _, %s in { p, 2, false } do', 'end'), ('for %s = 1, 3 do', 'end'), ('for %s in shared do', 'end'),
                               ('local %s = 0 while %s < 3 do %s += 1', 'end'), ('local %s = 0 repeat %s += 1', 'until %s > 2'))
        kept = list(self.names)
        self.names.append(name)
        body = self.guard()
        if 'repeat' in head or body[-1].startswith('return'):
            body = ['do'] + [line.replace('continue', 'step("go on")') if 'repeat' in head else line for line in body] + ['end']
        self.names = kept
        self.in_loop = was
        self.depth -= 1
        return '\n'.join([head.replace('%s', name), *body, tail.replace('%s', name)])

    def join(self, depth=0):
        """Conditions in each other."""
        inner = self.join(depth + 1) if depth < 4 and self.often(.7) else [f'step({self.r.randrange(9)}, name({self.pick(*self.names)}))']
        if self.often(.15):
            inner = [f'local {self.fresh()} = {self.chain()}', *inner]
        rest = self.pick([], [], ['else', *self.join(depth + 1)], ['elseif ' + self.condition() + ' then', *self.join(depth + 1)], ['else', 'step("else")']) if depth < 4 else []
        return [f'if {self.condition()} then', *inner, *rest, self.pick('end', 'end', 'end;')]

    def literal(self):
        """Variables that hold a literal, in every place that reads one."""
        out = []
        held = []
        for _ in range(self.r.randrange(1, 4)):
            name = self.fresh()
            out.append(f'local {name} = {self.pick("0", "1", "-1", "2.50", "0x10", "1e3", "100000", chr(34) * 2, chr(34) + "x" + chr(34), chr(39) + "text" + chr(39), "true", "nil")}')
            held.append(name)
        self.names += held * 2
        for _ in range(self.r.randrange(1, 5)):
            a = self.r.choice(held)
            out.append(self.pick(
                lambda: f'step({a})', lambda: f'step({self.values(1)}, {a})', lambda: f'plain.x = {{ {a}, x = {a}, [{a}] = 1 }}',
                lambda: f'{a} = {self.pick("3", "p", a)}', lambda: f'shared[{a}] = {a}', lambda: f'for i = {self.pick("1", a)}, {a} do step(i) break end',
                lambda: f'step(name(p {self.pick("+", "..", "==", "-", "*", "<")} {a}))', lambda: f'step(name({a} {self.pick("+", "..", "==", "and", "or")} {self.value(2)}))',
                lambda: f'run(function() return {a}, {self.value(2)} end)', lambda: f'step(name({a}), ({a}))', lambda: f'outer = {a}\n(two)({a})',
                lambda: f'step(({a}):rep(2))', lambda: f'if {a} then step("yes") end', lambda: f'if local c = {self.pick(a, "1")} then step(c, {a}) end', lambda: f'step(`{{{a}}}`, #{a})')())
        if self.often(.5):
            out.append(f'return {self.one_or_more(self.r.choice(held))}')
        return out

    def text(self):
        text = HEAD + 'local hooks = {}\nlocal known = false\n'
        for _ in range(3):
            self.names = ['p', 'q', 'shared']
            body = '\n'.join(getattr(self, self.rule)())
            if self.rule == 'guard' and self.often(.3):
                self.names = ['p', 'q', 'shared']
                body = self.loop()
            hook = self.pick('nil', 'nil', 'function() shared = outer end', 'function(n) if n % 2 == 0 then plain.x = { y = n } end end')
            target = self.pick('run(function(p, q, ...)\n%s\nend', 'local function kept(p, q, ...)\n%s\nend\nrun(kept', 'local function small(p, q)\n%s\nend\nrun(function(...) return small(...) end')
            if 'small' in target:
                body = body.replace('(...)', 'q').replace('...', 'q')
                body = body.replace('function(q)', 'function()')
            text += f'do\nhook = {hook}\n{target % body}, object("p"), {self.pick("nil", "7", "plain", chr(34) + "q" + chr(34))}, 8, nil)\nend\n'
        return text + 'hook = nil\nfor _, f in hooks do run(f) end\n'


def run(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=60)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, -1, '', 'took over 60 seconds')


def instructions(path, level):
    made = run('luau-compile', '--text', '-g0', level, path)
    return len(INSTRUCTION.findall(NOTES.sub('', made.stdout))) if made.returncode == 0 else None


def check(luve, rule, seed, scratch):
    path = os.path.join(scratch, f'{rule}{seed}.luau')
    out = os.path.join(scratch, f'{rule}{seed}.min.luau')
    # Some of what the parts make together is no Luau.
    for attempt in range(100):
        text = Program(rule, seed, attempt).text()
        with open(path, 'w') as file:
            file.write(text)
        if instructions(path, '-O1') is not None:
            break
    try:
        made = run(luve, 'minify', '-o', out, path)
        if made.returncode:
            return f'FAILED {made.stderr[:300]}', text
        for level in '-O1', '-O2':
            before, after = run('luau', level, path), run('luau', level, out)
            if before.returncode:
                return f'BROKEN GENERATOR {before.stderr[:300]}', text
            if after.returncode or PLACE.sub('', before.stdout) != PLACE.sub('', after.stdout):
                return f'DIFFERENT {level} {after.stderr[:300]}', text
            old, new = instructions(path, level), instructions(out, level)
            if new > old and level == '-O2':
                return 'copied', text
            if new > old:
                with open(out) as file:
                    return f'MORE INSTRUCTIONS {level}: {new} for {old}\n{file.read()}', text
        return 'same', text
    finally:
        for name in path, out:
            if os.path.exists(name):
                os.remove(name)


def main():
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument('luve')
    parser.add_argument('--rule', action='append', choices=RULES)
    parser.add_argument('--count', type=int, default=500)
    parser.add_argument('--seed', type=int, default=0)
    given = parser.parse_args()
    luve = os.path.abspath(given.luve)
    failed = False
    with tempfile.TemporaryDirectory() as scratch, concurrent.futures.ThreadPoolExecutor(os.cpu_count() // 2) as workers:
        for rule in given.rule or RULES:
            counts = collections.Counter()
            seeds = range(given.seed, given.seed + given.count)
            for seed, (result, text) in zip(seeds, workers.map(lambda seed: check(luve, rule, seed, scratch), seeds)):
                what = re.split(r' -O| [0-9]|:|\n| [a-z/]', result)[0]
                counts[what] += 1
                if result not in ('same', 'copied'):
                    failed = True
                    if counts[what] <= 2:
                        print(f'{rule}, seed {seed}: {result}\n{text[len(HEAD):]}')
            print(rule, dict(counts))
    return failed


if __name__ == '__main__':
    sys.exit(main())
