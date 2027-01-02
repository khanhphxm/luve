#!/usr/bin/env python3
"""Gets the Luau programs that Luau's own type tests check, and puts them into tools/.cache/luau-tests.txt.

Usage: tools/luau_tests.py

Downloads Luau's sources once. Left out are tests that need C++ to set them up (extern types, definitions, a program
joined from parts), requires that name no module of the test, and `class` declarations, which only a flag turns on.
"""
import collections
import fnmatch
import hashlib
import io
import os
import posixpath
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

COMMIT = '658989e5a686c2983fc47bbf28c20a4733aef232'  # 0.751
# Of the programs, as the archives that GitHub makes can change. After a change of COMMIT, take what this prints.
SUM = '49821b46b03def12c37b399222a9f8d8614aefb3fe4dcfb38f46c581ad9f57be'
CACHED = Path(__file__).resolve().parent / '.cache/luau-tests.txt'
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
        found = posixpath.relpath('/'.join(target), posixpath.dirname(name))
        return f'require("{found if found.startswith("..") else "./" + found}")'
    text = REQUIRE.sub(path, text)
    return None if missing or re.search(r'require\([^"\')]', text) else text


def checked(fixture, body):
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


def extract(sources):
    """The programs in {suite: C++}, each after a line '@@ PATH'."""
    used, out = collections.Counter(), []
    for suite, source in sorted(sources.items(), key=lambda each: each[0] + '.test.cpp'):
        cases = list(CASE.finditer(source))
        for case, after in zip(cases, cases[1:] + [None]):
            body = source[case.end():after.start() if after else len(source)]
            title = re.sub(r'\W+', '_', case[2])[:90]
            for mode, modules in checked(case[1] or '', body):
                if any(CLASS.search(text) or MODULE_NAME.fullmatch(text) for text in modules.values()):
                    continue
                path = f'{mode}/{suite}/{title}'
                used[path] += 1
                if used[path] > 1:
                    path += f'_{used[path]}'
                    used[path] += 1
                for name, text in modules.items():
                    if re.search(r'^@@ ', text, re.M) or '\r' in text:
                        sys.exit(f'{path}: the program needs a different format')
                    program = f'@@ {path}{"/" + name if name else ""}.luau\n{text.rstrip(" ")}'
                    out.append(program if program.endswith('\n') else program + '\n')
    return ''.join(out)


def download():
    address = f'https://codeload.github.com/luau-lang/luau/tar.gz/{COMMIT}'
    # Not urllib, for which Python on a Mac can lack the certificates.
    done = subprocess.run(['curl', '-fsSL', '--retry', '3', '--max-time', '300', address], capture_output=True)
    if done.returncode:
        sys.exit(f"luau_tests.py: cannot download Luau's tests: {done.stderr.decode(errors='replace').strip()}")
    sources = {}
    with tarfile.open(fileobj=io.BytesIO(done.stdout)) as archive:
        for member in archive:
            folder, name = posixpath.split(member.name)
            suite = name.removesuffix('.test.cpp')
            if folder.endswith('/tests') and suite != name and any(fnmatch.fnmatchcase(suite, each) for each in SUITES):
                sources[suite] = archive.extractfile(member).read().decode()
    return sources


def programs():
    """The text of tools/.cache/luau-tests.txt, which this makes if it is not there or of another version."""
    data = CACHED.read_bytes() if CACHED.exists() else b''
    if hashlib.sha256(data).hexdigest() != SUM:
        data = extract(download()).encode()
        found = hashlib.sha256(data).hexdigest()
        if found != SUM:
            sys.exit(f'luau_tests.py: the programs in the tests of {COMMIT} have the sum {found} and not {SUM}')
        CACHED.parent.mkdir(exist_ok=True)
        # Steps run side by side, and another may be reading it.
        with tempfile.NamedTemporaryFile(dir=CACHED.parent, delete=False) as file:
            file.write(data)
        os.replace(file.name, CACHED)
    return data.decode()


if __name__ == '__main__':
    if len(sys.argv) > 1:
        sys.exit(__doc__)
    programs()
