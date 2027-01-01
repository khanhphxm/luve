#!/usr/bin/env python3
"""Checks that the order in which functions and calls are solved changes no type and no error.

  tools/orders.py ORDERS PROJECTS [--count N] [--every N] [--jobs N]

ORDERS is a release build of tools/orders: blood build orders.main --release -o ORDERS
PROJECTS is a directory that holds projects, also one level deeper. The programs of tools/gate count as one more.
It solves the same sample of files every time, each once as usual and then in N random orders.

A difference means that the inference reads something before it is settled, or remembers what can still change. The
editor solves a file from another place after each edit, so the same code would then get other types by chance. See
src/analysis/types/inference/bodies.blood and calls/pending_classes.blood for what has to wait for what.

Exits with 0 if all orders agree, 1 if one differs, and 2 if something cannot run.
"""
import argparse
import concurrent.futures
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import answers

CHUNK = 60


def solve(job):
    binary, folder, files, count = job
    paths = '\n'.join(str(folder / file) for file in files)
    return subprocess.run([binary, str(folder), str(count)], input=paths, capture_output=True, text=True, errors='replace')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('orders', metavar='ORDERS', type=Path)
    parser.add_argument('projects', metavar='PROJECTS', type=Path)
    parser.add_argument('--count', type=int, default=5, metavar='N', help='how many random orders to try (default 5)')
    parser.add_argument('--every', type=int, default=answers.EVERY, metavar='N', help=f'take about one file in N (default {answers.EVERY}), 1 for all')
    parser.add_argument('--jobs', type=int, default=max(1, min(6, (os.cpu_count() or 2) // 2)), metavar='N', help='how many processes run at once')
    args = parser.parse_args()
    binary, solved, wrong = str(args.orders.resolve()), 0, []
    with tempfile.TemporaryDirectory(prefix='luve-orders-') as temp, concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        programs = Path(temp).resolve() / 'programs'
        programs.mkdir()
        answers.unpack(programs)
        jobs = []
        for folder in [*answers.projects(args.projects.resolve()), programs]:
            files = answers.sources(folder, 1 if folder == programs else args.every)
            jobs += [(binary, folder, files[i:i + CHUNK], args.count) for i in range(0, len(files), CHUNK)]
        for done in pool.map(solve, jobs):
            *found, last = done.stdout.splitlines() or ['']
            if done.returncode not in (0, 1) or not last.startswith('solved '):
                print(f'orders.py: {done.args[0]} ended with status {done.returncode}: {done.stderr.strip()[-300:]}', file=sys.stderr)
                return 2
            solved += int(last.split()[1])
            wrong += found
    if solved < 2000:
        print(f'orders.py: only {solved} files were solved', file=sys.stderr)
        return 2
    print(*wrong[:20], sep='\n', end='\n' if wrong else '')
    print(f'{solved} files in {args.count} random orders each, {len(wrong) // 2} with a difference')
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.exit(main())
