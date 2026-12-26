/* freestanding "kernel" for V6 ed: four in-memory files and a bump heap */
#define IMPORT(n) __attribute__((import_module("env"), import_name(#n)))
#define EXPORT(n) __attribute__((export_name(#n)))

IMPORT(js_reset) void js_reset(void);
IMPORT(js_exit) void js_exit(void);

enum { IN, OUT, TMP, FIL };
static char inbuf[16384], outbuf[65536], tmpbuf[65536], filebuf[32768];
static struct { char *buf; int cap, len, pos; } files[] = {
	{ inbuf, sizeof inbuf }, { outbuf, sizeof outbuf },
	{ tmpbuf, sizeof tmpbuf }, { filebuf, sizeof filebuf },
};
static int written;		/* has the non-temp file been created? */

static _Alignas(8) char heap[32768];
static int brkpos;

extern char tfname[];
int commands();

static void copy(char *d, const char *s, int n) { while (n-- > 0) *d++ = *s++; }

int read(int fd, void *p, int n)
{
	int left = files[fd].len - files[fd].pos;
	if (n > left) n = left > 0 ? left : 0;
	copy(p, files[fd].buf + files[fd].pos, n);
	files[fd].pos += n;
	return n;
}

int write(int fd, const void *p, int n)
{
	int room = files[fd].cap - files[fd].pos;
	if (n > room) n = room > 0 ? room : 0;
	copy(files[fd].buf + files[fd].pos, p, n);
	files[fd].pos += n;
	if (files[fd].pos > files[fd].len) files[fd].len = files[fd].pos;
	return n;
}

/* stdin must look unseekable, or errfunc() skips the rest of the script */
int lseek(int fd, int off, int whence)
{
	return fd < TMP ? -1 : (files[fd].pos = off);
}

/* ed's temp file is told apart by pointer; every other name is one file */
int open(const char *path, int mode)
{
	int fd = path == tfname ? TMP : FIL;
	if (fd == FIL && !written) return -1;
	files[fd].pos = 0;
	return fd;
}

int creat(const char *path, int mode)
{
	int fd = path == tfname ? TMP : FIL;
	if (fd == FIL) written = 1;
	files[fd].len = files[fd].pos = 0;
	return fd;
}

int close(int fd) { return 0; }
int unlink(const char *path) { return 0; }
int getpid(void) { return 1; }
void *signal(int sig, void *handler) { return 0; }

int sbrk(int n)
{
	int old = brkpos;
	if (n > (int)sizeof heap - brkpos) return -1;
	brkpos += n;
	return (int)(heap + old);
}

int brk(void *p) { brkpos = (char *)p - heap; return 0; }

char *strcpy(char *d, const char *s)
{
	char *r = d;
	while ((*d++ = *s++))
		;
	return r;
}

void longjmp(int *b, int v) { js_reset(); __builtin_trap(); }
void exit(int status) { js_exit(); __builtin_trap(); }

EXPORT(ed_commands) void ed_commands(void) { commands(); }
EXPORT(in_ptr) char *in_ptr(void) { return inbuf; }
EXPORT(set_in_len) void set_in_len(int n) { files[IN].len = n; files[IN].pos = 0; }
EXPORT(out_ptr) char *out_ptr(void) { return outbuf; }
EXPORT(out_len) int out_len(void) { return files[OUT].len; }
EXPORT(file_ptr) char *file_ptr(void) { return filebuf; }
EXPORT(file_len) int file_len(void) { return files[FIL].len; }
