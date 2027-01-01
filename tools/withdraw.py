#!/usr/bin/env python3
"""Take books out of a release that is already published, without fetching anything again.

What goes: every item in catalog/withdrawn.txt, plus every text that tools/fetch.py refuses today: for
Internet Archive scans, modern_text() (newer than its catalog date, or made from a CCEL file); for
Project Gutenberg, texts that credit CCEL. Wikisource texts go only when listed.

    # one shard: the raw .tar.gz and, where the release has them, the clean .tar.gz and guide .zip files
    python tools/withdraw.py shard --name archive-org-pd-shard0of32 --in dl --out out --report r.json
    # after every shard: the release-wide catalogs
    python tools/withdraw.py catalogs --tag archive-2026-12 --in dl --out out --reports reports/*.json

Only files that change are written to --out. A withdrawn book is listed in its shard's MANIFEST under
"skipped", with the reason. Guide ZIPs keep every other book at the same byte offset (the withdrawn book's
bytes become zeros), so a reader that still holds an older guide-catalog.json.gz keeps working.
"""

import argparse
import gzip
import io
import json
import shutil
import sys
import tarfile
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import fetch  # noqa: E402
import guide_pack  # noqa: E402
import normalize  # noqa: E402

LIST = Path(__file__).parent.parent / "catalog" / "withdrawn.txt"
MARK = "withdrawn: "
LISTED = "personal upload with no scanning centre or contributing library to vouch for its date"


def listed(source):
    """{file name without extension: reason} for the listed items of one source."""
    lines = (l.split("#")[0].strip() for l in LIST.read_text(encoding="utf-8").splitlines())
    out = {}
    for item in filter(None, lines):
        if "/" not in item and source.startswith("archive-org-pd"):
            out[item] = LISTED
        elif item.startswith(source + "/"):
            out[item.split("/", 1)[1]] = fetch.CCEL_REASON
    return out


def refuse(source, stem, body):
    if source.startswith("archive-org-pd"):
        return fetch.modern_text(body, stem)
    if source.startswith("gutenberg"):
        return fetch.CCEL_REASON if fetch.CCEL_MARK.search(body) else None
    return None  # Wikisource pages often just link to CCEL, so its texts go only when listed


def is_meta(name):
    return Path(name).name.startswith(("MANIFEST", "CATALOG", "SUMMARY"))


def scan_raw(path, source):
    """{identifier: reason} for the books to take out, including any taken out by an earlier run."""
    gone, kept, ids = {}, 0, listed(source)
    with tarfile.open(path, "r|gz") as tar:
        for m in tar:
            if not m.isfile():
                continue
            if Path(m.name).name.startswith("MANIFEST"):
                for s in json.load(tar.extractfile(m))["skipped"]:
                    if s["reason"].startswith(MARK):
                        gone[s["item"]] = s["reason"][len(MARK):]
            elif m.name.endswith(".txt"):
                stem = Path(m.name).stem
                reason = ids.get(stem) or refuse(
                    source, stem, tar.extractfile(m).read().decode("utf-8", "replace"))
                if reason:
                    gone[stem] = reason
                else:
                    kept += 1
    return gone, kept


def edit_meta(name, data, gone):
    base = Path(name).name
    if base.startswith("MANIFEST"):
        d = json.loads(data)
        out = {Path(f["path"]).stem for f in d["files"]} & gone.keys()
        d["files"] = [f for f in d["files"] if Path(f["path"]).stem not in gone]
        d["skipped"] = sorted(d["skipped"] + [{"item": i, "reason": MARK + gone[i]} for i in out],
                              key=lambda s: str(s["item"]))
        return json.dumps(d, indent=2, ensure_ascii=False).encode()
    if base.startswith("CATALOG"):
        return b"".join(l for l in data.splitlines(keepends=True)
                        if l.strip() and json.loads(l)["id"].split("/")[-1] not in gone)
    return data


def filter_tar(src, dst, gone):
    """Copy a .tar.gz without the withdrawn books. Returns (books removed, books kept)."""
    removed = kept = 0
    rows, summary = [], None
    with tarfile.open(src, "r|gz") as a, tarfile.open(str(dst), "w|gz") as b:
        for m in a:
            if not m.isfile():
                b.addfile(m)
                continue
            if not is_meta(m.name) and Path(m.name).stem in gone:
                removed += 1
                continue
            data = a.extractfile(m).read()
            if is_meta(m.name):
                data = edit_meta(m.name, data, gone)
                if Path(m.name).name.startswith("CATALOG"):
                    rows = [json.loads(l) for l in data.splitlines()]
                elif Path(m.name).name.startswith("SUMMARY"):
                    summary = (m, json.loads(data))
                    continue
            else:
                kept += 1
            m.size = len(data)
            b.addfile(m, io.BytesIO(data))
        if summary:  # last, because it is counted from the filtered catalog
            m, s = summary
            s.update(books=len(rows), grades=dict(Counter(r["quality"]["grade"] for r in rows)),
                     ready_for_reading=sum(r["ready_for_reading"] for r in rows),
                     ready_for_narration=sum(r["ready_for_narration"] for r in rows))
            data = json.dumps(s, indent=2).encode()
            m.size = len(data)
            b.addfile(m, io.BytesIO(data))
    return removed, kept


def blank_zip(src, dst, gone):
    """Copy a guide ZIP with the withdrawn books zeroed out and dropped from its directory."""
    before = guide_pack.data_offsets(src)
    shutil.copyfile(src, dst)
    drop = [n for n in before if Path(n).stem in gone]
    with zipfile.ZipFile(dst) as z:
        starts = {n: z.getinfo(n).header_offset for n in drop}
    with open(dst, "r+b") as f:
        for n in drop:
            offset, length = before[n][:2]
            f.seek(starts[n])
            f.write(bytes(offset + length - starts[n]))
    if drop:
        with zipfile.ZipFile(dst, "a") as z:
            z.filelist = [i for i in z.filelist if i.filename not in starts]
            for n in drop:
                del z.NameToInfo[n]
            z._didModify = True  # write the shorter directory on close
    after = guide_pack.data_offsets(dst)
    with zipfile.ZipFile(dst) as z:
        bad = z.testzip()
    if bad or after != {n: v for n, v in before.items() if n not in starts}:
        sys.exit(f"{dst}: the books that stay are damaged or moved ({bad})")
    return len(drop), len(after)


def shard(a):
    src, out = Path(a.in_dir), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    raw = src / f"{a.name}.tar.gz.part00"
    others = [p for p in src.iterdir() if ".tar.gz.part" in p.name and not p.name.endswith(".part00")]
    if others:
        sys.exit(f"split archives are not supported: {others}")
    source = a.name.rsplit("-shard", 1)[0]
    gone, kept = scan_raw(raw, source)
    print(f"{a.name}: {len(gone)} books to withdraw, {kept} stay")
    counts = {}
    for p in sorted(src.iterdir()):
        if p.name.endswith(".zip"):
            n = blank_zip(p, out / p.name, gone)
        else:
            n = filter_tar(p, out / p.name, gone)
            if p == raw and n[1] != kept:
                sys.exit(f"{p}: {n[1]} books left, expected {kept}")
        counts[p.name] = n
        print(f"  {p.name}: {n[0]} removed, {n[1]} kept")
        if not n[0]:
            (out / p.name).unlink()  # nothing to change
    Path(a.report).write_text(json.dumps({"name": a.name, "kept": kept, "files": counts,
                                          "gone": {f"{source}/{i}": r for i, r in gone.items()}}))


def catalogs(a):
    src, out = Path(a.in_dir), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    reports = [json.loads(Path(p).read_text()) for p in a.reports]
    gone = {k: v for r in reports for k, v in r["gone"].items()}
    text = {k: v for k, v in gone.items() if v != LISTED}
    print(f"::notice title=Withdrawn from {a.tag}::{len(gone)} books from {len(reports)} shards "
          f"({len(gone) - len(text)} personal uploads, {len(text)} by their text); "
          f"{sum(r['kept'] for r in reports)} stay in these shards")
    names = sorted(k.split("/")[-1] for k in text)
    for i in range(0, len(names), 60):
        print(f"::notice title=By text {i // 60 + 1}::{' '.join(names[i:i + 60])}")
    if not (src / "clean-catalog.jsonl.gz").exists():
        return
    for name in ("clean-catalog.jsonl.gz", "guide-index.jsonl.gz"):
        with gzip.open(out / f"tmp-{name}", "wt", encoding="utf-8") as f:
            for row in guide_pack.read_jsonl(src / name):
                if row["id"] not in gone:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
    normalize.merge_catalogs([out / "tmp-clean-catalog.jsonl.gz"], out / "clean-catalog.jsonl.gz")
    guide_pack.build_catalog(a.tag, out / "clean-catalog.jsonl.gz", [out / "tmp-guide-index.jsonl.gz"],
                             out / "guide-catalog.json.gz", out / "guide-index.jsonl.gz")
    for p in out.glob("tmp-*"):
        p.unlink()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("shard", "catalogs"):
        p = sub.add_parser(cmd)
        p.add_argument("--in", dest="in_dir", required=True)
        p.add_argument("--out", required=True)
        if cmd == "shard":
            p.add_argument("--name", required=True)
            p.add_argument("--report", required=True)
        else:
            p.add_argument("--tag", required=True)
            p.add_argument("--reports", nargs="+", required=True)
    a = ap.parse_args()
    (shard if a.cmd == "shard" else catalogs)(a)


if __name__ == "__main__":
    main()
