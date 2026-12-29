# Repository guidance

`AGENTS.md` links to this file so coding agents share the same repository guidance.

## What this is

Source for https://futro.dev — a Hugo static site (custom in-repo theme, no external theme) plus a resume PDF, deployed to Cloudflare Workers Static Assets via GitHub Actions. Design spec and implementation plan live in `docs/superpowers/`.

## Commands

```bash
./scripts/install-tools.sh          # verify and install Hugo, Dart Sass, Typst, lychee, and htmltest
./scripts/install-tools.sh --update # resolve latest releases, rewrite versions.env, install
./scripts/build.sh                  # Hugo, per-page font inlining, CSP, Typst PDF, and Brotli precompression
./scripts/check.sh                  # CSP tests, htmltest, lychee, and page-weight checks after build.sh
hugo server                         # local dev server (note: /resume.pdf does not exist in dev — typst only runs in build.sh)
```

Run `build.sh` before `check.sh` so the link checkers see the generated `/resume.pdf`. Set `FONT_PYTHON` to a Python virtual environment with the versions in `tools/font/requirements.txt`. The installer verifies new downloads before extraction using release checksum files for Hugo, lychee, and htmltest, and GitHub's release asset SHA-256 digests for Typst and Dart Sass. Hugo invokes the pinned Dart Sass compiler from `PATH`.

## Hard constraints

- **Site build toolchain.** Use the standalone binaries pinned in `versions.env` and the existing Python environment for font inlining and Brotli. The site build excludes npm, the JVM, and CSS frameworks. The separate font-master rebuild uses the container in `tools/font/`.
- **Page weight CI gate:** each page ≤ 13,200 bytes brotli-served (page HTML + all shared CSS/JS/fonts), so every page fits in the initial TCP congestion window (IW10); home page held tighter at 10 KiB. Enforced by `scripts/check-page-weight.sh`.
- **JavaScript:** the dark-mode toggle (`assets/js/theme.js`) runs site-wide. The live ed post also embeds its own runtime and `assets/ed.wasm`. Rebuild that binary from `tools/ed/` with `./scripts/build-ed.sh` when changing the editor. Run `python3 scripts/build-ed-timing.py` before building after changes to the transcript or WASM. The timing script uses Node to replay ed and refreshes `data/ed_timing.json`. Include drafts in the full build with `HUGO_BUILDDRAFTS=true ./scripts/build.sh`.
- **Strict builds:** `refLinksErrorLevel = "ERROR"` + `--panicOnWarning` — broken internal refs or any Hugo warning fails the build.
- Lighthouse 100 across all four mobile categories is the development bar (checked manually, deliberately not CI-gated).
- No snap packages on this machine; for headless visual checks use Playwright's bundled browsers.

## Architecture

- **Resume is single-sourced from `data/resume.yaml`:** the HTML page renders it via `layouts/_default/resume.html`; the PDF is rendered by Typst (`typst/resume.typ`), which reads the same YAML directly via its built-in `yaml()` loader. Edit content in the YAML, never in the templates.
- **Theme is hand-rolled.** Templates live in `layouts/`. Hugo compiles, minifies, and inlines the SCSS from `assets/scss/`. The light and dark themes use CSS custom properties and the toggle in `assets/js/theme.js`.
- **RSS:** the canonical feed is the posts section feed at `/posts/index.xml`; the site-level feed is disabled (`outputs` in `hugo.toml`).
- **Content:** `content/posts/` and `content/projects/` (one `.md` per entry), `content/_index.md` homepage. No taxonomies (`disableKinds`).

## CI / deploy (`.github/workflows/build.yml`)

Pull requests to `main` build GitHub's proposed merge tree with the pinned toolchain and Python dependencies, run `build.sh` and `check.sh`, and upload `public/` as an artifact. Branch protection requires the `build` and `staging` checks and an up-to-date branch. The staging job fails for fork PRs because deployment requires a branch in this repository.

The staging origin keeps `staging.futro.dev` attached so DNS and the certificate persist. The serialized staging job replaces its idle redirect with a static copy of the artifact and deploys a temporary Brotli Worker on the higher-priority `staging.futro.dev/*` route. Staging sends `X-Robots-Tag: noindex` and `X-Staging` with the tested merge commit SHA. `scripts/first_flight.py` uses the runner's libnghttp2 to decode response headers. It checks every generated `index.html` route over HTTP/2, verifies the commit header and exact Brotli body on every sample, and caps the response at 14,480 B including overhead measured at the TCP socket. A second probe sends the Brotli homepage's ETag back as `If-None-Match` and requires a bodyless `304` with that ETag and the expected `X-Staging` value. After deleting the route Worker, CI verifies the decoded static pages against the artifact on the same URLs. The job then restores the idle redirect on the staging origin, including after a failed check.

After successful verification and teardown, CI uploads the verified artifact. On PR merge, the publish job requires a successful artifact for that PR head and the exact merged Git tree. It deploys those bytes directly if the merged commit is still the tip of `main`.

All workflow actions are pinned to full commit SHAs. Dependabot checks GitHub Actions and `tools/font/requirements.txt` weekly, with one grouped version-update PR per ecosystem. Deployments use the pinned Wrangler action and three configs.
- `wrangler.assets.jsonc` — static-only origin on the `futro.dev` Custom Domain. Serve the verified artifact here first so quota fallback uses the same release.
- `wrangler.jsonc` + `cloudflare/precompressed-br.js` — Worker on the `futro.dev/*` route with an `ASSETS` service binding to the static origin. The Worker serves quality-11 `*.br` siblings with `encodeBody: "manual"` when clients accept Brotli and returns a bodyless `304` for a matching validator. Otherwise Cloudflare can apply dynamic compression to the fallback response. `/resume.pdf` and `/favicon.svg` bypass the Worker via scriptless routes. Publish uses `scripts/configure-brotli-route.sh` to set and verify fail open for the daily quota via the undocumented `request_limit_fail_open` field. If verification fails, check the route’s Failure mode in Cloudflare Workers Routes.
- `wrangler.www.jsonc` + `cloudflare/www-redirect.js` — redirect `www.futro.dev` to `https://futro.dev` (301). The idle staging environment in `wrangler.www.jsonc` reuses the script for a temporary redirect (302).

- Set `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` in both GitHub Actions and Dependabot repository secrets so staging can run for both kinds of PRs.
- Response headers (HSTS, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `X-Frame-Options`, `frame-ancestors 'none'`, asset `Cache-Control`) live in `static/_headers` (copied into `public/` by Hugo). The per-page hash-based CSP stays in each HTML file's `<meta>` tag (`scripts/csp-inline.py`).
- Cloudflare zone settings must keep Email Obfuscation, Rocket Loader, Cloudflare Fonts, and JS Web Analytics disabled so injected HTML/JS does not break the hash-based CSP or IW10 budget.
