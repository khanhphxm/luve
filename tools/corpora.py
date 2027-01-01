#!/usr/bin/env python3
"""Builds the real projects that the analyzer is measured on. Needs git and, for rojo-plugin, rojo.

usage: corpora.py OUT [NAME]...     (names: nevermore react-lua lute rojo-plugin; all if omitted)

OUT must be outside this repository, and existing results in it are replaced. Every source is a pinned
commit, so two runs give the same files. The corpora are:

  nevermore-roblox, nevermore-definitions    NevermoreEngine, with its requires resolved
  react-lua-roblox, react-lua-definitions    react-lua, with its requires resolved
  lute                                       As it is, with the aliases of its .luaurc. Not a Roblox project
  rojo-plugin                                Rojo's Studio plugin, with a sourcemap made by rojo

"roblox" uses our built-in Roblox types, and "definitions" the definition file of luve.

The first two find modules through loaders that analyzers do not follow, so this rewrites their requires to
relative paths. Lines keep their numbers. It is not always known which module is meant:

  nevermore   require("Maid") is resolved like the loader does it: a module of that name in the package
              itself or in those that its package.json depends on. If several have the name the nearest is
              taken, and if none has it, the nearest in the whole repository. Both are guesses, and counted
  react-lua   "@pkg/@jsdotlua/NAME" becomes modules/NAME/src. Nothing is guessed

A name found nowhere, such as "Jest" or luau-polyfill, stays as it is and does not resolve. The counts and
each guess are in OUT/NAME-report.txt.
"""
import collections
import json
import os
import re
import shutil
import subprocess
import sys

NEVERMORE = ('https://github.com/Quenty/NevermoreEngine', '9ca2d2eb00e4f6358a5aea7192979b7e053ca587')
REACT = ('https://github.com/jsdotlua/react-lua', '2e652e7ecf269b2611f5b58642c6740fc616f858')
LUTE = ('https://github.com/luau-lang/lute', 'a4fbce2b78fe307878c2dfe594e753c33a574836')
ROJO = ('https://github.com/rojo-rbx/rojo', 'f486090545b4d6168d1ee7b91d474e5a6e9616fd')
DEFINITIONS = ('https://github.com/JohnnyMorganz/luau-lsp', 'e9088064488d411ba20a41a17ac349fbcc86135e')

SETTINGS = {
    'roblox': {'environment': 'roblox'},
    'definitions': {'environment': 'standard', 'types': {'definitions': ['globalTypes.d.luau']}},
}
LOADER = re.compile(r'^local require = require\(.*\)\.(?:load|bootstrap\w+)\(.*\)', re.M)
# It keeps copies of Maid and others for itself.
LOADER_PACKAGE = 'src/loader'
BARE_REQUIRE = re.compile(r'\brequire\("([\w.]+)"\)')
PACKAGE_REQUIRE = re.compile(r'(\brequire\()"@pkg/@jsdotlua/([\w-]+)"\)')
FILE_REQUIRE = re.compile(r'(\brequire\("\.[^"]*)\.luau?"\)')


def git(cwd, *args):
    subprocess.run(['git', '-c', 'advice.detachedHead=false', *args], cwd=cwd, check=True, stdout=subprocess.DEVNULL)


def checkout(out, source, submodules=False):
    """The pinned commit, which is fetched once. Git checks that the content is what the hash says."""
    url, commit = source
    path = os.path.join(out, 'sources', f'{url.rsplit("/", 1)[1]}-{commit[:10]}')
    if not os.path.exists(path):
        partial = path + '.partial'
        shutil.rmtree(partial, ignore_errors=True)
        os.makedirs(partial)
        git(partial, 'init', '--quiet')
        git(partial, 'fetch', '--quiet', '--depth', '1', url, commit)
        git(partial, 'checkout', '--quiet', 'FETCH_HEAD')
        if submodules:
            git(partial, 'submodule', '--quiet', 'update', '--init', '--depth', '1')
        os.rename(partial, path)
    return path


def sources_below(root, directories):
    """Relative paths of the Luau files, in a fixed order. Templates have placeholders and do not parse."""
    found = []
    for directory in directories:
        for path, inner, files in os.walk(os.path.join(root, directory)):
            inner[:] = sorted(name for name in inner if not name.startswith('.') and name not in ('node_modules', 'templates'))
            found += [os.path.relpath(os.path.join(path, f), root) for f in sorted(files) if f.endswith(('.lua', '.luau'))]
    return found


def stem(path):
    return re.sub(r'\.luau?$', '', path)


def required_path(source, target):
    """The require of file `target` in file `source`."""
    name = stem(target)
    if os.path.basename(name) == 'init':
        name = os.path.dirname(name)
    # Seen from an init file, "./" is the directory above its own.
    base = os.path.dirname(source)
    if os.path.basename(stem(source)) == 'init':
        base = os.path.dirname(base)
    relative = os.path.relpath(name, base)
    return f'"{relative if relative.startswith("..") else "./" + relative}"'


def write_corpus(out, name, files, definitions):
    for mode, settings in SETTINGS.items():
        root = os.path.join(out, f'{name}-{mode}')
        shutil.rmtree(root, ignore_errors=True)
        for path, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(root, path)), exist_ok=True)
            with open(os.path.join(root, path), 'w', encoding='utf8', newline='') as file:
                file.write(text)
        with open(os.path.join(root, 'luve.jsonc'), 'w') as file:
            json.dump(settings, file)
        if mode == 'definitions':
            shutil.copy(definitions, os.path.join(root, 'globalTypes.d.luau'))


def read(root, path):
    with open(os.path.join(root, path), encoding='utf8', newline='') as file:
        return file.read()


def write_report(out, name, counts, notes):
    summary = ', '.join(f'{count} {what}' for what, count in sorted(counts.items()))
    print(f'{name}: {summary}')
    with open(os.path.join(out, f'{name}-report.txt'), 'w') as file:
        file.write('\n'.join([summary, *notes]) + '\n')


def package_scopes(root):
    """For each package directory, those whose modules its loader finds: itself and all it depends on."""
    directories, needs = {}, {}
    for path, inner, files in os.walk(root):
        inner[:] = [name for name in inner if name not in ('node_modules', '.git')]
        if 'package.json' in files:
            manifest = json.loads(read(path, 'package.json'))
            directory = os.path.relpath(path, root)
            directories[manifest.get('name', directory)] = directory
            needs[directory] = [name for key in ('dependencies', 'devDependencies', 'peerDependencies')
                                for name in manifest.get(key, {})]
    scopes = {}
    for directory in needs:
        reached, waiting = {directory}, [directory]
        while waiting:
            for name in needs[waiting.pop()]:
                found = directories.get(name)
                if found and found not in reached:
                    reached.add(found)
                    waiting.append(found)
        scopes[directory] = reached
    return scopes


def nevermore(out, definitions):
    root = checkout(out, NEVERMORE)
    paths = sources_below(root, ['games', 'plugins', 'src', 'tools'])
    scopes = package_scopes(root)
    modules = collections.defaultdict(list)
    for path in paths:
        name = os.path.basename(stem(path))
        modules[os.path.basename(os.path.dirname(path)) if name == 'init' else name].append(path)

    def package(path):
        while path and path not in scopes:
            path = os.path.dirname(path)
        return path
    counts, notes, files = collections.Counter(files=len(paths)), [], {}
    for path in paths:
        text = read(root, path)
        files[path] = text
        if not LOADER.search(text):
            continue
        scope = scopes.get(package(path), set())
        hidden = {LOADER_PACKAGE} - {package(path)}

        def resolve(match):
            named = [other for other in modules[match[1]] if other != path and package(other) not in hidden]
            if not named:
                counts['requires not found'] += 1
                return match[0]
            known = [other for other in named if package(other) in scope]
            near = min(known or named, key=lambda other: (os.path.relpath(other, os.path.dirname(path)).count('/'), other))
            if len(known) == 1:
                counts['requires resolved'] += 1
            else:
                counts['requires guessed'] += 1
                why = f'nearest of {len(known)}' if known else 'not in a dependency'
                notes.append(f'{path}: {match[1]} -> {near} ({why})')
            return f'require({required_path(path, near)})'
        files[path] = LOADER.sub(lambda match: '-- ' + match[0], BARE_REQUIRE.sub(resolve, text))
    write_corpus(out, 'nevermore', files, definitions)
    write_report(out, 'nevermore', counts, notes)


def react_lua(out, definitions):
    root = checkout(out, REACT)
    paths = sources_below(root, ['modules', 'bin', 'roblox-model', 'WorkspaceStatic'])
    counts, files = collections.Counter(files=len(paths)), {}
    for path in paths:
        def resolve(match):
            target = f'modules/{match[2]}/src'
            if not os.path.isdir(os.path.join(root, target)):
                counts['requires not found'] += 1
                return match[0]
            counts['requires resolved'] += 1
            return match[1] + required_path(path, target + '/init') + ')'
        # A require may not end in the extension of the file.
        files[path] = FILE_REQUIRE.sub(r'\1")', PACKAGE_REQUIRE.sub(resolve, read(root, path)))
    # It decides what './' means in an init file.
    files['.darklua.json'] = read(root, '.darklua.json')
    write_corpus(out, 'react-lua', files, definitions)
    write_report(out, 'react-lua', counts, [])


def copy_tree(source, target):
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source, target, symlinks=True, ignore=shutil.ignore_patterns('.git'))


def lute(out, _):
    copy_tree(checkout(out, LUTE), os.path.join(out, 'lute'))
    print('lute: copied')


def rojo_plugin(out, _):
    if not shutil.which('rojo'):
        sys.exit('rojo-plugin needs rojo on PATH: https://github.com/rojo-rbx/rojo/releases')
    target = os.path.join(out, 'rojo-plugin')
    source = checkout(out, ROJO, submodules=True)
    shutil.rmtree(target, ignore_errors=True)
    os.makedirs(target)
    copy_tree(os.path.join(source, 'plugin'), os.path.join(target, 'plugin'))
    shutil.copy(os.path.join(source, 'plugin.project.json'), os.path.join(target, 'default.project.json'))
    subprocess.run(['rojo', 'sourcemap', '--include-non-scripts', '-o', 'sourcemap.json'], cwd=target, check=True)
    with open(os.path.join(target, 'luve.jsonc'), 'w') as file:
        json.dump(SETTINGS['roblox'], file)
    print('rojo-plugin: copied, with a sourcemap')


BUILDERS = {'nevermore': nevermore, 'react-lua': react_lua, 'lute': lute, 'rojo-plugin': rojo_plugin}


def main():
    names = sys.argv[2:] or list(BUILDERS)
    if len(sys.argv) < 2 or sys.argv[1].startswith('-') or not set(names) <= set(BUILDERS):
        sys.exit(__doc__)
    out = os.path.realpath(sys.argv[1])
    repository = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    if os.path.commonpath([out, repository]) == repository:
        sys.exit('OUT must be outside the repository')
    os.makedirs(out, exist_ok=True)
    definitions = None
    if {'nevermore', 'react-lua'} & set(names):
        definitions = os.path.join(checkout(out, DEFINITIONS), 'scripts/globalTypes.None.d.luau')
    for name in names:
        BUILDERS[name](out, definitions)


if __name__ == '__main__':
    main()
