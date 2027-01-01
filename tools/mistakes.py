#!/usr/bin/env python3
"""Plants ordinary mistakes in real code, and counts how many of them luve, luau-analyze and Luck report.

usage: mistakes.py LUVE PROJECT [--count 300] [--seed 1] [--luck LUCK] [--save FILE] [--show KIND]

Each mistake is alone in a copy of the project, in a file that is made strict. A checker finds it if the file
then has a type error that it did not have before, on any line. Lints do not count. The same seed plants the
same mistakes for every luve, and with --save FILE the answers of the other checkers are kept for the next run.

A planted change can still be right, as with a second value of the same type, so no checker can find all of
them. What one finds and another does not is the measure. luau-analyze takes no definition files, so it does
not know Roblox's types.
"""
import argparse
import collections
import concurrent.futures
import json
import os
from pathlib import Path
import queue
import random
import re
import shutil
import subprocess
import tempfile

KINDS = ['wrong argument', 'too few arguments', 'too many arguments', 'misspelled member', 'missing nil check',
         'wrong return', 'wrong field', 'wrong operand', 'wrong assignment', 'wrong callback']
TOKEN = re.compile(r'''--\[(=*)\[.*?\]\1\]|--[^\n]*|\[(=*)\[.*?\]\2\]|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`'''
                   r'|[A-Za-z_]\w*|\d[\w.]*|\.\.\.|\.\.=|\.\.|[=~<>]=|::|->|//=|//|[-+*/%^]=|\s+|.', re.S)
KEYWORDS = set('and break do else elseif end false for function if in local nil not or repeat return then true until while'.split())
OPEN, CLOSE = '({[', ')}]'
OPERATORS = {'+', '-', '*', '/', '//', '%', '^', '..', '<', '>', '<=', '>='}
# What no checker is meant to follow, and what loads the other modules.
LEFT_OUT = {'require', 'typeof', 'type', 'setmetatable', 'getfenv', 'setfenv'}


def is_name(text):
    return re.fullmatch(r'[A-Za-z_]\w*', text) is not None and text not in KEYWORDS


def is_value(text):
    return is_name(text) or text[0] in '"\'`' or text[0].isdigit() or text in ('nil', 'true', 'false')


class Source:
    """The tokens of a file without spaces and comments, as (text, offset)."""

    def __init__(self, text):
        self.text = text
        self.tokens = [(m[0], m.start()) for m in TOKEN.finditer(text) if not m[0].isspace() and not m[0].startswith('--')]

    def at(self, i):
        return self.tokens[i][0] if 0 <= i < len(self.tokens) else ''

    def end(self, i):
        return self.tokens[i][1] + len(self.tokens[i][0])

    def closing(self, i):
        depth = 0
        for j in range(i, len(self.tokens)):
            depth += (self.at(j) in OPEN) - (self.at(j) in CLOSE)
            if depth == 0:
                return j
        return None

    def parts(self, i):
        """The (start, end) offsets of what commas separate inside the brackets at token i."""
        end = self.closing(i)
        if end is None or end == i + 1:
            return []
        found, depth, start, blocks = [], 0, i + 1, 0
        for j in range(i + 1, end + 1):
            text = self.at(j)
            if j == end or depth == 0 == blocks and text == ',':
                if j > start:
                    found.append((self.tokens[start][1], self.end(j - 1)))
                start = j + 1
            depth += (text in OPEN) - (text in CLOSE)
            blocks += (text in ('function', 'do', 'then')) - (text in ('end', 'elseif'))
        return found

    def is_call(self, i):
        """Whether token i opens the arguments of a call by name, as in f(, a.f( or a:f(."""
        if self.at(i) != '(' or not is_name(self.at(i - 1)) or self.at(i - 1) in LEFT_OUT:
            return False
        j = i - 1
        while self.at(j - 1) in ('.', ':') and is_name(self.at(j - 2)):
            j -= 2
        return self.at(j - 1) not in ('function', 'type', ':', '.', '->', '::')

    def statement_end(self, i):
        """The offset where the expression from token i ends, if that is on its line."""
        depth, j = 0, i
        line = self.text.find('\n', self.tokens[i][1])
        while j < len(self.tokens) and self.tokens[j][1] < (line if line >= 0 else len(self.text)):
            text = self.at(j)
            depth += (text in OPEN) - (text in CLOSE)
            if text in ('function', 'end', ';', 'if') or depth < 0:
                return None
            j += 1
        if depth or j == i or self.at(j) in OPERATORS | {'and', 'or', '.', ':', '==', '~=', '::'} or self.at(j - 1) in OPERATORS | {'and', 'or', '=', ','}:
            return None
        return self.end(j - 1)


def wrong(r, old):
    """A value of another kind than what `old` spells."""
    kinds = ['"text"', '12', '{}', 'true']
    if old[0] in '"\'`':
        kinds.remove('"text"')
    elif old[0].isdigit():
        kinds.remove('12')
    elif old[0] == '{':
        kinds.remove('{}')
    elif old in ('true', 'false') or ' == ' in old or old.startswith('not '):
        kinds.remove('true')
    return r.choice(kinds)


def misspelled(r, name):
    if len(name) < 3:
        return name + name[-1]
    i = r.randrange(1, len(name) - 1)
    return r.choice([name[:i] + name[i + 1:], name[:i] + name[i] + name[i:], name[:i] + name[i + 1] + name[i] + name[i + 2:]])


def plant(r, kind, source, i):
    """(start, end, new text) of a mistake of this kind at token i, or None if the kind has no place there."""
    text, at = source.text, source.at
    here = source.tokens[i][1]
    if kind in ('wrong argument', 'too few arguments', 'too many arguments', 'wrong callback') and not source.is_call(i):
        return None
    if kind == 'wrong argument':
        parts = source.parts(i)
        if not parts:
            return None
        start, end = r.choice(parts)
        if len(parts) > 1 and r.random() < .3:
            (start, a), (b, end) = parts[:2]
            return start, end, text[b:end] + text[a:b] + text[start:a]
        return start, end, wrong(r, text[start:end])
    if kind == 'too few arguments':
        parts = source.parts(i)
        return (parts[-2][1] if len(parts) > 1 else parts[-1][0], parts[-1][1], '') if parts else None
    if kind == 'too many arguments':
        end = source.closing(i)
        if end is None:
            return None
        given = r.choice(['1', '"text"', 'true'])
        return source.tokens[end][1], source.tokens[end][1], f', {given}' if source.parts(i) else given
    if kind == 'wrong callback':
        for start, end in source.parts(i):
            head = re.match(r'function\s*\(\s*([A-Za-z_]\w*)\s*(:\s*[\w.]+\??\s*)?(?=[,)])', text[start:end])
            if head:
                name = start + head.start(1)
                return name, start + head.end(), f'{head[1]}: {r.choice(["number", "string", "boolean"])}'
            if re.fullmatch(r'[A-Za-z_]\w*', text[start:end]) and re.search(rf'\bfunction {text[start:end]}\b', text):
                return start, end, text[start:end] + '()'
        return None
    if kind == 'misspelled member':
        if not is_name(at(i)) or at(i - 1) not in ('.', ':') or not (is_name(at(i - 2)) or at(i - 2) in (')', ']')):
            return None
        if at(i - 1) == ':' and at(i + 1) != '(' or at(i + 1) == '=' or at(i - 3) in (':', '->', '::', '|', '&'):
            return None
        j = i
        while at(j - 1) in ('.', ':'):
            j -= 2
        return None if at(j - 1) in ('function', ':', '::', '->', '|', '&', '?') else (here, source.end(i), misspelled(r, at(i)))
    if kind == 'missing nil check':
        if at(i) in ('if', 'elseif') and i + 2 < len(source.tokens):
            if is_name(at(i + 1)) and at(i + 2) == 'then':
                return source.tokens[i + 1][1], source.end(i + 1), 'true'
            if at(i + 1) == 'not' and is_name(at(i + 2)) and at(i + 3) == 'then' and at(i + 4) in ('return', 'continue', 'error'):
                return source.tokens[i + 1][1], source.end(i + 2), 'false'
            if is_name(at(i + 1)) and at(i + 2) in ('~=', '==') and at(i + 3) == 'nil' and at(i + 4) == 'then':
                return source.tokens[i + 1][1], source.end(i + 3), 'true' if at(i + 2) == '~=' else 'false'
        if at(i) == 'and' and is_name(at(i - 1)) and at(i - 2) in ('=', '(', 'if', 'return', ',') and at(i + 1) == at(i - 1) and at(i + 2) in ('.', ':'):
            return source.tokens[i - 1][1], source.tokens[i + 1][1], ''
        if at(i) == 'or' and is_value(at(i + 1)) and is_name(at(i - 1)) and at(i + 2) not in ('.', ':', '(', '[', '{') and at(i + 2) not in OPERATORS:
            return source.end(i - 1), source.end(i + 1), ''
        return None
    if kind == 'wrong return':
        end = source.statement_end(i + 1) if at(i) == 'return' and i + 1 < len(source.tokens) else None
        if end is None or at(i - 1) == '' or i + 2 >= len(source.tokens) or text[here:].count('\n') < 3:
            return None
        start = source.tokens[i + 1][1]
        return start, end, r.choice([wrong(r, text[start:end]), wrong(r, text[start:end]), ''])
    if kind == 'wrong field':
        if not is_name(at(i)) or at(i + 1) != '=' or at(i - 1) not in ('{', ',') or i + 3 >= len(source.tokens):
            return None
        if is_value(at(i + 2)) and at(i + 3) in (',', '}') and r.random() < .6:
            return source.tokens[i + 2][1], source.end(i + 2), wrong(r, at(i + 2))
        return here, source.end(i), misspelled(r, at(i))
    if kind == 'wrong operand':
        if at(i) not in OPERATORS or i < 2 or i + 2 >= len(source.tokens):
            return None
        if at(i) in '<>' and (at(i - 2) in (':', '->', 'type', 'function', '.', '|', '&', '?') or at(i - 1) == '>' or at(i + 1) in '{("'):
            return None
        if at(i + 1) == '#':
            return source.tokens[i + 1][1], source.end(i + 1), ''
        if is_value(at(i + 1)) and at(i + 2) not in ('.', ':', '(', '[', '{', '::', '>', ',') and (is_value(at(i - 1)) or at(i - 1) in (')', ']')):
            new = r.choice(['{}', 'nil', 'true', *(['"text"'] if at(i) != '..' and at(i + 1)[0] not in '"\'`' else [])])
            return source.tokens[i + 1][1], source.end(i + 1), new
        return None
    if kind == 'wrong assignment':
        if at(i) != '=' or not is_name(at(i - 1)) or i + 2 >= len(source.tokens) or at(i + 1) in ('function', '{'):
            return None
        line = text[text.rfind('\n', 0, here) + 1:here]
        if not re.fullmatch(r'\s*(local [A-Za-z_]\w*\s*:[^=]+|[A-Za-z_][\w.]*\s*)', line) or re.match(r'\s*type\b', line):
            return None
        end = source.statement_end(i + 1)
        start = source.tokens[i + 1][1]
        return None if end is None or 'require' in text[start:end] else (start, end, wrong(r, text[start:end]))
    raise ValueError(kind)


def strict(text):
    return '--!strict\n' + re.sub(r'^--!(strict|nonstrict|nocheck)', '-- was \\1', text, flags=re.M)


def count(pairs):
    return collections.Counter((line, re.sub(r"'(?:[^']|'(?=\w))*'|`[^`]*`|\{.*", '', what)[:40]) for line, what in pairs)


class Checkers:
    def __init__(self, luve, luck):
        self.luve, self.luck = luve, luck

    def run(self, command, folder):
        done = subprocess.run(command, cwd=folder, capture_output=True, text=True, errors='replace', timeout=180)
        return done.stdout, done.stderr

    def ours(self, folder, file):
        """(line, what) of each type error in the file, or None if it has a syntax error."""
        said = json.loads(self.run([self.luve, 'analyze', '--output-format', 'json', file], folder)[0])['files']
        found = [item for report in said if report['path'] == file for item in report['diagnostics']]
        if any(item['code'] == 'syntax-error' for item in found):
            return None
        return [(item['range']['start']['line'], item['code']) for item in found if item['severity'] == 1]

    def luau(self, folder, file):
        out, err = self.run(['luau-analyze', file], folder)
        return [(int(line), what) for path, line, what in re.findall(r'^(.+?)\((\d+),\d+\): TypeError: (.*)', out + err, re.M)
                if os.path.normpath(path) == os.path.normpath(file)]

    def lucks(self, folder, file):
        if not self.luck:
            return []
        out, err = self.run([self.luck, 'check', file], folder)
        return [(int(line), ' '.join(what.split())) for what, path, line in re.findall(
            r'^\[\w+\] \w+: (.*?)\n\s*╭─\[ (.+?):(\d+):\d+ \]', out + err, re.M | re.S) if os.path.normpath(path) == os.path.normpath(file)]


def mistakes(r, project, files, each, parses):
    """`each` mistakes of every kind, at random places in random files."""
    sources = {}
    for kind in KINDS:
        made, tries = set(), 0
        while len(made) < each and tries < 400 * each:
            tries += 1
            file = r.choice(files)
            if file not in sources:
                sources[file] = Source(strict((project / file).read_text(errors='replace')))
            source = sources[file]
            if len(source.tokens) < 20:
                continue
            first = r.randrange(len(source.tokens))
            for i in range(first, min(first + 200, len(source.tokens) - 1)):
                change = plant(r, kind, source, i)
                if change is None:
                    continue
                start, end, new = change
                old = source.text[start:end]
                text = source.text[:start] + new + source.text[end:]
                if old == new or '\n' in old or (file, start) in made or not parses(file, source.text, text):
                    continue
                made.add((file, start))
                line = source.text.count('\n', 0, start) + 1
                yield {'kind': kind, 'file': file, 'line': line, 'old': old, 'new': new, 'text': text,
                       'code': text.split('\n')[line - 1].strip()}
                break


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument('luve')
    options.add_argument('project', type=Path)
    options.add_argument('--count', type=int, default=300)
    options.add_argument('--seed', type=int, default=1)
    options.add_argument('--jobs', type=int, default=4)
    options.add_argument('--luck', help='the luck program. Without it there is no column for Luck')
    options.add_argument('--save', type=Path, help='keeps every mistake and answer in this file')
    options.add_argument('--show', metavar='KIND', help='prints what we miss and another finds, of this kind or "all"')
    args = options.parse_args()
    r = random.Random(args.seed)
    checkers = Checkers(str(Path(args.luve).resolve()), args.luck and str(Path(args.luck).resolve()))
    saved = {}
    if args.save and args.save.exists():
        saved = {(one['file'], one['text']): one for one in json.loads(args.save.read_text())}
    project = args.project.resolve()
    files = sorted(str(path.relative_to(project)) for path in project.rglob('*') if path.suffix in ('.lua', '.luau')
                   and path.is_file() and not path.name.endswith('.d.luau'))
    with tempfile.TemporaryDirectory(dir=project.parent) as place:
        folders = queue.Queue()
        for i in range(args.jobs):
            shutil.copytree(project, f'{place}/{i}', copy_function=os.link)
            settings = Path(f'{place}/{i}/luve.jsonc')
            if settings.exists() and '"roblox"' in settings.read_text() and not Path(f'{place}/{i}/luck.json').exists():
                Path(f'{place}/{i}/luck.json').write_text('{"definitions": ["@roblox"]}')
            folders.put(Path(f'{place}/{i}'))

        def ask(file, text, *checks):
            """What the checks say of the file with this text, in a copy that nobody else uses meanwhile."""
            folder = folders.get()
            try:
                target = folder / file
                target.unlink()
                target.write_text(text)
                answers = [check(folder, file) for check in checks]
                target.unlink()
                os.link(project / file, target)
                return answers
            finally:
                folders.put(folder)

        def parses(file, before, text):
            return ask(file, text, checkers.ours)[0] is not None

        planted = list(mistakes(r, project, files, max(1, args.count // len(KINDS)), parses))
        before = {}
        texts = {one['file']: strict((project / one['file']).read_text(errors='replace')) for one in planted}

        def judge(one):
            old = saved.get((one['file'], one['text']))
            base = before[one['file']]
            ours = ask(one['file'], one['text'], checkers.ours)[0]
            one['ours'] = sorted((count(ours or []) - count(base[0] or [])).elements())
            if old and ('luck' in old or not args.luck):
                one['luau'], one['luck'] = old['luau'], old.get('luck', [])
            else:
                luau, luck = ask(one['file'], one['text'], checkers.luau, checkers.lucks)
                one['luau'] = sorted((count(luau) - count(base[1])).elements())
                one['luck'] = sorted((count(luck) - count(base[2])).elements())
            return one

        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            for file, answers in zip(texts, pool.map(lambda file: ask(file, texts[file], checkers.ours, checkers.luau, checkers.lucks), texts)):
                before[file] = answers
            planted = list(pool.map(judge, planted))
    if args.save:
        args.save.write_text(json.dumps(planted))
    others = ['luau', 'luck'] if args.luck else ['luau']
    print(f'{"":20}{"planted":>8}{"luve":>7}{"Luau":>7}' + (f'{"Luck":>7}' if args.luck else '') + f'{"only we":>9}{"we miss":>9}')
    for kind in [*KINDS, 'all']:
        some = [one for one in planted if kind in (one['kind'], 'all')]
        found = [sum(bool(one[who]) for one in some) for who in ['ours', *others]]
        alone = sum(bool(one['ours']) and not any(one[who] for who in others) for one in some)
        missed = sum(not one['ours'] and any(one[who] for who in others) for one in some)
        print(f'{kind:20}{len(some):8}' + ''.join(f'{n:7}' for n in found) + f'{alone:9}{missed:9}')
    for one in planted if args.show else []:
        said = one['luck'] or one['luau']
        if not one['ours'] and said and args.show in (one['kind'], 'all'):
            print(f"\n{one['file']}:{one['line'] - 1} {one['kind']}: {one['old'][:60]!r} -> {one['new'][:40]!r}\n    {one['code'][:150]}\n    {said[0][0] - 1}: {said[0][1]}")


if __name__ == '__main__':
    main()
