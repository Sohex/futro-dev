"""Exercise the card build against isolated Hugo output and the real Typst template."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CardBuild(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for path in ("typst/og.typ", "static/favicon.svg"):
            (self.root / path).parent.mkdir()
            shutil.copyfile(ROOT / path, self.root / path)
        shutil.copytree(ROOT / "tools/font/masters", self.root / "tools/font/masters")
        self.page = self.root / "public/posts/example/index.html"
        self.page.parent.mkdir(parents=True)

    def build(self, markup):
        self.page.write_text(markup, encoding="utf-8")
        return subprocess.run(
            [sys.executable, ROOT / "scripts/build-og.py"],
            cwd=self.root, capture_output=True, text=True,
        )

    def test_alias(self):
        result = self.build('<meta http-equiv=refresh content="0; url=/posts/new/">')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.page.with_name("og.png").exists())

    def test_missing_image(self):
        result = self.build('<meta property="og:site_name" content="Example">')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("public/posts/example/index.html: missing or empty og:image", result.stderr)

    def test_word_width(self):
        markup = """
            <meta property="og:site_name" content="Example">
            <meta property="og:url" content="https://example.org/posts/example/">
            <meta property="og:image" content="https://example.org/posts/example/og.png">
            <meta property="og:image:width" content="1200">
            <meta property="og:image:height" content="630">
            <meta property="og:image:alt" content="A {} title">
        """
        result = self.build(markup.format("telecommunications_infrastructure"))
        self.assertEqual(result.returncode, 0, result.stderr)
        # Even at the minimum font size this word is wider than the card.
        result = self.build(markup.format("x" * 60))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Card title too long", result.stderr)


if __name__ == "__main__":
    unittest.main()
