#!/usr/bin/env bash
# Every check that must pass before a change lands. See usage below.
set -u

usage() {
    cat <<'END'
Runs every check that must pass before a change lands: check, lint, all tests, those of the tools, both builds,
tools/gate, tools/depth.py, luve.schema.json, the 20,000 programs of tools/fuzz.py for today, and bundles in luau,
Lune and Lute if they are on the PATH. CI runs this script too, so only what depends on the host can fail there alone.
Prints one line for each, and more only for what fails.

Usage: tools/check.sh [--only STEPS] [--release BINARY] [--quick | --profiled] [--out DIR] [--edit PROJECT]
                      [--against BINARY --projects DIR [--accept CODE]]

  --only STEPS      Only run these of: check lint tests tools dev release schema gate depth fuzz bundle. CI divides the
                    tests into tests-editor, tests-editor-rest, tests-cli and tests-core. schema and what follows it
                    need 'release' as well, or --release
  --release BINARY  Check this release build, and do not make one
  --quick           Make the release build without --lto full, which takes about half as long
  --profiled        Make the release build that is published, with tools/profiled_release.py. 2 to 6% faster, and takes
                    about four times as long to make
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

only='check lint tests tools dev release schema gate depth fuzz bundle' release='' out='' edit='' against='' projects='' accept='' lto='--lto full' profiled=''
while [ $# -gt 0 ]; do
    case $1 in
        -h | --help) usage; exit 0 ;;
        --quick) lto=''; shift; continue ;;
        --profiled) profiled=1; shift; continue ;;
        --only | --release | --out | --edit | --against | --projects | --accept) [ $# -gt 1 ] || stop "$1 needs a value" ;;
        *) stop "unknown argument '$1', see --help" ;;
    esac
    case $1 in
        --only) only=$2 ;;
        --release) [ -x "$2" ] || stop "no program at '$2'"; release=$(cd "$(dirname "$2")" && pwd)/$(basename "$2") ;;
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

wants() { case " $only " in *" $1 "*) ;; *) return 1 ;; esac; }
for name in $only; do
    case $name in
        check | lint | tests | tests-editor | tests-editor-rest | tests-cli | tests-core | tools | dev | release | schema | gate | depth | fuzz | bundle) ;;
        *) stop "no step '$name', see --help" ;;
    esac
done
for name in schema gate depth fuzz bundle; do
    wants "$name" && [ -z "$release" ] && ! wants release && stop "$name needs the step release, or --release"
done
[ -n "$edit$against" ] && [ -z "$release" ] && ! wants release && stop '--edit and --against need the step release, or --release'

# The release is for processors without what Blood expects by default, which is AVX2 on x86-64 and dotprod on
# arm64. v2 is everything since about 2009, and runs 1 to 4% more instructions than the default.
exe=''
case $(uname -sm) in
    'Darwin arm64') backend=arm64 cpu=apple-m1 ;;
    'Linux x86_64') backend=x64 cpu=x86-64-v2 ;;
    # Blood has no direct backend for it.
    'Linux aarch64') backend='' cpu=generic ;;
    MINGW64*x86_64)
        backend='' cpu=x86-64-v2 exe=.exe
        export PYTHONUTF8=1
        python3() { python "$@"; } ;;
    *) stop "no builds for $(uname -sm)" ;;
esac
# Set, it would also change the tests, and what `blood run` makes of tools/gate.
unset BLOOD_DEV_BACKEND

cd "$(dirname "$0")/.." || exit 2
# Blood takes a test for failed if it cannot make a file there when the test ends, and only says 'test process exited
# with status 0 before returning'.
temporary_room() {
    python3 -c 'import os, shutil, sys
free = shutil.disk_usage(sys.argv[1]).free
if free < 3 << 30: sys.exit(f"{sys.argv[1]} has only {free >> 20} MB left")
if not hasattr(os, "statvfs"): sys.exit()
s = os.statvfs(sys.argv[1])
if s.f_files and s.f_favail < 50000: sys.exit(f"{sys.argv[1]} has room for only {s.f_favail} more files")' "${TMPDIR:-/tmp}"
}
room=$(temporary_room 2>&1) || stop "$room, which makes tests fail. Clear it, or set TMPDIR to a directory elsewhere"

logs=$(mktemp -d "${TMPDIR:-/tmp}/luve-check.XXXXXX") || exit 2
builds=${out:-$logs}
build_it=1
if [ -n "$release" ]; then build_it=''; else release=$builds/luve-release$exe; fi
# With job control each job is a process group, so that stopping this stops all that it started.
set -m
trap 'for job in $(jobs -p); do kill -- "-$job" 2>/dev/null; done; rm -rf "$logs"' EXIT
trap 'exit 130' INT TERM

free_gigabytes() {
    if [ -r /proc/meminfo ]; then
        awk '/^(MemFree|MemAvailable)/ { free = $2 } END { print int(free / 1048576) }' /proc/meminfo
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
        printf 'ok    %-18s %4ss  %s\n' "$name" $((SECONDS - began)) "$(tail -n 1 "$log" | cut -c 1-160)"
    else
        touch "$logs/failed"
        printf 'FAIL  %-18s %4ss\n%s\n' "$name" $((SECONDS - began)) "$(tail -n 40 "$log" | cut -c 1-300 | sed 's/^/      /')"
    fi
    [ -z "$out" ] || cp "$log" "$out/"
    return $failed
}

# run_tests NAME PATH...: the slowest test is named because one that only the interpreter can run takes a hundred
# times as long.
run_tests() {
    local status=0 said=$logs/$1.out
    shift
    blood test --all-reaching --slowest 1 "$@" > "$said" 2>&1 || status=1
    sed '/^slowest tests/,$d' "$said" | awk '/^  pass / { held = ""; next } { if (held != "") print held; held = $0 } END { print held }'
    if grep -q 'exited with status 0 before returning' "$said"; then
        temporary_room 2>&1 || echo "a test could not make a file in ${TMPDIR:-/tmp} when it ended: was that full for a moment?"
    fi
    echo "$(grep -o 'passed=.*' "$said" | tail -n 1), slowest $(sed '1,/^slowest tests/d' "$said" | tr -s ' ')"
    return $status
}

# The parts for CI. Two of them are whatever the others leave, so that nothing new is forgotten. A file, unlike a
# directory, also stands for the tests elsewhere that use its helpers, so some run twice.
editor_tests() { printf 'src/editor/%s\n' tests rename navigation search completion file_moves hierarchy; }
other_editor_tests() {
    { find src/editor -mindepth 1 -maxdepth 1 -type d; grep -l '^test "' src/editor/*_tests.blood; } | grep -vxF "$(editor_tests)"
}
cli_tests() { printf 'src/%s\n' cli project; }
core_tests() { find src -mindepth 1 -maxdepth 1 -type d ! -name editor | grep -vxF "$(cli_tests)"; }

only_messages_print() {
    ! grep -rnE 'Stdio\.e?print' src/cli --include='*.blood' --exclude='*_tests.blood' --exclude=messages.blood ||
        { echo 'Print through src/cli/report/messages.blood, as AGENTS.md asks under "Command line output".'; return 1; }
}

run_lint() { blood lint && python3 tools/comments.py && python3 tools/messages.py && only_messages_print; }

run_tools() {
    local tool
    for tool in gate api; do (cd "tools/$tool" && blood test) || return 1; done
    (cd tools && python3 -B -m unittest moves_test)
}

build_dev() {
    BLOOD_DEV_BACKEND=$backend blood build luve.main --dev --no-fallback -o "$builds/luve-dev" || return 1
    # Not for x64, whose builds are scripts that share a few worker processes.
    [ $backend != arm64 ] || python3 tools/depth.py "$builds/luve-dev" || return 1
    local said
    said=$("$builds/luve-dev" --version 2>&1) && echo "$said, $backend backend" && return
    case $said in
        *'worker pool busy'*) echo "built for $backend, and not started because the worker pool of Blood is busy" ;;
        *) echo "the build does not start: $said"; return 1 ;;
    esac
}

build_release() {
    # With the relative relocations of today's linkers it needs glibc 2.36, and does not start on Ubuntu 22.04 or RHEL 9.
    local -x BLOOD_NO_RELR=1 BLOOD_CPU=$cpu
    if [ -n "$profiled" ]; then
        python3 tools/profiled_release.py "$release"
    else
        # shellcheck disable=SC2086
        blood build luve.main --release $lto -o "$release"
    fi && "$release" --version
}

run_schema() {
    "$release" schema | diff luve.schema.json - && echo 'luve.schema.json is up to date' && return
    echo 'luve.schema.json is out of date. Renew it with a new build: path/to/luve schema > luve.schema.json'
    return 1
}

run_gate() {
    (cd tools/gate && blood run -- check "$release") && echo 'parity and names hold'
}

run_depth() { python3 tools/depth.py "$release"; }
run_fuzz() { python3 tools/fuzz.py --count 20000 --seed $(($(date -u +%s) / 86400 * 20000)) "$release"; }

# The random programs differ each day.
run_bundle() {
    local luau lune lute missing='' given=() jobs
    luau=$(command -v luau) || missing=' luau'
    if lune=$(command -v lune); then given+=(--lune "$lune"); else missing+=' lune'; fi
    if lute=$(command -v lute); then given+=(--lute "$lute"); else missing+=' lute'; fi
    if [ -n "$missing" ] && [ -n "${GITHUB_ACTIONS:-}" ]; then echo "not on the PATH:$missing"; return 1; fi
    if [ -z "$luau" ]; then echo 'not run, since luau is not on the PATH'; return; fi
    jobs=$(getconf _NPROCESSORS_ONLN)
    python3 tools/bundle_check.py "$release" "$luau" ${given[@]+"${given[@]}"} --cases --graphs 100 \
        --seed $(($(date -u +%s) / 86400 * 100)) --jobs $((jobs < 12 ? jobs * 2 : 24)) || return 1
    echo "bundles do what their files do${missing:+, not run in:$missing}"
}

run_edits() { python3 tools/oracle.py "$release" "$edit" --seeds 100 --edits 25; }

compare() {
    local project name command status lines count=0 differ=0 old=$logs/old new=$logs/new format='' untimed='s/ in [0-9.]+m?s(,|$)/\1/'
    # One line for each problem makes the count of lines mean something.
    "$against" lint --help | grep -q -- --output-format && format=' --output-format concise'
    for project in "$projects"/*/; do
        [ -d "$project" ] || break
        name=$(basename "$project")
        for command in "analyze$format" "lint$format" 'format --check'; do
            count=$((count + 1))
            # shellcheck disable=SC2086
            (cd "$project" && "$against" $command; echo "exit status $?") 2>&1 | sed -E "$untimed" > "$old"
            # shellcheck disable=SC2086
            (cd "$project" && "$release" $command; echo "exit status $?") 2>&1 | sed -E "$untimed" > "$new"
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

# The check has to build the inference into a program of its own, as the command has no way to change the order.
check_orders() {
    blood build orders.main --release -o "$builds/orders" > "$logs/orders-build.out" 2>&1 || { cat "$logs/orders-build.out"; return 1; }
    python3 tools/orders.py "$builds/orders" "$projects"
}

compare_answers() { python3 tools/answers.py "$against" "$release" "$projects" --show 3 --accept "$accept"; }

use_release() {
    if [ -n "$build_it" ] && ! step release build_release; then
        echo 'skip  what needs the release build'
        return
    fi
    if wants schema; then step schema run_schema & fi
    if wants gate; then step gate run_gate & fi
    if wants depth; then step depth run_depth & fi
    if wants fuzz; then step fuzz run_fuzz & fi
    if wants bundle; then step bundle run_bundle & fi
    [ -z "$edit" ] || step edits run_edits &
    [ -z "$against" ] || step compare compare &
    [ -z "$against" ] || step answers compare_answers &
    [ -z "$against" ] || step orders check_orders &
    wait
}

# GitHub then shows what fails at its line in the source.
[ -z "${GITHUB_ACTIONS:-}" ] || echo '::add-matcher::.github/problems.json'

began=$SECONDS
# One after another without this memory.
if [ "$(free_gigabytes)" -ge 12 ]; then side_by_side=1; else side_by_side=''; fi
start() { if [ -n "$side_by_side" ]; then "$@" & else "$@"; fi; }

# First and alone: in a new checkout it also fetches the packages, which the others then find.
if wants check && ! step check blood check; then
    echo 'skip  everything else, which needs code that compiles'
else
    if wants lint; then start step lint run_lint; fi
    if wants tests; then start step tests run_tests tests src; fi
    # shellcheck disable=SC2046
    if wants tests-editor; then start step tests-editor run_tests tests-editor $(editor_tests); fi
    # shellcheck disable=SC2046
    if wants tests-editor-rest; then start step tests-editor-rest run_tests tests-editor-rest $(other_editor_tests); fi
    # shellcheck disable=SC2046
    if wants tests-cli; then start step tests-cli run_tests tests-cli $(cli_tests); fi
    # shellcheck disable=SC2046
    if wants tests-core; then start step tests-core run_tests tests-core $(core_tests); fi
    if wants tools; then start step tools run_tools; fi
    if wants dev && [ -n "$backend" ]; then start step dev build_dev; fi
    if wants release || [ -z "$build_it" ]; then start use_release; fi
    wait
fi
if [ -e "$logs/failed" ]; then
    echo "FAILED after $((SECONDS - began)) s"
    exit 1
fi
echo "everything passed in $((SECONDS - began)) s"
