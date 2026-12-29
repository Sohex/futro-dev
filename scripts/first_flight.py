#!/usr/bin/env python3
"""Does a page fit in the server's first flight? Measures it over real HTTP/2.

    first_flight.py https://example.com/ [more URLs]
    first_flight.py --site public https://staging.example.com

Linux with libnghttp2. No root needed. Fails if any page's response is
bigger than --budget (default 14,480 B: ten segments of 1,448 B). Bytes are
counted at the TCP socket, so TLS records, session tickets, HTTP/2 frames and
response headers are all included, as they are for a browser.

It also reports whether the response came in one flight. Bytes that arrive within
one round trip of the first response byte were sent before the server could have
seen an ACK for it. On a nearby server a round trip is short, so "yes" is solid
but "unclear" may only be jitter. For a firm answer, --delay 300 (needs root) uses
tc to delay outgoing packets, ACKs included, on the whole network interface; a
page that then needs a second flight is a failure too.

--site DIR requests every index.html route under DIR from the base URL.
The served body must match the corresponding index.html.br file byte for byte.
--staging-commit also requires a matching X-Staging header on every sample.
The probe retries for --wait seconds to allow the deployment to propagate.

Exit: 0 all good, 1 a page failed, 2 couldn't measure.
"""
import argparse, ctypes, os, re, socket, ssl, struct, subprocess, sys, time
from pathlib import Path
from urllib.parse import urlsplit

def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def frame(kind, flags, stream, body=b""):
    return struct.pack(">I", len(body))[1:] + bytes([kind, flags]) + struct.pack(">I", stream) + body


def text(s):  # HPACK string, no Huffman coding
    s = s.encode()
    if len(s) < 127:
        return bytes([len(s)]) + s
    n, out = len(s) - 127, b"\x7f"
    while n > 127:
        out, n = out + bytes([n % 128 + 128]), n // 128
    return out + bytes([n]) + s


def request(host, path):
    # :method GET and :scheme https are fully indexed; the rest are literals.
    headers = b"\x82\x87\x01" + text(host) + b"\x04" + text(path)
    headers += b"\x00" + text("accept-encoding") + text("br")
    headers += b"\x00" + text("user-agent") + text("Mozilla/5.0 first-flight")
    big = 1 << 24
    return (b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"
            + frame(4, 0, 0, struct.pack(">HIHI", 2, 0, 4, big))  # no push, large window
            + frame(8, 0, 0, struct.pack(">I", big))
            + frame(1, 5, 1, headers))


class HeaderField(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_void_p),
        ("value", ctypes.c_void_p),
        ("name_length", ctypes.c_size_t),
        ("value_length", ctypes.c_size_t),
        ("flags", ctypes.c_uint8),
    ]


def decode_headers(block):
    # Use the system HTTP/2 library for HPACK, including Huffman strings.
    library = ctypes.CDLL("libnghttp2.so.14")
    library.nghttp2_hd_inflate_new.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    library.nghttp2_hd_inflate_del.argtypes = [ctypes.c_void_p]
    library.nghttp2_hd_inflate_del.restype = None
    library.nghttp2_hd_inflate_hd2.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(HeaderField), ctypes.POINTER(ctypes.c_int),
        ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
    ]
    library.nghttp2_hd_inflate_hd2.restype = ctypes.c_ssize_t

    inflater = ctypes.c_void_p()
    if library.nghttp2_hd_inflate_new(ctypes.byref(inflater)) != 0:
        die("could not initialize the HTTP/2 header decoder")
    headers = {}
    buffer = ctypes.create_string_buffer(block)
    offset = 0
    try:
        while True:
            field, flags = HeaderField(), ctypes.c_int()
            consumed = library.nghttp2_hd_inflate_hd2(
                inflater, ctypes.byref(field), ctypes.byref(flags),
                ctypes.byref(buffer, offset), len(block) - offset, 1,
            )
            if consumed < 0 or (consumed == 0 and not flags.value):
                die("could not decode the HTTP/2 response headers")
            offset += consumed
            if flags.value & 2:  # NGHTTP2_HD_INFLATE_EMIT
                name = ctypes.string_at(field.name, field.name_length)
                value = ctypes.string_at(field.value, field.value_length)
                headers.setdefault(name, []).append(value)
            if flags.value & 1:  # NGHTTP2_HD_INFLATE_FINAL
                return headers
    finally:
        library.nghttp2_hd_inflate_del(inflater)


class StagingPropagation(Exception):
    """An edge still serves the idle redirect or the direct static origin."""


def measure(url, addr, insecure=False, *, staging=False):
    u = urlsplit(url)
    ctx = ssl.create_default_context()
    if insecure:
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    ctx.set_alpn_protocols(["h2"])
    inc, out = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = ctx.wrap_bio(inc, out, server_hostname=u.hostname)

    began = time.monotonic()
    sock = socket.create_connection(addr[:2], timeout=30)
    rtt = time.monotonic() - began
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    while True:
        try:
            tls.do_handshake()
            break
        except ssl.SSLWantReadError:
            sock.sendall(out.read())
            data = sock.recv(65536)
            if not data:
                die("connection closed during TLS handshake")
            inc.write(data)
    if tls.selected_alpn_protocol() != "h2":
        die(f"{u.hostname} didn't negotiate HTTP/2")
    path = (u.path or "/") + (f"?{u.query}" if u.query else "")
    tls.write(request(u.netloc, path))
    sock.sendall(out.read())  # Finished and the request leave together

    arrivals, plain, body, done = [], b"", b"", False
    header_block, headers, header_end_stream = b"", None, False
    while not done:
        data = sock.recv(1 << 20)
        if not data:
            die("connection closed before the page was complete")
        arrivals.append((time.monotonic(), len(data)))
        inc.write(data)
        try:
            while chunk := tls.read(1 << 16):
                plain += chunk
        except ssl.SSLWantReadError:
            pass
        while len(plain) >= 9:
            size = int.from_bytes(plain[:3], "big")
            if len(plain) < 9 + size:
                break
            kind, flags, stream = plain[3], plain[4], int.from_bytes(plain[5:9], "big")
            payload, plain = plain[9:9 + size], plain[9 + size:]
            if kind == 7 or (kind == 3 and stream == 1):
                die("server refused the request")
            if stream != 1:
                continue
            if kind in (1, 9) and headers is None:  # HEADERS / CONTINUATION
                if kind == 1:
                    header_end_stream = bool(flags & 1)
                    if flags & 8:  # PADDED
                        padding = payload[0]
                        payload = payload[1:len(payload) - padding]
                    if flags & 32:  # PRIORITY
                        payload = payload[5:]
                header_block += payload
                if flags & 4:  # END_HEADERS
                    headers = decode_headers(header_block)
                    done = header_end_stream
                continue
            if kind == 0:
                pad = payload[0] + 1 if flags & 8 else 0
                body += payload[1:size - pad + 1] if pad else payload
            done = kind in (0, 1) and bool(flags & 1)
    # struct tcp_info: tcpi_rcv_mss is the u32 at offset 20
    mss = struct.unpack_from("I", sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 104), 20)[0]
    sock.close()
    if not headers or headers.get(b":status") != [b"200"]:
        details = {key: (headers or {}).get(key) for key in (b":status", b"cf-ray", b"x-staging")}
        print(f"{url}: {details}", file=sys.stderr)
        if staging and headers and headers.get(b":status") == [b"302"] and not headers.get(b"x-staging"):
            raise StagingPropagation
        return None
    commits = headers.get(b"x-staging", [])
    if staging and any(value.startswith(b"static-") for value in commits):
        raise StagingPropagation
    return arrivals, body, mss, rtt, commits


def netem(delay, addr):
    """Delay everything we send to addr's interface; returns a function that undoes it."""
    sudo = [] if os.geteuid() == 0 else ["sudo"]
    route = subprocess.run(["ip", "-o", "route", "get", addr[0]], capture_output=True, text=True).stdout
    found = re.search(r" dev (\S+)", route)
    if not found:
        die("no route to the server")
    tc = [*sudo, "tc", "qdisc"]
    if subprocess.run([*tc, "replace", "dev", found[1], "root", "netem", "delay", f"{delay}ms"]).returncode:
        die("tc failed (try: sudo modprobe sch_netem)")
    return lambda: subprocess.run([*tc, "del", "dev", found[1], "root"])


def check(url, args, expected=None):
    u = urlsplit(url)
    staging_commit = [args.staging_commit.encode()] if args.staging_commit else None
    deadline = time.monotonic() + args.wait
    while True:
        try:
            addr = socket.getaddrinfo(u.hostname, u.port or 443, type=socket.SOCK_STREAM)[0][4]
            run = measure(url, addr, args.insecure, staging=bool(staging_commit))
            if run is None:
                why = "didn't return 200"
            elif staging_commit is not None and run[4] != staging_commit:
                why = f"expected X-Staging: {args.staging_commit}, received {run[4]!r}"
            elif expected is not None and run[1] != expected:
                why = f"served body ({len(run[1]):,} B) differs from the built file ({len(expected):,} B)"
            else:
                runs = [run]
                for _ in range(args.runs - 1):
                    runs.append(measure(url, addr, args.insecure, staging=bool(staging_commit)))
                break
        except StagingPropagation:
            if time.monotonic() >= deadline:
                print(f"FAIL  {url}: staging route has not propagated")
                return False
            # Discard the entire set and require consecutive fresh samples.
            time.sleep(5)
            continue
        except OSError as error:
            if expected is None or time.monotonic() >= deadline:
                raise
            print(f"Waiting for {url}: {error}", file=sys.stderr)
            time.sleep(5)
            continue
        if (expected is None and staging_commit is None) or time.monotonic() >= deadline:
            print(f"FAIL  {url}\n    {why}")
            return False
        time.sleep(2)
    if None in runs:
        die(f"{url} stopped returning 200 partway through")
    if staging_commit is not None and any(result[4] != staging_commit for result in runs):
        print(f"FAIL  {url}: X-Staging did not match {args.staging_commit} on every sample")
        return False
    if expected is not None and any(result[1] != expected for result in runs):
        print(f"FAIL  {url}: served body changed during measurement")
        return False
    if args.delay and min(r[3] for r in runs) < args.delay / 1000 * .9:
        die("the added delay isn't taking effect")
    # A connect can only overestimate the round trip, so the quickest is the safest.
    window = min(r[3] for r in runs) * .95
    sizes, firsts = [], []
    for arrivals, *_ in runs:
        start = arrivals[0][0]
        sizes.append(sum(n for _, n in arrivals))
        firsts.append(sum(n for t, n in arrivals if t - start < window))
    total, body = max(sizes), len(runs[0][1])
    one = sum(f == t for f, t in zip(firsts, sizes))
    ok = total <= args.budget and (not args.delay or one == args.runs)
    flight = f"yes ({one}/{args.runs} runs)" if one else "NO" if args.delay else "unclear"
    print(f"{'ok  ' if ok else 'FAIL'}  {url}\n"
          f"    body {body:,} B + overhead {total - body:,} B = {total:,} B on the wire, "
          + (f"{args.budget - total:,} B spare" if total <= args.budget else f"{total - args.budget:,} B OVER") + "\n"
          f"    one flight: {flight}   round trip {window / .95 * 1000:.0f} ms   segment size {runs[0][2]:,} B")
    return ok


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("urls", nargs="+", metavar="URL")
    p.add_argument("--budget", type=int, default=14480, metavar="BYTES")
    p.add_argument("--site", type=Path, metavar="DIR", help="check every index.html under DIR")
    p.add_argument("--staging-commit", metavar="SHA", help="require this X-Staging value")
    p.add_argument("--wait", type=float, default=60, metavar="SECONDS")
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--delay", type=int, default=0, metavar="MS", help="add delay with tc (root)")
    p.add_argument("--insecure", action="store_true", help="skip certificate checks")
    args = p.parse_args()
    if any(urlsplit(u).scheme != "https" for u in args.urls):
        die("URLs must be https")
    jobs = [(u, None) for u in args.urls]
    if args.site:
        if len(args.urls) != 1:
            die("--site takes one base URL")
        base = args.urls[0].rstrip("/")
        jobs = []
        for f in sorted(args.site.rglob("index.html")):
            rel = f.parent.relative_to(args.site).as_posix()
            jobs.append((base + ("/" if rel == "." else f"/{rel}/"), f.with_suffix(".html.br").read_bytes()))
        if not jobs:
            die(f"no index.html files under {args.site}")
    undo = None
    if args.delay:
        u = urlsplit(jobs[0][0])
        undo = netem(args.delay, socket.getaddrinfo(u.hostname, u.port or 443)[0][4])
    try:
        results = [check(url, args, expected) for url, expected in jobs]
    finally:
        if undo:
            undo()
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    try:
        main()
    except OSError as e:
        die(e)
