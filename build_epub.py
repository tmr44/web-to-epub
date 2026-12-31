#!/usr/bin/env python3
"""
web2epub - turn the chapters_*.json files from download.py into EPUB files.

Uses only the Python standard library (no pip install needed).

    python3 build_epub.py                          # all chapters_*.json files
    python3 build_epub.py chapters_0001-0250.json  # one specific file
    python3 build_epub.py --split 100              # 2 EPUBs per file, 125 each

Every input file becomes one EPUB with a table of contents (one entry per
chapter).  EPUBs are written to ./epubs/ next to this script if --out is not
given.

You can also build one big EPUB from all files:

    python3 build_epub.py --all --title "My Novel" --author "Some Author"
"""

import argparse
import datetime
import glob
import html as htmllib
import json
import os
import uuid
import zipfile

DEFAULT_TITLE = "Untitled"
DEFAULT_AUTHOR = "Unknown"
LANG = "en"


def esc(s: str) -> str:
    return htmllib.escape(s, quote=False)


def xhtml_page(title: str, body: str) -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{LANG}" lang="{LANG}">
<head>
  <meta charset="utf-8"/>
  <title>{esc(title)}</title>
  <link rel="stylesheet" type="text/css" href="style.css"/>
</head>
<body>
{body}
</body>
</html>
"""


CSS = """body { font-family: Georgia, serif; line-height: 1.5; margin: 0 5%; }
h1 { font-size: 1.3em; margin: 1.2em 0 1em; }
p { margin: 0 0 0.9em; }
"""


def chapter_to_xhtml(ch: dict) -> str:
    paras = "".join(
        f"<p>{esc(p.strip())}</p>\n" for p in ch["text"].split("\n\n") if p.strip()
    )
    return xhtml_page(ch["title"], f"<h1>{esc(ch['title'])}</h1>\n{paras}")


def build_epub(chapters: list[dict], out_path: str, book_title: str,
               author: str = DEFAULT_AUTHOR, volume_label: str = "") -> None:
    chapters = sorted(chapters, key=lambda c: c["index"])
    identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, out_path))

    title = f"{book_title} – {volume_label}" if volume_label else book_title
    file_names = [f"chap_{c['index']:05d}.xhtml" for c in chapters]

    items = "\n".join(
        f'    <item id="c{i}" href="{fn}" media-type="application/xhtml+xml"/>'
        for i, fn in enumerate(file_names)
    )
    spine = "\n".join(f'    <itemref idref="c{i}"/>' for i in range(len(file_names)))
    nav_points = "\n".join(
        f'    <navPoint id="np{i}" playOrder="{i + 1}">'
        f'<navLabel><text>{esc(c["title"])}</text></navLabel>'
        f'<content src="{file_names[i]}"/></navPoint>'
        for i, c in enumerate(chapters)
    )

    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
    <dc:identifier id="bookid">{identifier}</dc:identifier>
    <dc:title>{esc(title)}</dc:title>
    <dc:creator>{esc(author)}</dc:creator>
    <dc:language>{LANG}</dc:language>
  </metadata>
  <manifest>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="css" href="style.css" media-type="text/css"/>
    <item id="titlepage" href="title.xhtml" media-type="application/xhtml+xml"/>
{items}
  </manifest>
  <spine toc="ncx">
    <itemref idref="titlepage"/>
{spine}
  </spine>
</package>
"""

    ncx = f"""<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head>
    <meta name="dtb:uid" content="{identifier}"/>
    <meta name="dtb:depth" content="1"/>
    <meta name="dtb:totalPageCount" content="0"/>
    <meta name="dtb:maxPageNumber" content="0"/>
  </head>
  <docTitle><text>{esc(title)}</text></docTitle>
  <navMap>
{nav_points}
  </navMap>
</ncx>
"""

    container = """<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""

    title_page = xhtml_page(title, f"<h1>{esc(title)}</h1>\n<p>{esc(author)}</p>")

    with zipfile.ZipFile(out_path, "w") as z:
        # mimetype must be the first entry and stored uncompressed
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", container)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/toc.ncx", ncx)
        z.writestr("OEBPS/style.css", CSS)
        z.writestr("OEBPS/title.xhtml", title_page)
        for fn, ch in zip(file_names, chapters):
            z.writestr(f"OEBPS/{fn}", chapter_to_xhtml(ch),
                       compress_type=zipfile.ZIP_DEFLATED)

    print(f"  -> {os.path.basename(out_path)}  ({len(chapters)} chapters, "
          f"{os.path.getsize(out_path) / 1024:.0f} KB)")


def main() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Build EPUBs from chapters_*.json")
    ap.add_argument("files", nargs="*", help="JSON files (default: all chapters_*.json)")
    ap.add_argument("--title", default=DEFAULT_TITLE)
    ap.add_argument("--author", default=DEFAULT_AUTHOR)
    ap.add_argument("--split", type=int, default=0,
                    help="split each file into EPUBs of n chapters (0 = one per file)")
    ap.add_argument("--all", action="store_true",
                    help="merge all input files into a single EPUB")
    ap.add_argument("--out", default=os.path.join(here, "epubs"),
                    help="output directory (default: ./epubs)")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    files = args.files or sorted(glob.glob(os.path.join(here, "chapters_*.json")))
    if not files:
        print("No chapters_*.json found.")
        return

    if args.all:
        chapters = []
        for f in files:
            with open(f, encoding="utf-8") as fh:
                chapters += json.load(fh).get("chapters", [])
        chapters.sort(key=lambda c: c["index"])
        if not chapters:
            print("No chapters in the input files.")
            return
        name = f"{args.title} – chapters {chapters[0]['index']}–{chapters[-1]['index']}.epub"
        build_epub(chapters, os.path.join(args.out, name), args.title, args.author)
        return

    for f in files:
        with open(f, encoding="utf-8") as fh:
            chapters = json.load(fh).get("chapters", [])
        if not chapters:
            print(f"{f}: empty, skipped")
            continue
        chapters.sort(key=lambda c: c["index"])
        base = os.path.splitext(os.path.basename(f))[0]

        if args.split and args.split < len(chapters):
            for i in range(0, len(chapters), args.split):
                part = chapters[i:i + args.split]
                name = f"{base}_{part[0]['index']:04d}-{part[-1]['index']:04d}.epub"
                build_epub(part, os.path.join(args.out, name), args.title, args.author,
                           f"chapters {part[0]['index']}–{part[-1]['index']}")
        else:
            name = f"{base}.epub"
            build_epub(chapters, os.path.join(args.out, name), args.title, args.author,
                       f"chapters {chapters[0]['index']}–{chapters[-1]['index']}")


if __name__ == "__main__":
    main()
