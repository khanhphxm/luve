#!/usr/bin/env python3
"""Runs programs, and lists what `luve analyze` calls wrong on lines that ran without failing.

usage: false_errors.py LUVE [FILE|DIR]... [--mark] [--match GLOB] [--broken] [--jobs N]

A line that ran shows that luve is wrong to say that it fails, that a value is nil, or that it has no such field. It
shows nothing about declared types, as code can run that breaks them, nor about code that never ran.

Without FILE or DIR it takes tools/false_errors: programs without types, in the ways that people write Luau. A file of
a DIR runs on its own, from where it is, so it can require the others. Each is checked as strict and as nonstrict.

What luve is known to say falsely is marked at the end of the line, like `-- false: unknown-property`, and with a * if it
says so in nonstrict files too. The exit status is 1 if there is more than that. --mark writes the marks anew, which
shows in the diff what a change of luve did.

`value` is what the reported expression was when it ran, or ? if it is none that can be wrapped in a call. If it was
never evaluated, as the `b.c` in `b and b.c`, the report is left out. Needs luau and luau-compile, 0.751 or later.
"""
import argparse
import collections
import concurrent.futures
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

OWN = Path(__file__).with_suffix('')
MODES = ('strict', 'nonstrict')
LIMIT = 10
# Of the warnings, those that say what happens when the code runs.
FACTS = {'table-operations', 'unreachable-code', 'mismatched-arg-count', 'incorrect-standard-library-use', 'format-string',
         'uninitialized-local', 'misleading-and-or', 'ifs-same-cond'}
MARK = re.compile(r'[ \t]*-- false: ([\w-]+\*?(?:, [\w-]+\*?)*)$', re.M)
# One line before the program, which has the mode comment there when luve checks it, so that the lines agree. Coverage
# counts a line that failed inside of pcall like any other. So this tells of each error the lines that it went through,
# and the line of the pcall, as luve is right to complain there about `pcall(f, nil)`.
HEADER = (
    'local pcall, xpcall, coroutine, __value = (function() local xpcall, coroutine, info, print, type = xpcall, coroutine, debug.info, print, type '
    'local guard, handled, told = nil, nil, {} '
    'local function failed(level) local source, line = info(level, "sl") if source then print("\\1failed", source, line) end end '
    'local function note(level, thread) while true do local source, line, f '
    'if thread then source, line, f = info(thread, level, "slf") else source, line, f = info(level, "slf") end '
    'if not source then return end if f == guard or f == handled then return failed(level + 2) end '
    'if line > 0 then print("\\1failed", source, line) end level += 1 end end '
    'function guard(f, ...) return xpcall(f, function(e) note(3) return e end, ...) end '
    'function handled(f, h, ...) return xpcall(f, function(...) note(3) return h(...) end, ...) end '
    'local function resumed(t, ok, ...) if not ok then note(0, t) failed(4) end return ok, ... end '
    'local threads = table.clone(coroutine) threads.resume = function(t, ...) return resumed(t, coroutine.resume(t, ...)) end '
    'return guard, handled, threads, function(id, ...) local kind = id .. "\\t" .. type((...)) '
    'if not told[kind] then told[kind] = true print("\\1value", kind) end return ... end end)()')


def run(*command, cwd=None):
    try:
        return subprocess.run(command, cwd=cwd, capture_output=True, stdin=subprocess.DEVNULL, timeout=LIMIT, encoding='utf-8', errors='replace')
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, -1, '', f'took over {LIMIT} seconds')


def sources(root, only):
    files = {}
    for path in sorted(root.rglob('*')):
        if path.suffix in ('.lua', '.luau') and path.is_file() and '.git' not in path.parts:
            files[path.relative_to(root).as_posix()] = path.read_bytes().decode('utf-8', 'replace').replace('\r\n', '\n')
    return files, [only] if only else list(files)


class Runs:
    """What happened in the lines of all files, over every run."""

    def __init__(self):
        self.hits, self.failures = collections.Counter(), collections.Counter()
        self.values, self.broken = collections.defaultdict(set), {}


def name_of(path):
    return os.path.normpath(re.sub(r'^\[string "(.*)"\]$', r'\1', path)).replace(os.sep, '/').removeprefix('../program/')


def execute(args, pool, scratch, root, files, entries):
    program = Path(tempfile.mkdtemp(dir=scratch)) / 'program'
    for name, text in files.items():
        path = program / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(HEADER + '\n' + text, encoding='utf-8')
    for config in root.rglob('.luaurc'):
        shutil.copy(config, program / config.relative_to(root))
    runs = Runs()

    def one(entry):
        # Coverage goes into the working directory.
        folder = Path(tempfile.mkdtemp(dir=program.parent))
        done = run(args.luau, '--coverage', f'../program/{entry}', cwd=folder)
        report = folder / 'coverage.out'
        covered = report.read_text(errors='replace') if report.exists() else ''
        shutil.rmtree(folder)
        return entry, done, covered
    for entry, done, covered in pool.map(one, entries):
        path, lines = None, {}
        for line in covered.splitlines():
            if line.startswith('SF:'):
                path = name_of(line[3:])
            elif line.startswith('DA:'):
                at, count = map(int, line[3:].split(','))
                lines[path, at] = max(count, lines.get((path, at), 0))
        runs.hits.update(lines)
        for source, line in re.findall(r'\x01failed\t(.*?)\t(\d+)', done.stdout):
            runs.failures[name_of(source), int(line)] += 1
        for at, kind in re.findall(r'\x01value\t(\d+)\t(\w+)', done.stdout):
            runs.values[int(at)].add(kind)
        if done.returncode:
            runs.broken[entry] = done.stderr.strip().split('\n')[0]
            for source, line in re.findall(r'^(\S+?):(\d+)', done.stderr, re.M):
                runs.failures[name_of(source), int(line)] += 1
    shutil.rmtree(program.parent)
    return runs


def analyze(args, scratch, root, files):
    """Each report once, with the modes that have it."""
    found = {}
    for mode in MODES:
        folder = Path(tempfile.mkdtemp(dir=scratch))
        for name, text in files.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'--!{mode}\n{text}', encoding='utf-8')
        (folder / 'luve.jsonc').write_text('{}')
        for config in [*root.rglob('.luaurc'), *root.rglob('luve.jsonc')]:
            if (folder / config.relative_to(root)).parent.is_dir():
                shutil.copy(config, folder / config.relative_to(root))
        ran = subprocess.run([args.luve, 'analyze', '--offline', '--output-format', 'json', '.'], cwd=folder, capture_output=True, text=True)
        if not ran.stdout.startswith('{'):
            sys.exit(f'luve analyze failed: {ran.stderr or ran.stdout}')
        for file in json.loads(ran.stdout)['files']:
            for d in file['diagnostics']:
                if d['severity'] == 1 or d['code'] in FACTS:
                    start, end = d['range']['start'], d['range']['end']
                    place = (name_of(file['path']), start['line'], start['character'], end['line'], end['character'])
                    found.setdefault((place, d['code'], d['message']), []).append(mode)
        shutil.rmtree(folder)
    return found


def wrapped(line, spans):
    for (a, b), at in sorted(spans.items(), reverse=True):
        line = f'{line[:a]}__value({at}, {line[a:b]}){line[b:]}'
    return line


def evaluate(args, pool, scratch, root, files, entries, places):
    """What the expressions at `places` were. None stands for those that no call can go around."""
    def fits(at):
        name, line, a, end, b = places[at]
        if line != end:
            return False
        lines = files[name].split('\n')
        lines[line - 1] = wrapped(lines[line - 1], {(a, b): at})
        path = Path(scratch) / f'probe{at}.luau'
        path.write_text('\n'.join(lines), encoding='utf-8')
        done = run('luau-compile', '--null', str(path))
        path.unlink()
        return done.returncode == 0
    left = [at for at, ok in zip(range(len(places)), pool.map(fits, range(len(places)))) if ok]
    values = dict.fromkeys(range(len(places)))
    while left:
        taken, later = collections.defaultdict(dict), []
        for at in left:
            name, line, a, _, b = places[at]
            spans = taken[name, line]
            if any(a < y and x < b for x, y in spans):
                later.append(at)
            else:
                spans[a, b] = at
        probed = {name: text.split('\n') for name, text in files.items()}
        for (name, line), spans in taken.items():
            probed[name][line - 1] = wrapped(probed[name][line - 1], spans)
        runs = execute(args, pool, scratch, root, {name: '\n'.join(lines) for name, lines in probed.items()}, entries)
        for at in left:
            if at not in later:
                # If nothing of its line ran, a probe broke the program, and this tells nothing.
                values[at] = runs.values[at] if runs.values[at] or runs.hits[places[at][0], places[at][1] + 1] else None
        left = later
    return values


def check(args, pool, scratch, root, only):
    files, entries = sources(root, only)
    entries = [name for name in entries if Path(name).match(args.match)]
    runs = execute(args, pool, scratch, root, files, entries)
    found = []
    for (place, code, message), modes in analyze(args, scratch, root, files).items():
        name, line, _, end, _ = place
        ran = line + 1
        # No instruction belongs to the `end` that this is reported at.
        while code == 'missing-return' and ran and (name, ran) not in runs.hits:
            ran -= 1
        count, failures = runs.hits[name, ran], sum(runs.failures[name, n + 1] for n in range(line, end + 1))
        if count > failures:
            found.append((place, code, message, modes, count, failures))
    places = sorted({report[0] for report in found})
    values = evaluate(args, pool, scratch, root, files, entries, places)
    known, new = set(), 0
    for name, text in files.items():
        for m in MARK.finditer(text):
            known.update((name, text.count('\n', 0, m.start()) + 1, code) for code in m[1].split(', '))
    unused, marks = set(known), collections.defaultdict(set)
    for place, code, message, modes, count, failures in sorted(found):
        value = values[places.index(place)]
        if value is not None and not value:
            continue
        name, line, column, *_ = place
        marked = code + '*' * ('nonstrict' in modes)
        marks[name, line].add(marked)
        unused.discard((name, line, marked))
        if (name, line, marked) in known or args.mark:
            continue
        new += 1
        kinds = '?' if value is None else ', '.join(sorted(value))
        print(f'{root / name}:{line}:{column + 1} [{"/".join(modes)}] {code}: {message}\n    {files[name].split(chr(10))[line - 1].strip()[:160]}\n'
              f'    ran {count} times{f", failed {failures}" if failures else ""}, value: {kinds}')
    if args.mark:
        for name, text in files.items():
            lines = MARK.sub('', text).split('\n')
            for (of, line), codes in marks.items():
                if of == name:
                    lines[line - 1] += f' -- false: {", ".join(sorted(codes))}'
            if '\n'.join(lines) != text:
                (root / name).write_text('\n'.join(lines), encoding='utf-8')
    if args.broken:
        for entry, error in runs.broken.items():
            print(f'{root / entry} failed: {error}')
    return collections.Counter(programs=len(entries), failed=len(runs.broken), lines=sum(1 for count in runs.hits.values() if count), new=new,
                               known=len(known) - len(unused), unused=len(unused))


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, usage=argparse.SUPPRESS)
    options.add_argument('luve')
    options.add_argument('programs', type=Path, nargs='*', metavar='FILE|DIR')
    options.add_argument('--mark', action='store_true', help='write into the programs what luve says falsely now')
    options.add_argument('--match', default='*', metavar='GLOB', help='only run the files of a DIR with such a name')
    options.add_argument('--broken', action='store_true', help='also list the programs that end with an error')
    options.add_argument('--luau', default='luau', help='the luau program')
    options.add_argument('--jobs', type=int, default=8)
    args = options.parse_args()
    args.luve = os.path.abspath(args.luve)
    total = collections.Counter()
    with tempfile.TemporaryDirectory() as scratch, concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for path in args.programs or [OWN]:
            total += check(args, pool, scratch, *((path, None) if path.is_dir() else (path.parent, path.name)))
    print(f'{total["programs"]} programs, {total["lines"]} lines ran: {total["new"]} new false reports, {total["known"]} known'
          + (f', and {total["unused"]} marks that --mark would remove' if total['unused'] else ''))
    sys.exit(1 if total['new'] else 0)


if __name__ == '__main__':
    main()
