#!/usr/bin/env python3
"""Counts the names and calls in a project that luve cannot check because it does not know their type.

  tools/unknowns.py LUVE PROJECT [--show N] [--every N] [--all-modes]

Nothing is reported where a type is unknown, so a type that gets lost makes no test fail. This asks the language server
for the hover of each name, and counts where that is `any`, also if someone wrote it, by what stands before the name:

  known object    a member of an object whose type is known. Nearly always our fault: read these first
  parameter       declared in the list of a function. Without an annotation and a use, this is right
  result          a member of what a call or an index gives
  name            a variable, where it is declared or used
  follows         a member of an object that is unknown itself, so it goes away with that one

'partly' are the types of which only a part is unknown. What is around that part is checked.
Below the table are the names with the most unknown places, each with the first place.
Files that are not checked in strict mode are left out without --all-modes.
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

from answers import FENCE, KEYWORDS, NAMES, Build, sources

UNKNOWN = re.compile(r'\bany\b')
REASONS = ['known object', 'parameter', 'result', 'name', 'follows']


def names(text):
    """Each name as its offset, its text, the offset of the object that it is a member of, and its place."""
    found = [(m.start(), m.end()) for m in NAMES.finditer(text) if m['name'] and m['name'] not in KEYWORDS]
    ends = {end: start for start, end in found}
    for start, end in found:
        before = text[:start].rstrip()[-2:]
        owner = None
        if before[-1:] in (b'.', b':') and before != b'..' and (before[-1:] == b'.' or re.match(rb'\s*[({"\'\[]', text[end:end + 9])):
            at = len(text[:start].rstrip()[:-1].rstrip())
            owner = ends.get(at, -1)
        yield start, text[start:end].decode(), owner, re.match(rb'\s*[({"\']', text[end:end + 9]) is not None


def parameters(text):
    """The offsets inside of the parameter lists of functions, without what is between `:` and `,`."""
    inside = set()
    for head in re.finditer(rb'\bfunction\b[^(\n]*\(', text):
        depth, at, name = 1, head.end(), True
        while at < len(text) and depth:
            c = text[at:at + 1]
            depth += (c in b'({<[') - (c in b')}]' or c == b'>' and text[at - 1:at] != b'-')
            name = depth == 1 and (c == b',' or name and c != b':')
            if name:
                inside.add(at)
            at += 1
    return inside


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('luve', type=Path)
    parser.add_argument('project', type=Path)
    parser.add_argument('--show', type=int, default=15, help='how many names to list')
    parser.add_argument('--every', type=int, default=1, help='take one file of so many')
    parser.add_argument('--all-modes', action='store_true')
    args = parser.parse_args()
    folder = args.project.resolve()
    build = Build(str(args.luve.resolve()), folder)
    total, partly, lost, lost_calls = collections.Counter(), 0, collections.Counter(), collections.Counter()
    worst, first, files = collections.Counter(), {}, 0
    for file in sources(folder, args.every):
        text = (folder / file).read_bytes()
        if not args.all_modes and not re.search(rb'^--!strict\b', text, re.M):
            continue
        files += 1
        uri = (folder / file).as_uri()
        found = list(names(text))
        place = []
        for start, *_ in found:
            line = text.count(b'\n', 0, start)
            place.append((line, start - text.rfind(b'\n', 0, start) - 1))
        opened = {'method': 'textDocument/didOpen', 'params': {'textDocument': {
            'uri': uri, 'languageId': 'luau', 'version': 1, 'text': text.decode(errors='replace')}}}
        asked = [('textDocument/hover', {'textDocument': {'uri': uri}, 'position': {'line': line, 'character': column}}) for line, column in place]
        says = []
        for answer in build.ask(asked, [opened]) if asked else []:
            result = json.loads(answer).get('result')
            code = FENCE.search(result['contents']['value']) if result else None
            says.append(code[1] if code else '')
        build.write({'method': 'textDocument/didClose', 'params': {'textDocument': {'uri': uri}}})
        unknown = {start: says[i].endswith(': any') or '-- Unresolved type' in says[i] for i, (start, *_) in enumerate(found)}
        listed = parameters(text)
        for (start, name, owner, called), (line, column), said in zip(found, place, says):
            if not said:
                continue
            total['names'] += 1
            total['calls'] += called
            if not unknown[start]:
                partly += UNKNOWN.search(said) is not None
                continue
            if owner is None:
                reason = 'parameter' if start in listed else 'name'
            else:
                reason = 'result' if owner == -1 else 'follows' if unknown.get(owner, True) else 'known object'
            lost[reason] += 1
            lost_calls[reason] += called
            if reason != 'follows':
                worst[reason, name] += 1
                first.setdefault((reason, name), f'{file}:{line + 1}:{column + 1}')
    build.stop()
    print(f'{files} files, {total["names"]} names, {total["calls"]} of them called. Unknown:\n\n{"":14}{"names":>8}{"called":>8}')
    for reason in REASONS:
        print(f'{reason:14}{lost[reason]:8}{lost_calls[reason]:8}')
    print(f'{"all":14}{sum(lost.values()):8}{sum(lost_calls.values()):8}\n{"partly":14}{partly:8}\n')
    order = sorted(worst.items(), key=lambda item: (REASONS.index(item[0][0]), -item[1]))
    for (reason, name), count in order[:args.show]:
        print(f'{count:6}  {reason:14}{name}  {first[reason, name]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
