#!/usr/bin/env bash
# skip.sh PATH...: prints the jobs of ci.yml that cannot tell anything new about a change to these files.
# It names what a file does NOT need, so that one which nobody thought of runs everything.
set -eu

all='test build conformance fuzz bundle extension'
skip=$all
[ $# -gt 0 ] || skip=''
for file; do
    case $file in
        LICENSE | README.md | AGENTS.md | .omp/* | .github/dependabot.yml | .github/workflows/roblox.yml) needless=$all ;;
        # `check` has the tests of tools/api, and nothing in CI runs the others.
        editors/zed/* | tools/api/* | tools/answers.py | tools/corpora.py | tools/fix_check.py | \
            tools/goals.py | tools/minify_check.py | tools/minify_order_check.py | tools/mistakes.py | tools/moves.py | \
            tools/oracle.py | tools/unknowns.py) needless=$all ;;
        editors/vscode/*) needless='test conformance fuzz bundle' ;;
        tools/gate/*) needless='test fuzz bundle extension' ;;
        tools/fuzz.py) needless='test conformance bundle extension' ;;
        tools/bundle_check.py) needless='test conformance fuzz extension' ;;
        *) needless='' ;;
    esac
    both=''
    for job in $skip; do
        case " $needless " in *" $job "*) both="$both${both:+ }$job" ;; esac
    done
    skip=$both
done
echo "$skip"
