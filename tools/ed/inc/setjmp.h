typedef int jmp_buf[1];
#define setjmp(b) 0
void longjmp(jmp_buf b, int v);
