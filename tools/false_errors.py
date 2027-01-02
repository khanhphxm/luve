#!/usr/bin/env python3
"""Checks that `luve analyze` finds nothing wrong in programs that work, which are those in tools/false_errors.

Usage: tools/false_errors.py LUVE [--mark]

If luau is on the PATH, each program also has to run without an error. What luve is known to say falsely is marked at the
end of the line, as `-- false: unknown-property`, and with a * if it says so in nonstrict files too. Exits with 1 if it
says more, or no longer says what is marked. --mark writes the marks anew.
"""
import argparse
import collections
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROGRAMS = Path(__file__).with_suffix('')
# Of the warnings, those that say what happens when the code runs.
FACTS = {'table-operations', 'unreachable-code', 'mismatched-arg-count', 'incorrect-standard-library-use', 'format-string',
         'uninitialized-local', 'misleading-and-or', 'ifs-same-cond'}
MARK = re.compile(r'[ \t]*-- false: (.*)$', re.M)


def reports(luve):
    """{(file, line): {code: message}}, where the code has a * if nonstrict files have the report too."""
    found = collections.defaultdict(dict)
    for mode in 'strict', 'nonstrict':
        with tempfile.TemporaryDirectory() as folder:
            shutil.copytree(PROGRAMS, folder, dirs_exist_ok=True)
            Path(folder, '.luaurc').write_text(json.dumps({'languageMode': mode}))
            ran = subprocess.run([luve, 'analyze', '--offline', '--output-format', 'json', '.'], cwd=folder, capture_output=True, encoding='utf-8')
        if not ran.stdout.startswith('{'):
            sys.exit(f'luve analyze failed: {ran.stderr}')
        for file in json.loads(ran.stdout)['files']:
            for report in file['diagnostics']:
                if report['severity'] == 1 or report['code'] in FACTS:
                    codes = found[Path(file['path']).as_posix(), report['range']['start']['line']]
                    codes.pop(report['code'], None)
                    codes[report['code'] + '*' * (mode == 'nonstrict')] = report['message']
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('luve')
    parser.add_argument('--mark', action='store_true')
    args = parser.parse_args()
    found, failed, known, luau = reports(Path(args.luve).resolve()), 0, 0, shutil.which('luau')
    files = sorted(PROGRAMS.rglob('*.luau'))
    for path in files:
        name, lines = path.relative_to(PROGRAMS).as_posix(), path.read_text(encoding='utf-8').split('\n')
        for number, line in enumerate(lines):
            mark, said = MARK.search(line), found.get((name, number), {})
            marked = set(mark[1].split(', ')) if mark else set()
            known += len(marked)
            if args.mark:
                lines[number] = MARK.sub('', line) + (f' -- false: {", ".join(sorted(said))}' if said else '')
                continue
            for code in sorted({*said} ^ marked):
                failed += 1
                print(f'{path}:{number + 1}: {code}: {said.get(code, "is marked, and no longer reported. Renew the marks with --mark")}')
        if args.mark:
            path.write_text('\n'.join(lines), encoding='utf-8', newline='\n')
        if luau:
            ran = subprocess.run([luau, path.name], cwd=path.parent, capture_output=True, encoding='utf-8', stdin=subprocess.DEVNULL, timeout=60)
            if ran.returncode:
                failed += 1
                print(f'{path} does not work: {ran.stderr.strip()}')
    print(f'{len(files)} programs, {failed} problems, {known} reports known to be false{"" if luau else ", not run since luau is not on the PATH"}')
    return failed > 0


if __name__ == '__main__':
    sys.exit(main())
