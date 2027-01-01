#!/usr/bin/env python3
"""Checks that code has few and short comments, as AGENTS.md asks under "Comments".

Usage: tools/comments.py [SOURCE]

Fails for a comment of more than two lines, and for a package in SOURCE, by default src, where more than 3% of the lines have one.
"""
import re
import sys
from pathlib import Path

MOST_LINES = 2
MOST_SHARE = 0.03
EXCEPTED = {'analysis'}  # Until its redesign is done, which rewrites it anyway.
GENERATED = '_data.blood'  # Has the license of the data, which has to be whole.

CHARACTER = re.compile(r"'(\\.[^']*|[^'])'")
STRING = re.compile(r'(?<![\w.])r(#*)("""|")|()("""|")')


def comment_start(line, inside):
    """Where the comment in `line` starts, or None. `inside` has the strings and the holes `${...}` that are open, and is updated."""
    at = 0
    while at < len(line):
        end = inside[-1] if inside else None
        if isinstance(end, tuple):
            closer, raw = end
            if line[at] == '\\' and not raw:
                at += 2
            elif line.startswith(closer, at):
                inside.pop()
                at += len(closer)
            elif line.startswith('${', at) and not raw:
                inside.append(0)
                at += 2
            else:
                at += 1
            continue
        if line.startswith('//', at):
            return at
        if end is not None and line[at] in '{}':
            inside[-1] += 1 if line[at] == '{' else -1
            if inside[-1] < 0:
                inside.pop()
        elif character := CHARACTER.match(line, at):
            at = character.end()
            continue
        elif string := STRING.match(line, at):
            raw = string[2] is not None
            inside.append(((string[2] or string[4]) + (string[1] or ''), raw))
            at = string.end()
            continue
        at += 1
    return None


def check_file(path):
    """How many lines the file has, how many of them have a comment, and the first line of each comment that is too long."""
    lines = path.read_text().splitlines()
    inside, commented, run, long = [], 0, 0, []
    for number, line in enumerate(lines, 1):
        start = comment_start(line, inside)
        commented += start is not None
        run = run + 1 if start is not None and not line[:start].strip() else 0
        if run == MOST_LINES + 1:
            long.append(number - MOST_LINES)
    if inside:
        sys.exit(f'{path}: tools/comments.py does not see where a string ends')
    return len(lines), commented, long


def main():
    source = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent.parent / 'src')
    failed, shares = False, []
    for package in sorted(path for path in source.iterdir() if path.is_dir() and path.name not in EXCEPTED):
        total = commented = 0
        for path in sorted(package.rglob('*.blood')):
            if path.name.endswith(GENERATED):
                continue
            count, own, long = check_file(path)
            total, commented = total + count, commented + own
            for line in long:
                failed = True
                print(f'{path}:{line}: a comment of more than {MOST_LINES} lines: say only what breaks without it')
        share = commented / max(total, 1)
        shares.append(f'{package.name} {share:.1%}')
        if share > MOST_SHARE:
            failed = True
            print(f'{package}: {share:.1%} of the lines have a comment, at most {MOST_SHARE:.0%} may: '
                  'delete what says what the code does, and rename or split what needs it')
    print('comments:', ', '.join(shares))
    return failed


if __name__ == '__main__':
    sys.exit(main())
