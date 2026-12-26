# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Source for https://futro.dev — a Hugo static site (custom in-repo theme, no external theme) plus a resume PDF, deployed to Cloudflare Workers Static Assets via GitHub Actions. Design spec and implementation plan live in `docs/superpowers/`.

## Commands

```bash
./scripts/install-tools.sh          # install pinned toolchain (hugo, typst, lychee, htmltest) from versions.env into ~/.local/bin
./scripts/install-tools.sh --update # resolve latest releases, rewrite versions.env, install
./scripts/build.sh                  # full build: hugo --minify --panicOnWarning, then typst renders public/resume.pdf
./scripts/check.sh                  # all verification gates (run AFTER build.sh): htmltest, lychee, page-weight
hugo server                         # local dev server (note: /resume.pdf does not exist in dev — typst only runs in build.sh)
```

Verification = `build.sh` then `check.sh`. Build order matters: typst writes the PDF into `public/` after Hugo, and the link checkers run after that so the `/resume.pdf` link is covered.

## Hard constraints

- **Toolchain ethos: pinned single binaries only.** No npm, no JVM, no CSS frameworks anywhere in the build path. Versions are pinned in `versions.env`. Do not introduce package-manager dependencies.
- **Page weight CI gate:** each page ≤ 13,200 bytes brotli-served (page HTML + all shared CSS/JS/fonts), so every page fits in the initial TCP congestion window (IW10); home page held tighter at 10 KiB. Enforced by `scripts/check-page-weight.sh`.
- **JavaScript:** the dark-mode toggle (`assets/js/theme.js`) runs site-wide. The live ed post also embeds its own runtime and `assets/ed.wasm`. Rebuild that binary from `tools/ed/` with `./scripts/build-ed.sh` when changing the editor. Run `python3 scripts/build-ed-timing.py` before building after changes to the transcript or WASM. The timing script uses Node to replay ed and refreshes `data/ed_timing.json`. Preview the draft through all build steps with `HUGO_BUILDDRAFTS=true ./scripts/build.sh`.
- **Strict builds:** `refLinksErrorLevel = "ERROR"` + `--panicOnWarning` — broken internal refs or any Hugo warning fails the build.
- Lighthouse 100 across all four mobile categories is the development bar (checked manually, deliberately not CI-gated).
- No snap packages on this machine; for headless visual checks use Playwright's bundled browsers.

## Architecture

- **Resume is single-sourced from `data/resume.yaml`:** the HTML page renders it via `layouts/_default/resume.html`; the PDF is rendered by Typst (`typst/resume.typ`), which reads the same YAML directly via its built-in `yaml()` loader. Edit content in the YAML, never in the templates.
- **Theme is hand-rolled:** `layouts/` (templates + `_partials/`), `assets/scss/main.scss` (hand-written SCSS via Hugo's pipeline, fingerprinted), `assets/js/theme.js`. Typography-first, near-monochrome + one accent, light/dark via CSS custom properties.
- **RSS:** the canonical feed is the posts section feed at `/posts/index.xml`; the site-level feed is disabled (`outputs` in `hugo.toml`).
- **Content:** `content/posts/` and `content/projects/` (one `.md` per entry), `content/_index.md` homepage. No taxonomies (`disableKinds`).

## CI / deploy (`.github/workflows/build.yml`)

Pull requests to `main` build GitHub's proposed merge tree with the pinned toolchain (`versions.env`), set up the `fonttools`/`brotli` venv (`FONT_PYTHON`), run `build.sh` and `check.sh`, and upload `public/` as an artifact. Branch protection requires the `build` and `staging` checks and an up-to-date branch. The staging job needs a PR branch in this repository to access deployment secrets.

The root Worker keeps `staging.futro.dev` attached so DNS and the certificate persist. The serialized staging job deploys the artifact to a temporary Worker on the higher-priority `staging.futro.dev/*` route. Staging sends `X-Robots-Tag: noindex` and `X-Staging` with the tested merge commit SHA. `scripts/first_flight.py` uses the runner's libnghttp2 to decode response headers. It checks every generated `index.html` route over HTTP/2, verifies the commit header and exact Brotli body on every sample, and caps the response at 14,480 B including overhead measured at the TCP socket. The job attempts teardown after a staging deploy attempt. Deleting that Worker returns page requests to the root Worker, which redirects them to `futro.dev`.

After successful verification and teardown, CI uploads the verified artifact. On PR merge, the publish job requires a successful artifact for that PR head and the exact merged Git tree. It downloads the artifact and deploys it to production without rebuilding or staging again.

Deployments use `cloudflare/wrangler-action@v4` and two configs:
- `wrangler.jsonc` + `cloudflare/precompressed-br.js` — Workers Static Assets for `futro.dev` (`workers_dev: false`, `not_found_handling: "404-page"`). Serves quality-11 `*.br` siblings with `encodeBody: "manual"` when clients accept `br` and fails through to Cloudflare's dynamic edge q4 otherwise. `/resume.pdf` and `/favicon.svg` bypass the Worker via `run_worker_first`.
- `wrangler.www.jsonc` + `cloudflare/www-redirect.js` — tiny edge-only redirect Worker for `www.futro.dev` → `https://futro.dev` (301, preserves path/query; no client JS).

- Required GitHub repository secrets: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`.
- Response headers (HSTS, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `X-Frame-Options`, `frame-ancestors 'none'`, asset `Cache-Control`) live in `static/_headers` (copied into `public/` by Hugo). The per-page hash-based CSP stays in each HTML file's `<meta>` tag (`scripts/csp-inline.py`).
- Cloudflare zone settings must keep Email Obfuscation, Rocket Loader, Cloudflare Fonts, and JS Web Analytics disabled so injected HTML/JS does not break the hash-based CSP or IW10 budget.
