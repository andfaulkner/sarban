#!/usr/bin/env python3
"""Convert a small Markdown subset into Atlassian Document Format (ADF).

Jira Cloud comments are stored as ADF. The Atlassian MCP accepts markdown, but
markdown has no way to reference an attachment as an inline image. This script
lets you write the comment in markdown and still get inline screenshots:

    ![Terminal shows in the drawer](flag-on-terminal-working.png)
    ![Same drawer, flag off](flag-off-terminal-absent.png){width=600}

Each image line becomes a mediaSingle node whose media id is the UUID that
jira-attach.sh resolved for that filename.

Usage:
    md-to-adf.py [--issue KEY | --map attachments.json] [--wrap] [--compact] INPUT.md
    md-to-adf.py --issue PROJ-1234 comment.md > comment.adf.json

    --issue KEY   read tmp/jira-comment/KEY-attachments.json (written by jira-attach.sh)
    --map FILE    read an explicit attachments JSON list instead
    --wrap        emit {"body": <doc>} for the REST API (default emits the bare
                  doc, which is what the MCP addCommentToJiraIssue tool wants as
                  commentBody with contentFormat "adf")
    --compact     single-line JSON
    INPUT.md      markdown file, or "-" for stdin

Supported markdown:
    # / ## / ###          headings (rendered as h3 / h4 / h5; h1 in a comment is shouting)
    blank-line paragraphs, lines inside a paragraph are joined with spaces
    - item / * item        bullet lists, nest with two-space indent
    1. item                ordered lists
    ```lang ... ```        code blocks
    ---                    divider
    **bold**, `code`, [text](url), bare https:// URLs
    PROJ-1234              bare Jira keys become links to the issue
    @[Name](accountId)     user mention; get the accountId with the MCP
                           lookupJiraAccountId tool (looks like 712020:uuid)
    ![alt](file.png)       inline image; file.png must be in the attachments map,
                           or give a media UUID directly. Optional {width=NNN}.

Anything else is emitted as plain text. Exit 2 with a clear message when an
image filename is not in the map.
"""
import json
import os
import re
import sys

def _jira_domain():
    """JIRA_DOMAIN from the environment, else the workspace .env, else a placeholder."""
    domain = os.environ.get("JIRA_DOMAIN", "").strip()
    if not domain:
        env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), *[".."] * 4, ".env")
        try:
            with open(env_path) as fh:
                for line in fh:
                    if line.startswith("JIRA_DOMAIN="):
                        domain = line.split("=", 1)[1].strip().strip("\"'")
        except OSError:
            pass
    domain = domain.removeprefix("https://").rstrip("/")
    return domain or "your-org.atlassian.net"


JIRA_BROWSE = f"https://{_jira_domain()}/browse/"
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
IMAGE_RE = re.compile(r"^\s*!\[([^\]]*)\]\(([^)\s]+)\)\s*(?:\{\s*width\s*=\s*(\d+)\s*\})?\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
LIST_RE = re.compile(r"^(\s*)(?:([-*+])|(\d+)[.)])\s+(.*)$")
FENCE_RE = re.compile(r"^\s*```\s*([\w+-]*)\s*$")
HR_RE = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")

# Inline tokens, leftmost match wins. URLs come before Jira keys so a key inside
# a URL is swallowed by the URL.
INLINE_RE = re.compile(
    r"(?P<code>`[^`\n]+`)"
    r"|(?P<link>\[(?P<ltext>[^\]\n]+)\]\((?P<lurl>[^)\s]+)\))"
    r"|(?P<mention>@\[(?P<mname>[^\]\n]+)\]\((?P<mid>[^)\s]+)\))"
    r"|(?P<bold>\*\*(?P<btext>[^*\n]+?)\*\*)"
    r"|(?P<url>https?://[^\s<>()\[\]]+)"
    r"|(?P<key>(?<![\w/-])[A-Z]{2,10}-\d{1,6}(?![\w-]))"
)
# ALL-CAPS-digits patterns that are not Jira keys.
NOT_JIRA = {"UTF", "ISO", "RFC", "SHA", "MD", "HTTP", "ID", "IP", "TLS", "SSL", "OAUTH", "ES", "EC"}
URL_TRAIL = ".,;:!?'\""


def text_node(text, marks=None):
    node = {"type": "text", "text": text}
    if marks:
        node["marks"] = marks
    return node


def link_mark(href):
    return {"type": "link", "attrs": {"href": href}}


def parse_inline(s):
    """Return a list of ADF inline nodes for one line of text."""
    out = []
    pos = 0
    for m in INLINE_RE.finditer(s):
        if m.start() > pos:
            out.append(text_node(s[pos:m.start()]))
        if m.group("code"):
            out.append(text_node(m.group("code")[1:-1], [{"type": "code"}]))
        elif m.group("link"):
            out.append(text_node(m.group("ltext"), [link_mark(m.group("lurl"))]))
        elif m.group("mention"):
            name = m.group("mname").lstrip("@")
            out.append({"type": "mention", "attrs": {"id": m.group("mid"), "text": "@" + name}})
        elif m.group("bold"):
            out.append(text_node(m.group("btext"), [{"type": "strong"}]))
        elif m.group("url"):
            url = m.group("url")
            trail = ""
            while url and url[-1] in URL_TRAIL:
                trail = url[-1] + trail
                url = url[:-1]
            out.append(text_node(url, [link_mark(url)]))
            if trail:
                out.append(text_node(trail))
        elif m.group("key"):
            key = m.group("key")
            if key.split("-")[0] in NOT_JIRA:
                out.append(text_node(key))
            else:
                out.append(text_node(key, [link_mark(JIRA_BROWSE + key)]))
        pos = m.end()
    if pos < len(s):
        out.append(text_node(s[pos:]))
    # merge adjacent plain text nodes
    merged = []
    for n in out:
        if (merged and n["type"] == "text" and merged[-1]["type"] == "text"
                and "marks" not in n and "marks" not in merged[-1]):
            merged[-1]["text"] += n["text"]
        else:
            merged.append(n)
    return merged or [text_node("")]


def paragraph(lines):
    text = " ".join(l.strip() for l in lines if l.strip())
    return {"type": "paragraph", "content": parse_inline(text)}


def heading(level, text):
    # Comments read better with smaller headings: '#' -> h3, '##' -> h4, '###' -> h5.
    return {"type": "heading", "attrs": {"level": min(level + 2, 6)}, "content": parse_inline(text)}


def media_single(media_id, alt, width):
    media = {"type": "media", "attrs": {"type": "file", "id": media_id, "collection": ""}}
    if alt:
        media["attrs"]["alt"] = alt
    attrs = {"layout": "center"}
    if width:
        attrs.update({"width": int(width), "widthType": "pixel", "layout": "align-start"})
    return {"type": "mediaSingle", "attrs": attrs, "content": [media]}


def code_block(lang, lines):
    node = {"type": "codeBlock", "content": [text_node("\n".join(lines))]} if lines else {"type": "codeBlock"}
    if lang:
        node["attrs"] = {"language": lang}
    return node


class ListBuilder:
    """Turns consecutive list lines (with indentation) into nested ADF lists."""

    def __init__(self):
        self.stack = []  # entries: (indent, list_node)
        self.root = None
        self.last_raw = ""  # raw markdown of the most recent item, for continuation lines

    def active(self):
        return bool(self.stack)

    def add(self, indent, ordered, number, text):
        while self.stack and indent < self.stack[-1][0]:
            self.stack.pop()
        if not self.stack or indent > self.stack[-1][0]:
            node = {"type": "orderedList" if ordered else "bulletList", "content": []}
            if ordered and number not in (None, 1):
                node["attrs"] = {"order": number}
            if self.stack:
                parent_items = self.stack[-1][1]["content"]
                if parent_items:
                    parent_items[-1]["content"].append(node)
                else:  # indented line before any item: treat as top-level
                    self.stack = []
                    self.root = node
            else:
                self.root = node
            self.stack.append((indent, node))
        self.last_raw = text
        self.stack[-1][1]["content"].append({"type": "listItem", "content": [paragraph([text])]})

    def continue_text(self, text):
        # Re-parse from the raw markdown so bold/code/link marks survive the join.
        self.last_raw = self.last_raw.rstrip() + " " + text.strip()
        item = self.stack[-1][1]["content"][-1]
        item["content"][0] = paragraph([self.last_raw])

    def finish(self):
        node = self.root if self.stack else None
        self.stack = []
        self.root = None
        return node

def load_map(args):
    path = None
    if args.map:
        path = args.map
    elif args.issue:
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
        path = os.path.join(root, "tmp", "jira-comment", f"{args.issue}-attachments.json")
    if not path:
        return {}, None
    if not os.path.exists(path):
        return {}, path
    entries = json.load(open(path))
    return {e["filename"]: e["mediaId"] for e in entries if e.get("mediaId")}, path


def convert(md, name_to_media, map_path):
    lines = md.splitlines()
    doc = []
    para = []
    lists = ListBuilder()
    i = 0

    def flush_para():
        if para:
            doc.append(paragraph(para))
            para.clear()

    def flush_list():
        node = lists.finish()
        if node:
            doc.append(node)

    while i < len(lines):
        line = lines[i]

        fence = FENCE_RE.match(line)
        if fence:
            flush_para(); flush_list()
            lang = fence.group(1)
            body = []
            i += 1
            while i < len(lines) and not FENCE_RE.match(lines[i]):
                body.append(lines[i]); i += 1
            doc.append(code_block(lang, body))
            i += 1
            continue

        if not line.strip():
            flush_para(); flush_list()
            i += 1
            continue

        img = IMAGE_RE.match(line)
        if img:
            flush_para(); flush_list()
            alt, target, width = img.group(1), img.group(2), img.group(3)
            target = target.split("attachment:", 1)[-1]
            if UUID_RE.match(target):
                media_id = target
            elif target in name_to_media:
                media_id = name_to_media[target]
            else:
                known = ", ".join(sorted(name_to_media)) or "(none)"
                where = f" in {map_path}" if map_path else " (no --issue/--map given)"
                print(f"md-to-adf: image '{target}' not found{where}. Known attachments: {known}. "
                      f"Upload it first with jira-attach.sh, or use the same filename.", file=sys.stderr)
                sys.exit(2)
            doc.append(media_single(media_id, alt.strip(), width))
            i += 1
            continue

        if HR_RE.match(line):
            flush_para(); flush_list()
            doc.append({"type": "rule"})
            i += 1
            continue

        h = HEADING_RE.match(line)
        if h:
            flush_para(); flush_list()
            doc.append(heading(len(h.group(1)), h.group(2)))
            i += 1
            continue

        li = LIST_RE.match(line)
        if li:
            flush_para()
            indent = len(li.group(1).replace("\t", "  "))
            ordered = li.group(3) is not None
            number = int(li.group(3)) if ordered else None
            lists.add(indent, ordered, number, li.group(4))
            i += 1
            continue

        if lists.active() and line[:1].isspace():
            lists.continue_text(line)
            i += 1
            continue

        flush_list()
        para.append(line)
        i += 1

    flush_para(); flush_list()
    if not doc:
        doc.append({"type": "paragraph", "content": [text_node("")]})
    return {"type": "doc", "version": 1, "content": doc}


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help="markdown file or - for stdin")
    ap.add_argument("--issue", help="issue key; loads tmp/jira-comment/KEY-attachments.json")
    ap.add_argument("--map", help="explicit attachments JSON (from jira-attach.sh)")
    ap.add_argument("--wrap", action="store_true", help='emit {"body": doc} for the REST API')
    ap.add_argument("--compact", action="store_true", help="single-line JSON")
    args = ap.parse_args()

    md = sys.stdin.read() if args.input == "-" else open(args.input, encoding="utf-8").read()
    name_to_media, map_path = load_map(args)
    doc = convert(md, name_to_media, map_path)
    out = {"body": doc} if args.wrap else doc
    print(json.dumps(out, ensure_ascii=False, indent=None if args.compact else 2))


if __name__ == "__main__":
    main()
