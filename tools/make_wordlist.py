#!/usr/bin/env python3
"""Build tools/data/wordlist-en.txt.gz, the English word list tools/normalize.py uses to spot OCR errors.

Usage:
    python tools/make_wordlist.py DIR [DIR ...]

Each DIR is a folder of hand-made, proofread English texts as fetch.py writes them (Project Gutenberg,
Standard Ebooks, Wikisource, Text Creation Partnership). Never point it at OCR text: its errors would
become "known words". A word is listed when it appears in at least MIN_BOOKS different books, so
one-off typos and names stay out. The texts are public domain or CC0, and a list of single words
carries no copyright, so the list is CC0 like the rest of the tools' data.
"""

import gzip
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from normalize import fix_chars, read_epub, read_header  # noqa: E402

MIN_BOOKS = 10
OUT = Path(__file__).resolve().parent / "data" / "wordlist-en.txt.gz"
# Common OCR misreadings that also turn up a few times in proofread texts; never "known words".
OCR_ERRORS = set("tbe tlie tbat tliat wbich wliich aud bnt aiid bave tbis tliis bim tben tbey tbem tbere tbou tby wbo wben wbat bis liis hy iu tbings witb witli tbeir".split())
WORD = re.compile(r"[A-Za-z]+")


def texts(d):
    for p in sorted(Path(d).rglob("*")):
        if p.suffix == ".txt" and not p.name.startswith(("MANIFEST", "CATALOG")):
            head, body = read_header(p.read_text(encoding="utf-8", errors="replace"))
            if head.get("language", "en") not in ("en", ""):
                continue
            yield body
        elif p.suffix == ".epub":
            try:
                meta, blocks = read_epub(p)
            except (KeyError, zipfile.BadZipFile, AttributeError):
                continue
            if meta.get("language", "en").startswith("en"):
                yield "\n".join(blocks)


def main():
    seen = Counter()
    books = 0
    for d in sys.argv[1:]:
        for body in texts(d):
            words = {w.lower().replace("’", "'") for w in WORD.findall(fix_chars(body)) if len(w) > 1}
            seen.update(w for w in words if not w.isupper() or len(w) <= 3)
            books += 1
    keep = sorted(w for w, n in seen.items() if n >= MIN_BOOKS and w not in OCR_ERRORS)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT, "wt", encoding="utf-8", compresslevel=9) as f:
        f.write("\n".join(keep) + "\n")
    print(f"{len(keep)} words from {books} books -> {OUT}")


if __name__ == "__main__":
    main()
