#define SIGHUP 1
#define SIGINT 2
#define SIGQUIT 3
#define SIG_DFL ((void *)0)
#define SIG_IGN ((void *)1)
void *signal(int sig, void *handler);
