#!/usr/bin/env python3
"""
web2epub - download sequentially numbered chapters from a website and
save them as JSON (and later EPUB).

Many web novel sites number their chapters sequentially, e.g.

    https://example.com/book/chapter-1
    https://example.com/book/chapter-2
    https://example.com/book/chapter-3
    ...

You give this script the URL of one chapter with {n} in place of the
number, plus the range you want (--from / --to):

    python3 download.py --url "https://example.com/book/chapter-{n}" \
                        --from 1 --to 500

The chapters are fetched via the Jina Reader (https://r.jina.ai/<url>),
which turns a page into clean Markdown. That also works for pages that
block plain HTTP clients with a JavaScript challenge.

  * Without an API key Jina allows 20 requests per minute, so the script
    waits ~3 s between chapters.
  * Put a Jina API key into the JINA_API_KEY environment variable to get
    500 requests/minute and a much shorter wait.

Output: JSON files with 250 chapters each (chapters_0001-0250.json,
chapters_0251-0500.json, ...) in the output directory (default: next to
this script).  Abort with Ctrl+C at any time - progress is written after
every chapter and a restart continues where it left off.

Please respect the site's robots.txt / terms of service. Only download
content you are allowed to read; don't republish it.
"""

import argparse
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request

JINA = "https://r.jina.ai/"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

BATCH = 250          # chapters per JSON file
DELAY = 3.2          # seconds between requests (anonymous limit: 20/min)
FAST_DELAY = 0.3     # with JINA_API_KEY
RETRY_WAIT = 90      # pause on HTTP 429
MAX_TRIES = 5

# Boilerplate lines that sometimes survive the extraction
JUNK = re.compile(
    r"^(source:.*|shortcuts:.*|comments?\s*\(\d+\)|"
    r"discuss(ion)?s?|loading comments.*)$", re.I)


def _ssl_context() -> ssl.SSLContext:
    """Some Python builds (e.g. from python.org on macOS) lack CA certs."""
    try:
        import certifi  # optional
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    for path in ("/etc/ssl/cert.pem", "/usr/local/etc/openssl/cert.pem"):
        if os.path.exists(path):
            return ssl.create_default_context(cafile=path)
    return ssl.create_default_context()


SSL_CTX = _ssl_context()


def delay() -> float:
    return FAST_DELAY if os.environ.get("JINA_API_KEY", "").strip() else DELAY


def fetch(url: str) -> str | None:
    """Fetch one page through the Jina Reader, return raw Markdown."""
    headers = {"User-Agent": UA, "Accept": "text/plain"}
    key = os.environ.get("JINA_API_KEY", "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(JINA + url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=90, context=SSL_CTX) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 429:
            print(f"    [429] rate limit, waiting {RETRY_WAIT}s ...", flush=True)
            time.sleep(RETRY_WAIT)
            return None
        if e.code == 401:
            print("    [401] anonymous requests blocked from this IP - "
                  "wait a while or set JINA_API_KEY", flush=True)
            sys.exit(2)
        if e.code in (403, 404):
            return ""
        print(f"    [HTTP {e.code}]", flush=True)
        return None
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"    [network: {e}]", flush=True)
        return None


def is_404(raw: str) -> bool:
    head = raw[:600]
    return "returned error 404" in head or "Page Not Found" in head


def parse(raw: str, n: int) -> dict | None:
    """Split the Jina response into title and text. None = nothing useful."""
    if not raw or "Markdown Content:" not in raw:
        return None
    content = raw.split("Markdown Content:", 1)[1].strip()
    if not content:
        return None

    lines = content.split("\n")
    title = None
    if lines and lines[0].lstrip().startswith("#"):
        title = lines[0].lstrip("# ").strip()
        lines = lines[1:]

    paras = []
    for line in lines:
        line = line.strip()
        if not line or JUNK.match(line):
            continue
        paras.append(line)

    text = "\n\n".join(paras).strip()
    if len(text) < 200:                      # error page instead of chapter
        return None
    head = text[:200].lower()
    if "page not found" in head or head.lstrip().startswith("404"):
        return None

    return {"index": n, "title": title or f"Chapter {n}", "text": text}


def batch_path(out_dir: str, start: int, end: int) -> str:
    return os.path.join(out_dir, f"chapters_{start:04d}-{end:04d}.json")


def load(path: str) -> dict:
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {"chapters": []}


def save(path: str, data: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def download_range(url_tpl: str, out_dir: str, first: int, last: int) -> None:
    path = batch_path(out_dir, first, last)
    data = load(path)
    have = {c["index"] for c in data["chapters"]}
    todo = [n for n in range(first, last + 1) if n not in have]

    if not todo:
        print(f"[{first:04d}-{last:04d}] already complete "
              f"({len(have)} chapters) - skipping")
        return

    print(f"[{first:04d}-{last:04d}] {len(have)} present, {len(todo)} to fetch "
          f"(~{len(todo) * delay() / 60:.0f} min)")

    started = time.time()
    done = 0
    missing = []

    for n in todo:
        url = url_tpl.replace("{n}", str(n))
        raw = None
        for attempt in range(1, MAX_TRIES + 1):
            raw = fetch(url)
            if raw and is_404(raw):
                print(f"  [{n:4d}] does not exist (404) - skipped", flush=True)
                missing.append(n)
                break
            if raw:
                ch = parse(raw, n)
                if ch:
                    data["chapters"].append(ch)
                    save(path, data)
                    done += 1
                    rate = done / max(time.time() - started, 1)
                    eta = (len(todo) - done) / rate / 60 if rate else 0
                    print(f"  [{n:4d}] {len(ch['text']):5d} chars  "
                          f"({done}/{len(todo)}, ~{eta:.0f} min left)", flush=True)
                    break
            print(f"  [{n:4d}] attempt {attempt} failed", flush=True)
            time.sleep(10 * attempt)
        else:
            print(f"  [{n:4d}] giving up - chapter missing", flush=True)
            missing.append(n)
        time.sleep(delay())

    if missing:
        print(f"  missing chapters ({len(missing)}): {missing}", flush=True)

    save(path, data)
    print(f"[{first:04d}-{last:04d}] done: {len(data['chapters'])} chapters")


def main() -> None:
    global DELAY, FAST_DELAY
    ap = argparse.ArgumentParser(
        description="Download sequentially numbered chapters into JSON files.")
    ap.add_argument("--url", required=True,
                    help="URL template; {n} becomes the chapter number, e.g. "
                         "'https://example.com/book/chapter-{n}'")
    ap.add_argument("--from", dest="first", type=int, default=1,
                    help="first chapter number (default 1)")
    ap.add_argument("--to", dest="last", type=int, required=True,
                    help="last chapter number")
    ap.add_argument("--batch", type=int, default=BATCH,
                    help=f"chapters per file (default {BATCH})")
    ap.add_argument("--delay", type=float, default=None,
                    help="seconds between requests (default: %.1f without a "
                         "key, %.1f with JINA_API_KEY)" % (DELAY, FAST_DELAY))
    ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)),
                    help="output directory (default: next to this script)")
    args = ap.parse_args()

    if args.delay is not None:
        DELAY = FAST_DELAY = args.delay

    os.makedirs(args.out, exist_ok=True)
    first = max(1, args.first)
    last = args.last

    # align to batch boundaries so file names are stable
    first = ((first - 1) // args.batch) * args.batch + 1
    last = ((last - 1) // args.batch + 1) * args.batch

    for b_start in range(first, last + 1, args.batch):
        download_range(args.url, args.out, b_start,
                       min(b_start + args.batch - 1, last))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nAborted - progress is saved, just run it again.")
        sys.exit(0)
