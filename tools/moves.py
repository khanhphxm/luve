#!/usr/bin/env python3
"""Moves random files and folders of a project the way an editor does, and checks that nothing breaks.

usage: moves.py LUVE PROJECT [--moves N] [--seed N] [--rojo ROJO] [--project] [--keep]

Each round asks the language server what to change, changes that, moves the files and runs 'analyze'. It must find the
same problems as before, apart from paths and from each 'require' that was broken already. Then the files move back, which
must restore every byte, or else write another path that leads to the same module. With --rojo, the
sourcemap is made again after each move. With --project, the project gets
a 'default.project.json' that names each of its folders, and no sourcemap. PROJECT itself stays as it is: the work is done on a copy.
Prints each round that differs, and what the server said that it could not do. Exits with 1 if a round differs without
a word about it.
"""
import argparse
import collections
import contextlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote, unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lsp import Client  # noqa: E402

SOURCE = ('.luau', '.lua')


def sources(root):
    found = []
    for folder, folders, files in os.walk(root):
        folders[:] = [name for name in folders if name not in ('.git', '.cache')]
        found += [os.path.relpath(os.path.join(folder, name), root) for name in files if name.endswith(SOURCE)]
    return sorted(found)


def snapshot(root):
    texts = {}
    for folder, folders, files in os.walk(root):
        folders[:] = [name for name in folders if name not in ('.git', '.cache')]
        for name in files:
            path = os.path.join(folder, name)
            if name != 'sourcemap.json' and not os.path.islink(path):
                with open(path, 'rb') as file:
                    texts[os.path.relpath(path, root)] = file.read()
    return texts


def stem(path):
    return re.sub(r'(\.server|\.client|\.d)?\.luau?$', '', os.path.basename(path))


def suffix(path):
    return os.path.basename(path)[len(stem(path)):]


def choose(random_, root):
    """A list of (old, new), and what kind of move it is."""
    files = sources(root)
    folders = sorted({os.path.dirname(path) for path in files} - {''})
    above = sorted({'/'.join(folder.split('/')[:n]) for folder in folders for n in range(1, folder.count('/') + 2)})
    new_name = f'Moved{random_.randrange(1000)}'
    kind = random_.choice(['rename', 'rename', 'move', 'move', 'new folder', 'rename folder', 'rename folder', 'move folder', 'to folder', 'to file', 'several', 'swap'])
    file = random_.choice(files)
    plain = [path for path in files if not os.path.basename(path).startswith('init.')]
    if kind == 'rename':
        file = random_.choice(plain)
        return kind, [(file, os.path.join(os.path.dirname(file), new_name + suffix(file)))]
    if kind == 'move':
        file = random_.choice(plain)
        return kind, [(file, os.path.join(random_.choice(above), os.path.basename(file)))]
    if kind == 'new folder':
        file = random_.choice(plain)
        return kind, [(file, os.path.join(random_.choice(above), new_name, 'deep', os.path.basename(file)))]
    if kind == 'rename folder':
        folder = random_.choice(above)
        return kind, [(folder, os.path.join(os.path.dirname(folder), new_name))]
    if kind == 'move folder':
        folder = random_.choice(above)
        return kind, [(folder, os.path.join(random_.choice(above), os.path.basename(folder)))]
    if kind == 'to folder':
        file = random_.choice(plain)
        return kind, [(file, os.path.join(os.path.dirname(file), stem(file), 'init' + suffix(file)))]
    if kind == 'to file':
        inits = [path for path in files if os.path.basename(path).startswith('init.') and os.path.dirname(path)]
        if not inits:
            return 'none', []
        file = random_.choice(inits)
        return kind, [(file, os.path.dirname(file) + suffix(file))]
    if kind == 'swap':
        a, b = random_.sample(plain, 2)
        return kind, [(a, b), (b, a)]
    folder = random_.choice(above)
    chosen = random_.sample(plain, min(len(plain), random_.randrange(2, 6)))
    return kind, [(file, os.path.join(folder, os.path.basename(file))) for file in chosen]


def possible(root, moves):
    leaving = {old for old, _ in moves}
    arriving = [new for _, new in moves]
    return moves and len(set(arriving)) == len(arriving) and all(
        old != new and not (new + '/').startswith(old + '/')
        and (new in leaving or not os.path.lexists(os.path.join(root, new))) for old, new in moves)


def new_place(moves, path):
    best = max((move for move in moves if path == move[0] or path.startswith(move[0] + '/')), key=lambda move: len(move[0]), default=None)
    return best[1] + path[len(best[0]):] if best else path


def offset(line, units):
    return len(line.encode('utf-8')[:units].decode('utf-8'))


def apply(root, edit):
    """Makes the edits to files that no editor has open. Returns the lines that changed."""
    touched = set()
    for change in (edit or {}).get('documentChanges', []):
        path = unquote(change['textDocument']['uri'][len('file://'):])
        with open(path, encoding='utf-8', newline='') as file:
            lines = re.split(r'(?<=\n)', file.read())
        for item in sorted(change['edits'], key=lambda item: (item['range']['start']['line'], item['range']['start']['character']), reverse=True):
            start, end = item['range']['start'], item['range']['end']
            assert start['line'] == end['line'], item
            line = lines[start['line']]
            lines[start['line']] = line[:offset(line, start['character'])] + item['newText'] + line[offset(line, end['character']):]
            touched.add((os.path.relpath(path, root), start['line'] + 1))
        with open(path, 'w', encoding='utf-8', newline='') as file:
            file.write(''.join(lines))
    return touched


def make_moves(root, moves):
    """All at once, by way of a folder outside."""
    made = []
    with tempfile.TemporaryDirectory(dir=os.path.dirname(root), prefix='.moves-') as aside:
        for i, (old, _) in enumerate(moves):
            os.rename(os.path.join(root, old), os.path.join(aside, str(i)))
        for i, (_, new) in enumerate(moves):
            folder = os.path.dirname(os.path.join(root, new))
            missing = folder
            while not os.path.isdir(missing):
                made.append(missing)
                missing = os.path.dirname(missing)
            os.makedirs(folder, exist_ok=True)
            os.rename(os.path.join(aside, str(i)), os.path.join(root, new))
    return made


class Project:
    def __init__(self, luve, source, rojo, project):
        self.luve, self.rojo = luve, rojo
        self.work = os.path.realpath(tempfile.mkdtemp(prefix='luve-moves-'))
        self.root = os.path.join(self.work, 'project')
        shutil.copytree(source, self.root, symlinks=True, ignore=shutil.ignore_patterns('.git'))
        if project:
            tree = {name: {'$path': name} for name in sorted(os.listdir(self.root)) if os.path.isdir(os.path.join(self.root, name))}
            with contextlib.suppress(FileNotFoundError):
                os.remove(os.path.join(self.root, 'sourcemap.json'))
            with open(os.path.join(self.root, 'default.project.json'), 'w') as file:
                json.dump({'name': 'moves', 'tree': {'$className': 'Folder', **tree}}, file)
        self.map()
        self.notes = []
        self.client = Client(luve, self.root, notified=self.hear)

    def hear(self, method, params):
        if method == 'window/showMessage':
            self.notes += params['message'].split('\n')[1:]

    def map(self):
        if self.rojo:
            subprocess.run([self.rojo, 'sourcemap', '--include-non-scripts', '-o', 'sourcemap.json'], cwd=self.root, check=True, capture_output=True)

    def analyze(self):
        out = subprocess.run([self.luve, 'analyze', '--cache-dir', os.path.join(self.work, 'cache'), '.'], cwd=self.root, capture_output=True, text=True).stdout
        return [line for line in out.split('\n') if re.match(r'.+?:\d+:\d+ ', line)]

    def definition(self, path, text, line, column):
        """The file that the place leads to if the file holds `text`."""
        document = {'uri': self.client.uri(path)}
        self.client.notify('textDocument/didOpen', {'textDocument': {**document, 'languageId': 'luau', 'version': 1, 'text': text.decode()}})
        answer = self.client.request('textDocument/definition', {'textDocument': document, 'position': {'line': line, 'character': column}})
        self.client.notify('textDocument/didClose', {'textDocument': document})
        found = answer.get('result') or []
        return (found if isinstance(found, dict) else found[0])['uri'] if found else None

    def ask(self, moves):
        uri = lambda path: 'file://' + quote(os.path.join(self.root, path))
        self.notes = []
        start = time.time()
        edit = self.client.request('workspace/willRenameFiles', {'files': [{'oldUri': uri(old), 'newUri': uri(new)} for old, new in moves]})
        if 'error' in edit:
            print(f'   error: {edit["error"]}')
        edit = edit.get('result')
        self.took = time.time() - start
        return edit


def compared(lines, moves, touched, back):
    """Problems by where they were before the move, without columns on lines that changed."""
    found = collections.Counter()
    for line in lines:
        path, row, column, rest = re.match(r' *(.+?):(\d+):(\d+) (.*)', line).groups()
        if back:
            path = new_place([(new, old) for old, new in moves], path)
        if (path, int(row)) in touched:
            column = '*'
        found[f'{path}:{row}:{column} {rest}'] += 1
    return found


def differences(before, after, moves, touched):
    """The problems that are new and those that are gone. What becomes of a 'require' that was broken already does not count."""
    at = re.compile(r' *(.+?:\d+):\d+ \w+\[[a-z-]+-require\]')
    broken = {match[1] for match in map(at.match, before) if match}
    old, new = compared(before, moves, touched, False), compared(after, moves, touched, True)
    counts = lambda found: [line for line in found if not ((match := at.match(re.sub(r':\*', ':0', line, count=1))) and match[1] in broken)]
    return counts(new - old), counts(old - new)


def leads_alike(old, new, definition):
    """Whether two texts of a file differ only in paths of 'require' that lead to the same module, or led to none.
    `definition` says what is at a line and column, from 0, of a text."""
    was, now = old.split(b'\n'), new.split(b'\n')
    if len(was) != len(now):
        return False
    call = re.compile(rb'(.*?\brequire\()([^()]*)(\).*)', re.S)
    for line, (a, b) in enumerate(zip(was, now)):
        if a == b:
            continue
        one, other = call.fullmatch(a), call.fullmatch(b)
        if not one or not other or (one[1], one[3]) != (other[1], other[3]):
            return False
        target = definition(old, line, one.end(2) - 1)
        if target and target != definition(new, line, other.end(2) - 1):
            return False
    return True


def remove_empty(folders):
    for folder in sorted(set(folders), key=len, reverse=True):
        if os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)


def restore(root, first, made):
    last = snapshot(root)
    for path in first.keys() | last.keys():
        target = os.path.join(root, path)
        if first.get(path) == last.get(path):
            continue
        if path in first:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, 'wb') as file:
                file.write(first[path])
        else:
            os.remove(target)
    remove_empty(made)


def main():
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument('luve')
    parser.add_argument('project')
    parser.add_argument('--moves', type=int, default=100)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--rojo')
    parser.add_argument('--project', action='store_true', dest='own')
    parser.add_argument('--keep', action='store_true')
    options = parser.parse_args()
    random_ = random.Random(options.seed)
    project = Project(os.path.abspath(options.luve), options.project, options.rojo and os.path.abspath(options.rojo), options.own)
    root = project.root
    before, first = project.analyze(), snapshot(root)
    refused = rewritten = 0
    count, kinds, silent, told, slowest, edited = 0, collections.Counter(), 0, 0, 0.0, 0
    while count < options.moves:
        kind, moves = choose(random_, root)
        if not possible(root, moves):
            continue
        count += 1
        kinds[kind] += 1
        try:
            edit = project.ask(moves)
        except (EOFError, TimeoutError):
            print(f'no answer to {moves}')
            raise
        slowest = max(slowest, project.took)
        touched = apply(root, edit)
        edited += len(touched)
        notes = project.notes
        told += len(notes) > 0
        made = make_moves(root, moves)
        try:
            project.map()
        except subprocess.CalledProcessError:
            # A file that a project or model of Rojo needs is gone.
            refused += 1
            make_moves(root, [(new, old) for old, new in moves])
            restore(root, first, made)
            project.map()
            continue
        worse, better = differences(before, project.analyze(), moves, touched)
        back = [(new, old) for old, new in moves]
        edit = project.ask(back)
        apply(root, edit)
        make_moves(root, back)
        remove_empty(made)
        project.map()
        last = snapshot(root)
        changed = sorted(path for path in first.keys() | last.keys() if first.get(path) != last.get(path))
        other = [path for path in changed if path in first and path in last
                 and leads_alike(first[path], last[path], lambda text, line, column: project.definition(path, text, line, column))]
        changed = [path for path in changed if path not in other]
        rewritten += len(other) > 0
        if worse or better or changed or notes:
            print(f'{count}. {kind}: {", ".join(f"{old} -> {new}" for old, new in moves)}')
            for line in notes[:12]:
                print(f'   said: {line}')
            for sign, lines in (('new', worse), ('gone', better)):
                for line in lines[:6]:
                    print(f'   {sign}: {line}')
            for path in changed[:6]:
                was, now = (first.get(path) or b'').split(b'\n'), (last.get(path) or b'').split(b'\n')
                line = next(((a, b) for a, b in zip(was, now) if a != b), (b'', b''))
                print(f'   not restored: {path}: {line[0].decode()} -> {line[1].decode()}')
            sys.stdout.flush()
        if (worse or better or changed) and not notes:
            silent += 1
        restore(root, first, made)
    print(f'{count} moves ({", ".join(f"{kind} {n}" for kind, n in kinds.most_common())}), {edited} lines changed. '
          f'{told} with something left alone and said, {silent} that differ without a word. Slowest answer {slowest:.2f} s.')
    if rewritten:
        print(f'{rewritten} came back with another path to the same module.')
    if refused:
        print(f'{refused} of them left Rojo without a file that it needs, and were not checked.')
    project.client.request('shutdown', None)
    project.client.notify('exit', None)
    if not options.keep:
        shutil.rmtree(project.work)
    sys.exit(silent > 0)


if __name__ == '__main__':
    main()
