#!/usr/bin/env python3
"""Search, list, check and extend the workspace glossary (docs/GLOSSARY.md).

The glossary is one `## Definitions` section of `### <Term>` entries sorted
case-insensitively and an `## Acronyms` table. The file does not exist until
the first `add`, which creates it. This script is the only thing that should
edit the Definitions and Acronyms sections, so the layout stays parseable.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
GLOSSARY_PATH = Path(os.environ.get("AIW_GLOSSARY") or REPO_ROOT / "docs" / "GLOSSARY.md")

DEFINITIONS = "## Definitions"
ACRONYMS = "## Acronyms"
ACRONYM_TABLE_HEADER = "| Acronym | Meaning |\n|---|---|"
WIP_BODY = "[WIP — no definition yet.]"
NEW_PREAMBLE = "# Glossary\n\nDomain terms, product names and acronyms for this workspace."


@dataclass
class Entry:
    heading: str
    body: str

    @property
    def anchor(self) -> str:
        return anchor_for(self.heading)

    @property
    def aliases(self) -> set[str]:
        # "Service Level Agreement (SLA)" -> {"service level agreement (sla)", "service level agreement", "sla"}; "A / B" -> {"a", "b"}
        names = {self.heading}
        stripped = re.sub(r"\s*\((.*?)\)", "", self.heading)
        names.add(stripped)
        names.update(m for m in re.findall(r"\((.*?)\)", self.heading))
        parts: set[str] = set()
        for n in names:
            parts.update(p for p in re.split(r"\s*(?:/|,)\s*", n) if p)
        return {normalize(p) for p in names | parts}

    def markdown(self) -> str:
        return f"### {self.heading}\n\n{self.body.strip()}\n"


@dataclass
class Acronym:
    key: str
    meaning: str

    def row(self) -> str:
        return f"| {self.key} | {self.meaning} |"


@dataclass
class Glossary:
    preamble: str
    entries: list[Entry]
    acronyms: list[Acronym]
    tail: str = ""
    extra_sections: list[str] = field(default_factory=list)

    def find(self, term: str) -> Entry | None:
        want = normalize(term)
        return next((e for e in self.entries if want in e.aliases), None)

    def render(self) -> str:
        entries = sorted(self.entries, key=lambda e: sort_key(e.heading))
        acronyms = sorted(self.acronyms, key=lambda a: a.key.lower())
        body = "\n".join(e.markdown() for e in entries)
        table = "\n".join([ACRONYM_TABLE_HEADER, *(a.row() for a in acronyms)])
        out = f"{self.preamble.rstrip()}\n\n{DEFINITIONS}\n\n{body}\n{ACRONYMS}\n\n{table}\n"
        if self.tail.strip():
            out += f"\n{self.tail.strip()}\n"
        return out


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def sort_key(heading: str) -> str:
    return re.sub(r"^the ", "", heading.lower())


def anchor_for(heading: str) -> str:
    a = re.sub(r"[^a-z0-9 -]", "", heading.lower())
    return re.sub(r" ", "-", a.strip())


def parse(text: str) -> Glossary:
    if DEFINITIONS not in text or ACRONYMS not in text:
        raise SystemExit(f"{GLOSSARY_PATH}: expected '{DEFINITIONS}' and '{ACRONYMS}' sections")
    preamble, rest = text.split(f"\n{DEFINITIONS}\n", 1)
    defs, rest = rest.split(f"\n{ACRONYMS}\n", 1)
    acr_text, _, tail = rest.partition("\n## ")
    tail = f"## {tail}" if tail else ""

    entries: list[Entry] = []
    for block in re.split(r"^### ", defs.strip() + "\n", flags=re.M)[1:]:
        heading, _, body = block.partition("\n")
        entries.append(Entry(heading.strip(), body.strip()))

    acronyms = [
        Acronym(k.strip(), v.strip())
        for k, v in re.findall(r"^\| (.+?) \| (.+?) \|$", acr_text, flags=re.M)
        if k.strip() not in ("Acronym", "---")
    ]
    return Glossary(preamble.strip(), entries, acronyms, tail)


def load(create: bool = False) -> Glossary:
    if not GLOSSARY_PATH.exists():
        if create:
            return Glossary(NEW_PREAMBLE, [], [])
        print(f"no glossary yet ({display_path()}); add the first term with /aiw:glossary-add", file=sys.stderr)
        raise SystemExit(1)
    return parse(GLOSSARY_PATH.read_text())


def save(g: Glossary) -> None:
    GLOSSARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    GLOSSARY_PATH.write_text(g.render())


# ---------------------------------------------------------------- commands

def cmd_search(args: argparse.Namespace) -> int:
    g = load()
    query = normalize(" ".join(args.term))
    word = re.compile(rf"(?<![a-z0-9]){re.escape(query)}(?![a-z0-9])")
    scored: list[tuple[int, Entry]] = []
    for e in g.entries:
        if query in e.aliases:
            score = 3
        elif word.search(normalize(e.heading)):
            score = 2
        elif not args.exact and word.search(normalize(e.body)):
            score = 1
        else:
            continue
        scored.append((score, e))
    acr = [a for a in g.acronyms if query == a.key.lower() or word.search(a.meaning.lower())]

    if args.json:
        print(json.dumps({
            "query": query,
            "entries": [{"heading": e.heading, "anchor": e.anchor, "score": s, "body": e.body}
                        for s, e in sorted(scored, key=lambda t: (-t[0], sort_key(t[1].heading)))],
            "acronyms": [{"acronym": a.key, "meaning": a.meaning} for a in acr],
        }, indent=2, ensure_ascii=False))
        return 0 if scored or acr else 1

    if not scored and not acr:
        print(f"No glossary entry matches '{query}'. Add one with /aiw:glossary-add.")
        return 1
    exact = [e for s, e in scored if s >= 2]
    shown = exact or [e for _, e in scored][: args.limit]
    for e in shown:
        print(e.markdown())
    mentions = [e.heading for s, e in scored if s == 1 and e not in shown]
    if mentions:
        print(f"Also mentioned in: {', '.join(mentions[:15])}" + (" …" if len(mentions) > 15 else ""))
    acr_only = [a for a in acr if not any(a.key.lower() in e.aliases for e in shown)]
    if acr_only:
        print("Acronyms:")
        for a in acr_only:
            print(f"  {a.key}: {a.meaning}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    g = load()
    for e in g.entries:
        print(e.heading)
    if args.acronyms:
        print()
        for a in g.acronyms:
            print(f"{a.key}\t{a.meaning}")
    return 0


def read_body(args: argparse.Namespace) -> str:
    if args.body:
        return args.body.strip()
    if args.body_file:
        return Path(args.body_file).read_text().strip()
    if not sys.stdin.isatty():
        return sys.stdin.read().strip()
    raise SystemExit("provide the definition with --body, --body-file, or on stdin")


def cmd_add(args: argparse.Namespace) -> int:
    g = load(create=True)
    heading = args.term.strip()
    body = WIP_BODY if args.wip else read_body(args)
    if re.search(r"^#{1,6} ", body, flags=re.M):
        raise SystemExit("definition body must not contain markdown headings")

    existing = g.find(heading)
    if existing and not args.replace:
        print(f"'{existing.heading}' already exists (pass --replace to overwrite):\n")
        print(existing.markdown())
        return 2
    if existing:
        g.entries.remove(existing)
    entry = Entry(heading, body)
    g.entries.append(entry)

    for spec in args.acronym or []:
        key, _, label = spec.partition("=")
        label = label or re.sub(r"\s*\(.*?\)", "", heading).strip()
        g.acronyms = [a for a in g.acronyms if a.key.lower() != key.lower()]
        g.acronyms.append(Acronym(key, f"[{label}](#{entry.anchor})"))

    save(g)
    print(f"{'Replaced' if existing else 'Added'} '{heading}' in {display_path()}")
    return 0


def display_path() -> str:
    try:
        return str(GLOSSARY_PATH.relative_to(REPO_ROOT))
    except ValueError:
        return str(GLOSSARY_PATH)


def cmd_check(args: argparse.Namespace) -> int:
    g = load()
    problems: list[str] = []
    heads = [e.heading for e in g.entries]
    for a, b in zip(heads, heads[1:]):
        if sort_key(a) > sort_key(b):
            problems.append(f"out of order: '{a}' > '{b}'")
    # same heading under two spellings is a dupe; a shared alias ("BE") is only ambiguity, which search reports
    norm_heads = [normalize(h) for h in heads]
    problems += [f"duplicate entry: '{h}'" for h in set(norm_heads) if norm_heads.count(h) > 1]
    anchors = {e.anchor for e in g.entries}
    for a in g.acronyms:
        for target in re.findall(r"\]\(#([^)]+)\)", a.meaning):
            if target not in anchors:
                problems.append(f"acronym {a.key} links to missing anchor #{target}")
    keys = [a.key.lower() for a in g.acronyms]
    problems += [f"duplicate acronym row: {k}" for k in set(keys) if keys.count(k) > 1]
    if GLOSSARY_PATH.read_text() != g.render():
        problems.append("file is not in canonical layout (run `check --fix` to rewrite)")
        if args.fix:
            save(g)
            problems[-1] += " — fixed"

    print(f"{len(g.entries)} entries, {len(g.acronyms)} acronyms")
    for p in problems:
        print(f"  ! {p}")
    return 1 if problems and not (args.fix and len(problems) == 1) else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", help="print the entries matching a term")
    s.add_argument("term", nargs="+")
    s.add_argument("--exact", action="store_true", help="match headings/aliases only, not body text")
    s.add_argument("--limit", type=int, default=5, help="max body-text matches to print when no heading matches")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_search)

    l = sub.add_parser("list", help="list every entry heading")
    l.add_argument("--acronyms", action="store_true", help="also list the acronym table")
    l.set_defaults(fn=cmd_list)

    a = sub.add_parser("add", help="add (or --replace) a definition, keeping the file sorted")
    a.add_argument("--term", required=True, help='heading text, e.g. "Service Level Agreement (SLA)"')
    a.add_argument("--body", help="definition markdown (no headings)")
    a.add_argument("--body-file", help="read the definition from a file")
    a.add_argument("--wip", action="store_true", help="add a placeholder body")
    a.add_argument("--acronym", action="append", metavar="KEY[=Label]",
                   help="also add/refresh an Acronyms row pointing at the entry (repeatable); "
                        "Label defaults to the heading without its parenthetical")
    a.add_argument("--replace", action="store_true", help="overwrite an existing entry")
    a.set_defaults(fn=cmd_add)

    c = sub.add_parser("check", help="validate ordering, aliases, anchors and canonical layout")
    c.add_argument("--fix", action="store_true", help="rewrite the file in canonical layout")
    c.set_defaults(fn=cmd_check)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
