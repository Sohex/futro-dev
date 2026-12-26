// Edge-only Worker that serves precompressed quality-11 *.br siblings from Workers Static
// Assets when the client accepts brotli, falling through to Cloudflare's dynamic edge
// compression (q4) whenever no .br sibling exists or anything fails.
const COMPRESSIBLE_EXTS = [
  ".html",
  ".css",
  ".js",
  ".svg",
  ".xml",
  ".json",
  ".txt",
  ".webmanifest",
];

function brCandidate(pathname) {
  if (pathname.endsWith("/")) return `${pathname}index.html.br`;
  if (COMPRESSIBLE_EXTS.some((ext) => pathname.endsWith(ext))) {
    return `${pathname}.br`;
  }
  return null;
}

function acceptsBrotli(header) {
  if (!header) return false;
  for (const part of header.split(",")) {
    const [rawToken, ...params] = part.trim().toLowerCase().split(";");
    if (rawToken.trim() !== "br") continue;
    const qParam = params.map((p) => p.trim()).find((p) => p.startsWith("q="));
    if (!qParam) return true;
    const q = Number(qParam.slice(2));
    return Number.isFinite(q) && q > 0;
  }
  return false;
}

function addVary(headers, value) {
  const existing = headers.get("Vary");
  if (!existing) {
    headers.set("Vary", value);
    return;
  }
  const tokens = existing.split(",").map((t) => t.trim().toLowerCase());
  if (!tokens.includes(value.toLowerCase())) {
    headers.set("Vary", `${existing}, ${value}`);
  }
}

function addCacheControlDirective(headers, directive) {
  const existing = headers.get("Cache-Control");
  if (!existing) {
    headers.set("Cache-Control", directive);
    return;
  }
  const tokens = existing.split(",").map((t) => t.trim().toLowerCase());
  if (!tokens.includes(directive.toLowerCase())) {
    headers.set("Cache-Control", `${existing}, ${directive}`);
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.hostname === "staging.futro.dev" && env.STAGING !== "true") {
      url.hostname = "futro.dev";
      return Response.redirect(url, 302);
    }

    let originResp = await env.ASSETS.fetch(request);
    if (env.STAGING === "true") {
      originResp = new Response(originResp.body, originResp);
      originResp.headers.set("X-Robots-Tag", "noindex");
      if (env.STAGING_COMMIT) originResp.headers.set("X-Staging", env.STAGING_COMMIT);
    }

    if (request.method !== "GET" && request.method !== "HEAD") return originResp;
    if (originResp.status !== 200 || originResp.headers.has("Content-Encoding")) {
      return originResp;
    }
    if (!acceptsBrotli(request.headers.get("Accept-Encoding"))) return originResp;

    const brPath = brCandidate(url.pathname);
    if (!brPath) return originResp;

    try {
      const brResp = await env.ASSETS.fetch(
        new Request(new URL(brPath, url), { method: request.method }),
      );
      if (brResp.status !== 200) {
        await brResp.body?.cancel();
        return originResp;
      }

      const headers = new Headers(originResp.headers);
      headers.set("Content-Encoding", "br");
      addVary(headers, "Accept-Encoding");
      // Tell Cloudflare's edge not to decode and re-encode our q11 br body as zstd.
      addCacheControlDirective(headers, "no-transform");
      headers.delete("Content-Length");

      const brLen = brResp.headers.get("Content-Length");
      if (brLen) headers.set("Content-Length", brLen);

      const brEtag = brResp.headers.get("ETag");
      if (brEtag) headers.set("ETag", brEtag);
      else headers.delete("ETag");

      await originResp.body?.cancel();

      return new Response(request.method === "HEAD" ? null : brResp.body, {
        status: originResp.status,
        statusText: originResp.statusText,
        headers,
        encodeBody: "manual",
      });
    } catch {
      return originResp;
    }
  },
};
