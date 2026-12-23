// Edge-only Worker for www.futro.dev -> https://futro.dev (not shipped to browsers).
export default {
  fetch(request) {
    const url = new URL(request.url);
    url.protocol = "https:";
    url.hostname = "futro.dev";
    url.port = "";
    return Response.redirect(url.toString(), 301);
  },
};
