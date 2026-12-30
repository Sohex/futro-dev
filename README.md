# futro.dev

Source for <https://futro.dev> — a Hugo static site with a hand-rolled theme and a
Typst-rendered resume PDF, deployed to Cloudflare Workers Static Assets via GitHub
Actions. See [`AGENTS.md`](AGENTS.md) for architecture, constraints, and deployment details.

## One-time setup

```bash
./scripts/install-tools.sh   # verify SHA-256 and install pinned tools into ~/.local/bin
```

Put `~/.local/bin` on your `PATH` so Hugo can find the installed Dart Sass compiler.
Use `./scripts/install-tools.sh --update` to resolve current releases and refresh
`versions.env`.

Create a Python virtual environment for font inlining and Brotli precompression.
Use the same requirements file as CI and rerun the pip command when it changes.

```bash
python3 -m venv ~/.cache/futro-font-venv
~/.cache/futro-font-venv/bin/pip install -r tools/font/requirements.txt
export FONT_PYTHON="$HOME/.cache/futro-font-venv/bin/python"   # add to your shell profile
```

## Everyday loop

```bash
hugo server          # live preview at http://localhost:1313  (note: /resume.pdf and og.png cards only exist after build.sh)
./scripts/build.sh   # Hugo, per-page font inlining, CSP, Typst PDF and Open Graph cards, then Brotli precompression
./scripts/check.sh   # run after build.sh (CSP tests, htmltest, lychee, page-weight checks)
```

All content lives in `content/`. Pages are plain Markdown with YAML front matter.
Adding or removing a file is the whole operation — no index to update; list pages
(`/posts/`, `/projects/`) are generated automatically. Posts are sorted newest-first by
`date`; projects are dateless (evergreen). New files are scaffolded from the templates in
`archetypes/` (`posts.md`, `projects.md`).

## Add a post

Scaffold with `hugo new content posts/<slug>.md` — the `archetypes/posts.md` template
fills the title, today's `date`, `draft: true`, and an empty `description`. The filename is
the URL slug (`content/posts/my-thing.md` → `/posts/my-thing/`).

```markdown
---
title: "My post title"
date: 2026-06-08
draft: true
description: "One-line summary — used for the <meta> description, the listing blurb, and Open Graph tags."
---

Body in Markdown. Internal links are root-relative, e.g. [resume](/resume/).
```

- `date` drives ordering on `/posts/`. Hugo calculates the reading-time estimate from the post content.
- `description` is required for the one-line blurb to appear under the title in lists; it
  also feeds `<meta name="description">` and the Open Graph tags used for link previews.
- Preview drafts with `hugo server -D` or run them through the full build with
  `HUGO_BUILDDRAFTS=true ./scripts/build.sh`. Set `draft: false` or delete the line to publish.
- Posts are included in the RSS feed at `/posts/index.xml` automatically.

## Add a project

Scaffold with `hugo new content projects/<slug>.md` — the `archetypes/projects.md`
template fills `title`, `draft: true`, and an empty `description`. Projects have **no
`date`**: they're an evergreen catalog, so neither the listing nor the page shows a date
(revise the entry in place as the thing changes). They're listed on `/projects/` but are
**not** in any RSS feed (the section is HTML-only by design).

## Remove a post or project

Delete the corresponding `content/posts/<slug>.md` or `content/projects/<slug>.md`,
then rebuild. The list page and feed update on the next build.

> Check for inbound links before deleting — `refLinksErrorLevel = "ERROR"` plus
> `--panicOnWarning` means a dangling internal ref will fail the build. Grep the repo
> for the slug first: `grep -rn "<slug>" content/ layouts/`.

## Edit the resume

The resume is single-sourced from [`data/resume.yaml`](data/resume.yaml). The HTML page
(`/resume/`) and the PDF (`/resume.pdf`, rendered by Typst) both read it — **edit the
YAML, never the templates**, so the two can't drift.

## Edit the homepage

`content/_index.md` — title front matter plus the intro Markdown body.

## Ship it

Push a branch to this repository and open a PR against `main`.

```bash
git checkout -b my-change
git add content/posts/my-thing.md          # stage by name, not -A
git commit -m "post: my thing"
git push -u origin my-change
gh pr create --base main --head my-change --title "post: my thing" --body "..."
```

The PR workflow builds GitHub's proposed merge tree and deploys the artifact to
staging. It verifies the HTTP/2 response budget, exact Brotli bodies, and a bodyless
`304` for the homepage's Brotli ETag before uploading the verified artifact. Keep
the branch up to date and wait for both `build` and `staging` before merging with
`gh pr merge <n> --merge --delete-branch`.

After the merge, the publish job deploys the verified artifact for the exact merged
tree without rebuilding, provided the merge is still the tip of `main`. Staging
requires a branch in this repository. Configure `CLOUDFLARE_API_TOKEN` and
`CLOUDFLARE_ACCOUNT_ID` in both GitHub Actions and Dependabot repository secrets.
Dependabot opens weekly grouped version updates for GitHub Actions and the font
Python dependencies, with one open version-update PR per ecosystem.
