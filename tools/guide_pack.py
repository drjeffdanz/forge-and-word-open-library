#!/usr/bin/env python3
"""Pack the cleaned books so a website can read any single book straight from a release asset.

The clean-<source>-shardXofN.tar.gz assets can only be read from the start, so finding one book
means downloading the whole shard. This tool repacks the books that are ready for reading into
ZIP files (each book compressed on its own) and records where each book's bytes start. A reader
such as the Forge & Word library guide then fetches one book with an HTTP Range request
(GitHub release downloads support them) and inflates it, without downloading anything else.

Usage:
    # one clean shard -> guide-<name>.zip (+ .2.zip ... if it would pass 1.9 GB) and guide-<name>.jsonl
    cat clean-gutenberg-christian-shard0of2.tar.gz.part* | \
        python tools/guide_pack.py pack --name gutenberg-christian-shard0of2 --out pkg

    # every shard's .jsonl + the release's clean-catalog.jsonl.gz -> guide-catalog.json.gz
    # (+ guide-index.jsonl.gz, the merged per-book locations, kept so a one-source rebuild can reuse it)
    python tools/guide_pack.py catalog --tag archive-2026-12 --catalog clean-catalog.jsonl.gz \
        --index [guide-index.jsonl.gz] pkg/*.jsonl --out guide-catalog.json.gz --index-out guide-index.jsonl.gz

Inside a guide ZIP, each entry is <book id>.md: the clean Markdown text without its YAML front
matter (the metadata is in the catalog). Entries are DEFLATE-compressed (method 8, raw deflate).

guide-catalog.json.gz is one JSON object:
    {"tag": release tag, "built": ISO time, "fields": [...], "assets": [asset names],
     "books": [[one value per field], ...]}
fields: id, title, author, year, language, spelling, words, score, narration, source_url,
license, subjects, asset (index into "assets"), offset (first byte of the compressed data),
length (compressed bytes), size (uncompressed bytes), method (8 deflate, 0 stored).
"""

import argparse
import gzip
import json
import re
import struct
import sys
import tarfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

MAX_ZIP_BYTES = 1900 * 1024 * 1024  # under GitHub's 2 GB release asset limit, and no ZIP64 needed
FRONT_RE = re.compile(r"\A---\n(.*?)\n---\n+", re.S)


def split_front(text):
    m = FRONT_RE.match(text)
    if not m:
        return "", text
    return m.group(1), text[m.end():]


def ready_for_reading(front):
    return re.search(r"^ready_for_reading: true\s*$", front, re.M) is not None


def book_id(member_name):
    """clean/<source>/<path>.md -> <source>/<path> (the catalog id)."""
    parts = [p for p in Path(member_name).parts if p != "."]
    if parts and parts[0] == "clean":
        parts = parts[1:]
    if len(parts) < 2 or not parts[-1].endswith(".md"):
        return None
    return "/".join(parts)[: -len(".md")]


def data_offsets(zip_path):
    """Where each entry's compressed bytes start, read from its local file header."""
    out = {}
    with zipfile.ZipFile(zip_path) as z, open(zip_path, "rb") as f:
        for info in z.infolist():
            f.seek(info.header_offset)
            head = f.read(30)
            if head[:4] != b"PK\x03\x04":
                sys.exit(f"{zip_path}: bad local header for {info.filename}")
            name_len, extra_len = struct.unpack("<HH", head[26:30])
            out[info.filename] = (info.header_offset + 30 + name_len + extra_len,
                                  info.compress_size, info.file_size, info.compress_type)
    return out


def pack(stream, name, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    zips, z, size, kept, skipped = [], None, 0, 0, 0

    def open_next():
        n = len(zips) + 1
        path = out_dir / (f"guide-{name}.zip" if n == 1 else f"guide-{name}.{n}.zip")
        zips.append(path)
        return zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6)

    with tarfile.open(fileobj=stream, mode="r|*") as tar:
        for member in tar:
            if not member.isfile():
                continue
            bid = book_id(member.name)
            if not bid or Path(member.name).name.startswith(("CATALOG", "SUMMARY")):
                continue
            text = tar.extractfile(member).read().decode("utf-8")
            front, body = split_front(text)
            if not ready_for_reading(front):
                skipped += 1
                continue
            data = body.encode("utf-8")
            if z is None or size + len(data) // 3 > MAX_ZIP_BYTES:
                if z is not None:
                    z.close()
                z, size = open_next(), 0
            info = zipfile.ZipInfo(bid + ".md", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data, compresslevel=6)
            size += len(data) // 3  # rough; the real size is checked below
            kept += 1
    if z is not None:
        z.close()

    index = out_dir / f"guide-{name}.jsonl"
    with index.open("w", encoding="utf-8") as f:
        for path in zips:
            if path.stat().st_size >= 2 * 1024 ** 3:
                sys.exit(f"{path} is {path.stat().st_size} bytes, over the release asset limit")
            for entry, (offset, length, usize, method) in data_offsets(path).items():
                f.write(json.dumps({"id": entry[: -len(".md")], "asset": path.name, "offset": offset,
                                    "length": length, "size": usize, "method": method}) + "\n")
    print(f"{name}: {kept} books ready for reading packed into {len(zips)} zip(s); {skipped} held back")
    return zips, index


def read_jsonl(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


FIELDS = ["id", "title", "author", "year", "language", "spelling", "words", "score", "narration",
          "source_url", "license", "subjects", "asset", "offset", "length", "size", "method"]


def subjects_text(record):
    s = record.get("subjects") or []
    if isinstance(s, str):
        s = [s]
    return "; ".join(str(x) for x in s)[:300]


def shard_of(asset):
    """guide-<name>.zip / guide-<name>.2.zip -> <name>"""
    return re.sub(r"(\.\d+)?\.zip$", "", asset)[len("guide-"):]


def build_catalog(tag, catalog, indexes, out, index_out=None):
    """A .jsonl.gz among the indexes is the release's earlier merged guide-index.jsonl.gz: its rows
    are kept only for shards that none of the new guide-*.jsonl files rebuilt."""
    new = [row for p in indexes if not str(p).endswith(".gz") for row in read_jsonl(p)]
    rebuilt = {shard_of(row["asset"]) for row in new}
    old = [row for p in indexes if str(p).endswith(".gz") for row in read_jsonl(p)
           if shard_of(row["asset"]) not in rebuilt]
    where = {row["id"]: row for row in old + new}
    if index_out:
        index_out.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(index_out, "wt", encoding="utf-8") as f:
            for row in sorted(where.values(), key=lambda r: r["id"]):
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    assets, asset_ix, books, missing = [], {}, [], 0
    for r in read_jsonl(catalog):
        if not r.get("ready_for_reading"):
            continue
        w = where.get(r["id"])
        if not w:
            missing += 1
            continue
        if w["asset"] not in asset_ix:
            asset_ix[w["asset"]] = len(assets)
            assets.append(w["asset"])
        books.append([r["id"], r.get("title", ""), r.get("author", ""), r.get("year"), r.get("language", ""),
                      r.get("spelling"), r.get("words", 0), r["quality"]["score"], bool(r.get("ready_for_narration")),
                      r.get("source_url", ""), r.get("license", ""), subjects_text(r),
                      asset_ix[w["asset"]], w["offset"], w["length"], w["size"], w["method"]])
    doc = {"tag": tag, "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "fields": FIELDS, "assets": assets, "books": books}
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(f"guide catalog: {len(books):,} books in {len(assets)} assets"
          + (f"; {missing:,} ready books not found in any guide zip" if missing else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack", help="repack one clean shard (tar.gz on stdin or --tar) into guide zip(s)")
    p.add_argument("--name", required=True, help="shard name, e.g. gutenberg-christian-shard0of2")
    p.add_argument("--tar", help="the clean shard's .tar.gz (default: read it from stdin)")
    p.add_argument("--out", default="pkg")
    c = sub.add_parser("catalog", help="merge the shards' indexes with the release catalog")
    c.add_argument("--tag", required=True)
    c.add_argument("--catalog", required=True, help="clean-catalog.jsonl.gz")
    c.add_argument("--index", nargs="+", required=True,
                   help="guide-*.jsonl files, plus optionally the release's earlier guide-index.jsonl.gz")
    c.add_argument("--out", default="guide-catalog.json.gz")
    c.add_argument("--index-out", help="also write the merged index here (guide-index.jsonl.gz)")
    a = ap.parse_args()
    if a.cmd == "pack":
        if a.tar:
            with open(a.tar, "rb") as f:
                pack(f, a.name, Path(a.out))
        else:
            pack(sys.stdin.buffer, a.name, Path(a.out))
    else:
        build_catalog(a.tag, Path(a.catalog), [Path(p) for p in a.index], Path(a.out),
                      Path(a.index_out) if a.index_out else None)


if __name__ == "__main__":
    main()
