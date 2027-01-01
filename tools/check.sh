#!/usr/bin/env bash
# Every check that must pass before a change lands. See usage below.
set -u

usage() {
    cat <<'END'
Runs every check that must pass before a change lands: check, lint, all tests, both builds, tools/gate,
tools/depth.py and 10,000 programs of tools/fuzz.py. Prints one line for each, and more only for what fails.

Usage: tools/check.sh [--out DIR] [--edit PROJECT] [--against BINARY --projects DIR [--accept CODE]]

  --out DIR         Keep the builds 'luve-dev' and 'luve-release', and the output of each step, in DIR
  --edit PROJECT    Also edit this project with tools/oracle.py, and compare what the language server answers
                    with a new one and with analyze. About a minute if it has some hundred files
  --against BINARY  Also compare with this earlier release build what analyze, lint and format --check print, and with
                    tools/answers.py every type that the editor shows in a sample of the files
  --projects DIR    The projects for that, which are the directories in DIR
  --accept CODE     Take the changes of types with this code as wanted. 'answers' prints the code when it fails, and
                    tools/answers.py --help tells how to judge them

Exits with 1 if anything fails, and a difference from BINARY counts. The steps run side by side if 12 GB of
memory are free, and else one after another.
END
}

stop() { echo "check.sh: $1" >&2; exit 2; }

out='' edit='' against='' projects='' accept=''
while [ $# -gt 0 ]; do
    case $1 in
        -h | --help) usage; exit 0 ;;
        --out | --edit | --against | --projects | --accept) [ $# -gt 1 ] || stop "$1 needs a value" ;;
        *) stop "unknown argument '$1', see --help" ;;
    esac
    case $1 in
        --out) mkdir -p "$2" && out=$(cd "$2" && pwd) || exit 2 ;;
        --edit) [ -d "$2" ] || stop "no directory at '$2'"; edit=$(cd "$2" && pwd) ;;
        --against) [ -x "$2" ] || stop "no program at '$2'"; against=$(cd "$(dirname "$2")" && pwd)/$(basename "$2") ;;
        --accept) accept=$2 ;;
        --projects) [ -d "$2" ] || stop "no directory at '$2'"; projects=$(cd "$2" && pwd) ;;
    esac
    shift 2
done
[ -n "$against" ] && [ -z "$projects" ] && stop '--against needs --projects'
[ -z "$against" ] && [ -n "$projects$accept" ] && stop '--projects and --accept need --against'
# Builds of the experimental x64 backend are scripts that run in a pool of 8 workers for all programs of the
# user. When it is full they print "worker pool busy" and exit, so nothing here runs one more than once.
[ -n "$against" ] && [ "$(head -c 2 "$against")" = '#!' ] && stop "'$against' is a development build, which cannot run often enough"

case $(uname -m) in
    arm64 | aarch64) backend=arm64 ;;
    x86_64 | amd64) backend=x64 ;;
    *) stop "no development backend for $(uname -m)" ;;
esac
# Set, it would also change the tests, and what `blood run` makes of tools/gate.
unset BLOOD_DEV_BACKEND

cd "$(dirname "$0")/.." || exit 2
logs=$(mktemp -d "${TMPDIR:-/tmp}/luve-check.XXXXXX") || exit 2
builds=${out:-$logs}
# With job control each job is a process group, so that stopping this stops all that it started.
set -m
trap 'for job in $(jobs -p); do kill -- "-$job" 2>/dev/null; done; rm -rf "$logs"' EXIT
trap 'exit 130' INT TERM

free_gigabytes() {
    if [ -r /proc/meminfo ]; then
        awk '/^MemAvailable/ { print int($2 / 1048576) }' /proc/meminfo
    else
        vm_stat | awk '/page size of/ { size = $8 } /^Pages (free|inactive|speculative|purgeable)/ { pages += $NF }
            END { print int(pages * size / 1073741824) }'
    fi
}

# step NAME COMMAND...: runs the command, whose last line is its result.
step() {
    local name=$1 began=$SECONDS log=$logs/$1.log failed=0
    shift
    "$@" > "$log" 2>&1 || failed=1
    if [ $failed = 0 ]; then
        printf 'ok    %-8s %4ss  %s\n' "$name" $((SECONDS - began)) "$(tail -n 1 "$log" | cut -c 1-160)"
    else
        touch "$logs/failed"
        printf 'FAIL  %-8s %4ss\n%s\n' "$name" $((SECONDS - began)) "$(tail -n 40 "$log" | cut -c 1-300 | sed 's/^/      /')"
    fi
    [ -z "$out" ] || cp "$log" "$out/"
    return $failed
}

# The slowest test is named because one that only the interpreter can run takes a hundred times as long.
run_tests() {
    local status=0
    blood test --all-reaching --slowest 1 src > "$logs/tests.out" 2>&1 || status=1
    sed '/^slowest tests/,$d' "$logs/tests.out"
    echo "$(grep -o 'passed=.*' "$logs/tests.out" | tail -n 1), slowest $(sed '1,/^slowest tests/d' "$logs/tests.out" | tr -s ' ')"
    return $status
}

build_dev() {
    BLOOD_DEV_BACKEND=$backend blood build luve.main --dev -o "$builds/luve-dev" || return 1
    local said
    said=$("$builds/luve-dev" --version 2>&1) && echo "$said, $backend backend" && return
    case $said in
        *'worker pool busy'*) echo "built for $backend, and not started because the worker pool of Blood is busy" ;;
        *) echo "the build does not start: $said"; return 1 ;;
    esac
}

build_release() {
    blood build luve.main --release --lto full -o "$builds/luve-release" && "$builds/luve-release" --version
}

run_gate() {
    (cd tools/gate && blood run -- check "$builds/luve-release") && echo 'parity and names hold'
}

run_depth() { python3 tools/depth.py "$builds/luve-release"; }

# A wrong report that only CI found was in one program of 2,000. Ten of ten runs of 10,000 had at least three.
run_fuzz() { python3 tools/fuzz.py --count 10000 "$builds/luve-release"; }

run_edits() { python3 tools/oracle.py "$builds/luve-release" "$edit" --seeds 100 --edits 25; }

compare() {
    local project name command status lines count=0 differ=0 old=$logs/old new=$logs/new format=''
    # One line for each problem makes the count of lines mean something.
    "$against" lint --help | grep -q -- --output-format && format=' --output-format concise'
    for project in "$projects"/*/; do
        [ -d "$project" ] || break
        name=$(basename "$project")
        for command in "analyze$format" "lint$format" 'format --check'; do
            count=$((count + 1))
            # shellcheck disable=SC2086
            (cd "$project" && "$against" $command; echo "exit status $?") > "$old" 2>&1
            # shellcheck disable=SC2086
            (cd "$project" && "$builds/luve-release" $command; echo "exit status $?") > "$new" 2>&1
            status=$(tail -n 1 "$new")
            lines=$(diff "$old" "$new" | grep -c '^[<>]')
            [ "${status##* }" -le 2 ] && [ "$lines" = 0 ] && continue
            differ=$((differ + 1))
            echo "$name, $command: $lines lines differ, $status"
            diff "$old" "$new" | grep '^<' | head -n 2
            diff "$old" "$new" | grep '^>' | head -n 2
        done
    done
    echo "$differ of $count outputs differ or are of a crash"
    [ $count -gt 0 ] && [ $differ = 0 ]
}

compare_answers() { python3 tools/answers.py "$against" "$builds/luve-release" "$projects" --show 3 --accept "$accept"; }

use_release() {
    if ! step release build_release; then
        echo 'skip  gate, fuzz, depth, edits, compare and answers, which need the release build'
        return
    fi
    step gate run_gate &
    step fuzz run_fuzz &
    step depth run_depth &
    [ -z "$edit" ] || step edits run_edits &
    [ -z "$against" ] || step compare compare &
    [ -z "$against" ] || step answers compare_answers &
    wait
}

began=$SECONDS
# First and alone: in a new checkout it also fetches the packages, which the others then find.
if ! step check blood check; then
    echo 'skip  everything else, which needs code that compiles'
elif [ "$(free_gigabytes)" -ge 12 ]; then
    step lint blood lint &
    step tests run_tests &
    step dev build_dev &
    use_release &
    wait
else
    step lint blood lint
    step tests run_tests
    step dev build_dev
    use_release
fi
if [ -e "$logs/failed" ]; then
    echo "FAILED after $((SECONDS - began)) s"
    exit 1
fi
echo "everything passed in $((SECONDS - began)) s"
