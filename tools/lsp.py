#!/usr/bin/env python3
"""Opens a folder in the language server, sends it requests in order, and prints the answers.

  tools/lsp.py path/to/luve path/to/project 'hover src/a.luau:3:5' 'diagnostic src/a.luau'

A REQUEST is one argument, 'METHOD [FILE[:LINE:COLUMN[-LINE:COLUMN]]] [JSON]':

  completion src/a.luau:3:5                    'textDocument/' can be left out
  rename src/a.luau:3:5 {"newName": "b"}       JSON adds to the parameters
  codeAction src/a.luau:3:1-4:1                A place with an end is a range
  workspace/symbol {"query": "part"}
  change src/a.luau /tmp/new.luau              Gives the open file the text of another. The disk stays as it is

Lines and columns count from 1, as 'luve analyze' prints them, but columns are bytes and not characters. Files are relative to
the folder, and are opened when first named. Answers go to standard output as JSON, and what the server sends
by itself to standard error. Exits with 1 if an answer is an error, and 2 if the server stops or is silent.
Scripts can import Client.
"""
import argparse
import contextlib
import io
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

PLACE = re.compile(r'(.+?)(?::(\d+):(\d+)(?:-(\d+):(\d+))?)?')
CONTEXTS = {'textDocument/codeAction': {'diagnostics': []}, 'textDocument/references': {'includeDeclaration': True}}
CAPABILITIES = {
    'general': {'positionEncodings': ['utf-8']}, 'workspace': {'workspaceEdit': {'documentChanges': True}, 'fileOperations': {'willRename': True}},
    'textDocument': {
        'diagnostic': {}, 'rename': {'prepareSupport': True}, 'hover': {'contentFormat': ['markdown']},
        'documentSymbol': {'hierarchicalDocumentSymbolSupport': True},
        'codeAction': {'codeActionLiteralSupport': {'codeActionKind': {'valueSet': ['quickfix', 'refactor']}}},
    },
}


class Client:
    def __init__(self, binary, folder, capabilities=CAPABILITIES, timeout=60, notified=lambda method, params: None):
        self.folder, self.timeout, self.notified = Path(folder).resolve(), timeout, notified
        self.versions, self.last, self.answers, self.writing = {}, 0, queue.Queue(), threading.Lock()
        self.sent, self.arrived = [], 0
        self.server = subprocess.Popen([os.path.abspath(binary), 'lsp'], cwd=self.folder, bufsize=0,
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        threading.Thread(target=self._read, daemon=True).start()
        self.request('initialize', {'processId': os.getpid(), 'rootUri': self.uri(''), 'capabilities': capabilities,
                                    'workspaceFolders': [{'uri': self.uri(''), 'name': self.folder.name}]})
        self.notify('initialized', {})

    def _read(self):
        stream = io.BufferedReader(self.server.stdout)
        while header := stream.readline():
            stream.readline()
            length = int(header.split(b':')[1])
            body = stream.read(length)
            self.arrived = time.perf_counter()
            if len(body) < length:
                break
            message = json.loads(body)
            if 'method' not in message:
                self.answers.put(message)
                continue
            self.notified(message['method'], message.get('params'))
            if 'id' in message:
                asked = message['method'] == 'workspace/configuration'
                self._send(id=message['id'], result=[None] * len(message['params']['items']) if asked else None)
        self.answers.put(None)

    def _send(self, **message):
        body = json.dumps({'jsonrpc': '2.0', **message}).encode()
        # The reader notices as well when the server has ended, and then `request` reports it.
        with self.writing, contextlib.suppress(BrokenPipeError):
            self.sent.append(time.perf_counter())
            self.server.stdin.write(b'Content-Length: %d\r\n\r\n' % len(body) + body)

    def notify(self, method, params):
        self._send(method=method, params=params)

    def request(self, method, params):
        """The whole answer, which has 'result' or 'error'."""
        self.last += 1
        self._send(id=self.last, method=method, params=params)
        try:
            while answer := self.answers.get(timeout=self.timeout):
                if answer.get('id') == self.last:
                    return answer
        except queue.Empty:
            self.server.kill()
            raise TimeoutError(f'no answer to {method} within {self.timeout} s') from None
        raise EOFError(f'the server ended with status {self.server.wait()} before it answered {method}')

    def uri(self, file):
        return (self.folder / file).as_uri()

    def open(self, file, text=None):
        """Opens the file, or if it is open gives it `text`. Without a text, a new file has that on disk."""
        uri = self.uri(file)
        version = self.versions[uri] = self.versions.get(uri, 0) + 1
        if version == 1:
            text = (self.folder / file).read_bytes().decode() if text is None else text
            document = {'uri': uri, 'languageId': 'luau', 'version': version, 'text': text}
            self.notify('textDocument/didOpen', {'textDocument': document})
        elif text is not None:
            document = {'uri': uri, 'version': version}
            self.notify('textDocument/didChange', {'textDocument': document, 'contentChanges': [{'text': text}]})


def run(client, text):
    """The answer to one REQUEST. A change has none."""
    method, _, rest = text.strip().partition(' ')
    target, brace, extra = rest.partition('{')
    if method == 'change':
        file, source = target.split()
        client.open(file)
        return client.open(file, Path(source).read_bytes().decode())
    if '/' not in method or method.startswith('semanticTokens/'):
        method = 'textDocument/' + method
    params = {'context': CONTEXTS[method]} if method in CONTEXTS else {}
    if target.strip():
        file, *numbers = PLACE.fullmatch(target.strip()).groups()
        client.open(file)
        params['textDocument'] = {'uri': client.uri(file)}
        if numbers[0]:
            line, column, last, end = [int(number or 1) - 1 for number in numbers]
            params['position'] = start = {'line': line, 'character': column}
            params['range'] = {'start': start, 'end': {'line': last, 'character': end} if numbers[2] else start}
    return client.request(method, {**params, **json.loads(brace + extra or '{}')})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('binary', 'folder'):
        parser.add_argument(name)
    parser.add_argument('request', nargs='+')
    args, failed = parser.parse_args(), False
    try:
        client = Client(args.binary, args.folder, notified=lambda method, params: print(
            f'<- {method} {json.dumps(params)}', file=sys.stderr))
        for answer in filter(None, (run(client, text) for text in args.request)):
            failed |= 'error' in answer
            print(json.dumps(answer.get('result', answer.get('error')), indent=2, ensure_ascii=False))
        client.request('shutdown', None)
        client.notify('exit', None)
    except (EOFError, TimeoutError) as stopped:
        print(f'lsp.py: {stopped}', file=sys.stderr)
        return 2
    return failed


if __name__ == '__main__':
    sys.exit(main())
