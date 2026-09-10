#!/usr/bin/env python3
"""Split a branch's changes to given files into behaviour hunks and test-id hunks.

A hunk is "test-id only" when every changed line is one of: a line mentioning a
test id (data-testid, TEST_IDS, *TestIds*, psdk-/ptok- ids), pure punctuation
or whitespace, or JSX attribute re-wrapping whose only new content is a
data-testid attribute (e.g. `<GridItem colSpan={2}>` split over three lines to
fit `data-testid={...}`). Everything else is behaviour.

Prints a unified diff (-U0) of the selected hunks to stdout; apply with
`git apply --unidiff-zero`.

Usage: split-behaviour-hunks.py <base_ref> <head_ref> (--behaviour | --test-ids) <file> ...
Run inside the repository.
"""

import re
import subprocess
import sys

TEST_ID_LINE = re.compile(r"data-testid|TEST_IDS|[Tt]est ?[Ii][Dd]s?|psdk-|ptok-")
PUNCT_ONLY = re.compile(r"^[+-][\s\[\]{}();,]*$")
TESTID_ATTR = re.compile(r"\s*data-testid=\{[^}]*(\}[^}]*)?\}")


def squash(lines):
    """Join changed-line bodies with whitespace removed so re-wrapping compares equal."""
    return re.sub(r"\s+", "", "".join(l[1:] for l in lines))


def hunk_is_test_id_only(changed):
    if not changed:
        return True
    if all(TEST_ID_LINE.search(l) or PUNCT_ONLY.match(l) for l in changed):
        return True
    removed = [l for l in changed if l.startswith("-")]
    added = [l for l in changed if l.startswith("+")]
    added_stripped = ["+" + TESTID_ATTR.sub("", l[1:]) for l in added]
    return squash(removed) == squash(added_stripped) and any(
        TEST_ID_LINE.search(l) for l in added
    )


def split(base, head, files):
    diff = subprocess.run(
        ["git", "diff", "-U0", base, head, "--", *files],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines(keepends=True)

    behaviour, test_ids = [], []
    header, hunk, changed = [], [], []

    def flush():
        nonlocal hunk, changed
        if hunk:
            target = test_ids if hunk_is_test_id_only(changed) else behaviour
            target.append((tuple(header), "".join(hunk)))
        hunk, changed = [], []

    for line in diff:
        if line.startswith("diff --git"):
            flush()
            header = [line]
        elif line.startswith(("index ", "--- ", "+++ ")):
            header.append(line)
        elif line.startswith("@@"):
            flush()
            hunk = [line]
        elif line.startswith(("+", "-")):
            hunk.append(line)
            changed.append(line.rstrip("\n"))
        else:
            hunk.append(line)
    flush()
    return behaviour, test_ids


HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


def renumber(hunks):
    """Recompute new-side start lines so a patch with hunks dropped stays consistent.

    `git diff -U0` numbers each hunk's new-side start assuming every earlier hunk
    is applied. Once some hunks are dropped, `git apply` (with no context to
    anchor on) trusts the stale offset and lands later hunks too low. Rebuild
    new starts from the old starts plus the net delta of the hunks kept so far.
    """
    out, delta = [], 0
    for hunk in hunks:
        first, rest = hunk.split("\n", 1)
        m = HUNK_HEADER.match(first)
        old_start, old_len = int(m.group(1)), int(m.group(2) or 1)
        new_len = int(m.group(4) or 1)
        new_start = old_start + delta if old_len else old_start + delta + 1
        header = f"@@ -{old_start},{old_len} +{new_start},{new_len} @@{m.group(5)}"
        out.append(header + "\n" + rest)
        delta += new_len - old_len
    return out


def render(selected):
    out, last_header, pending = [], None, []

    def flush_file():
        out.extend(renumber(pending))
        pending.clear()

    for header, hunk in selected:
        if header != last_header:
            flush_file()
            out.extend(header)
            last_header = header
        pending.append(hunk)
    flush_file()
    return "".join(out)


def main():
    args = sys.argv[1:]
    if len(args) < 4 or args[2] not in ("--behaviour", "--test-ids"):
        print(__doc__)
        sys.exit(2)
    base, head, mode, files = args[0], args[1], args[2], args[3:]
    behaviour, test_ids = split(base, head, files)
    sys.stdout.write(render(behaviour if mode == "--behaviour" else test_ids))
    print(
        f"behaviour hunks: {len(behaviour)}, test-id hunks: {len(test_ids)}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
