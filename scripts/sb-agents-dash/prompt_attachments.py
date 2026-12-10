# Part of scripts/sb-agents-dash.py: pasted images, notifications, job names, plain rows.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Image attachments for the new-job prompt ───────────────────────────
#
# `claude --bg` takes the prompt as a plain argument and has no flag for
# attaching an image, and a terminal pastes nothing for picture data on
# the clipboard. So the editor saves the clipboard image to a file
# (Ctrl-V, see clipboard_image_to_file), shows an "[image: /path]" marker
# in the text, and at launch the marker becomes an "[Image #N]" reference
# plus a footer telling the job to view the file with its Read tool.
# The files live in the project's temp folder (agent_images_dir): the
# gitignored tmp/ in a Sarban workspace, else <project>/.sarban/, which is
# made on the first paste with a `*` .gitignore. Either way they sit inside
# the launched job's working directory.


def agent_images_dir(project_dir=None):
    """Where pasted images go for the project (default: the current folder)."""
    return _helper.project_tmp_dir(project_dir or os.getcwd()) / "agent-images"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
_IMAGE_MARK_RE = re.compile(r"\[image: ([^\]\n]+)\]")


def image_marker(path):
    """Editor placeholder for an attached image: "[image: /abs/path.png]"."""
    return f"[image: {path}]"


def find_image_markers(text):
    """Paths of every [image: …] marker in text, in order of appearance."""
    return [m.group(1).strip() for m in _IMAGE_MARK_RE.finditer(text or "")]


def strip_image_markers(text):
    """text with every [image: …] marker removed."""
    return _IMAGE_MARK_RE.sub("", text or "")


def insert_image_marker(buf, cur, path):
    """
    Insert an [image: …] marker at cur, space-separated from any text it
    touches. Returns (buf, cur) with cur just after the inserted text.
    """
    marker = image_marker(path)
    before = "" if cur == 0 or buf[cur - 1] in " \n" else " "
    after = "" if cur < len(buf) and buf[cur] in " \n" else " "
    text = before + marker + after
    return buf[:cur] + text + buf[cur:], cur + len(text)


def prompt_with_attachments(prompt):
    """
    Turn a prompt's [image: PATH] markers into what the job receives:
    each marker becomes "[Image #N]" inline and a footer lists the paths
    with an instruction to view them with the Read tool. Returns
    (prompt_text, paths); a prompt without markers comes back unchanged.
    """
    paths = find_image_markers(prompt)
    if not paths:
        return prompt, []
    counter = iter(range(1, len(paths) + 1))
    body = _IMAGE_MARK_RE.sub(lambda _m: f"[Image #{next(counter)}]", prompt)
    footer = [
        "",
        "Attached images - view each with the Read tool before starting:",
    ]
    footer += [f"[Image #{i}]: {p}" for i, p in enumerate(paths, 1)]
    return body.rstrip() + "\n" + "\n".join(footer) + "\n", paths


def pasted_image_path(text):
    """
    If a paste is a lone path to an existing image file - what dragging
    a file from Finder into the terminal, or Cmd-V after copying one,
    sends - return its absolute path; else None. Accepts shell-escaped
    paths ("My\\ Shot.png") and file:// URLs.
    """
    line = (text or "").strip()
    if not line or "\n" in line or "\r" in line:
        return None
    cands = [line]
    if line.startswith("file://"):
        from urllib.parse import unquote, urlparse
        cands.append(unquote(urlparse(line).path))
    try:
        cands.extend(shlex.split(line))
    except ValueError:
        pass
    for cand in cands:
        cand = os.path.expanduser(cand)
        if (
            os.path.splitext(cand)[1].lower() in IMAGE_EXTS
            and os.path.isfile(cand)
        ):
            return os.path.abspath(cand)
    return None


def _osascript(script, timeout=10):
    """Run an AppleScript source string. Returns (ok, stdout or stderr)."""
    try:
        proc = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True,
            timeout=timeout,
        )
    except (subprocess.SubprocessError, FileNotFoundError) as exc:
        return False, str(exc)
    out = (proc.stdout if proc.returncode == 0 else proc.stderr).strip()
    return proc.returncode == 0, out


def _applescript_str(s):
    """Quote s as an AppleScript string literal."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _deliver_jira_notification(title, subtitle, url):
    try:
        if shutil.which("terminal-notifier"):
            subprocess.Popen(
                ["terminal-notifier", "-title", title, "-subtitle", subtitle, "-open", url],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        else:
            _osascript(
                "display notification %s with title %s"
                % (_applescript_str(subtitle), _applescript_str(title))
            )
    except OSError:
        pass


def clipboard_image_to_file(dest_dir=None):
    """
    Save the macOS clipboard image as a PNG under dest_dir (default
    agent_images_dir(), resolved now) and return (path, ""), or (None, reason) when
    there is nothing usable. A file copied in Finder (a furl on the
    clipboard) is referenced in place when it is an image. Picture data
    - a screenshot taken with Cmd-Ctrl-Shift-4, a copied selection from
    Preview, a browser image - is coerced to PNG by AppleScript and
    written out; text or an empty clipboard fails with AppleScript
    error -1700, reported as "No image on the clipboard".
    """
    if sys.platform != "darwin":
        return None, "Image paste needs macOS (uses the system clipboard)"
    ok, out = _osascript("POSIX path of (the clipboard as «class furl»)")
    if ok and out:
        path = os.path.abspath(out)
        if os.path.isfile(path):
            if os.path.splitext(path)[1].lower() in IMAGE_EXTS:
                return path, ""
            return None, f"Copied file isn't an image: {os.path.basename(path)}"
    try:
        if dest_dir is None:
            # create=True writes .sarban/.gitignore outside a workspace.
            _helper.project_tmp_dir(os.getcwd(), create=True)
            dest_dir = agent_images_dir()
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return None, f"Can't create {dest_dir}: {exc}"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = dest_dir / f"paste-{stamp}.png"
    n = 1
    while dest.exists():
        n += 1
        dest = dest_dir / f"paste-{stamp}-{n}.png"
    target = _applescript_str(str(dest))
    script = "\n".join([
        f"set f to open for access POSIX file {target} with write permission",
        "try",
        "set eof of f to 0",
        "write (the clipboard as «class PNGf») to f",
        "close access f",
        "on error msg number errnum",
        "close access f",
        "error msg number errnum",
        "end try",
    ])
    ok, out = _osascript(script)
    if ok and dest.is_file() and dest.stat().st_size > 0:
        return str(dest), ""
    try:
        dest.unlink()
    except OSError:
        pass
    if "-1700" in out:
        return None, "No image on the clipboard"
    return None, f"Clipboard read failed: {out[:60] or 'unknown error'}"


def name_from_prompt(prompt, max_len=60):
    """
    Derive a job name from a prompt: the first non-empty line with
    bullet/whitespace noise, a leading "## Task in " and [image: …]
    markers removed, first letter
    capitalised, trailing period dropped, and truncated on a word
    boundary to max_len (None = no cap; the dashboard truncates names at
    60). A prompt that is only image markers is named after its first
    image; a blank prompt returns "Untitled job".
    """
    line = ""
    for raw in (prompt or "").splitlines():
        cand = strip_image_markers(raw)
        cand = re.sub(r"^\s*(?:[-*•]+|\d+[.)])\s*", "", cand).strip()
        cand = _helper.strip_task_prefix(cand)
        if cand:
            line = cand
            break
    line = re.sub(r"\s+", " ", line).rstrip(".").strip()
    if not line:
        images = find_image_markers(prompt)
        if not images:
            return "Untitled job"
        line = "Image: " + os.path.basename(images[0])
    if line[0].isalpha():
        line = line[0].upper() + line[1:]
    if max_len is None or len(line) <= max_len:
        return line
    cut = line[: max_len - 1]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,;:-") + "…"


def split_category(name):
    """
    Split an optional "[CAT] rest" prefix off a job name. Returns
    (category, rest) with the category upper-cased, or ("", name) when
    there is no prefix. A prefix with nothing after it yields
    ("CAT", "Untitled job").
    """
    m = re.match(r"^\[([A-Za-z][A-Za-z0-9-]*)\]\s*(.*)$", name or "")
    if not m:
        return "", name
    rest = m.group(2).strip() or "Untitled job"
    if rest[0].isalpha():
        rest = rest[0].upper() + rest[1:]
    return m.group(1).upper(), rest


def full_job_name(job, name):
    """
    Untruncated name for a job whose stored name was cut at creation
    (name_from_prompt's max_len, trailing "…"): the first line of the
    job's intent (its first prompt), re-prefixed with the name's
    category. Returns name unchanged when it isn't truncated, the job
    has no intent, or it was renamed so the intent no longer matches.
    """
    intent = job.get("intent") if isinstance(job, dict) else None
    if not name or not name.endswith("…") or not intent:
        return name
    cat, stem = split_category(name[:-1])
    _, long = split_category(name_from_prompt(intent, max_len=None))
    if long == "Untitled job" or not long.startswith(stem):
        return name
    return f"[{cat}] {long}" if cat else long


NAME_DISPLAY_MODES = ("name", "prompt")


def given_name(row):
    """The job's stored name even while the Name column shows prompts."""
    return row.get("given_name") or row.get("name") or ""


def prompt_label(intent, category=""):
    """First line of a job's original prompt as a Name-column label, re-prefixed
    with the row's category; "" when there is no usable prompt."""
    if not (intent or "").strip():
        return ""
    _, line = split_category(name_from_prompt(intent, max_len=None))
    if line == "Untitled job":
        return ""
    return f"[{category}] {line}" if category else line


def strip_category_prefix(prompt):
    """The prompt as sent to the agent: leading image markers and the
    "[CAT] " prefix (which only names the job) removed."""
    prompt = re.sub(r"^\s*(?:\[image: [^\]\n]+\]\s*)+", "", prompt, count=1)
    return re.sub(r"^\[([A-Za-z][A-Za-z0-9-]*)\]\s*", "", prompt, count=1)


def apply_name_display(rows, mode):
    """In "prompt" mode relabel job rows with prompt_label, keeping the stored name in given_name."""
    if mode != "prompt":
        return rows
    for row in rows:
        if row.get("kind") not in JOB_ROW_KINDS:
            continue
        label = prompt_label(row.get("intent"), row.get("category"))
        if not label or label == row["name"]:
            continue
        row["given_name"] = row["name"]
        row["name"] = row["full_name"] = label
    return rows


def format_row_plain(row, max_name=55, hidden=None, show_group=False):
    """Format a row as plain text for --render mode."""
    if hidden is None:
        hidden = set()
    if row["kind"] == ROW_SEPARATOR:
        return "  " + "─" * 80
    if row["kind"] == ROW_BLOCK_END:
        return block_end_text(row, hidden)
    if row["kind"] == ROW_GROUP_HEADER:
        return " " * column_x("sel", hidden) + _group_header_name(row)
    if row["kind"] == ROW_CHAIN_HEADER:
        arrow = "▾" if row.get("expanded") else "▸"
        lead, link = block_header_lead(row, hidden, plain=True)
        return f"{lead}{link}{arrow} {CHAIN_HEADER_GLYPH} {_chain_header_text(row)}"
    if row["kind"] == ROW_JOBGROUP_HEADER:
        arrow = "▾" if row.get("expanded") else "▸"
        lead = header_row_lead(row, hidden, plain=True)
        return f"{lead}{arrow} {JOBGROUP_HEADER_GLYPH} {_jobgroup_header_text(row)}"
    if row["kind"] == ROW_QUEUE_HEADER:
        lead, link = block_header_lead(row, hidden, plain=True)
        text = "".join(t for t, _ in queue_header_segments(row, 10 ** 6))
        return f"{lead}{link}{queue_header_arrow(row)}{text}"
    if row["kind"] == ROW_QUEUED and row.get("chain_header"):
        shell = queued_chain_shell(row)
        arrow = "▾" if shell["expanded"] else "▸"
        lead, link = block_header_lead(shell, hidden, plain=True)
        tail = "".join(text for text, _ in queued_chain_tail(row, hidden))
        return (f"{lead}{link}{arrow} {CHAIN_HEADER_GLYPH} "
                f"{queued_chain_text(row)}{tail}")
    if row["kind"] == ROW_QUEUED:
        return _plain_queued_row(row, hidden, show_group)
    if row["kind"] == ROW_JOB_PR:
        name_x = display_width("".join(_plain_job_parts(row, hidden, show_group)))
        prefix, label, title = job_pr_row_parts(row, max(120, name_x + 60), name_x)
        return (tree_overlay(prefix, row, hidden) + label + title).rstrip()
    parts = _plain_job_parts(row, hidden, show_group)
    parts.append(row["name"][:max_name])
    return "".join(parts)


def _plain_job_parts(row, hidden, show_group):
    """The --render cells of a job row, one string per visible column left
    of Name: the same cells the dashboard draws (job_row_cells), with
    letters for the done and pin marks."""
    return [text for _col, text in job_row_cells(row, hidden, show_group, plain=True)]


def _plain_queued_row(row, hidden, show_group):
    """--render line for a queued row: the same cells the dashboard draws
    (queued_row_cells), with letters for the done and pin marks and no Sel
    column, then the name and its note."""
    cells = queued_row_cells(row, hidden, show_group, plain=True)
    label, tail = _queued_label_tail(row, hidden)
    return ("".join(text for _col, text in cells) + label + tail).rstrip()


_shell_quote = _helper._shell_quote


def _strip_ansi_text(s):
    """Remove SGR color escapes so subprocess output can be flashed."""
    return re.sub(r"\x1b\[[0-9;]*m", "", s)
