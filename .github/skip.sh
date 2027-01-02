#!/usr/bin/env bash
# Names what a file does NOT need, so that one which nobody thought of runs everything.
set -eu

all='test build conformance fuzz windows bundle'
skip=$all
[ $# -gt 0 ] || skip=''
for file; do
    case $file in
        LICENSE | NOTICE | README.md | docs/* | AGENTS.md | .omp/* | .github/dependabot.yml | .github/workflows/release.yml | .github/workflows/roblox.yml) needless=$all ;;
        tools/api/* | tools/answers.py | tools/corpora.py | tools/fix_check.py | \
            tools/goals.py | tools/minify_check.py | tools/minify_order_check.py | tools/mistakes.py | tools/moves.py | \
            tools/oracle.py | tools/unknowns.py) needless=$all ;;
        tools/gate/*) needless='test fuzz windows bundle' ;;
        tools/fuzz.py) needless='test conformance windows bundle' ;;
        tools/bundle_check.py) needless='test conformance fuzz windows' ;;
        tools/windows_check.py) needless='test conformance fuzz bundle' ;;
        *) needless='' ;;
    esac
    both=''
    for job in $skip; do
        case " $needless " in *" $job "*) both="$both${both:+ }$job" ;; esac
    done
    skip=$both
done
echo "$skip"
