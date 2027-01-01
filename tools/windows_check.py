#!/usr/bin/env python3
"""Checks what is different on Windows: paths, open files, access lists, links, the editor's pipe.

  python tools/windows_check.py LUVE [--online]

LUVE is a luve.exe, or the DIR/luve of tools/windows.py, for which it leaves out what Wine can't show. --online also
downloads a file with 'luve fetch'. Exits with 1 if a check fails.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lsp import Client  # noqa: E402

LUVE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith('-') else sys.exit(__doc__)
REAL = os.name == 'nt'
UNTIDY, TIDY = b'local  x = 1\r\n-- \xc3\xa9\r\nreturn x\r\n', b'local x = 1\r\n-- \xc3\xa9\r\nreturn x\r\n'
CHECKS = []


def check(run):
    CHECKS.append(run)
    return run


def only_on_windows(run):
    return check(run) if REAL else run


class Project:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.write('luve.jsonc', b'{\r\n  "include": ["**/*.luau"]\r\n}\r\n')
        self.write('.luaurc', b'{"languageMode": "strict"}\r\n')
        self.write('src/a.luau', UNTIDY)
        self.write('src/b.luau', b'local a = require("./a")\r\nlocal n: string = a\r\nreturn n\r\n')

    def write(self, name, text):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text)
        return path

    def read(self, name):
        return (self.folder / name).read_bytes()

    def whole(self, name=''):
        path = str(self.folder / name)
        return path if REAL else 'Z:' + path.replace('/', '\\')

    def luve(self, *words, status=0, given=None):
        done = subprocess.run([LUVE, *map(str, words)], cwd=self.folder, input=given, capture_output=True, timeout=120)
        said = (done.stdout + done.stderr).decode()
        assert done.returncode == status, f'luve {words} ended with {done.returncode}, not {status}:\n{said}'
        return said

    def files(self):
        return sorted(path.relative_to(self.folder).as_posix() for path in self.folder.rglob('*'))


def holds(part, text):
    assert part in text, f'{part!r} is not in:\n{text}'


@check
def every_spelling_of_a_path(p):
    for name in ['src\\b.luau', 'src/b.luau', '.\\src\\..\\src\\b.luau', p.whole('src/b.luau'), p.whole('src/b.luau').swapcase() if REAL else 'src\\b.luau',
                 '\\\\?\\' + p.whole('src/b.luau')]:
        holds("rc/b.luau:2:19 error[type-mismatch]".lower(), p.luve('analyze', name, status=1).lower())
    said = p.luve('analyze', p.whole('nothing.luau'), status=2)
    assert '\\' not in said and not re.search(r'(^|\s)/[A-Z]:', said), said


@check
def line_ends_stay(p):
    p.luve('format', '--write')
    assert p.read('src/a.luau') == TIDY
    done = subprocess.run([LUVE, 'format'], cwd=p.folder, input=UNTIDY, capture_output=True, timeout=60)
    assert done.stdout == TIDY, done
    p.luve('lint', '--fix')
    p.luve('analyze', status=1)


@check
def outputs(p):
    p.luve('bundle', 'src\\b.luau', '-o', 'out\\new\\b.luau')
    p.luve('bundle', 'src\\b.luau', '-o', p.whole('out/new/b.luau'))
    p.luve('minify', 'src', '-o', 'min')
    assert {'out/new/b.luau', 'min/a.luau', 'min/b.luau'} <= set(p.files()), p.files()


@check
def no_devices_and_no_streams(p):
    before = p.files()
    for name in ['nul', 'con', 'aux.luau', 'out\\com1.luau', 'dot.', 'src\\a.luau:more', 'src\\a.luau::$DATA', 'C:b.luau']:
        p.luve('bundle', 'src\\b.luau', '-o', name, status=2)
    assert p.files() == before and p.read('src/a.luau') == UNTIDY, p.files()


@check
def long_paths(p):
    deep = '/'.join(['a' * 50] * 7)
    prefix = '\\\\?\\' if REAL else ''
    folder = prefix + os.path.join(p.folder, *deep.split('/'))
    os.makedirs(folder)
    with open(os.path.join(folder, 'long.luau'), 'wb') as out:
        out.write(UNTIDY)
    p.luve('format', '--write')
    with open(os.path.join(folder, 'long.luau'), 'rb') as text:
        assert text.read() == TIDY
    holds('Checked 3 files', p.luve('analyze', status=1))


@check
def nothing_is_left_behind(p):
    before = p.files()
    p.luve('format', '--write')
    p.luve('analyze', '--cache-dir', '.luve\\results', status=1)
    first = p.luve('analyze', '--cache-dir', '.luve\\results', status=1)
    assert 'type-mismatch' in first
    assert [name for name in p.files() if name not in before and not name.startswith('.luve')] == []


@check
def init_replaces_nothing(p):
    (p.folder / 'luve.jsonc').unlink()
    p.luve('init')
    text = p.read('luve.jsonc')
    holds('already exists', p.luve('init', status=2))
    assert p.read('luve.jsonc') == text


@check
def hard_links_are_refused(p):
    os.link(p.folder / 'src/a.luau', p.folder / 'src/c.luau')
    p.luve('format', '--write', status=2)
    assert p.read('src/a.luau') == UNTIDY


@check
def watching(p):
    command = subprocess.Popen([LUVE, 'analyze', '--watch'], cwd=p.folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    limit = threading.Timer(90, command.terminate)
    limit.start()
    try:
        lines = iter(command.stdout.readline, b'')
        next(line for line in lines if b'Watching' in line)
        started = time.time()
        p.write('src/c.luau', b'local q: string = 5\nreturn q\n')
        next(line for line in lines if b'c.luau:1:19 error' in line)
        print(f'    noticed after {time.time() - started:.2f} s')
    finally:
        limit.cancel()
        command.terminate()


@check
def language_server(p):
    client = Client(LUVE, p.folder)
    client.open('src/b.luau')
    hover = client.request('textDocument/hover', {'textDocument': {'uri': client.uri('src/b.luau')}, 'position': {'line': 0, 'character': 6}})
    holds('number', json.dumps(hover))
    place = client.request('textDocument/definition', {'textDocument': {'uri': client.uri('src/b.luau')}, 'position': {'line': 0, 'character': 20}})
    holds('src/a.luau', json.dumps(place))
    problems = client.request('textDocument/diagnostic', {'textDocument': {'uri': client.uri('src/b.luau')}})
    holds('type-mismatch', json.dumps(problems))
    times = []
    for i in range(30):
        client.open('src/b.luau', f'local a = require("./a")\nlocal n: number = a\nreturn n + {i}\n')
        started = time.perf_counter()
        problems = client.request('textDocument/diagnostic', {'textDocument': {'uri': client.uri('src/b.luau')}})
        times.append(time.perf_counter() - started)
        assert 'type-mismatch' not in json.dumps(problems), problems
    print(f'    problems after a keystroke: median {sorted(times)[15] * 1000:.0f} ms, slowest {max(times) * 1000:.0f} ms')
    # What the server holds open must not keep others from saving.
    os.replace(p.write('src/new.luau', b'return "text"\n'), p.folder / 'src/a.luau')
    client.server.kill()


@only_on_windows
def server_ends_with_its_pipe(p):
    client = Client(LUVE, p.folder)
    client.server.stdin.close()
    client.server.wait(timeout=10)


@only_on_windows
def a_file_in_use_keeps_its_text(p):
    # Python shares an open file with readers and writers, but lets nobody rename or delete it.
    with open(p.folder / 'src/a.luau', 'rb'):
        p.luve('format', '--write', status=2)
    assert p.read('src/a.luau') == UNTIDY and p.files() == ['.luaurc', 'luve.jsonc', 'src', 'src/a.luau', 'src/b.luau'], p.files()
    p.luve('format', '--write')
    assert p.read('src/a.luau') == TIDY


@only_on_windows
def a_read_only_file_stays(p):
    os.chmod(p.folder / 'src/a.luau', 0o444)
    p.luve('format', '--write', status=2)
    assert p.read('src/a.luau') == UNTIDY
    os.chmod(p.folder / 'src/a.luau', 0o666)


@only_on_windows
def access_stays(p):
    path = str(p.folder / 'src/a.luau')
    access = lambda: subprocess.run(['icacls', path], capture_output=True, check=True, text=True).stdout
    inherited = access()
    p.luve('format', '--write')
    assert access() == inherited, f'{inherited}\n{access()}'
    p.write('src/a.luau', UNTIDY)
    subprocess.run(['icacls', path, '/inheritance:r', '/grant:r', f'{os.environ["USERNAME"]}:F'], check=True, capture_output=True)
    private = access()
    assert private != inherited
    p.luve('format', '--write')
    assert p.read('src/a.luau') == TIDY and access() == private, f'{private}\n{access()}'


@only_on_windows
def links_lead_nowhere_outside(p):
    with tempfile.TemporaryDirectory() as outside:
        other = Path(outside) / 'x.luau'
        other.write_bytes(UNTIDY)
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(p.folder / 'link'), outside], check=True, capture_output=True)
        p.luve('format', '--write')
        assert other.read_bytes() == UNTIDY
        holds("aren't followed", p.luve('analyze', status=1))
        os.rmdir(p.folder / 'link')


@only_on_windows
def a_share(p):
    drive, rest = os.path.splitdrive(str(p.folder))
    share = f'\\\\localhost\\{drive[0]}$'
    if not os.path.exists(share):
        print('    left out: no share of the drive')
        return
    p.write('src/b.luau', b'local _ = require("./gone")\r\n' + p.read('src/b.luau'))
    for words in [['analyze', f'{share}{rest}\\src\\b.luau', '--root', share + rest], ['analyze', f'{share}{rest}'], ['analyze', f'{share}{rest}\\src', '--root', share + rest]]:
        said = p.luve(*words, status=1)
        holds('b.luau:3:19 error[type-mismatch]', said)
        holds("There's no module at this path", said)
        assert f'//localhost/{drive[0]}$/' in said, said
    p.luve('format', '--write', '--root', share + rest)
    assert p.read('src/a.luau') == TIDY
    p.luve('bundle', f'{share}{rest}\\src\\a.luau', '-o', f'{share}{rest}\\out.luau')
    assert (p.folder / 'out.luau').exists()
    client = Client(LUVE, Path(share + rest))
    client.open('src/b.luau')
    holds('type-mismatch', json.dumps(client.request('textDocument/diagnostic', {'textDocument': {'uri': client.uri('src/b.luau')}})))
    client.server.kill()


def download(p):
    url = 'https://raw.githubusercontent.com/JohnnyMorganz/luau-lsp/main/scripts/globalTypes.d.luau'
    p.write('luve.jsonc', json.dumps({'types': {'definitions': [url]}}).encode())
    print('    ' + p.luve('fetch').strip().replace('\n', '\n    '))
    assert any(name.startswith('.luve/cache/') for name in p.files()), p.files()


def main():
    failed = []
    for run in CHECKS + [download] * ('--online' in sys.argv):
        print(run.__name__.replace('_', ' '), flush=True)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            try:
                run(Project(os.path.realpath(folder)))
            except Exception:
                failed.append(run.__name__.replace('_', ' '))
                traceback.print_exc(file=sys.stdout)
    print(f'{len(CHECKS)} checks, failed: {", ".join(failed) or "none"}')
    sys.exit(bool(failed))


if __name__ == '__main__':
    main()
