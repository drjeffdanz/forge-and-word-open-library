#!/usr/bin/env python3
"""Replace release files without a moment where the only copy could be lost.

    python tools/release_swap.py archive-2026-12 out/*          (needs the gh command and GH_REPO)
    python tools/release_swap.py archive-2026-12 --resume NAME  (finish swaps an earlier run left half done)

Each file is uploaded as <name>.new and its checksum compared; only then is the old file deleted and
the new one renamed.
"""

import hashlib
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

REPO = os.environ.get("GH_REPO", "")


def wait_for_quota(need=150):
    """Sleep until the hourly API allowance (shared by every job of the repository) has room."""
    while True:
        r = subprocess.run(["gh", "api", "rate_limit"], capture_output=True, text=True)
        if r.returncode:
            return
        core = json.loads(r.stdout)["resources"]["core"]
        if core["remaining"] >= need:
            return
        pause = max(core["reset"] - time.time(), 0) + random.randint(5, 90)
        print(f"API allowance at {core['remaining']}; waiting {pause:.0f}s", flush=True)
        time.sleep(pause)


def gh(*args, tries=7):
    for i in range(tries):
        r = subprocess.run(["gh", *args], capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout
        if "DELETE" in args and "HTTP 404" in r.stderr:
            return ""  # already gone: an earlier try worked but its reply was lost
        print(f"gh {' '.join(args[:4])}: {r.stderr.strip()[:300]} {r.stdout[:200]}", flush=True)
        if i < tries - 1:
            time.sleep(10 * 2 ** i)
            wait_for_quota()
    sys.exit(f"gh {' '.join(args[:4])} failed {tries} times")


def release(tag):
    """(release id, {asset name: asset})"""
    r = json.loads(gh("api", f"repos/{REPO}/releases/tags/{tag}"))
    return r["id"], {a["name"]: a for a in r["assets"]}


def upload(rid, name, path, have):
    if name in have:  # left over from an earlier run
        gh("api", "-X", "DELETE", f"repos/{REPO}/releases/assets/{have[name]['id']}")
    for i in range(4):
        r = subprocess.run(["gh", "api", "-X", "POST", "-H", "Content-Type: application/octet-stream", "--input", str(path),
                            f"https://uploads.github.com/repos/{REPO}/releases/{rid}/assets?name={name}"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return json.loads(r.stdout)
        print(f"upload {name}: {r.stderr.strip()[:300]} {r.stdout[:300]}", flush=True)
        time.sleep(30 * 2 ** i)
        wait_for_quota()
        # A broken upload can leave a partial file under this name.
        partial = release_by_id(rid).get(name)
        if partial:
            gh("api", "-X", "DELETE", f"repos/{REPO}/releases/assets/{partial['id']}")
    sys.exit(f"could not upload {name}; the old file is untouched")


def release_by_id(rid):
    return {a["name"]: a for a in json.loads(gh("api", f"repos/{REPO}/releases/{rid}"))["assets"]}


def finish(name, have):
    if name in have:
        gh("api", "-X", "DELETE", f"repos/{REPO}/releases/assets/{have[name]['id']}")
    gh("api", "-X", "PATCH", f"repos/{REPO}/releases/assets/{have[name + '.new']['id']}", "-f", f"name={name}")
    print(f"replaced {name}", flush=True)


def main():
    tag, *rest = sys.argv[1:]
    wait_for_quota()
    if rest[0] == "--wait":
        return
    rid, have = release(tag)
    if rest[0] == "--resume":
        for new in [n for n in have if n.endswith(".new") and rest[1] + "." in n]:
            name = new[: -len(".new")]
            if name not in have:  # the old file is gone, so the new one was complete and checked
                finish(name, have)
        return
    files = list(map(Path, rest))
    for f in files:
        digest = "sha256:" + hashlib.sha256(f.read_bytes()).hexdigest()
        a = upload(rid, f.name + ".new", f, have)
        if a["state"] != "uploaded" or a["size"] != f.stat().st_size or a.get("digest") != digest:
            sys.exit(f"{f.name}: the upload does not match ({a['state']} {a.get('digest')}); the old file is untouched")
        have[f.name + ".new"] = a
    wait_for_quota()
    for f in files:
        finish(f.name, have)


if __name__ == "__main__":
    main()
