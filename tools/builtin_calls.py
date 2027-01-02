#!/usr/bin/env python3
"""Calls every function of Luau's library with every kind of argument, and compares what fails with what luve says.

usage: builtin_calls.py LUVE [--missed]

Each function of src/analysis/environment/standard.blood is called with what it declares, with fewer arguments, with one
more, and with each argument replaced by each kind of value. `luve analyze` may say "This call will fail" in a nonstrict
file only of those that fail. The exit status is 1 if it says so of others. What to change then is `runtime_rule`.

--missed lists the functions with calls that fail and that luve accepts. Needs luau 0.751 or later.
"""
import argparse
import collections
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

DECLARATIONS = Path(__file__).parent.parent / 'src/analysis/environment/standard.blood'
# These wait, stop the program or load a file, or belong to type functions.
LEFT_OUT = {'coroutine.yield', 'error', 'require', 'types'}
FITTING = {'number': '1', 'string': '"1"', 'boolean': 'true', 'thread': 'coroutine.create(print)', 'buffer': 'buffer.create(64)',
           'vector': 'vector.create(1, 2, 3)'}
KINDS = ['nil', '1', '"1"', '" 0x1p4 "', '"nan"', '"1px"', '"none"', 'text', 'true', '{}', '{ 1, 2 }', 'print', 'coroutine.create(print)',
         'buffer.create(64)', 'vector.create(1, 2, 3)', 'newproxy()', '("a b"):gsub(" ", "")', '("ab"):find("b")', '("ab"):find("c")']
# The declared types alone do not make a call of these that runs.
CALLS = {
    'string.unpack': ['"b"', '"abc"', '1'], 'string.packsize': ['"b"'], 'string.pack': ['"b"', '1'], 'string.gsub': ['"a"', '"a"', '"b"', '1'],
    'buffer.copy': ['buffer.create(64)', '0', 'buffer.create(64)', '0', '1'], 'table.insert': ['{}', '1', '1'], 'debug.info': ['1', '"s"'],
    'debug.traceback': ['"a"', '1'], 'os.date': ['"*t"', '1'], 'os.time': ['{ year = 2000, month = 1, day = 1 }'],
    'os.difftime': ['1', '1'], 'setmetatable': ['{}', '{}'], 'select': ['1', '1'], 'setfenv': ['print', '{}'],
}


def functions():
    library = ''
    for line in DECLARATIONS.read_text(encoding='utf-8').split('\n'):
        if opened := re.match(r'declare (\w+): \{$', line):
            library = opened[1]
        elif line == '}':
            library = ''
        elif found := re.match(r'(?:    read|declare) (\w+): (.*)', line):
            name = f'{library}.{found[1]}' if library else found[1]
            if '->' in found[2] and name not in LEFT_OUT and library not in LEFT_OUT:
                yield name, CALLS.get(name) or [fitting(part) for part in parameters(found[2])]


def parameters(signature):
    """The parameters of a function type, each as it is declared."""
    depth, parts, start = 0, [], signature.index('(') + 1
    for at in range(start, len(signature)):
        char = signature[at]
        if char in '({<' or char in ')}' and depth:
            depth += 1 if char in '({<' else -1
        elif char == '>' and signature[at - 1] != '-':
            depth -= 1
        elif char in ',)' and not depth:
            parts.append(signature[start:at].strip())
            start = at + 1
            if char == ')':
                return [part for part in parts if part]


def fitting(parameter):
    declared = re.sub(r'^(\.\.\.|\w+: )', '', parameter).rstrip('?')
    if '->' in declared:
        return 'print'
    return '{}' if declared.startswith('{') else FITTING.get(declared, '{}')


def calls():
    for name, given in functions():
        made = {tuple(given[:count]) for count in range(len(given) + 1)} | {(*given, kind) for kind in KINDS}
        made |= {(*given[:at], kind, *given[at + 1:]) for at in range(len(given)) for kind in KINDS}
        yield from ((name, f'{name}({", ".join(values)})') for values in sorted(made))


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, usage=argparse.SUPPRESS)
    options.add_argument('luve')
    options.add_argument('--missed', action='store_true')
    args = options.parse_args()
    made = list(calls())
    with tempfile.TemporaryDirectory() as folder:
        checked, ran = Path(folder) / 'checked.luau', Path(folder) / 'ran.luau'
        (Path(folder) / 'luve.jsonc').write_text('{}')
        # A function can hold no more than some hundred calls with constants of their own.
        lines = [f'(function() local text: string = "1" return {call} end)' for _, call in made]
        checked.write_text('--!nonstrict\n' + '\n'.join(f'local _ = {line}' for line in lines), encoding='utf-8')
        ran.write_text('local out = print\nlocal print = function() end\n'
                       + '\n'.join(f'do local f = {line} out("\\1", {at}, (pcall(f))) end' for at, line in enumerate(lines)), encoding='utf-8')
        done = subprocess.run(['luau', str(ran)], capture_output=True, text=True, errors='replace')
        works = {int(at): ok == 'true' for at, ok in re.findall(r'\x01\t(\d+)\t(\w+)', done.stdout)}
        if len(works) != len(made):
            sys.exit(f'luau ran {len(works)} of {len(made)} calls: {done.stderr[:500]}')
        report = subprocess.run([Path(args.luve).resolve(), 'analyze', '--offline', '--output-format', 'json', checked.name], cwd=folder, capture_output=True, text=True)
        if not report.stdout.startswith('{'):
            sys.exit(f'luve analyze failed: {report.stderr or report.stdout}')
    said = {}
    for file in json.loads(report.stdout)['files']:
        for d in file['diagnostics']:
            if d['code'] == 'checked-call':
                said[d['range']['start']['line'] - 1] = d['message']
    wrong = [at for at in said if works[at]]
    for at in wrong:
        print(f'{made[at][1]} runs: {said[at]}')
    fails = [at for at, ok in works.items() if not ok]
    if args.missed:
        missed = collections.defaultdict(list)
        for at in fails:
            if at not in said:
                missed[made[at][0]].append(made[at][1])
        for name, which in missed.items():
            print(f'{name}: {len(which)}, such as {which[0]} and {which[-1]}')
    print(f'{len(made)} calls of {len({name for name, _ in made})} functions, {len(fails)} fail, and luve says so of {len(said) - len(wrong)}. '
          f'It is wrong about {len(wrong)}')
    sys.exit(bool(wrong))


if __name__ == '__main__':
    main()
