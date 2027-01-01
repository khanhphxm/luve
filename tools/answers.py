#!/usr/bin/env python3
"""Compares everything that two builds say about the types in real code, not only the errors.

  tools/answers.py OLD NEW PROJECTS [--accept CODE] [--show N] [--every N] [--jobs N]

OLD and NEW are release builds of luve, and PROJECTS is a directory that holds projects, also one level deeper.
It opens each file in the language server of both builds, and asks for the hover at every name, the inlay hints
and the problems. So every variable, member, call and signature that an editor can show is compared, and no build needs
code for this. The programs of tools/gate count as one more project. Of each project it takes the same files every time.

WHAT A DIFFERENCE MEANS
  Each line has a place, what OLD says and what NEW says. Equal changes are counted once, with one place.
  lost     The type is gone, or is now 'any' or 'unknown'. Nearly always a bug, also if every test passes:
           tests look at few places, and a type that is missing makes no error.
  gained   There was no type, or 'any' or 'unknown'. Good if it is true. Read the code at the place.
  other    Another type. Right if it says more, or the same in other words. Wrong if it is wider than before
           ('number' became 'number | string'), or if only its order changed, as then it can depend on luck.
  problem  An error or warning came, went, or has another text.

HOW TO JUDGE ONE
  1. Read the code at the place, and decide which answer is true.
  2. Ask Luau: put 'local _: never = NAME' below it, and read the type in the error of
     'luau-analyze --solver=new FILE'. Without the types of Roblox it often knows less than luve.
  3. To see it again: tools/lsp.py BUILD PROJECT 'hover FILE:LINE:COLUMN'
  A refactoring or a speedup must change nothing at all.

IF ALL CHANGES ARE WANTED
  Run it again with --accept and the code from the last line. The code stands for exactly these changes, so one more
  that comes later fails again. Say in the commit message what changed and why.

Exits with 0 if nothing differs or all is accepted, 1 if something differs, and 2 if a server fails.
"""
import argparse
import collections
import concurrent.futures
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import lsp

GATE = Path(__file__).resolve().parent / 'gate'
# Comments and plain strings have no names. Those inside `{}` of an interpolated string are found as well.
NAMES = re.compile(rb'--\[(=*)\[.*?\]\1\]|--[^\n]*|\[(=*)\[.*?\]\2\]|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|\d\w*|(?P<name>[A-Za-z_]\w*)', re.S)
KEYWORDS = set(b'and break do else elseif end false for function if in local nil not or repeat return then true until while'.split())
VAGUE = re.compile(r'(?:\S+: )?(?:any|unknown|\*error-type\*|\?)')
# To read each answer as JSON takes longer than to make it.
ANSWER = re.compile(rb'\{"jsonrpc":"2\.0","id":(\d+),"result":')
FENCE = re.compile(r'```luau\n(.*?)\n```', re.S)


EVERY, CHUNK = 10, 40


class Build:
    """A server that gets many requests at once. Its answers are kept as the bytes that came."""
    def __init__(self, binary, folder):
        self.folder, self.last = folder, 0
        self.server = subprocess.Popen([binary, 'lsp'], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=1 << 20)
        try:
            self.begin(folder)
        except (EOFError, BrokenPipeError):
            self.stop()
            raise

    def begin(self, folder):
        root = {'uri': folder.as_uri(), 'name': folder.name}
        self.ask([('initialize', {'processId': os.getpid(), 'rootUri': root['uri'], 'capabilities': lsp.CAPABILITIES, 'workspaceFolders': [root]})])
        self.write({'method': 'initialized', 'params': {}})

    def write(self, *messages):
        for message in messages:
            body = json.dumps({'jsonrpc': '2.0', **message}).encode()
            self.server.stdin.write(b'Content-Length: %d\r\n\r\n%b' % (len(body), body))
        self.server.stdin.flush()

    def ask(self, requests, before=()):
        """The body of each answer, in the order of the requests."""
        first = self.last + 1
        self.last += len(requests)
        messages = [*before, *({'id': first + i, 'method': method, 'params': params} for i, (method, params) in enumerate(requests))]
        # The server stops to read while nobody reads its answers.
        writer = threading.Thread(target=self.send, args=(messages,))
        writer.start()
        answers = {}
        while len(answers) < len(requests):
            body = self.read()
            if number := ANSWER.match(body):
                answers[int(number[1])] = body
                continue
            message = json.loads(body)
            if 'method' not in message:
                answers[message['id']] = body
            elif 'id' in message:
                asked = message['method'] == 'workspace/configuration'
                writer.join()
                self.write({'id': message['id'], 'result': [None] * len(message['params']['items']) if asked else None})
        writer.join()
        return [answers[first + i] for i in range(len(requests))]

    def send(self, messages):
        # If the server ended, `read` says so.
        with contextlib.suppress(BrokenPipeError):
            self.write(*messages)

    def stop(self):
        self.server.kill()
        self.server.wait()
        with contextlib.suppress(BrokenPipeError):
            self.server.stdin.close()

    def read(self):
        header = self.server.stdout.readline()
        if not header:
            raise EOFError(f'{self.server.args[0]} ended with status {self.server.wait()} in {self.folder}')
        self.server.stdout.readline()
        return self.server.stdout.read(int(header.split(b':')[1]))


def projects(root):
    """Each directory with a project, by its name from `root`."""
    marks = ('luve.jsonc', '.luaurc', '.git')
    for first in sorted(path for path in root.iterdir() if path.is_dir()):
        inner = [] if any((first / mark).exists() for mark in marks) else [path for path in first.iterdir() if path.is_dir()]
        yield from sorted(inner) if inner and not any(first.glob('*.lua*')) else [first]


def sources(folder, every):
    """The same files each time: those whose name has the right hash."""
    found = []
    for base, names, files in os.walk(folder, followlinks=True):
        names[:] = sorted(name for name in names if name != 'node_modules' and not name.startswith('.'))
        found += [os.path.relpath(os.path.join(base, name), folder) for name in files
                  if name.endswith(('.lua', '.luau')) and not name.endswith('.d.luau')]
    return sorted(file for file in found if int(hashlib.sha256(file.encode()).hexdigest()[:8], 16) % every == 0)


def unpack(folder):
    """The programs of tools/gate, each as a file."""
    for mode in 'strict', 'nonstrict':
        (folder / mode).mkdir()
        (folder / mode / '.luaurc').write_text(f'{{"languageMode": "{mode}"}}')
    for source in 'luau-tests.txt', 'cases.txt':
        for part in re.split(r'^@@ ', (GATE / source).read_text(), flags=re.M)[1:]:
            name, _, text = part.partition('\n')
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(re.sub(r'^@= .*\n?', '', text, flags=re.M))


def places(text):
    """Line, column and text of each name."""
    line, start, at = 0, 0, 0
    for found in NAMES.finditer(text):
        line += text.count(b'\n', at, found.start())
        at = found.start()
        if found['name'] and found['name'] not in KEYWORDS:
            start = text.rfind(b'\n', 0, at) + 1
            yield line, at - start, found['name'].decode()


def compare(job):
    """The changes in some files of a project, how many answers were compared, and how many of them say something."""
    binaries, folder, files = job
    builds = []
    changes, count, full = [], 0, 0
    try:
        for binary in binaries:
            builds.append(Build(binary, folder))
        for file in files:
            text = (folder / file).read_bytes()
            try:
                document = {'uri': (folder / file).as_uri(), 'languageId': 'luau', 'version': 1, 'text': text.decode()}
            except UnicodeDecodeError:
                continue
            own, names = {'textDocument': {'uri': document['uri']}}, list(places(text))
            whole = {'start': {'line': 0, 'character': 0}, 'end': {'line': text.count(b'\n') + 1, 'character': 0}}
            requests = [('textDocument/hover', {**own, 'position': {'line': line, 'character': column}}) for line, column, _ in names]
            requests += [('textDocument/inlayHint', {**own, 'range': whole}), ('textDocument/diagnostic', own)]
            old, new = (build.ask(requests, [{'method': 'textDocument/didOpen', 'params': {'textDocument': document}}]) for build in builds)
            for build in builds:
                build.write({'method': 'textDocument/didClose', 'params': own})
            count += len(requests)
            full += sum(b'"contents"' in answer[:80] for answer in new)
            for (line, column, name), a, b in zip(names, old, new):
                if a != b:
                    changes.append((file, line + 1, column + 1, name, shown(a), shown(b)))
            for a, b, read in (old[-2], new[-2], hints), (old[-1], new[-1], problems):
                if a != b:
                    before, after = collections.Counter(read(a)), collections.Counter(read(b))
                    gone, come = before - after, after - before
                    for where in sorted({key[:3] for key in [*gone, *come]}):
                        said = [' & '.join(sorted(key[3] for key in side.elements() if key[:3] == where)) for side in (gone, come)]
                        changes.append((file, *where, *said))
    finally:
        for build in builds:
            build.stop()
    return folder.name, changes, count, full


def result(body):
    message = json.loads(body)
    return message['result'] if 'result' in message else {'contents': {'value': 'error: ' + message['error']['message']}}


def shown(body):
    """What a hover says: the code in it, or all if it has none."""
    text = ((result(body) or {}).get('contents') or {}).get('value', '')
    return (FENCE.search(text) or [None, text])[1] if FENCE.search(text) else text


def hints(body):
    for hint in result(body) or []:
        label = hint['label'] if isinstance(hint['label'], str) else ''.join(part['value'] for part in hint['label'])
        yield hint['position']['line'] + 1, hint['position']['character'] + 1, '(hint)', label


def problems(body):
    for item in (result(body) or {}).get('items', []):
        start = item['range']['start']
        yield start['line'] + 1, start['character'] + 1, '(problem)', item['message']


def kind(change):
    _, _, _, name, old, new = change
    if name == '(problem)':
        return 'problem'
    vague = [not text or VAGUE.fullmatch(text) is not None for text in (old, new)]
    return 'other' if vague[0] == vague[1] else 'lost' if vague[1] else 'gained'


def report(found, show):
    """Prints each distinct change, the worst first."""
    groups = collections.defaultdict(list)
    for project, changes in found.items():
        for change in changes:
            groups[kind(change), *change[3:]].append((project, *change[:3]))
    order = ['lost', 'problem', 'other', 'gained']
    printed = collections.Counter()
    for (sort, name, old, new), at in sorted(groups.items(), key=lambda item: (order.index(item[0][0]), -len(item[1]), item[0])):
        printed[sort] += 1
        if printed[sort] > show:
            continue
        project, file, line, column = min(at)
        again = f'  ({len(at)} places)' if len(at) > 1 else ''
        print(f'{sort:8}{project}/{file}:{line}:{column}  {name}{again}')
        a, b = cut(old or 'nothing', new or 'nothing')
        print(f'    old  {a}\n    new  {b}')
    for sort in order:
        if printed[sort] > show:
            print(f'{sort:8}{printed[sort] - show} more, see --show')
    files = len({(project, change[0]) for project, changes in found.items() for change in changes})
    print(', '.join(f'{printed[sort]} {sort}' for sort in order) + f' (each counted once), in {files} files')


def cut(a, b, width=150):
    """Both texts in one line each, from shortly before the first place where they differ."""
    a, b = (re.sub(r'\s+', ' ', text) for text in (a, b))
    same = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    start = max(0, same - 40) if max(len(a), len(b)) > width else 0
    return [('...' if start else '') + text[start:start + width] + ('...' if len(text) > start + width else '') for text in (a, b)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in 'old', 'new', 'projects':
        parser.add_argument(name, metavar=name.upper(), type=Path)
    parser.add_argument('--accept', default='', metavar='CODE', help='take exactly the changes with this code as wanted')
    parser.add_argument('--show', type=int, default=10, metavar='N', help='print at most N changes of each kind (default 10)')
    parser.add_argument('--every', type=int, default=EVERY, metavar='N', help=f'compare about one file in N (default {EVERY}), 1 for all')
    parser.add_argument('--jobs', type=int, default=max(1, min(6, (os.cpu_count() or 2) // 2)), metavar='N', help='how many pairs of servers run at once')
    args, began = parser.parse_args(), time.monotonic()
    binaries = [str(path.resolve()) for path in (args.old, args.new)]
    with tempfile.TemporaryDirectory(prefix='luve-answers-') as temp, concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        programs = Path(temp).resolve() / 'programs'
        programs.mkdir()
        unpack(programs)
        jobs = []
        for folder in [*projects(args.projects.resolve()), programs]:
            files = sources(folder, 1 if folder == programs else args.every)
            jobs += [(binaries, folder, files[i:i + CHUNK]) for i in range(0, len(files), CHUNK)]
        found, count, full = collections.defaultdict(list), 0, collections.Counter()
        try:
            for name, changes, compared, said in pool.map(compare, jobs):
                found[name] += changes
                count += compared
                full[name] += said
        except (EOFError, BrokenPipeError) as stopped:
            print(f'answers.py: {stopped}', file=sys.stderr)
            return 2
    silent = [name for name in found if not full[name]]
    if silent or len(found) < 2:
        print(f'answers.py: {"NEW has no hover at all in " + ", ".join(silent) if silent else f"no projects in {args.projects}"}', file=sys.stderr)
        return 2
    files = sum(len(job[2]) for job in jobs)
    size = f'{count} answers in {files} files of {len(found)} projects, {time.monotonic() - began:.0f} s'
    if not any(found.values()):
        print(f'the same {size}')
        return 0
    report(found, args.show)
    code = hashlib.sha256(json.dumps(sorted((name, sorted(changes)) for name, changes in found.items() if changes)).encode()).hexdigest()[:10]
    if code == args.accept:
        print(f'accepted as {code}: compared {size}')
        return 0
    print(f'compared {size}. What this means: tools/answers.py --help. If all changes are wanted: --accept {code}')
    return 1


if __name__ == '__main__':
    sys.exit(main())
