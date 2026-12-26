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

function matchesValidator(validator, etag) {
  if (validator === null) return false;
  if (validator.trim() === "*") return true;
  if (etag === null) return false;
  // GET and HEAD use weak comparison. Quoted entity tags can contain commas.
  const opaqueTag = etag.replace(/^W\//, "");
  return [...validator.matchAll(/(?:^|,)\s*(?:W\/)?("[^"]*")\s*(?=,|$)/g)]
    .some(([, tag]) => tag === opaqueTag);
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
    if (![200, 304].includes(originResp.status) || originResp.headers.has("Content-Encoding")) {
      return originResp;
    }
    if (!acceptsBrotli(request.headers.get("Accept-Encoding"))) return originResp;

    const brPath = brCandidate(url.pathname);
    if (!brPath) return originResp;

    try {
      const headersForSibling = new Headers();
      const validator = request.headers.get("If-None-Match");
      if (validator !== null) headersForSibling.set("If-None-Match", validator);
      const brResp = await env.ASSETS.fetch(
        new Request(new URL(brPath, url), { method: request.method, headers: headersForSibling }),
      );
      if (brResp.status !== 200 && brResp.status !== 304) {
        await brResp.body?.cancel();
        return originResp;
      }

      const brEtag = brResp.headers.get("ETag");
      const notModified = brResp.status === 304 || matchesValidator(validator, brEtag);
      const headers = new Headers(originResp.headers);
      // The identity asset can match a validator even when the Brotli asset differs.
      // Recover the identity metadata needed to serve a fresh Brotli body in that case.
      if (originResp.status === 304 && !notModified) {
        const metadataRequest = new Request(request, { method: "HEAD" });
        metadataRequest.headers.delete("If-None-Match");
        metadataRequest.headers.delete("If-Modified-Since");
        const metadata = await env.ASSETS.fetch(metadataRequest);
        if (metadata.status !== 200 || metadata.headers.has("Content-Encoding")) {
          await brResp.body?.cancel();
          return originResp;
        }
        for (const [name, value] of metadata.headers) headers.set(name, value);
      }
      headers.set("Content-Encoding", "br");
      addVary(headers, "Accept-Encoding");
      // Tell Cloudflare's edge not to decode and re-encode our q11 br body as zstd.
      addCacheControlDirective(headers, "no-transform");
      headers.delete("Content-Length");

      const brLen = brResp.headers.get("Content-Length");
      if (!notModified && brLen) headers.set("Content-Length", brLen);

      if (brEtag) headers.set("ETag", brEtag);
      else headers.delete("ETag");

      await originResp.body?.cancel();
      if (notModified) await brResp.body?.cancel();

      return new Response(request.method === "HEAD" || notModified ? null : brResp.body, {
        status: notModified ? 304 : 200,
        headers,
        encodeBody: "manual",
      });
    } catch {
      return originResp;
    }
  },
};
