#!/usr/bin/env python3
"""Fails if a text that luve shows about code is not in its style: whole sentences in plain words, code in backticks.

  tools/messages.py

Looks at the strings in src/lint, src/analysis, src/syntax and src/project that read like a sentence. AGENTS.md says more under "Writing".
"""
import glob
import re
import sys

CODE = r'''\$\{(?:[^{}"]|"(?:[^"\\]|\\.)*"|\{(?:[^{}"]|"(?:[^"\\]|\\.)*")*\})*\}'''
STRING = re.compile(r'"((?:\\.|' + CODE + r'|[^"\\])*)"')
SENTENCE = re.compile(r"[a-z'`}$] [a-z'`$&|!]")
# What people would not say, and what they would.
STYLE = [
    (re.compile(r"(?<![\w}`])'[^'`\s]+`|(?<![\w`])`[^'`\s]+'(?!\w)"), 'close a backtick with a backtick'),
    (re.compile(r"(?<![\w}`])'[^'\s][^'\n]*?'(?!\w)"), 'put code in `backticks`, not in quotes'),
    (re.compile(r'\b(cannot|does not|do not|is not|are not|was not|has not)\b', re.I), 'write can\'t, doesn\'t, isn\'t'),
    (re.compile(r'\b(directory|directories|consider|invalid|malformed|silence|intended)\b', re.I), 'use a plain word'),
]
# Types as the editor spells them, and the words by which a description of Roblox names a successor.
OTHER = ('src/analysis/types/', 'src/analysis/modules/orders.blood', 'src/analysis/environment/')


def main():
    found = 0
    for path in sorted(p for folder in ('lint', 'analysis', 'syntax', 'project') for p in glob.glob(f'src/{folder}/**/*.blood', recursive=True)):
        if path.endswith(('_tests.blood', '_data.blood')) or path.startswith(OTHER):
            continue
        for number, line in enumerate(open(path, encoding='utf-8'), 1):
            if line.lstrip().startswith('//'):
                continue
            for text in STRING.findall(line):
                # Of code such as `${if at == "" { "here" } else { directory }}`, only its strings are text.
                text = re.sub(CODE, lambda code: '$' + ' | '.join(STRING.findall(code[0])), text)
                if len(text) < 12 or not SENTENCE.search(text):
                    continue
                for pattern, advice in STYLE:
                    if pattern.search(text):
                        found += 1
                        print(f'{path}:{number}: {advice}: {text}')
    return found > 0


if __name__ == '__main__':
    sys.exit(main())
