#!/usr/bin/env python3
"""Edits code the way people do, and checks that a running language server answers like a new one.

Usage: tools/oracle.py LUVE [--first SEED] [--seeds N]

A seed gives files that require each other, and edits: typing, pasting, deleting, commenting out, renaming, moving,
changing types, unfinished syntax, undoing, saving, closing, removing files. In a fifth of the seeds, settings and type
files are also broken, repaired and removed. Each answer after an edit must equal that of a new server with the same
text, asked in another order, and diagnostics also those of 'luve analyze', which must refuse the same files. Not
compared are the folder, `resultId`, `version`, files without diagnostics, as a removed file gets an empty report, and
`unknown-loader` and broken settings, which 'analyze' reports once for all files. Of the differences that look alike,
one is shrunk. The files are those of Luau's tests and of tools/fuzz.py that require others. Exits with 1 if an answer
differs.
"""
import argparse
import bisect
import concurrent.futures
import contextlib
import itertools
import json
import os
import posixpath
import random
import re
import subprocess
import tempfile
import time
from pathlib import Path

import fuzz
import lsp
import luau_tests

ALL = 'workspace/diagnostic'
ASKED = {'completion': 6, 'diagnostic': 5, 'hover': 4, 'definition': 4, 'signatureHelp': 1, 'inlayHint': 1, 'rename': 1,
         'references': 1, 'documentSymbol': 1, 'semanticTokens/full': 1, 'codeAction': 1, ALL: .1,
         'workspace/symbol': .5, 'workspace/willRenameFiles': .3}
SETTINGS = ['{}', '{ "environment": "standard" }', '{ "environment": "roblox" }', '{ "exclude": ["src/*/src/Client"] }',
            '{ "diagnostics": { "severity": { "unused-variable": "off", "unknown-global": "warning" } } }']
# What people have in files that decide how others are checked, whole and broken. None is the text of the project.
CONFIG_TEXTS = {
    'luve.jsonc': [None, *SETTINGS, '{', '{ "environment": "robloks" }', '{ "extends": "./none.jsonc" }', '{ "types": { "definitions": ["host.d.luau"] } }',
                   '{ "types": { "definitions": ["none.d.luau", "host.d.luau"] } }', '{ "roblox": { "sourcemap": { "project": "none.project.json" } } }'],
    '.luaurc': [None, '{}', '{', '{ "languageMode": "strict" }', '{ "languageMode": "nochek" }', '{ "aliases": { "here": "./", "up": 1 } }',
                '{ "aliases": { "here": "./" } }', '{ "globals": ["game", "host"], "lint": { "LocalUnused": false } }', '{ "lint": { "Nope": true } }',
                '{ "languageMode": "strict", "lintErrors": true '],
    '.config.luau': ['return {}', 'return {', 'return { luau = { languagemode = "strict" } }', 'return { luau = { aliases = { here = "./" } } }',
                     'return { luau = { languagemode = mode, globals = { "game" } } }', 'local luau = {} return { luau = luau }'],
    'host.d.luau': ['declare host: { size: number }', 'declare host: {', 'declare host: Missing', 'declare game: any\ntype Item = number'],
}
# `analyze` says these once for all files.
NOTES = ('Modules loaded by name', 'No .luaurc here defines the alias', 'Install your packages')
WAYS = ['type', 'type', 'paste', 'delete', 'cut', 'comment', 'rename', 'move', 'retype', 'retype', 'break']
UNFINISHED = ['(', '{', '"', '[[', '--[[', '`', '.', ':', '::', '<', ')', ' end', ' =', '\nif x then', '\nlocal x =',
              '\nreturn', '\nlocal function f(', '\nfor i = ', '\ntype T = {', '\nlocal x: ', '\n--!strict\n']
TYPES, VALUES = ['number', 'string?', '{ string }', 'Missing'], ['1', '"a"', '{ a = 1 }']
LUAU, EDITS, SETTINGS_SHARE = '.luau', 25, .2
CAPABILITIES = {**lsp.CAPABILITIES, 'general': {'positionEncodings': ['utf-16']}, 'workspace': {
    **lsp.CAPABILITIES['workspace'], 'fileOperations': {'willRename': True}}, 'textDocument': {
    **lsp.CAPABILITIES['textDocument'],  # And diagnostics with all that `luve analyze` has as JSON.
    **dict.fromkeys(('diagnostic', 'publishDiagnostics'), {'relatedInformation': True, 'tagSupport': {'valueSet': [1, 2]}}),
    'completion': {'completionItem': {'snippetSupport': True, 'labelDetailsSupport': True}}}}

# A state is {file: [whether it is open, or None if removed, text]}. A step is ['edit', file, text, how], ['save' | 'open' | 'close' |
# 'remove', file] or ['ask', file, method, line, column]. The line is a number, or its text if the shrinker may take others away.


def common(a, b):
    return bisect.bisect_left(range(min(len(a), len(b))), True, key=lambda last: a[:last + 1] != b[:last + 1])


def place(text, offset, row=0):
    line = text[text.rfind('\n', 0, offset) + 1:offset]
    return {'line': row + text.count('\n', 0, offset), 'character': len(line.encode('utf-16-le')) // 2}


def change(old, new, row=0):
    """The smallest change, which is what an editor sends for typing and pasting."""
    a = common(old, new)
    b = common(old[a:][::-1], new[a:][::-1])
    return {'range': {'start': place(old, a, row), 'end': place(old, len(old) - b, row)}, 'text': new[a:len(new) - b]}


def after(state, steps):
    for kind, file, *rest in steps:
        is_open, text = state[file]
        is_open = {'open': True, 'close': False, 'remove': None, 'edit': bool(is_open)}.get(kind, is_open)
        state = {**state, file: [is_open, rest[0] if kind == 'edit' else text]}
    return state


class Editor(lsp.Client):

    def __init__(self, folder, state):
        super().__init__(BINARY, folder, CAPABILITIES, timeout=20)
        self.state, self.reports = state, {}
        for file in [file for file in state if state[file][0]]:
            self.do(['open', file])

    def close(self):
        self.server.kill()
        self.server.wait()
        self.server.stdin.close()

    def do(self, step):
        kind, file, *rest = step
        if kind == 'ask':
            return self.ask(file, *rest)
        (was_open, old), self.state = self.state[file], after(self.state, [step])
        new, item, path = self.state[file][1], {'uri': self.uri(file)}, self.folder / file
        if kind == 'open':
            self.open(file, None if was_open else new)
        elif kind != 'edit' or not was_open:
            path.unlink() if kind == 'remove' else path.write_bytes(new.encode())
            event = {**item, 'type': 3 if kind == 'remove' else 1 if was_open is None else 2}
            self.notify('workspace/didChangeWatchedFiles', {'changes': [event]})
            if kind in ('close', 'remove') and self.versions.pop(item['uri'], None):
                self.notify('textDocument/didClose', {'textDocument': item})
        elif old != new:
            pairs = zip(old.split('\n'), new.split('\n')) if rest[1] == 'lines' and old.count('\n') == new.count('\n') else ()
            parts = [change(a, b, row) for row, (a, b) in enumerate(pairs) if a != b][::-1] or [{'text': new} if rest[1] == 'full' else change(old, new)]
            item['version'] = self.versions[item['uri']] = self.versions[item['uri']] + 1
            self.notify('textDocument/didChange', {'textDocument': item, 'contentChanges': parts})

    def without_folder(self, text):
        return text.replace(self.folder.as_uri().removeprefix('file://'), '').replace(self.folder.as_posix(), '')

    def ask(self, file, method, line, column):
        """The answer as text, without what may differ. Diagnostics are {path: list}."""
        lines, uri, known = self.state[file][1].split('\n'), self.uri(file), self.reports
        row = line if isinstance(line, int) else lines.index(line) if line in lines else 0
        params = {'textDocument': {'uri': uri}, 'position': place(lines[row], column, row), 'newName': 'renamed',
                  'range': {'start': place('', 0), 'end': place('', 0, len(lines))}, 'context': {'diagnostics': [], 'includeDeclaration': True}}
        if method == 'diagnostic' and 'resultId' in known.get(uri, ()):
            params['previousResultId'] = known[uri]['resultId']
        elif method == ALL:
            # The server waits with the answer if there is nothing new, so one report is always asked for anew.
            params = {'previousResultIds': [{'uri': each, 'value': known[each]['resultId']} for each in [*known][1:] if 'resultId' in known[each]]}
        elif 'workspace/' in method:
            params = {'query': (re.findall(r'\w+', lines[row][:column]) or ['a'])[-1],
                      'files': [{'oldUri': uri, 'newUri': self.uri(Path(file).with_stem('moved'))}]}
        try:
            answer = self.request(method if 'workspace/' in method else 'textDocument/' + method, params)
        except (EOFError, TimeoutError) as stopped:
            return re.sub(' before.*', '', str(stopped))
        # A search that several files stand in the way of names the one that it came to first.
        result = answer['result'] if 'result' in answer else re.sub('(Cannot complete the reference search): .*', r'\1', str(answer['error']))
        if 'result' in answer and method in ('diagnostic', ALL):
            reports = {report['uri']: report for report in result['items']} if method == ALL else {uri: result}
            known |= {each: report for each, report in reports.items() if report['kind'] == 'full'}
            result = {each.removeprefix(self.uri('') + '/'): known[each]['items'] for each in sorted(reports)}
        return re.sub(r'"(resultId|version)": ("\d+"|\d+)', r'"\1": 0', self.without_folder(json.dumps(result, ensure_ascii=False)))


def editor(copy, state):
    folder = Path(COPIES.name).resolve() / copy
    TOUCHED.update(state)
    for file in TOUCHED:
        (folder / file).parent.mkdir(parents=True, exist_ok=True)
        (folder / file).unlink(missing_ok=True)
        if file not in state and file in TEXTS:
            (folder / file).write_bytes(TEXTS[file].encode())
        elif file in state and state[file][0] is not None:
            (folder / file).write_bytes(state[file][1].encode())
    return contextlib.closing(Editor(folder, state))


def compare(got, new, ask):
    """What is wrong with an answer, with that answer and the right one, or None."""
    want = new.do(ask)
    if ask[2] not in ('diagnostic', ALL) or not got[:1] == want[:1] == '{' or '"code": -3' in got + want:
        return ('history', got, want) if got != want or want.startswith(('no answer', 'the server ended')) else None
    answers = [json.loads(got), json.loads(want)]
    # An editor also shows the problems of an open file that the settings exclude.
    if '"exclude"' not in str(new.state.get('luve.jsonc')):
        command = [BINARY, 'analyze', '--output-format', 'json', *([ask[1]] if ask[2] != ALL else [])]
        ran = subprocess.run(command, cwd=new.folder, capture_output=True)
        if ran.returncode not in (0, 1, 2):
            return 'analyze', want, f'it ended with status {ran.returncode}: {ran.stderr.decode()}'
        said = json.loads(new.without_folder((ran.stdout or b'{"files": []}').decode()))['files']
        refused = {file for report in said for file in report.get('unchecked', ())}
        if ask[2] != ALL and (ask[1] in refused) != ("This file wasn't checked" in want):
            return 'refused', want, json.dumps(said)
        answers += [{report['path']: report['diagnostics'] for report in said if report['path'].endswith(LUAU if ask[2] == ALL else ask[1])}
                    ] if not refused else []
    for how, *pair in zip(('history', 'analyze'), answers, answers[1:]):
        # An editor gets those of closed configurations apart.
        answer, right = ({file: kept for file, items in each.items() if (kept := [item for item in items if how == 'history' or not (
            item['message'].startswith(NOTES) or ask[2] == ALL and item['code'] == 'invalid-config')])} for each in pair)
        for file, items in answer.items() if how == 'analyze' else ():
            if items[-1]['code'] == 'too-many-errors' and all(item in right.get(file, ()) for item in items[:-1]):
                right[file] = items  # The server shows fewer.
        if answer != right:
            return how, json.dumps(answer), json.dumps(right)
    return None


def verdict(state, steps, ask):
    with editor('running', state) as running:
        got = [running.do(step) for step in [*steps, ask]][-1]
    with editor('another', running.state) as new:
        return compare(got, new, ask)


def edits(r, way, texts, file):
    """One way to edit, as (file, next text) after each change. `file` is one of the `texts`."""
    text, count = texts[file], r.randint(1, 8)
    lines, other = text.split('\n'), r.choice([*texts.values()]).split('\n')
    at, start, spot = r.randrange(len(lines)), r.randrange(len(other)), r.choice([0, *(word.end() for word in re.finditer(r'\w+|\n', text))])
    head, block, tail = lines[:at], lines[at:at + count], lines[at + count:]
    typed, name = '\n'.join(block), r.choice(re.findall(r'[A-Za-z_]\w*', text) or ['_'])
    old = r.choice([*re.finditer(r'(?<=: )[\w.]+\??|(?<=[=>] )(?:\w+|"[^"\n]*"|\{\})', text)] or [re.match('', text)])
    parts = re.split(r'(^(?:local )?function .*?^end\n)', text, flags=re.M | re.S)
    moved = r.randrange(1, len(parts), 2) if len(parts) > 1 else 0
    without = ''.join(parts[:moved] + parts[moved + 1:])
    return {
        'type': lambda: [(file, '\n'.join([*head, typed[:length], *tail]))
                         for length in [*range(len(typed) - len(typed.lstrip()), min(len(typed), 40)), len(typed)]],
        'paste': lambda: [(file, '\n'.join(head + other[start:start + count] + block + tail))],
        'delete': lambda: [(file, '\n'.join(head + tail))],
        'cut': lambda: [(file, text[:spot] + text[spot + 4 * count:])],
        'break': lambda: [(file, text[:spot] + r.choice(UNFINISHED) + text[spot:])],
        'comment': lambda: [(file, '\n'.join([*head, *('-- ' + line for line in block), *tail]))],
        'rename': lambda: [(each, re.sub(rf'\b{name}\b', 'renamed', texts[each])) for each in texts],
        'move': lambda: [(file, without), (file, parts[moved] + without)],
        'retype': lambda: [(file, text[:old.start()] + r.choice(TYPES if text[:old.start()][-2:] in (': ', '> ') else VALUES) + text[old.end():])],
    }[way]()


def scenario(seed):
    r, steps = random.Random(seed), []
    names = [r.choice(FILES)]
    for _ in range(3):
        required = sorted({*required_by(names[-1])} - {*names})
        names += r.sample(required, min(len(required), 2))
    names += ['luve.jsonc'] if r.random() < .1 else []
    texts = {file: TEXTS.get(file, '{}') for file in names}
    state = {file: [None if file not in TEXTS and file == 'luve.jsonc' else file == names[0] or r.random() < .7, text]
                     for file, text in texts.items()}
    configs = []
    if r.random() < SETTINGS_SHARE:
        folders = ['', *(str(each) + '/' for each in [*Path(names[0]).parents][:-1])]
        configs = sorted({r.choice(folders) + name for name in r.choices([*CONFIG_TEXTS], [3, 3, 2, 0], k=3)} | {'luve.jsonc', 'host.d.luau'})
        for file in configs:
            texts[file] = TEXTS.get(file, CONFIG_TEXTS[Path(file).name][1])
            state.setdefault(file, [False if file in TEXTS else None, texts[file]])
        names += [file for file in configs if file not in names]
    old = twin = None
    if r.random() < .3:
        old = r.choice([name for name in names if name.endswith(LUAU)])
        twin = r.choice([Path(old).with_stem('moved').as_posix(), 'moved/' + old])
        names, state, texts[twin] = [*names, twin], {**state, twin: [None, texts[old]]}, texts[old]
    start, undo = state, {file: [text] for file, text in texts.items()}
    while len(steps) < EDITS:
        file, way, count = r.choice(names), r.choice(WAYS), r.randint(1, 30)
        if r.random() < .25:
            way, changed = None, [(file, text) for text in undo[file][-2::-1][:count]]
            undo[file] = undo[file][:max(1, len(undo[file]) - count)]
        elif configs and r.random() < .3:
            file = r.choice(configs)
            if state[file][0] is not None and r.random() < .25:
                way, changed = None, [(file, None)]
            else:
                text = r.choice(CONFIG_TEXTS[Path(file).name])
                changed = [(file, TEXTS.get(file, '{}') if text is None else text)]
        elif file == 'luve.jsonc' and r.random() < .7:
            changed = [(file, r.choice(SETTINGS))]
        else:
            changed = edits(r, way, {name: undo[name][-1] for name in names}, r.choice(names[1:] or names) if way == 'retype' else file)
        for file, text in changed:
            removed, text = text is None, state[file][1] if text is None else text
            undo[file] += [text] if way else []
            near = text.count('\n', 0, common(state[file][1], text))
            step = [['remove', file]] if removed else [['edit', file, text, 'full' if r.random() < .1 else 'lines' if way in ('rename', 'comment') else 'range']]
            step += [] if removed else [[r.choice(['save', 'close', 'remove']) if state[file][0] else 'open', file]] if r.random() < .08 else []
            state = after(state, step)
            pair = r.sample([old, twin], 2) if names[-1] == twin and r.random() < .1 else ()
            if pair and state[pair[0]][0] is not None:  # It moves, in place of what may be there.
                move = [['remove', pair[0]], ['edit', pair[1], state[pair[0]][1], 'full'], ['open', pair[1]]]
                state, step = after(state, move), step + move
            shown, asks = [name for name in names if state[name][0] and name.endswith(LUAU)], []
            for method in r.choices([*ASKED], ASKED.values(), k=r.randint(1, 8)) if shown else ():
                about = r.choice([file, *shown] if file in shown else shown)
                lines, others = state[about][1].split('\n'), '|'.join(re.escape(Path(name).stem) for name in names if name != about)
                line = lines[min(max(0, near + r.randint(-3, 3)), len(lines) - 1) if r.random() < .6 else r.randrange(len(lines))]
                spot = [line, r.choice([len(line), *(word.end() for word in re.finditer(r'\w+|[.:(]', line))])]
                uses = [[line, use.end()] for line in lines for use in re.finditer(rf'\b({others})\b([.:]\w+)?', line)] if others else []
                asks.append(['ask', about, method, *(r.choice(uses) if uses and r.random() < .3 else spot)])  # Few lead there by chance.
            steps.append((step, asks))
    return start, steps


def explore(seed):
    """Takes the steps of a seed until an answer is wrong, maybe that of the new server. Gives how many edits and answers, and what was wrong."""
    (state, steps), r, done, answers = scenario(seed), random.Random(seed), [], 0
    with editor('running', state) as running:
        for number, (step, asks) in enumerate(steps, 1):
            got = [running.do(each) for each in step + asks][len(step):]
            done, answers, order = done + step, answers + len(asks), r.sample(range(len(asks)), len(asks))
            with editor('another', running.state) as new:
                for at, index in enumerate(order):
                    if wrong := compare(got[index], new, asks[index]):
                        for case in (state, done + asks[:index], asks[index]), (running.state, [asks[i] for i in order[:at]], asks[index]):
                            if again := verdict(*case):
                                break
                        return number, answers, (seed, again or ('unstable', *wrong[1:]), case)
            done += asks
    return len(steps), answers, None


def shrink(failure):
    seed, wrong, (state, steps, ask) = failure
    number = lambda lines: [(line, lines[:row].count(line)) for row, line in enumerate(lines)]  # Equal lines differ then.

    def built(pieces):
        keep = {*pieces, ask[1], (ask[3], 0)}
        less = lambda text: '\n'.join(line[0] for line in number(text.split('\n')) if line in keep)
        return ({file: [is_open, less(text)] for file, (is_open, text) in state.items() if file in keep},
                [[*step[:2], less(step[2]), step[3]] if step[0] == 'edit' else step
                 for index, step in enumerate(steps) if index in keep and step[1] in keep], ask)

    fails = lambda pieces, until=time.monotonic() + 120: time.monotonic() < until and (verdict(*built(pieces)) or ' ')[0] == wrong[0]
    texts = [*(text for _, text in state.values()), *(step[2] for step in steps if step[0] == 'edit')]
    pieces = [*range(len(steps)), *state, *dict.fromkeys(line for text in texts for line in number(text.split('\n')))]
    case = built(fuzz.shrink(pieces, fails, lambda all, at, size: all[:at] + all[at + size:]))
    return seed, verdict(*case) or wrong, case


def shown(failure):
    (_, got, want), (state, steps, ask), lines, at = *failure[1:], [], max(0, common(*failure[1][1:]) - 80)
    for file, (is_open, text) in state.items():
        lines += [f'{file}, {({True: "open", False: "closed"}).get(is_open, "removed")}:', *('  | ' + line for line in text.split('\n'))]
    for name, file, *rest in [*steps, ask]:
        about = change(state[file][1], rest[0]) if name == 'edit' else f'{rest[0]} after {rest[1][:rest[2]]!r}' if name == 'ask' else ''
        lines.append(f'> {name} {file} {about}')
        state = after(state, [[name, file, *rest]])
    return '\n'.join([*lines, f'  wrong: ...{got[at:at + 400]}', f'  right: ...{want[at:at + 400]}'])


def required_by(file):
    paths = (posixpath.normpath(posixpath.join(posixpath.dirname(file), path)) + LUAU for path in re.findall(r'require\("(\.[^"]+)"\)', TEXTS[file]))
    return [path for path in paths if path in TEXTS]


def prepare(binary):
    global BINARY, FILES, TEXTS, COPIES, TOUCHED
    BINARY, TOUCHED, COPIES = os.path.abspath(binary), set(), tempfile.TemporaryDirectory()
    cases = luau_tests.programs() + Path(__file__).with_name('gate').joinpath('cases.txt').read_text(encoding='utf-8')
    TEXTS = dict(case.split('\n', 1) for case in re.split('^@@ ', cases, flags=re.M)[1:])
    for seed in range(50):
        modules = fuzz.split_files(fuzz.make_modules(random.Random(seed)))[0]
        TEXTS |= {f'generated/{seed}/{name}': text for name, text in modules.items()}
    FILES = [file for file in TEXTS if required_by(file)]
    used = {*FILES, *(path for file in FILES for path in required_by(file))}
    TEXTS = {file: text for file, text in TEXTS.items() if file in used}
    for copy, (file, text) in itertools.product(('running', 'another'), TEXTS.items()):
        path = Path(COPIES.name, copy, file)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('luve')
    parser.add_argument('--first', type=int, default=0)
    parser.add_argument('--seeds', type=int, default=100)
    args = parser.parse_args()
    started, kinds = time.monotonic(), {}
    with concurrent.futures.ProcessPoolExecutor(max(2, os.cpu_count() // 3), initializer=prepare, initargs=[args.luve]) as pool:
        results = [*pool.map(explore, range(args.first, args.first + args.seeds))]
        for failure in sorted((result[2] for result in results if result[2]), key=lambda failure: len(failure[2][1])):
            (how, got, want), (*_, ask) = failure[1:]
            kind = [how, ask[2], *re.findall('"code": "(.*?)"', got[max(0, common(got, want) - 200):])[:1]]
            kinds.setdefault(' '.join(kind), []).append(failure)
        edited, answered = (sum(result[part] for result in results) for part in (0, 1))
        print(f'{edited} edits in {time.monotonic() - started:.0f} s, and {answered} answers. Kinds of difference: {len(kinds)}', flush=True)
        for name, failure in zip(kinds, pool.map(shrink, [failures[0] for failures in kinds.values()])):
            print(f'\n{len(kinds[name])} times, as with seed {failure[0]}: {name}\n{shown(failure)}', flush=True)
    return bool(kinds)


if __name__ == '__main__':
    raise SystemExit(main())
