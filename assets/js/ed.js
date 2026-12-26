(async () => {
  const src = document.querySelector('.ed-src');
  const stage = document.querySelector('.ed-stage');
  const doc = stage.querySelector('.ed-doc');
  const term = stage.querySelector('.ed-term');
  const input = stage.querySelector('.ed-in');
  const skip = stage.querySelector('.ed-skip');
  if (!src) return;
  const mod = await WebAssembly.compile(
    Uint8Array.from(atob(document.getElementById('ed-wasm').textContent), c => c.charCodeAt(0)));
  const runEd = edRunner(mod);

  // Follow new output until the reader scrolls back; resume when they return to the end.
  let following = true, lastPos = 0;
  const docScrolls = () => getComputedStyle(doc).overflowY === 'auto';
  function trackReader() {
    const inDoc = docScrolls();
    const pos = inDoc ? doc.scrollTop : window.scrollY;
    const below = inDoc
      ? doc.scrollHeight - doc.clientHeight - pos
      : doc.getBoundingClientRect().bottom - window.innerHeight;
    if (below < 8) following = true;
    else if (pos < lastPos) following = false;
    lastPos = pos;
  }
  doc.addEventListener('scroll', trackReader, { passive: true });
  window.addEventListener('scroll', trackReader, { passive: true });

  let shown = 0, written = '';
  function show(r, followDocument = false) {
    const fresh = r.out.slice(shown);
    shown = r.out.length;
    term.append(fresh);
    if (r.html !== written) {
      doc.innerHTML = written = r.html;
      if (followDocument && following) {
        if (docScrolls()) {
          doc.scrollTop = doc.scrollHeight;
        } else {
          const belowViewport = doc.getBoundingClientRect().bottom - window.innerHeight;
          if (belowViewport > 0) window.scrollBy(0, belowViewport);
        }
      }
    }
    term.scrollTop = term.scrollHeight;
    return fresh;
  }

  const script = src.textContent.trimEnd().replace(/(?:^|\n)q$/, '');
  const complete = script + '\n';
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const final = await runEd(complete);
  src.hidden = true;
  stage.hidden = false;

  let transcript = '';
  let skipping = false;
  if (reducedMotion) {
    show(final);
  } else {
    let finishPause;
    const sleep = ms => {
      if (skipping) return;
      return new Promise(resolve => {
        const timer = setTimeout(() => {
          finishPause = undefined;
          resolve();
        }, ms);
        finishPause = () => {
          clearTimeout(timer);
          finishPause = undefined;
          resolve();
        };
      });
    };
    skip.addEventListener('click', () => {
      skipping = true;
      following = true;
      finishPause?.();
    }, { once: true });
    skip.hidden = false;
    let typing = false;
    const delays = JSON.parse(stage.dataset.delays);
    for (const [index, line] of script.split('\n').entries()) {
      const body = typing && line !== '.';
      if (!body) await sleep(300);
      for (let i = 0, step = body ? 8 : 1; i < line.length; i += step) {
        if (skipping) {
          term.append(line.slice(i));
          break;
        }
        term.append(line.slice(i, i + step));
        term.scrollTop = term.scrollHeight;
        await sleep(body ? 22 : 50 + Math.random() * 40);
      }
      term.append('\n');
      transcript += line + '\n';
      const fresh = show(await runEd(transcript), true);
      const readingDelay = delays[index + 1];
      if (readingDelay) await sleep(readingDelay);
      else if (fresh) await sleep(fresh.includes('?') ? 1400 : 500);
      typing = typing ? line !== '.' : /^[.$0-9,+; -]*[aic]$/.test(
        line.replace(/^\/(?:\\.|[^/\\])*\//, ''));
    }
  }

  transcript = complete;
  const focusPrompt = skipping || document.activeElement === skip;
  skip.hidden = true;
  input.hidden = false;
  if (focusPrompt) input.focus({ preventScroll: true });
  term.scrollTop = term.scrollHeight;
  if (!reducedMotion && following && !docScrolls()) {
    window.scrollTo(0, document.documentElement.scrollHeight);
  }
  let busy = false;
  input.addEventListener('keydown', async e => {
    if (e.key !== 'Enter' || busy) return;
    busy = true;
    const line = input.value + '\n';
    try {
      const r = await runEd(transcript + line);
      transcript += line;
      input.value = '';
      term.append(line);
      input.disabled = r.done || r.full;
      show(r);
      if (r.full) {
        term.append('\nBuffer full, reload the page to continue experiencing the glory of ed.\n');
        term.scrollTop = term.scrollHeight;
      }
    } catch (err) {
      term.append(err.message + '\n');
    }
    busy = false;
  });
})().catch(error => {
  document.querySelector('.ed-stage').hidden = true;
  const src = document.querySelector('.ed-src');
  if (src) src.hidden = false;
  console.error('ed playback failed', error);
});
