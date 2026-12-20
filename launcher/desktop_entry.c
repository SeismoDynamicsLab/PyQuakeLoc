/* Locate the enclosing package and launch its existing desktop entry script. */
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    char location[PATH_MAX], script[PATH_MAX];
    ssize_t size = readlink("/proc/self/exe", location, sizeof(location) - 1);
    if (size < 0 || size >= (ssize_t) sizeof(location) - 1) {
        fprintf(stderr, "Cannot locate PyQuakeLoc executable: %s\n", strerror(errno));
        return 1;
    }
    location[size] = '\0';
    char *slash = strrchr(location, '/');
    if (!slash) return 1;
    *slash = '\0';
    int length = snprintf(script, sizeof(script), "%s/start_launcher.sh", location);
    if (length < 0 || length >= (int) sizeof(script)) {
        fprintf(stderr, "PyQuakeLoc package path is too long\n");
        return 1;
    }
    char **arguments = calloc((size_t) argc + 3, sizeof(char *));
    if (!arguments) return 1;
    arguments[0] = "bash";
    arguments[1] = script;
    arguments[2] = "--desktop";
    for (int i = 1; i < argc; ++i) arguments[i + 2] = argv[i];
    execv("/bin/bash", arguments);
    fprintf(stderr, "Cannot start PyQuakeLoc: %s\n", strerror(errno));
    free(arguments);
    return 1;
}
