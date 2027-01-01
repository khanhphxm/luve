#!/usr/bin/env python3
"""Builds luve.exe on Linux and runs it with Wine, as if it were a luve for Linux.

  tools/windows.py DIR prepare    Downloads Wine and import libraries from Debian into DIR. Needs no root
  tools/windows.py DIR build      Builds DIR/luve.exe
  DIR/luve analyze src            Runs it. The tools in this folder take DIR/luve too

Needs Debian or Ubuntu on x64 with clang, lld and llvm. Inside Wine, drive Z: is the whole disk of Linux. DIR/luve puts
Z: before paths that go in and takes it from those that come out, also in the messages of the language server.

Wine is not Windows: files that are open can be deleted more often, and nothing scans what is written. What
tools/windows_check.py finds on a real one counts.
"""
import glob
import os
import re
import signal
import subprocess
import sys
import threading

PACKAGES = ['wine64', 'libwine', 'libz-mingw-w64', 'mingw-w64-x86-64-dev']
LIBRARIES = ['kernel32', 'synchronization', 'bcrypt', 'ws2_32', 'ucrt', 'advapi32']
TARGET = '--target=x86_64-pc-windows-msvc'
VCRUNTIME = 'memcpy memmove memset memcmp memchr strchr strrchr strstr __C_specific_handler'

# What of Microsoft's msvcrt.lib a Blood program needs.
START = r'''
#pragma section(".tls", read, write)
#pragma section(".tls$ZZZ", read, write)
#pragma section(".CRT$XLA", read)
#pragma section(".CRT$XLZ", read)
#pragma section(".rdata$T", read)
int _fltused = 0x9875;
unsigned long _tls_index = 0;
__declspec(allocate(".tls")) char tls_start = 0;
__declspec(allocate(".tls$ZZZ")) char tls_end = 0;
__declspec(allocate(".CRT$XLA")) void *callbacks_start = 0;
__declspec(allocate(".CRT$XLZ")) void *callbacks_end = 0;
__declspec(allocate(".rdata$T")) const struct { void *start, *end, *index, *callbacks; unsigned long zero, flags; }
_tls_used = {&tls_start, &tls_end, &_tls_index, &callbacks_start + 1, 0, 0};
int main(int, char **, char **);
int _configure_narrow_argv(int);
int _initialize_narrow_environment(void);
int *__p___argc(void);
char ***__p___argv(void);
char ***__p__environ(void);
void exit(int);
void mainCRTStartup(void) {
    _configure_narrow_argv(1);
    _initialize_narrow_environment();
    exit(main(*__p___argc(), *__p___argv(), *__p__environ()));
}
'''

# Wine can't look into a pipe from Linux, which the server needs. So this passes its input on through a pipe of Wine.
PIPE = r'''
typedef void *handle;
struct startup { unsigned size; void *unused[3]; unsigned place[7], flags; short more[2]; void *rest; handle in, out, err; };
struct started { handle process, thread; unsigned ids[2]; };
struct security { unsigned size; void *access; int inherited; };
__declspec(dllimport) handle GetStdHandle(unsigned);
__declspec(dllimport) int CreatePipe(handle *, handle *, struct security *, unsigned);
__declspec(dllimport) int SetHandleInformation(handle, unsigned, unsigned);
__declspec(dllimport) int CreateProcessA(void *, char *, void *, void *, int, unsigned, void *, void *, struct startup *, struct started *);
__declspec(dllimport) int ReadFile(handle, void *, unsigned, unsigned *, void *);
__declspec(dllimport) int WriteFile(handle, const void *, unsigned, unsigned *, void *);
__declspec(dllimport) int CloseHandle(handle);
__declspec(dllimport) unsigned WaitForSingleObject(handle, unsigned);
__declspec(dllimport) int GetExitCodeProcess(handle, unsigned *);
__declspec(dllimport) char *GetCommandLineA(void);
char *strstr(const char *, const char *);
static char text[65536];
int main(void) {
    struct security inherited = {sizeof inherited, 0, 1};
    struct startup how = {sizeof how};
    struct started child;
    handle input = GetStdHandle(-10), to;
    unsigned count, done, code = 1;
    char *command = strstr(GetCommandLineA(), "pipe.exe") + 8;
    while (*command == '"' || *command == ' ') command++;
    CreatePipe(&how.in, &to, &inherited, 1 << 20);
    SetHandleInformation(to, 1, 0);
    how.flags = 256, how.out = GetStdHandle(-11), how.err = GetStdHandle(-12);
    if (!CreateProcessA(0, command, 0, 0, 1, 0, 0, 0, &how, &child)) return 1;
    CloseHandle(how.in);
    while (ReadFile(input, text, sizeof text, &count, 0) && count && WriteFile(to, text, count, &done, 0)) {}
    CloseHandle(to);
    WaitForSingleObject(child.process, -1);
    GetExitCodeProcess(child.process, &code);
    return code;
}
'''

# Touches each page of a large frame in order, as Windows grows the stack by one page at a time.
GROW_STACK = '''
.globl __chkstk
__chkstk:
    pushq %rcx
    pushq %rax
    leaq 24(%rsp), %rcx
1:  cmpq $0x1000, %rax
    jb 2f
    subq $0x1000, %rcx
    testl %eax, (%rcx)
    subq $0x1000, %rax
    jmp 1b
2:  subq %rax, %rcx
    testl %eax, (%rcx)
    popq %rax
    popq %rcx
    retq
'''


def run(*command, **options):
    subprocess.run([str(part) for part in command], check=True, **options)


def prepare(folder):
    debs, wine, mingw, libs = (os.path.join(folder, name) for name in ['debs', 'wine', 'mingw', 'libs'])
    for path in [debs, wine, mingw, libs]:
        os.makedirs(path, exist_ok=True)
    run('apt-get', 'download', *PACKAGES, cwd=debs)
    for package in glob.glob(f'{debs}/*.deb'):
        run('dpkg-deb', '-x', package, mingw if 'mingw' in os.path.basename(package) else wine)
    [zlib] = glob.glob(f'{mingw}/usr/x86_64-w64-mingw32/lib/zlib1.dll')
    run('cp', zlib, f'{wine}/usr/lib/x86_64-linux-gnu/wine/x86_64-windows/')
    for name in LIBRARIES:
        run('cp', f'{mingw}/usr/x86_64-w64-mingw32/lib/lib{name}.a', f'{libs}/{name}.lib')
    for name, text in [('start.c', START), ('pipe.c', PIPE), ('stack.s', GROW_STACK), ('none.c', ''),
                       ('vcruntime.def', 'LIBRARY vcruntime140.dll\nEXPORTS\n' + VCRUNTIME.replace(' ', '\n') + '\n')]:
        with open(f'{libs}/{name}', 'w') as out:
            out.write(text)
    for name in ['start.c', 'pipe.c', 'stack.s', 'none.c']:
        run('clang', TARGET, '-O1', '-c', name, '-o', f'{name[:-2]}.obj', cwd=libs)
    run('llvm-dlltool', '-m', 'i386:x86-64', '-d', 'vcruntime.def', '-l', 'vcruntime.lib', cwd=libs)
    run('llvm-ar', 'rc', 'msvcrt.lib', 'start.obj', 'stack.obj', cwd=libs)
    for name in ['oldnames', 'legacy_stdio_definitions', 'libvcruntime']:
        run('llvm-ar', 'rc', f'{name}.lib', 'none.obj', cwd=libs)
    run('lld-link', '/out:../pipe.exe', '/subsystem:console', '/libpath:.', 'pipe.obj', 'msvcrt.lib', 'ucrt.lib',
        'vcruntime.lib', 'kernel32.lib', cwd=libs)
    with open(f'{folder}/luve', 'w') as out:
        out.write(f'#!/bin/sh\nexec python3 {os.path.abspath(__file__)} {folder} run "$@"\n')
    os.chmod(f'{folder}/luve', 0o755)


def build(folder, flags):
    run('blood', 'build', 'luve.main', '--target', 'x86_64-pc-windows-msvc', *flags, '-o', f'{folder}/luve.exe',
        env={**os.environ, 'LIB': f'{folder}/libs'})


def inward(word):
    return re.sub(r'^(--[a-z-]+=)?/', r'\1Z:/', word)


def copy_text(source, target):
    while text := source.readline():
        target.write(re.sub(rb'\bZ:/', b'/', text))
        target.flush()


def copy_messages(source, target, change):
    while header := source.readline():
        length = 0
        while header.strip():
            name, _, value = header.partition(b':')
            if name.lower() == b'content-length':
                length = int(value)
            header = source.readline()
        body = change(source.read(length))
        target.write(b'Content-Length: %d\r\n\r\n' % len(body) + body)
        target.flush()
    target.close()


def execute(folder, words):
    is_server = words[:1] == ['lsp']
    environment = {**os.environ, 'WINEPREFIX': f'{folder}/prefix', 'WINEDEBUG': os.environ.get('WINEDEBUG', '-all'),
                   'WINESERVER': '/usr/lib/wine/wineserver64', 'WINEDLLOVERRIDES': 'mscoree=;mshtml=;winemenubuilder.exe='}
    # Wine finds its files only under /usr, and as root it trips over its own folder.
    mounted = (f'mount -t overlay overlay -o lowerdir={folder}/wine/usr:/usr /usr && exec unshare -U --map-user={os.getuid()} '
               f'--map-group={os.getgid()} /usr/lib/wine/wine64 "$@"')
    command = ['unshare', '-r', '-m', 'sh', '-c', mounted, 'sh', *[f'{folder}/pipe.exe'] * is_server, f'Z:{folder}/luve.exe',
               *map(inward, words)]
    child = subprocess.Popen(command, env=environment, stdin=subprocess.PIPE if is_server else None,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    signal.signal(signal.SIGTERM, lambda *_: child.kill())
    copies = [threading.Thread(target=copy_text, args=(child.stderr, sys.stderr.buffer))]
    if is_server:
        going_in = lambda body: body.replace(b'file:///', b'file:///z%3A/')
        coming_out = lambda body: re.sub(rb'file:///[zZ](:|%3A)/', b'file:///', body)
        threading.Thread(target=copy_messages, args=(sys.stdin.buffer, child.stdin, going_in), daemon=True).start()
        copies.append(threading.Thread(target=copy_messages, args=(child.stdout, sys.stdout.buffer, coming_out)))
    else:
        copies.append(threading.Thread(target=copy_text, args=(child.stdout, sys.stdout.buffer)))
    for copy in copies:
        copy.start()
    for copy in copies:
        copy.join()
    os._exit(child.wait())


def main():
    if len(sys.argv) < 3 or sys.argv[2] not in ['prepare', 'build', 'run']:
        sys.exit(__doc__)
    folder, action, words = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3:]
    if action == 'prepare':
        prepare(folder)
    elif action == 'build':
        build(folder, words)
    else:
        execute(folder, words)


if __name__ == '__main__':
    main()
