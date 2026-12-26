function edRunner(mod) {
  const DONE = Symbol(), RESET = Symbol();

  // A fresh ed for every call: replaying the whole transcript is cheap.
  return async function runEd(transcript) {
    const { exports: x } = await WebAssembly.instantiate(mod, { env: {
      js_reset() { throw RESET; }, js_exit() { throw DONE; },
    } });
    const bytes = new TextEncoder().encode(transcript);
    if (bytes.length > 16384) throw new Error('Buffer full, reload the page to continue experiencing the glory of ed.');
    new Uint8Array(x.memory.buffer).set(bytes, x.in_ptr());
    x.set_in_len(bytes.length);
    const sp = x.__stack_pointer.value;
    let done = false;
    x.ed_init();
    for (;;) {
      try { x.ed_commands(); break; }
      catch (e) {
        if (e === DONE) { done = true; break; }
        if (e !== RESET) throw e;
        x.__stack_pointer.value = sp;   // longjmp: unwind the C stack
      }
    }
    const text = (p, n) => new TextDecoder().decode(new Uint8Array(x.memory.buffer, p, n));
    return { out: text(x.out_ptr(), x.out_len()), html: text(x.file_ptr(), x.file_len()), done,
      full: x.out_len() === 65536 };   // sizeof outbuf in shim.c
  };
}
