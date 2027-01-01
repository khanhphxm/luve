#!/usr/bin/env python3
"""Scores the language server by its goals for speed and memory, in time, on the machine where it runs.

    python3 tools/goals.py LUVE PROJECT [--against LUVE] [--rounds N] [--only WORDS]

PROJECT is a copy of NevermoreEngine with its requires resolved. The client declares what
Zed does. The rows marked `bare` come from one that declares nothing, as the first script did, so that they can be compared with older numbers.

A pause comes before each request, as between two keystrokes. It matters: macOS runs a program that waits most of the
time on a slow core, where the same work takes three to five times as long. With --against both programs run in turns.
On a Mac it also scores the setting `luve.performance.mode` at `high`, which asks for a fast core."""
import argparse, json, os, platform, random, re, select, statistics, subprocess, sys, time
from pathlib import Path

PAUSE = .03
WAIT = 60
CONFIGURATION = {'platform': {'type': 'roblox'}, 'sourcemap': {'enabled': False}}
BARE = {'textDocument': {'diagnostic': {}}, 'workspace': {'configuration': True, 'diagnostics': {}}}
DYNAMIC = {'dynamicRegistration': True}
REFRESH = {'refreshSupport': True}
MARKUP = ['markdown', 'plaintext']
# crates/lsp/src/lsp.rs in Zed, `default_initialize_params`.
ZED = {
    'general': {'positionEncodings': ['utf-16']},
    'workspace': {
        'configuration': True, 'workspaceFolders': True, 'applyEdit': True,
        'didChangeWatchedFiles': {**DYNAMIC, 'relativePatternSupport': True},
        'didChangeConfiguration': DYNAMIC, 'symbol': DYNAMIC, 'executeCommand': DYNAMIC,
        'inlayHint': REFRESH, 'diagnostics': REFRESH, 'codeLens': REFRESH, 'semanticTokens': REFRESH,
        'workspaceEdit': {'resourceOperations': ['create', 'rename', 'delete'], 'documentChanges': True, 'snippetEditSupport': True},
        'fileOperations': {**DYNAMIC, 'didRename': True, 'willRename': True},
    },
    'textDocument': {
        'definition': {**DYNAMIC, 'linkSupport': True}, 'documentHighlight': DYNAMIC,
        'codeAction': {
            **DYNAMIC, 'dataSupport': True,
            'codeActionLiteralSupport': {'codeActionKind': {'valueSet': ['refactor', 'quickfix', 'source']}},
            'resolveSupport': {'properties': ['kind', 'diagnostics', 'isPreferred', 'disabled', 'edit', 'command']},
        },
        'completion': {
            **DYNAMIC, 'contextSupport': True, 'insertTextMode': 2,
            'completionItem': {
                'snippetSupport': True, 'deprecatedSupport': True, 'preselectSupport': True, 'insertReplaceSupport': True,
                'labelDetailsSupport': True, 'documentationFormat': MARKUP, 'tagSupport': {'valueSet': [1]},
                'insertTextModeSupport': {'valueSet': [1, 2]},
                'resolveSupport': {'properties': ['additionalTextEdits', 'command', 'detail', 'documentation']},
            },
            'completionList': {'itemDefaults': ['commitCharacters', 'editRange', 'insertTextMode', 'insertTextFormat', 'data']},
        },
        'rename': {**DYNAMIC, 'prepareSupport': True, 'prepareSupportDefaultBehavior': 1},
        'hover': {**DYNAMIC, 'contentFormat': ['markdown']},
        'inlayHint': {**DYNAMIC, 'resolveSupport': {'properties': ['textEdits', 'tooltip', 'label.tooltip', 'label.location', 'label.command']}},
        'publishDiagnostics': {
            'relatedInformation': True, 'versionSupport': True, 'dataSupport': True, 'codeDescriptionSupport': True,
            'tagSupport': {'valueSet': [1, 2]},
        },
        'formatting': DYNAMIC, 'rangeFormatting': DYNAMIC, 'onTypeFormatting': DYNAMIC, 'codeLens': DYNAMIC, 'callHierarchy': DYNAMIC,
        'colorProvider': DYNAMIC, 'documentLink': {**DYNAMIC, 'tooltipSupport': True},
        'signatureHelp': {**DYNAMIC, 'signatureInformation': {
            'documentationFormat': MARKUP, 'parameterInformation': {'labelOffsetSupport': True}, 'activeParameterSupport': True,
        }},
        'synchronization': {**DYNAMIC, 'didSave': True},
        'documentSymbol': {**DYNAMIC, 'hierarchicalDocumentSymbolSupport': True},
        'diagnostic': {**DYNAMIC, 'relatedDocumentSupport': True, 'markupMessageSupport': True},
        'foldingRange': {
            **DYNAMIC, 'lineFoldingOnly': False, 'foldingRange': {'collapsedText': True},
            'foldingRangeKind': {'valueSet': ['comment', 'region', 'imports']},
        },
        'filters': {'relativePatternSupport': True},
    },
    'window': {'workDoneProgress': True, 'showMessage': {'messageActionItem': {'additionalPropertiesSupport': True}}, 'showDocument': {'support': True}},
    'experimental': {'serverStatusNotification': True, 'localDocs': True},
}


class Case:
    """`Binder.lua` with an unfinished `game:` above its last line, as somebody types it."""
    def __init__(self, project):
        self.project = Path(project).resolve()
        file = min((p for p in self.project.glob('src/**/Binder.lua')), key=lambda p: len(str(p)))
        lines = file.read_text().split('\n')
        self.line = max(i for i, line in enumerate(lines) if line.startswith('return'))
        called = next(i for i, line in enumerate(lines) if re.search(r'\bself:_\w+\(', line))
        self.called = {'line': called, 'character': re.search(r'self:(_\w+)\(', lines[called]).start(1) + 1}
        self.text = '\n'.join(lines[:self.line] + ['local _ = game:'] + lines[self.line:])
        self.uri = file.as_uri()
        self.document = {'uri': self.uri}
        self.after = {'textDocument': self.document, 'position': {'line': self.line, 'character': 15}}


class Server:
    def __init__(self, luve, case, client, mode='balanced'):
        self.settings = {**CONFIGURATION, 'performance': {'mode': mode}}
        self.case, self.buffer, self.last, self.version = case, b'', 0, 1
        self.born = time.perf_counter()
        self.process = subprocess.Popen([luve, 'lsp'], stdin=-1, stdout=-1, stderr=subprocess.DEVNULL, cwd=case.project, bufsize=0)
        self.out = self.process.stdout.fileno()
        root = case.project.as_uri()
        self.ask('initialize', {
            'processId': None, 'rootUri': root, 'workspaceFolders': [{'uri': root, 'name': 'project'}], 'capabilities': client,
        })
        self.first_answer = time.perf_counter() - self.born
        self.send(method='initialized', params={})

    def open(self):
        self.send(method='textDocument/didOpen', params={'textDocument': {**self.case.document, 'languageId': 'luau', 'version': 1, 'text': self.case.text}})
        self.ask('textDocument/diagnostic', {'textDocument': self.case.document})
        return time.perf_counter() - self.born

    def send(self, **message):
        body = json.dumps({'jsonrpc': '2.0', **message}).encode()
        data = b'Content-Length: %d\r\n\r\n' % len(body) + body
        while data: data = data[os.write(self.process.stdin.fileno(), data):]

    def message(self):
        while True:
            end = self.buffer.find(b'\r\n\r\n')
            if end >= 0:
                start = end + 4
                stop = start + int(re.search(rb'ength: (\d+)', self.buffer[:end])[1])
                if len(self.buffer) >= stop:
                    body, self.buffer = self.buffer[start:stop], self.buffer[stop:]
                    return body
            if not select.select([self.out], [], [], WAIT)[0]: raise SystemExit('the server does not answer')
            data = os.read(self.out, 1 << 20)
            if not data: raise SystemExit('the server ended')
            self.buffer += data

    def request(self, method, params):
        self.last += 1
        self.send(id=self.last, method=method, params=params)
        return self.last

    def answer(self, *wanted):
        """The next answer to one of `wanted`, and when it was there. Answers what the server asks on the way."""
        while True:
            body = self.message()
            now = time.perf_counter()
            message = json.loads(body)
            if 'method' in message:
                if 'id' in message:
                    count = len(message['params'].get('items', [])) if 'configuration' in message['method'] else None
                    self.send(id=message['id'], result=count and [self.settings] * count)
            elif message.get('id') in wanted:
                if 'error' in message: raise SystemExit(f'the server refused: {message["error"]}')
                return message, now

    def ask(self, method, params):
        return self.answer(self.request(method, params))[0]['result']

    def timed(self, method, params, useful=bool, before=None):
        start = time.perf_counter()
        if before: before()
        message, end = self.answer(self.request(method, params))
        if not useful(message['result']): raise SystemExit(f'no useful answer to {method}')
        return end - start

    def type(self):
        """Types the `:` of `game:` over itself."""
        self.version += 1
        place = [{'line': self.case.line, 'character': c} for c in (14, 15)]
        self.send(method='textDocument/didChange', params={
            'textDocument': {**self.case.document, 'version': self.version},
            'contentChanges': [{'range': {'start': place[0], 'end': place[1]}, 'text': ':'}],
        })

    def complete(self, edited):
        return self.timed('textDocument/completion', self.case.after, offers_services, self.type if edited else None)

    def diagnose(self):
        return self.timed('textDocument/diagnostic', {'textDocument': self.case.document}, lambda r: 'items' in r or r['kind'] == 'unchanged', self.type)

    def status(self, field):
        return subprocess.run(['ps', '-o', field + '=', '-p', str(self.process.pid)], capture_output=True, text=True).stdout.strip()

    def footprint(self):
        """What the process costs, in MiB: on macOS its memory without the pages of system libraries."""
        if sys.platform != 'darwin': return None
        found = subprocess.run(['footprint', str(self.process.pid)], capture_output=True, text=True).stdout
        size, unit = re.search(r'Footprint: ([\d.]+) (\w+)', found).groups()
        return float(size) * {'KB': 1 / 1024, 'MB': 1, 'GB': 1024}[unit]

    def memory(self): return int(self.status('rss')) / 1024

    def cpu(self):
        if sys.platform == 'linux':  # where `ps` knows whole seconds only
            fields = Path(f'/proc/{self.process.pid}/stat').read_text().rsplit(')', 1)[1].split()
            return (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')
        parts = [float(x) for x in re.split('[:-]', self.status('time'))]
        return sum(x * y for x, y in zip(reversed(parts), (1, 60, 3600, 86400)))

    def end(self):
        """Ends the server, and gives the most memory it had, in MiB."""
        self.process.stdin.close()
        self.process.stdout.close()
        usage = os.wait4(self.process.pid, 0)[2]
        self.process.returncode = 0
        return usage.ru_maxrss / (1 << 20 if sys.platform == 'darwin' else 1 << 10)


def offers_services(result):
    return any(item['label'] == 'GetService' for item in result['items'])


def each(count, work):
    """Times of `count` runs of `work`, in order, each after a pause."""
    times = []
    for _ in range(count):
        time.sleep(PAUSE)
        times.append(work())
    return times


def measure(luve, mode, case, wanted):
    """One round: every row once, or often for those that take microseconds, from fresh servers."""
    rows = {}
    def add(name, times): rows.setdefault(name, []).extend(times if isinstance(times, list) else [times])
    for name, client in (('', ZED), (' (bare)', BARE)):
        if name and not wanted('bare'): continue
        server = Server(luve, case, client, mode)
        first = server.open()
        if not name:
            add('start', server.first_answer)
            add('first', first)
        add('A' + name, each(40, lambda: server.complete(False)))
        both = []
        def pair():
            both.append(server.complete(True))
            time.sleep(PAUSE)
            return server.diagnose()
        add('D' + name, each(40, pair))
        add('B' + name, both)
        if not name:
            add('definition', each(40, lambda: server.timed('textDocument/definition', {'textDocument': case.document, 'position': case.called})))
        server.end()
    if wanted('workspace'):
        server = Server(luve, case, ZED, mode)
        server.open()
        add('workspace', server.timed('workspace/diagnostic', {'previousResultIds': []}))
        add('peak memory', server.end())
        server = Server(luve, case, ZED, mode)
        server.open()
        whole, waits = server.request('workspace/diagnostic', {'previousResultIds': []}), []
        while True:
            # As somebody who looks at the lists while the project is checked.
            time.sleep(.05)
            sent = time.perf_counter()
            asked = server.request('textDocument/completion', case.after)
            message, end = server.answer(whole, asked)
            if message['id'] == whole:
                server.answer(asked)
                break
            waits.append(end - sent)
        add('during', waits)
        time.sleep(1)
        add('again (bare)', each(3, lambda: server.timed('workspace/diagnostic', {'previousResultIds': []})))
        # A client sends what it holds, and gets an answer once one report differs. So it lacks one that has no problem.
        reports = server.ask('workspace/diagnostic', {'previousResultIds': []})['items']
        known = [{'uri': report['uri'], 'value': report['resultId']} for report in reports]
        lacks = next(i for i, report in enumerate(reports) if report['kind'] == 'full' and not report['items'])
        most = known[:lacks] + known[lacks + 1:]
        add('again', each(10, lambda: server.timed('workspace/diagnostic', {'previousResultIds': most})))
        reference = {'textDocument': case.document, 'position': case.called, 'context': {'includeDeclaration': True}}
        add('references', each(3, lambda: server.timed('textDocument/references', reference)))
        add('symbols', each(3, lambda: server.timed('workspace/symbol', {'query': 'Binder'})))
        time.sleep(3)
        add('idle memory', server.memory())
        if (size := server.footprint()) is not None: add('idle footprint', size)
        held = server.request('workspace/diagnostic', {'previousResultIds': known})
        time.sleep(1)
        before = server.cpu()
        time.sleep(5)
        add('idle', (server.cpu() - before) / 5)
        server.answer(held)
        before, began = server.cpu(), time.perf_counter()
        for i in range(30):
            server.complete(True)
            server.diagnose()
            time.sleep(max(0, began + (i + 1) / 10 - time.perf_counter()))
        add('active', (server.cpu() - before) / (time.perf_counter() - began))
        add('peak memory', server.end())
    return rows


# What, its unit by seconds, the first and the final goal. Goals for B hold at p99, those for others at the median.
ROWS = {
    'start': ('Start to first answer', 'ms', 5, 5),
    'first': ('Start to first diagnostics', 'ms', 50, 10),
    'A': ('A. Completion, nothing changed', 'us', 100, 100),
    'A (bare)': ('A, bare client', 'us', None, None),
    'B': ('B. Completion after a keystroke', 'ms', 2, 1),
    'B (bare)': ('B, bare client', 'ms', None, None),
    'during': ('Completion during the workspace', 'ms', 10, 2),
    'definition': ('Go to definition', 'us', 50, 25),
    'D': ('Diagnostics after an edit', 'ms', 5, .25),
    'D (bare)': ('D, bare client', 'ms', None, None),
    'workspace': ('Workspace, every file', 'ms', 1000, 250),
    'again': ('Workspace again, no change', 'ms', 10, 1),
    'again (bare)': ('The same, client holds no report', 'ms', None, None),
    'references': ('Find references', 'ms', 50, 10),
    'symbols': ('Workspace symbols', 'ms', 20, 5),
    'peak memory': ('Peak memory', 'MiB', 64, 64),
    'idle memory': ('Idle memory', 'MiB', 48, 32),
    'idle footprint': ('Idle memory without system libraries', 'MiB', None, None),
    'active': ('CPU at 10 edits per second', '%', 20, 5),
    'idle': ('CPU when idle', '%', 0, 0),
}
SCALE = {'us': 1e6, 'ms': 1e3, 'MiB': 1, '%': 100}


def at(values, share):
    return sorted(values)[min(len(values) - 1, int(len(values) * share))]


def show(number): return '%.0f' % number if number >= 100 else '%.1f' % number if number >= 10 else '%.2f' % number


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('luve')
    parser.add_argument('project')
    parser.add_argument('--against', help='another build, which runs in turns with the first')
    parser.add_argument('--rounds', type=int, default=5)
    parser.add_argument('--modes', default='balanced,high' if sys.platform == 'darwin' else 'balanced', help='values of luve.performance.mode')
    parser.add_argument('--only', default='bare,workspace', help='which slower parts to do: bare, workspace, or none')
    options = parser.parse_args()
    case = Case(options.project)
    builds = {f'new, {mode}': (os.path.abspath(options.luve), mode) for mode in options.modes.split(',')}
    if options.against: builds['old'] = os.path.abspath(options.against), 'balanced'
    found, load = {name: {} for name in builds}, []
    for _ in range(options.rounds):
        for name in random.sample(list(builds), len(builds)):
            load.append(os.getloadavg()[0])
            for row, values in measure(*builds[name], case, lambda part: part in options.only.split(',')).items():
                found[name].setdefault(row, []).extend(values)
    print(f'{platform.machine()}, load {min(load):.1f} to {max(load):.1f}, {options.rounds} rounds, {PAUSE * 1000:.0f} ms before each request')
    for name, rows in found.items():
        print(f'\n{name}: {builds[name][0]}\n\n| Measure | p50 | p95 | p99 | n | first goal | final goal |\n|---|---:|---:|---:|---:|---:|---:|')
        for row, (title, unit, first, final) in ROWS.items():
            if row not in rows: continue
            values = [v * SCALE[unit] for v in rows[row]]
            decides = at(values, .99) if row == 'B' else statistics.median(values)
            goal = lambda limit: '' if limit is None else f'{limit} {unit} ' + ('yes' if decides <= limit else 'no')
            print(f'| {title} | {show(statistics.median(values))} {unit} | {show(at(values, .95))} | {show(at(values, .99))} | {len(values)} | {goal(first)} | {goal(final)} |')


if __name__ == '__main__': main()
