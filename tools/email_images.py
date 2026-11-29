#!/usr/bin/env python3
"""Download the content images from a promo email so Claude can read them.

Many bookie emails put the offer (amount, min odds, expiry) in a picture, not in
the text. This pulls the <img> pictures out of the email's HTML and saves them,
skipping tracking pixels, logos and links. Claude then reads the saved files
(it can read text in images directly; no OCR library needed).

Usage:
  email_images.py MESSAGE.json [--out DIR] [--max 6]
  email_images.py MESSAGE.html [--out DIR] [--max 6]

MESSAGE.json is a Gmail get_message result in FULL_CONTENT format (it has an
"htmlBody" field; a get_thread result with "messages" also works). Prints one
saved file path per line. Read-only towards the sender: it never follows links
(<a href>) and never loads tracking pixels.
"""
import argparse, hashlib, html.parser, json, os, re, sys, urllib.parse, urllib.request

SKIP_URL = re.compile(r"/open\b|/open\?|track|pixel|beacon|/click\b|/click\?|spacer|1x1", re.I)
SKIP_NAME = re.compile(r"logo|badge|crest|gamstop|gamcare|gambleaware|gclogo|begambleaware|"
                       r"facebook|twitter|instagram|youtube|tiktok|social|icon|arrow|divider", re.I)
MIN_WIDTH = 200          # images narrower than this (by width attribute) are usually logos/icons
MAX_BYTES = 5_000_000
UA = {"User-Agent": "Mozilla/5.0 (email image reader)"}


class ImgParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.imgs = []

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        a = dict(attrs)
        self.imgs.append((a.get("src") or "", a.get("width") or "", a.get("height") or ""))


def html_from(path):
    raw = open(path, encoding="utf-8", errors="replace").read()
    if path.endswith(".json") or raw.lstrip().startswith("{"):
        d = json.loads(raw)
        msgs = d.get("messages") or [d]
        return "\n".join(m.get("htmlBody") or "" for m in msgs)
    return raw


def num(x):
    try:
        return float(str(x).replace("px", ""))
    except ValueError:
        return None


def candidates(html_text):
    p = ImgParser()
    p.feed(html_text)
    seen, out = set(), []
    for src, w, h in p.imgs:
        if not src.startswith("https://") or src in seen:
            continue
        seen.add(src)
        name = urllib.parse.unquote(urllib.parse.urlparse(src).path.rsplit("/", 1)[-1])
        wn, hn = num(w), num(h)
        if SKIP_URL.search(src) or SKIP_NAME.search(name):
            continue
        if (wn is not None and wn <= 2) or (hn is not None and hn <= 2):
            continue  # tracking pixel
        if wn is not None and wn < MIN_WIDTH:
            continue  # logo / icon
        out.append(src)
    return out


def fetch(url, out_dir):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        ctype = r.headers.get("Content-Type", "")
        if not ctype.startswith("image/"):
            return None
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        return None
    ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}.get(
        ctype.split(";")[0], ".img")
    path = os.path.join(out_dir, hashlib.sha1(url.encode()).hexdigest()[:12] + ext)
    with open(path, "wb") as f:
        f.write(data)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("message")
    ap.add_argument("--out", default=os.path.expanduser("~/.cache/mb-email-images"))
    ap.add_argument("--max", type=int, default=6)
    ap.add_argument("--list", action="store_true", help="only list the image URLs, don't download")
    a = ap.parse_args()
    urls = candidates(html_from(a.message))[: a.max]
    if a.list:
        print("\n".join(urls))
        return
    os.makedirs(a.out, exist_ok=True)
    for u in urls:
        try:
            p = fetch(u, a.out)
            if p:
                print(p)
        except Exception as e:  # keep going; one bad image shouldn't stop the run
            print(f"# skipped {u}: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
