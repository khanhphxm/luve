#!/usr/bin/env python3
"""Moves random files and folders across the borders of several Rojo projects, and checks that no 'require' breaks in silence.

usage: border_moves.py LUVE PROJECT --rojo ROJO --inside FOLDER... [--moves N] [--seed N]

Works on a copy of PROJECT in which each FOLDER gets a Rojo project of its own, and half of the paths in there that lead
to a module become paths through instances. What a 'require' leads to is found here, from what Rojo itself says about
the files, and not by asking luve. After each move every 'require' must lead where it did, or the server must have
named its place. Prints each round with one that does neither, and each with a place that was named though nothing
broke there. Exits with 1 if there is any.
"""
import argparse
import collections
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

from lsp import Client
from moves import SOURCE, Project, apply, make_moves, new_place, possible, restore, snapshot, sources, stem, suffix

COMMENT = re.compile(r'--\[(=*)\[.*?\]\1\]|--[^\n]*', re.S)
CALL = re.compile(r'\brequire\s*\(')
STEP = re.compile(r'\s*(?:\.\s*([A-Za-z_]\w*)|\[\s*(["\'])(.*?)\2\s*\]|:\s*(\w+)\(\s*(["\'])(.*?)\5[^()]*\))')
IDENTIFIER = re.compile(r'[A-Za-z_]\w*')
# Members of every instance, and words that cannot follow a dot.
TAKEN = {'Name', 'Parent', 'Changed', 'Clone', 'Destroy', 'GetChildren', 'and', 'break', 'do', 'else', 'elseif', 'end', 'false', 'for', 'function',
         'if', 'in', 'local', 'nil', 'not', 'or', 'repeat', 'return', 'then', 'true', 'until', 'while'}


class Node:
    def __init__(self, data, parent, folder, root):
        self.name, self.kind, self.parent, self.children = data['name'], data['className'], parent, collections.defaultdict(list)
        files = [os.path.relpath(os.path.join(folder, path), root) for path in data.get('filePaths', []) if path.endswith(SOURCE)]
        self.file = files[0] if len(files) == 1 and self.kind in ('ModuleScript', 'Script', 'LocalScript') else None
        for child in data.get('children', []):
            self.children[child['name']].append(Node(child, self, folder, root))

    def child(self, name):
        found = self.children.get(name, [])
        return found[0] if len(found) == 1 else None

    def all(self):
        yield self
        for group in self.children.values():
            for node in group:
                yield from node.all()


class World:
    """What every 'require' in a folder leads to."""
    def __init__(self, root, rojo):
        self.root, self.places = root, {}
        self.files = set(sources(root))
        projects = [os.path.dirname(path) for path in snapshot_names(root) if os.path.basename(path) == 'default.project.json']
        for folder in sorted(projects, key=lambda path: (path.count('/') if path else -1, path)):
            full = os.path.join(root, folder)
            made = subprocess.run([rojo, 'sourcemap', '--include-non-scripts', 'default.project.json'], cwd=full, capture_output=True, text=True)
            if made.returncode:
                raise RuntimeError(made.stderr)
            found = collections.defaultdict(list)
            for node in Node(json.loads(made.stdout), None, full, root).all():
                if node.file:
                    found[node.file].append(node)
            for path, nodes in found.items():
                self.places.setdefault(path, nodes[0] if len(nodes) == 1 else None)

    def by_file(self, importer, text):
        module = os.path.dirname(importer) if os.path.basename(importer).startswith('init.') else re.sub(r'\.luau?$', '', importer)
        # Luau cannot tell which one asks if a file or folder beside it has the same name.
        own = [module + end for end in ('.luau', '.lua', '/init.luau', '/init.lua') if module + end in self.files]
        if len(own) > 1 or not os.path.basename(importer).startswith('init.') and os.path.isdir(os.path.join(self.root, module)):
            return None
        at = os.path.dirname(importer) if not os.path.basename(importer).startswith('init.') else os.path.dirname(os.path.dirname(importer))
        if text.startswith('@self'):
            at, text = os.path.dirname(importer) if os.path.basename(importer).startswith('init.') else re.sub(r'\.luau?$', '', importer), text[5:]
        elif not text.startswith(('./', '../')):
            return None
        # An init file goes only by the name of its folder.
        if text.endswith('/init'):
            return None
        path = os.path.normpath(os.path.join(at, text.lstrip('/')))
        if path.startswith('..'):
            return None
        fits = [path + end for end in SOURCE] + [f'{path}/init{end}' for end in SOURCE]
        found = [fit for fit in fits if fit in self.files]
        folder = os.path.isdir(os.path.join(self.root, path))
        return found[0] if len(found) == 1 and not (folder and '/init.' not in found[0]) else None

    def by_instance(self, script, text):
        if text.startswith('@self'):
            at, text = script, text[5:]
        elif text.startswith(('./', '../')):
            at = script.parent
        else:
            return None
        for name in text.split('/'):
            if at and name not in ('', '.'):
                at = at.parent if name == '..' else at.child(name)
        return at

    def walk(self, script, text, code, depth=0):
        """The instance that the expression at the start of `text` means."""
        base = IDENTIFIER.match(text)
        if not base or depth > 8:
            return None
        rest = text[base.end():]
        if base[0] == 'script':
            at = script
        elif base[0] == 'game':
            at = script
            while at.parent:
                at = at.parent
            at = at if at.kind == 'DataModel' else None
        else:
            value = re.search(rf'\blocal\s+{base[0]}(?:\s*:[^=\n]*)?\s*=\s*', code)
            at = self.walk(script, code[value.end():].split('\n')[0], code, depth + 1) if value else None
        while at and (step := STEP.match(rest)):
            rest = rest[step.end():]
            name = step[1] or step[3] or step[6]
            if step[4] == 'GetService':
                at = next((node for group in at.children.values() for node in group if node.kind == name), None)
            else:
                at = at.parent if step[1] == 'Parent' else at.child(name)
        return at

    def requires(self, path):
        """(line, start, end, text, where it leads) of each call."""
        with open(os.path.join(self.root, path), encoding='utf-8', newline='') as file:
            text = file.read()
        code = COMMENT.sub(lambda match: re.sub(r'[^\n]', ' ', match[0]), text)
        script = self.places.get(path)
        loader = re.search(r'\blocal\s+require\s*=\s*', code)
        for call in CALL.finditer(code):
            if loader and call.start() > loader.end() + 1:
                break
            depth, end = 1, call.end()
            while depth and end < len(code):
                depth += {'(': 1, ')': -1}.get(code[end], 0)
                end += 1
            argument = code[call.end():end - 1].strip()
            string = re.fullmatch(r'(["\'`])(.*)\1', argument)
            if string and script:
                target = self.by_instance(script, string[2])
            elif string:
                target = self.by_file(path, string[2])
            else:
                target = self.walk(script, argument, code) if script else None
            if isinstance(target, Node):
                target = target.file if target.kind == 'ModuleScript' else None
            yield code.count('\n', 0, call.start()) + 1, call.end(), end - 1, argument, target

    def leads(self):
        return {(path, line, i): target for path in sorted(self.files) for i, (line, _, _, _, target) in enumerate(self.requires(path))}


def snapshot_names(root):
    for folder, folders, files in os.walk(root):
        folders[:] = [name for name in folders if name not in ('.git', '.cache')]
        for name in files:
            yield os.path.relpath(os.path.join(folder, name), root)


def add_project(root, folder, service):
    """A project for `folder`, that names what is in there. With `service` it is a place."""
    full = os.path.join(root, folder)
    tree = {stem(name) if name.endswith(SOURCE) else name: {'$path': name} for name in sorted(os.listdir(full))
            if os.path.isdir(os.path.join(full, name)) or name.endswith(SOURCE) and stem(name) != 'init'}
    if service:
        tree = {'$className': 'DataModel', 'ReplicatedStorage': {'Code': {'$className': 'Folder', **tree}}}
    else:
        tree = {'$className': 'Folder', **tree}
    with open(os.path.join(full, 'default.project.json'), 'w') as file:
        json.dump({'name': folder, 'tree': tree}, file, indent=2)


def use_instances(world, random_):
    """Writes half of the paths to modules as paths through instances."""
    for path in sorted(world.files):
        script = world.places.get(path)
        if not script:
            continue
        with open(os.path.join(world.root, path), encoding='utf-8', newline='') as file:
            text = file.read()
        for _, start, end, argument, target in reversed(list(world.requires(path))):
            goal = world.places.get(target) if target else None
            if not goal or argument[0] not in '"\'' or random_.random() < 0.5:
                continue
            above, chain = [], script
            while chain:
                above.append(chain)
                chain = chain.parent
            way = []
            while goal not in above:
                way.append(goal.name)
                goal = goal.parent
            plain = lambda name: f'.{name}' if IDENTIFIER.fullmatch(name) and name not in TAKEN else f':WaitForChild("{name}")'
            text = text[:start] + 'script' + '.Parent' * above.index(goal) + ''.join(map(plain, reversed(way))) + text[end:]
        with open(os.path.join(world.root, path), 'w', encoding='utf-8', newline='') as file:
            file.write(text)


def choose(random_, root, inside):
    files = sources(root)
    above = sorted({'/'.join(path.split('/')[:n]) for path in files for n in range(1, path.count('/') + 1)})
    side = lambda path: next((name for name in inside if path == name or path.startswith(name + '/')), '')
    # As often from and to a small part as from and to a large one.
    sides = sorted({side(path) for path in files})
    of = lambda paths, where: [path for path in paths if side(path) == where]
    start, goal = random_.sample(sides, 2)
    if random_.random() < 0.2:
        goal = start
    plain = [path for path in of(files, start) if not os.path.basename(path).startswith('init.')]
    target = random_.choice(of(above, goal) or above)
    new = f'Moved{random_.randrange(1000)}'
    kind = random_.choice(['file', 'file', 'file', 'folder', 'folder', 'new folder', 'several', 'swap', 'init', 'same name', 'same name folder', 'project'])
    moved = [path for path in of(above, start) if path not in inside] or above
    if kind == 'folder':
        folder = random_.choice(moved)
        return kind, [(folder, f'{target}/{os.path.basename(folder)}')]
    if kind == 'project':
        folder = random_.choice([name for name in inside if os.path.isdir(os.path.join(root, name))])
        return kind, [(folder, random_.choice([new, f'{target}/{new}']))]
    if kind == 'init':
        path = random_.choice([path for path in of(files, start) if os.path.basename(path).startswith('init.')] or files)
        return kind, [(path, f'{target}/{os.path.basename(path)}')]
    if not plain:
        return kind, []
    path = random_.choice(plain)
    if kind == 'new folder':
        return kind, [(path, f'{target}/{new}/deep/{os.path.basename(path)}')]
    if kind == 'several':
        return kind, [(path, f'{target}/{os.path.basename(path)}') for path in random_.sample(plain, min(len(plain), 4))]
    if kind == 'swap':
        other = random_.choice(of(files, goal))
        return kind, [(path, other), (other, path)]
    if kind == 'same name':
        other = random_.choice(of(files, goal))
        beside = os.path.dirname(other) if stem(other) == 'init' else other[:-len(suffix(other))]
        return kind, [(path, beside + random_.choice(SOURCE))]
    if kind == 'same name folder':
        folder, other = random_.choice(moved), random_.choice(of(files, goal))
        return kind, [(folder, other[:-len(suffix(other))])]
    return kind, [(path, f'{target}/{os.path.basename(path)}')]


def main():
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument('luve')
    parser.add_argument('project')
    parser.add_argument('--rojo', required=True)
    parser.add_argument('--inside', nargs='+', required=True)
    parser.add_argument('--moves', type=int, default=100)
    parser.add_argument('--seed', type=int, default=1)
    options = parser.parse_args()
    random_, rojo = random.Random(options.seed), os.path.abspath(options.rojo)
    work = os.path.realpath(tempfile.mkdtemp(prefix='luve-borders-'))
    root = os.path.join(work, 'project')
    shutil.copytree(options.project, root, symlinks=True, ignore=shutil.ignore_patterns('.git', '*.project.json', 'sourcemap.json'))
    for i, folder in enumerate(options.inside):
        add_project(root, folder, i % 2 == 0)
    use_instances(World(root, rojo), random_)
    before, first = World(root, rojo).leads(), snapshot(root)
    print(f'{sum(target is not None for target in before.values())} of {len(before)} requires lead to a module')
    told = []
    client = Client(os.path.abspath(options.luve), root, notified=lambda method, params: told.append(params['message']) if method == 'window/showMessage' else None)
    asker = Project.__new__(Project)
    asker.root, asker.client, asker.notes = root, client, []
    count, refused, broken, silent, needless, bad, kinds = 0, 0, 0, 0, 0, 0, collections.Counter()
    while count < options.moves:
        kind, moves = choose(random_, root, options.inside)
        if not possible(root, moves):
            continue
        told.clear()
        edit = asker.ask(moves)
        edited = apply(root, edit)
        made = make_moves(root, moves)
        back = [(new, old) for old, new in moves]
        try:
            after = World(root, rojo).leads()
        except RuntimeError as error:
            refused += 1
            after = None
        if after is not None:
            count += 1
            kinds[kind] += 1
            text = '\n'.join(told)
            said = {(path, int(line)) for path, line in re.findall(r'^(.+?\.luau?):(\d+): ', text, re.M)}
            total = max([int(number) for number in re.findall(r'(\d+) (?:places|requires)', text)], default=len(said))
            lost = []
            for (path, line, i), target in before.items():
                if target is None:
                    continue
                now = after.get((new_place(moves, path), line, i), '')
                if now != new_place(moves, target):
                    lost.append((new_place(moves, path), line, new_place(moves, target), now))
            quiet = [item for item in lost if item[:2] not in said]
            # The message names the first ones, and counts all.
            hidden = re.search(r'and (\d+) more', text)
            if hidden and len(lost) <= max(total, len(said) + int(hidden[1])):
                quiet = []
            wrong = {(new_place(moves, path), line) for (path, line, _), target in before.items() if target} - {item[:2] for item in lost}
            extra = said & wrong
            broken += len(lost)
            silent += len(quiet)
            needless += len(extra)
            if quiet or extra:
                bad += 1
                print(f'{count}. {kind}: {", ".join(f"{old} -> {new}" for old, new in moves)}   [{len(lost)} broken, {len(edited)} lines edited, {len(said)} said]')
                for path, line, target, now in quiet[:4]:
                    print(f'   SILENT {path}:{line}: meant {target}, now {now}')
                for path, line in sorted(extra)[:4]:
                    print(f'   NEEDLESS {path}:{line}')
                sys.stdout.flush()
        make_moves(root, back)
        restore(root, first, made)
    print(f'{count} moves ({", ".join(f"{kind} {n}" for kind, n in kinds.most_common())}), {refused} more that Rojo refuses. '
          f'{broken} requires could not follow, {silent} of them in silence. {needless} places named though nothing broke. {bad} rounds to look at.')
    client.request('shutdown', None)
    client.notify('exit', None)
    shutil.rmtree(work)
    sys.exit(bad > 0)


if __name__ == '__main__':
    main()
