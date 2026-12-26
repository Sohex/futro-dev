#!/usr/bin/env python3
"""Refresh the playback delays after editing the ed post or rebuilding ed.wasm."""
import json
import subprocess
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POST = ROOT / "content/posts/ed-is-the-standard-web-framework.md"
OUTPUT = ROOT / "data/ed_timing.json"
WORDS_PER_MINUTE = 500
VISUAL_CHANGE_PAUSE_MS = 1200

# Replay against the same WASM and host code the browser uses.
REPLAY = """
const fs = require('node:fs');
const vm = require('node:vm');
(async () => {
  const mod = await WebAssembly.compile(fs.readFileSync('assets/ed.wasm'));
  const factory = vm.runInThisContext(
    fs.readFileSync('assets/js/ed-engine.js', 'utf8') + '\\nedRunner');
  const run = factory(mod);
  const lines = JSON.parse(fs.readFileSync(0, 'utf8'));
  const writes = {};
  let transcript = '', previous = '';
  for (const [index, line] of lines.entries()) {
    transcript += line + '\\n';
    const { html } = await run(transcript);
    if (html !== previous) writes[index + 1] = previous = html;
  }
  process.stdout.write(JSON.stringify(writes));
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


class OutputText(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.parts = []
        self.feed(html)
        self.close()

    def handle_data(self, text):
        self.parts.append(text)

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "pre", "br", "h2", "h3"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        self.handle_starttag(tag, ())

    def words(self):
        return Counter("".join(self.parts).split())


def main():
    _, script = POST.read_text(encoding="utf-8").split("```ed-script\n", 1)
    script, _ = script.split("\n```", 1)
    lines = script.splitlines()
    if lines[-1] != "q":
        raise ValueError("The ed transcript must end with q")
    result = subprocess.run(
        ["node", "-e", REPLAY], cwd=ROOT, input=json.dumps(lines[:-1]),
        text=True, stdout=subprocess.PIPE, check=True,
    )
    previous = Counter()
    delays = {}
    for line, html in json.loads(result.stdout).items():
        words = OutputText(html).words()
        added = sum((words - previous).values())
        # Rearranging or removing rendered content needs a beat even without new words.
        delays[line] = added * 60_000 // WORDS_PER_MINUTE if added else VISUAL_CHANGE_PAUSE_MS
        previous = words
    OUTPUT.write_text(json.dumps(delays, indent=2) + "\n", encoding="utf-8")
    print(f"{len(delays)} reading pauses at {WORDS_PER_MINUTE} words per minute")


if __name__ == "__main__":
    main()
