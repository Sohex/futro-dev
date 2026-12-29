// Edge-only Worker for idle staging and www.futro.dev -> https://futro.dev (not shipped to browsers).
export default {
  fetch(request) {
    const url = new URL(request.url);
    const status = url.hostname === "staging.futro.dev" ? 302 : 301;
    url.protocol = "https:";
    url.hostname = "futro.dev";
    url.port = "";
    return Response.redirect(url.toString(), status);
  },
};
