#!/usr/bin/env python3
"""Pull real API response bodies out of Playwright trace.zip files.

Every JSON response from a Cloudbeds host is written to <out>/<slug>.<n>.json,
where slug is the URL path with slashes replaced by dots. Identical bodies are
written once. Use the output as the "real" side of fixture-drift.py.

Usage: extract-trace-bodies.py <out_dir> <trace.zip or dir containing them> ...
"""

import hashlib
import json
import os
import sys
import zipfile
from urllib.parse import urlparse

HOST_RE = ("cloudbeds",)


def traces(paths):
    for p in paths:
        if os.path.isdir(p):
            for root, _, files in os.walk(p):
                for f in files:
                    if f == "trace.zip":
                        yield os.path.join(root, f)
        elif p.endswith(".zip"):
            yield p


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    seen = {}
    count = 0
    for tz in traces(sys.argv[2:]):
        with zipfile.ZipFile(tz) as z:
            names = set(z.namelist())
            for n in names:
                if not n.endswith(".network"):
                    continue
                for line in z.read(n).decode("utf-8", "replace").splitlines():
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    snap = e.get("snapshot", {})
                    req, res = snap.get("request", {}), snap.get("response", {})
                    url = req.get("url", "")
                    host = urlparse(url).netloc
                    if not any(h in host for h in HOST_RE):
                        continue
                    sha = res.get("content", {}).get("_sha1")
                    if not sha or f"resources/{sha}" not in names:
                        continue
                    body = z.read(f"resources/{sha}")
                    try:
                        parsed = json.loads(body)
                    except ValueError:
                        continue
                    path = urlparse(url).path.strip("/")
                    slug = path.replace("/", ".")
                    digest = hashlib.sha1(body).hexdigest()[:8]
                    key = (slug, digest)
                    if key in seen:
                        continue
                    seen[key] = True
                    idx = sum(1 for k in seen if k[0] == slug)
                    fn = os.path.join(out, f"{slug}.{idx}.json")
                    with open(fn, "w") as fh:
                        json.dump(
                            {
                                "_source": {
                                    "url": url,
                                    "method": req.get("method"),
                                    "status": res.get("status"),
                                    "trace": os.path.relpath(tz),
                                },
                                "body": parsed,
                            },
                            fh,
                            indent=2,
                        )
                    count += 1
    print(f"wrote {count} distinct bodies to {out}")


if __name__ == "__main__":
    main()
