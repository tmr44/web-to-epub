# web-to-epub

Turn a web novel (or any site whose chapters are numbered sequentially) into
EPUB files — with no dependencies beyond the Python standard library.

```
https://example.com/book/chapter-1
https://example.com/book/chapter-2
https://example.com/book/chapter-3
...
                              ↓  download.py
        chapters_0001-0250.json, chapters_0251-0500.json, ...
                              ↓  build_epub.py
        chapters_0001-0250.epub, chapters_0251-0500.epub, ...
```

## How it works

`download.py` takes a URL template in which `{n}` marks the chapter number:

```bash
python3 download.py --url "https://example.com/book/chapter-{n}" --from 1 --to 500
```

It fetches each chapter through the **Jina Reader** (`https://r.jina.ai/<url>`),
which returns a page as clean Markdown — that also works for pages that block
plain HTTP clients with a JavaScript challenge (Cloudflare etc.). The title
(the first heading) and the body text are extracted, boilerplate is dropped,
and the result is written to JSON, 250 chapters per file:

```json
{
  "chapters": [
    { "index": 1, "title": "Chapter 1: The Beginning", "text": "Paragraph one.\n\nParagraph two." }
  ]
}
```

Then build the EPUBs:

```bash
python3 build_epub.py                        # one EPUB per JSON file
python3 build_epub.py --title "My Novel" --author "Some Author"
python3 build_epub.py --all --title "My Novel"   # everything in one EPUB
```

Output goes to `./epubs/` (override with `--out`).  Each EPUB has a table of
contents with one entry per chapter.

## Requirements

* Python 3.9+ — **no `pip install` needed**, both scripts use only the standard
  library.

## Usage details

| Option | Meaning |
|---|---|
| `--url URL` | URL template, `{n}` is replaced by the chapter number |
| `--from N` / `--to N` | chapter range (default first: 1) |
| `--batch N` | chapters per JSON file (default 250) |
| `--delay SEC` | seconds between requests |
| `--out DIR` | output directory |

Interrupt at any time with Ctrl+C: progress is saved after every chapter and
a restart simply continues with the chapters still missing.  Chapters that
don't exist (HTTP 404 / “Page Not Found”) are skipped and reported at the end.

### Jina Reader and rate limits

* Without an API key: **20 requests per minute** — the script waits ~3 s per
  chapter by default.  After a few hundred anonymous requests Jina may answer
  with HTTP 401 (“anonymous queries blocked”); wait a while or use a key.
* With an API key: 500 requests/minute, and the script automatically switches
  to a 0.3 s delay.

```bash
export JINA_API_KEY="jina_..."
python3 download.py --url "…chapter-{n}" --from 1 --to 250
```

Get a free key at <https://jina.ai> (Reader has a free tier with a few million
tokens).

### If the text doesn't come out right

The extraction is generic: it takes the Markdown body after the
`Markdown Content:` marker and keeps the first `#` heading as the title.  For
unusual page layouts you may need to adjust `parse()` in `download.py` (skip
extra header/footer lines, pick a different heading, etc.).  If a chapter
comes back empty or too short, it is treated as failed and retried a few
times instead of being saved.

## Disclaimer

This tool is meant for **personal, private use** — reading a story offline on
your own device.  Only download content you are legally allowed to read, and
respect the website's robots.txt and terms of service.  Don't redistribute
what you download.  Be polite: don't hammer a site with requests
(keep a sensible delay, one connection at a time).
