#!/usr/bin/env python3
"""Compare mock-server fixtures with real API bodies captured from staging.

For each fixture the mock serves, find the real bodies for the same endpoint and
report:
  - key paths present in the real response but missing from the fixture
  - key paths present in the fixture but never seen in any real response
  - scalar type mismatches on shared paths
  - value-domain mismatches for status-like fields (e.g. fixture says
    "declined", staging says "failed")

Real bodies come from extract-trace-bodies.py (files named <path.slug>.<n>.json
with a {"_source":..., "body":...} wrapper) or from plain JSON files whose name
starts with the endpoint slug. Endpoint slugs match the mock's route table.

Usage: fixture-drift.py <fixtures_dir> <real_dir> [--out report.md]
"""

import glob
import json
import os
import re
import sys

# fixture glob (relative to fixtures dir) -> endpoint path slug(s) as produced by
# extract-trace-bodies.py (URL path with '/' -> '.').
ROUTES = {
    "settings.*.json": ["payment.PaymentElement.v2.settings"],
    "gateway.*.json": ["payments-configuration.v1.0.property"],
    "tokenex-auth-key.json": ["payments-configuration.v1.0.tokenex.authentication_key"],
    "hash.json": ["payments.payment-methods.v1.0.hash"],
    "mapping.json": ["mapping.v1.0.mfd.property"],
    "pbl/labels.json": ["payment.PayByLink.labels"],
    "pbl/terms.json": ["payment.PayByLink.terms"],
    "pbl/load.*.json": ["payment.PayByLink.loadGuestPage"],
    "pbl/pay.*.json": ["payment.PayByLink.v3.pay", "payment.PayByLink.v2.pay", "payment.PayByLink.pay"],
    "pbl/status.*.json": ["payment.PayByLink.checkPaymentStatus"],
}

STATUS_KEY = re.compile(r"(^|\.)(status|state|type|mode|processor)$")


def paths(obj, prefix=""):
    """Yield (path, type) for every scalar; arrays are flattened as [] (schema union)."""
    if isinstance(obj, dict):
        if not obj:
            yield prefix, "object{}"
        for k, v in obj.items():
            yield from paths(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(obj, list):
        if not obj:
            yield prefix + "[]", "array[]"
        for v in obj:
            yield from paths(v, prefix + "[]")
    else:
        yield prefix, type(obj).__name__ if obj is not None else "null"


def schema(obj):
    out = {}
    for p, t in paths(obj):
        out.setdefault(p, set()).add(t)
    return out


def status_values(obj):
    out = {}
    for p, t in paths(obj):
        pass
    def walk(o, prefix=""):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{prefix}.{k}" if prefix else k)
        elif isinstance(o, list):
            for v in o:
                walk(v, prefix + "[]")
        elif isinstance(o, str) and STATUS_KEY.search(prefix):
            out.setdefault(prefix, set()).add(o)
    walk(obj)
    return out


def load_real(real_dir, slugs):
    bodies = []
    for slug in slugs:
        for f in sorted(glob.glob(os.path.join(real_dir, f"{slug}.*.json")) + glob.glob(os.path.join(real_dir, f"{slug}.json"))):
            with open(f) as fh:
                d = json.load(fh)
            body = d.get("body", d) if isinstance(d, dict) and "_source" in d else d
            bodies.append((os.path.basename(f), body))
    return bodies


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    fx_dir, real_dir = sys.argv[1], sys.argv[2]
    out_path = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None

    md = ["# Fixture drift: mock fixtures vs real staging responses", ""]
    md.append(f"Fixtures: `{fx_dir}`. Real bodies: `{real_dir}`.")
    md.append("")
    md.append("Key paths use `a.b[].c` notation. 'Missing in fixture' means staging returns it and the mock never does; 'not in staging' means the fixture invents it.")
    md.append("")

    totals = {"fixtures": 0, "compared": 0, "missing": 0, "invented": 0, "types": 0, "values": 0}
    for pattern, slugs in ROUTES.items():
        real = load_real(real_dir, slugs)
        fixtures = sorted(glob.glob(os.path.join(fx_dir, pattern)))
        md.append(f"## `{pattern}` -> {', '.join(slugs)}")
        md.append("")
        if not real:
            md.append(f"No real body captured for this endpoint ({len(fixtures)} fixture(s) not checked).")
            md.append("")
            totals["fixtures"] += len(fixtures)
            continue
        md.append(f"Real bodies: {', '.join(n for n, _ in real)}")
        md.append("")
        real_schema = {}
        real_status = {}
        for _, b in real:
            for p, ts in schema(b).items():
                real_schema.setdefault(p, set()).update(ts)
            for p, vs in status_values(b).items():
                real_status.setdefault(p, set()).update(vs)
        for fx in fixtures:
            totals["fixtures"] += 1
            totals["compared"] += 1
            with open(fx) as fh:
                body = json.load(fh)
            fs = schema(body)
            missing = sorted(p for p in real_schema if p not in fs and not p.startswith("_source"))
            invented = sorted(p for p in fs if p not in real_schema)
            types = sorted(
                f"{p}: fixture {'/'.join(sorted(fs[p]))} vs real {'/'.join(sorted(real_schema[p]))}"
                for p in fs
                if p in real_schema and not (fs[p] & real_schema[p]) and "null" not in fs[p] | real_schema[p]
            )
            fst = status_values(body)
            values = sorted(
                f"{p}: fixture {sorted(fst[p])} vs staging {sorted(real_status[p])}"
                for p in fst
                if p in real_status and not (fst[p] & real_status[p])
            )
            totals["missing"] += len(missing)
            totals["invented"] += len(invented)
            totals["types"] += len(types)
            totals["values"] += len(values)
            rel = os.path.relpath(fx, fx_dir)
            flag = "OK" if not (missing or invented or types or values) else "DRIFT"
            md.append(f"### `{rel}` - {flag}")
            md.append("")
            if missing:
                md.append(f"- Missing in fixture ({len(missing)}): " + ", ".join(f"`{p}`" for p in missing[:25]) + (" ..." if len(missing) > 25 else ""))
            if invented:
                md.append(f"- Not in staging ({len(invented)}): " + ", ".join(f"`{p}`" for p in invented[:25]) + (" ..." if len(invented) > 25 else ""))
            if types:
                md.append(f"- Type mismatch ({len(types)}): " + "; ".join(f"`{t}`" for t in types[:10]))
            if values:
                md.append(f"- Value domain ({len(values)}): " + "; ".join(f"`{v}`" for v in values))
            if flag == "OK":
                md.append("- Shape matches every captured staging body.")
            md.append("")

    md.insert(4, f"Fixtures: {totals['fixtures']}, compared against a real body: {totals['compared']}. Paths missing in fixtures: {totals['missing']}; invented: {totals['invented']}; type mismatches: {totals['types']}; status-value mismatches: {totals['values']}.")
    md.insert(5, "")
    text = "\n".join(md)
    if out_path:
        with open(out_path, "w") as fh:
            fh.write(text)
    print(text)


if __name__ == "__main__":
    main()
