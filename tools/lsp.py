"""A client of the language server, for the other tools."""
import contextlib
import io
import json
import os
import queue
import subprocess
import threading
from pathlib import Path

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
            self.server.stdin.write(b'Content-Length: %d\r\n\r\n' % len(body) + body)

    def notify(self, method, params):
        self._send(method=method, params=params)

    def request(self, method, params):
        self.last += 1
        self._send(id=self.last, method=method, params=params)
        try:
            while answer := self.answers.get(timeout=self.timeout):
                if answer.get('id') == self.last:
                    return answer
        except queue.Empty:
            self.server.kill()
            self.server.wait()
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
