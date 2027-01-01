// Tells macOS when the language server has work that somebody waits for. A program that mostly waits is otherwise run on
// a slow core at a low clock, where the same request takes three to five times as long, and no quality of service, real-time
// policy or task role changes that. A work interval that is past its deadline does.
#include <dlfcn.h>
#include <mach/mach_time.h>
#include <os/workgroup.h>
#include <pthread.h>
#include <stdatomic.h>

enum { DEADLINE_NS = 1000000 };

typedef os_workgroup_interval_t create_interval(const char *name, uint32_t clock, void *attributes);

static _Atomic(os_workgroup_interval_t) made;
static os_workgroup_interval_t joined;
static uint64_t deadline;
static int asked, refused, running;

// The framework takes milliseconds to load, which the first answer must not wait for.
static void *load(void *unused) {
    void *audio = dlopen("/System/Library/Frameworks/AudioToolbox.framework/AudioToolbox", RTLD_LAZY | RTLD_LOCAL);
    create_interval *create = audio ? (create_interval *)dlsym(audio, "AudioWorkIntervalCreate") : 0;
    if (create) atomic_store(&made, create("luve", OS_CLOCK_MACH_ABSOLUTE_TIME, 0));
    return unused;
}

static void join(void) {
    static os_workgroup_join_token_s token;
    os_workgroup_interval_t interval = atomic_load(&made);
    if (!interval) return;
    mach_timebase_info_data_t base;
    refused = mach_timebase_info(&base) != 0 || os_workgroup_join(interval, &token) != 0;
    if (refused) return;
    deadline = (uint64_t)DEADLINE_NS * base.denom / base.numer;
    joined = interval;
}

// Both are for the thread that answers, and do nothing where the system does not offer this.
void luve_turn_begin(void) {
    pthread_t loader;
    if (!asked) {
        asked = 1;
        if (pthread_create(&loader, 0, load, 0) == 0) pthread_detach(loader);
    }
    if (!joined && !refused) join();
    if (!joined || running) return;
    uint64_t now = mach_absolute_time();
    running = os_workgroup_interval_start(joined, now, now + deadline, 0) == 0;
}

void luve_turn_end(void) {
    if (running && os_workgroup_interval_finish(joined, 0) != 0) refused = 1, joined = 0;
    running = 0;
}
