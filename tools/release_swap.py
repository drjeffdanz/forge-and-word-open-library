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
import subprocess
import sys
import time
from pathlib import Path

REPO = os.environ.get("GH_REPO", "")


def gh(*args, tries=5):
    for i in range(tries):
        r = subprocess.run(["gh", *args], capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout
        print(f"gh {' '.join(args[:4])}: {r.stderr.strip()[:300]}", flush=True)
        if i < tries - 1:
            time.sleep(10 * 2 ** i)
    sys.exit(f"gh {' '.join(args[:4])} failed {tries} times")


def assets(tag):
    rid = json.loads(gh("api", f"repos/{REPO}/releases/tags/{tag}"))["id"]
    out, page = {}, 1
    while True:
        got = json.loads(gh("api", f"repos/{REPO}/releases/{rid}/assets?per_page=100&page={page}"))
        out.update({a["name"]: a for a in got})
        if len(got) < 100:
            return out
        page += 1


def finish(name, have):
    if name in have:
        gh("api", "-X", "DELETE", f"repos/{REPO}/releases/assets/{have[name]['id']}")
    gh("api", "-X", "PATCH", f"repos/{REPO}/releases/assets/{have[name + '.new']['id']}", "-f", f"name={name}")
    print(f"replaced {name}", flush=True)


def main():
    tag, *rest = sys.argv[1:]
    if rest[0] == "--resume":
        have = assets(tag)
        for new in [n for n in have if n.endswith(".new") and rest[1] + "." in n]:
            name = new[: -len(".new")]
            if name not in have:  # the old file is gone, so the new one was complete and checked
                finish(name, have)
        return
    new = []
    for f in map(Path, rest):
        digest = "sha256:" + hashlib.sha256(f.read_bytes()).hexdigest()
        tmp = f.with_name(f.name + ".new")
        f.rename(tmp)
        gh("release", "upload", tag, str(tmp), "--clobber")
        new.append((f.name, digest))
    have = assets(tag)
    for name, digest in new:
        a = have.get(name + ".new")
        if not a or a["state"] != "uploaded" or a.get("digest") != digest:
            sys.exit(f"{name}: the upload does not match ({a and a.get('digest')}); the old file is untouched")
    for name, _ in new:
        finish(name, have)


if __name__ == "__main__":
    main()
