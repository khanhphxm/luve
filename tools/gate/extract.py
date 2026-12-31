#!/usr/bin/env python3
"""Extracts the Luau programs that Luau's own type tests check into the format of luau-tests.txt.

usage: extract.py LUAU_CHECKOUT > luau-tests.txt

Then `gate refresh` records what luau-analyze reports about them. Left out are tests that need C++ to set
them up (extern types, definitions, a program joined from parts), requires that name no module of the test,
and `class` declarations, which only a flag of the tests turns on.
"""
import collections
import glob
import os
import re
import sys

SUITES = ['TypeInfer*', 'NonStrictTypeChecker', 'NonstrictMode', 'TypeFunction', 'TypeFunction.user',
          'Generalization', 'BuiltinDefinitions']
QUOTED = r'"(?:[^"\\]|\\.)*"(?:\s*"(?:[^"\\]|\\.)*")*'
CASE = re.compile(r'^TEST_CASE(?:_FIXTURE)?\((?:(\w+), *)?"([^"]+)"', re.M)
CHECK = re.compile(r'\b(check\w*)\(\s*(?:Mode::(\w+),\s*)?(?:R"(\w*)\((.*?)\)\3"|(' + QUOTED + '))', re.S)
VARIABLE = re.compile(r'(?:std::string|const char\*|auto)\s+(\w+)\s*=\s*R"(\w*)\((.*?)\)\2"', re.S)
CLASS = re.compile(r'^\s*(?:export\s+)?class\s+\w', re.M)
MODULE_NAME = re.compile(r'[\w/]+/\w+')
MODULE = re.compile(r'fileResolver\.source\["([^"]+)"\]\s*=\s*(?:R"(\w*)\((.*?)\)\2"|(' + QUOTED + '))', re.S)
REQUIRE = re.compile(r'require\(((?:game|workspace|script|Modules)(?:\.\w+)*)\)')


def unquote(text):
    return ''.join(part.encode().decode('unicode_escape') for part in re.findall(r'"((?:[^"\\]|\\.)*)"', text, re.S))


def resolved(name, text, modules):
    """`text` with paths in place of the instances it requires, or None if one is not in the test."""
    missing = []

    def path(match):
        parts = match[1].split('.')
        target = name.split('/') if parts[0] == 'script' else [parts[0]]
        for part in parts[1:]:
            target = target[:-1] if part == 'Parent' else target + [part]
        if '/'.join(target) not in modules:
            missing.append(match[1])
        found = os.path.relpath('/'.join(target), os.path.dirname(name))
        return f'require("{found if found.startswith("..") else "./" + found}")'
    text = REQUIRE.sub(path, text)
    return None if missing or re.search(r'require\([^"\')]', text) else text


def programs(fixture, body):
    """Yields (mode, {module: source}) for each program that the test checks."""
    if re.search('Class|ExternType', fixture) or re.search('loadDefinition|addGlobalBinding', body):
        return
    found = MODULE.findall(body)
    if found:
        modules = {name: raw or unquote(quoted) for name, _, raw, quoted in found}
        if len(modules) == len(found) == body.count('fileResolver.source['):
            modules = {name: resolved(name, text, modules) for name, text in modules.items()}
            if None not in modules.values():
                yield 'strict', modules
        return
    for match in CHECK.finditer(body):
        call, mode, _, raw, quoted = match.groups()
        whole = body[match.end():].lstrip().startswith((')', ','))
        if whole and mode != 'NoCheck':
            loose = mode == 'Nonstrict' or call.startswith('checkNonStrict')
            yield 'nonstrict' if loose else 'strict', {'': raw or unquote(quoted)}
    for name, _, raw in VARIABLE.findall(body):
        if re.search(rf'check\(\s*{name}\b', body):
            yield 'strict', {'': raw}


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    used = collections.Counter()
    files = {file for suite in SUITES for file in glob.glob(f'{sys.argv[1]}/tests/{suite}.test.cpp')}
    out = []
    for file in sorted(files):
        source = open(file, encoding='utf8').read()
        suite = os.path.basename(file).removesuffix('.test.cpp')
        cases = list(CASE.finditer(source))
        for case, after in zip(cases, cases[1:] + [None]):
            body = source[case.end():after.start() if after else len(source)]
            title = re.sub(r'\W+', '_', case[2])[:90]
            for mode, modules in programs(case[1] or '', body):
                if any(CLASS.search(text) or MODULE_NAME.fullmatch(text) for text in modules.values()):
                    continue
                path = f'{mode}/{suite}/{title}'
                used[path] += 1
                if used[path] > 1:
                    path += f'_{used[path]}'
                for name, text in modules.items():
                    if re.search(r'^@[@=] ', text, re.M) or '\r' in text:
                        sys.exit(f'{path}: the program needs a different format')
                    out.append(f'@@ {path}{"/" + name if name else ""}.luau\n{text.rstrip(" ")}')
                    if not out[-1].endswith('\n'):
                        out[-1] += '\n'
    sys.stdout.write(''.join(out))
    print(f'{len(out)} files of {sum(used.values())} programs', file=sys.stderr)


if __name__ == '__main__':
    main()
