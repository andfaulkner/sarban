# Part of scripts/sb-agents-dash.py: cursor movement, cell widths, wrapping, vim motions and text objects.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Text-editor cursor movement (pure, testable) ───────────────────────────


def word_left(buf, cur):
    """Move cursor to the start of the previous word (readline alt-b)."""
    while cur > 0 and buf[cur - 1].isspace():
        cur -= 1
    while cur > 0 and not buf[cur - 1].isspace():
        cur -= 1
    return cur


def word_right(buf, cur):
    """Move cursor past the end of the next word (readline alt-f)."""
    n = len(buf)
    while cur < n and buf[cur].isspace():
        cur += 1
    while cur < n and not buf[cur].isspace():
        cur += 1
    return cur


def delete_word_left(buf, cur):
    """Delete from the previous word start to the cursor (alt-backspace)."""
    start = word_left(buf, cur)
    return buf[:start] + buf[cur:], start


def line_start(buf, cur):
    """Move cursor to the start of the current line."""
    return buf.rfind("\n", 0, cur) + 1


def line_end(buf, cur):
    """Move cursor to the end of the current line."""
    i = buf.find("\n", cur)
    return len(buf) if i < 0 else i


def line_up(buf, cur):
    """Move cursor one line up, keeping the column where possible."""
    ls = line_start(buf, cur)
    if ls == 0:
        return cur
    col = cur - ls
    prev_ls = line_start(buf, ls - 1)
    return min(prev_ls + col, ls - 1)


def line_down(buf, cur):
    """Move cursor one line down, keeping the column where possible."""
    le = line_end(buf, cur)
    if le >= len(buf):
        return cur
    col = cur - line_start(buf, cur)
    next_ls = le + 1
    return min(next_ls + col, line_end(buf, next_ls))


def char_width(c):
    """
    Terminal columns a character occupies: 0 for combining and format
    characters (accents, ZWJ, variation selectors) and controls, 2 for
    wide/fullwidth (emoji, CJK), else 1.
    """
    cat = unicodedata.category(c)
    if cat in ("Mn", "Me", "Cf", "Cc"):
        return 0
    return 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1


def display_width(s):
    """Terminal columns `s` occupies (see char_width)."""
    return sum(char_width(c) for c in s)


def glyph_cells(s):
    """Cells the terminal draws `s` in: display_width, plus one for each
    narrow (N- or A-class) character followed by VS16, which terminals
    draw two cells wide (`⛓️` is 2). Such a glyph never goes through
    addstr (ncurses counts it 1): see Dashboard._write_overlays."""
    extra = sum(
        1 for i, c in enumerate(s[:-1])
        if s[i + 1] == "\ufe0f" and char_width(c) == 1
    )
    return display_width(s) + extra


def fit_cells(s, cells):
    """
    Longest prefix of `s` that fits in `cells` terminal columns. Slicing
    by len() overshoots when the text holds emoji (1 char, 2 cells): the
    row then runs past the right margin and ncurses wraps the tail onto
    the next screen line - on top of a tier divider when the row sits
    right above one. A wide char that would straddle the limit is dropped;
    zero-width marks (VS16, combining accents) stay with their base char.
    """
    if cells <= 0:
        return ""
    used = 0
    for i, c in enumerate(s):
        w = char_width(c)
        if used + w > cells:
            return s[:i]
        used += w
    return s


def wrap_cells(s, cells, first_cells=None):
    """Word-wrap `s` into lines of at most `cells` terminal columns (see
    display_width); the first line may be limited to `first_cells` instead.
    Breaks at spaces; a word wider than the line is hard-split."""
    if cells <= 0:
        return [s]
    if first_cells is None or first_cells <= 0:
        first_cells = cells
    if display_width(s) <= first_cells:
        return [s]

    def limit(lines):
        return cells if lines else first_cells

    lines = []
    cur = ""
    for word in s.split(" "):
        while display_width(word) > limit(lines):
            if cur:
                lines.append(cur)
                cur = ""
            head = fit_cells(word, limit(lines))
            if not head:
                head = word[0]
            lines.append(head)
            word = word[len(head):]
        if not cur:
            cur = word
        elif display_width(cur) + 1 + display_width(word) <= limit(lines):
            cur += " " + word
        else:
            lines.append(cur)
            cur = word
    if cur or not lines:
        lines.append(cur)
    return lines


def strip_control_chars(text, keep="\n"):
    """Drop control characters (category Cc) except those in `keep`."""
    return "".join(
        c for c in text if c in keep or unicodedata.category(c) != "Cc"
    )


def _latin1_to_utf8(s):
    """
    Reassemble text read byte-by-byte through curses getch (each byte
    stored as chr(byte)) into real UTF-8 characters, so emoji and
    accents pasted into the editor survive. Bytes that are not valid
    UTF-8 become U+FFFD rather than being lost.
    """
    return s.encode("latin-1", "ignore").decode("utf-8", "replace")


def utf8_tail_length(lead):
    """Continuation bytes that follow a UTF-8 lead byte, or 0 if not one."""
    if 0xC2 <= lead <= 0xDF:
        return 1
    if 0xE0 <= lead <= 0xEF:
        return 2
    if 0xF0 <= lead <= 0xF4:
        return 3
    return 0


def wrap_segments(buf, width):
    """
    Soft-wrap buf for display at `width` columns. Returns a list of
    (start, end, final) index ranges into buf, one per visual row: each
    logical line (split on "\n") is cut into chunks no wider than width
    display columns (see display_width), breaking after the last space
    that fits when there is one. `final` is True for the last row of a
    logical line (its end is the "\n" or the end of the buffer). An
    empty buffer yields a single empty row.
    """
    width = max(1, width)
    segs = []
    pos = 0
    n = len(buf)
    while True:
        nl = buf.find("\n", pos)
        line_end_ = n if nl < 0 else nl
        start = pos
        while True:
            # Walk forward until one more character would overflow the row.
            cols, i = 0, start
            while i < line_end_:
                cw = char_width(buf[i])
                if cols + cw > width and i > start:
                    break
                cols += cw
                i += 1
            if i >= line_end_:
                break
            cut = buf.rfind(" ", start + 1, i + 1)
            if cut < 0:
                cut = i
            else:
                cut += 1  # the space stays on this row
            segs.append((start, cut, False))
            start = cut
        segs.append((start, line_end_, True))
        if nl < 0:
            return segs
        pos = nl + 1


def cursor_rowcol(buf, segs, cur):
    """
    Visual (row, col) of buffer offset cur within wrap_segments output.
    col is in display columns, so the cursor sits after an emoji's two
    cells rather than one.
    """
    for row, (start, end, final) in enumerate(segs):
        if start <= cur < end or (final and cur == end):
            return row, display_width(buf[start:cur])
    row = len(segs) - 1
    start, end, _ = segs[row]
    return row, display_width(buf[start:end])


def offset_at(buf, segs, row, col):
    """
    Buffer offset for a visual (row, display col), clamped to that row.
    Lands on a character boundary: a column inside a wide character
    maps to the offset before it.
    """
    row = max(0, min(len(segs) - 1, row))
    start, end, final = segs[row]
    last = end if final else max(start, end - 1)
    cols, i = 0, start
    while i < last:
        cw = char_width(buf[i])
        if cols + cw > col:
            break
        cols += cw
        i += 1
    return i


def visual_up(buf, cur, width):
    segs = wrap_segments(buf, width)
    row, col = cursor_rowcol(buf, segs, cur)
    return cur if row == 0 else offset_at(buf, segs, row - 1, col)


def visual_down(buf, cur, width):
    segs = wrap_segments(buf, width)
    row, col = cursor_rowcol(buf, segs, cur)
    return cur if row >= len(segs) - 1 else offset_at(buf, segs, row + 1, col)


# ── Vim editing mode (pure, testable) ──────────────────────────────────────

_VIM_WAIT = object()
_VIM_BRACKETS = {
    "(": "()", ")": "()", "b": "()", "[": "[]", "]": "[]",
    "{": "{}", "}": "{}", "B": "{}", "<": "<>", ">": "<>",
}
_VIM_UNDO_MAX = 100
_VIM_REMAP_WINDOW = 1.0
_VIM_INDENT = "  "


_VIM_CASE_OPS = ("gu", "gU", "g~")
_VIM_NORMAL_PREFIX = "\"mq@`'zZ[]"
_VIM_VISUAL_PREFIX = "\"m`'z"
_VIM_EOL = 1 << 30
_VIM_MOTION_KEYS = "hjkl wWeEbB0$^GgfFtT;,\x7f{}"


def _vim_class(c, big=False):
    if c.isspace():
        return 0
    if big:
        return 1
    return 1 if (c.isalnum() or c == "_") else 2


def vim_word_forward(buf, cur, big=False, eol=False):
    """vim fwd_word(). eol=True is operator-pending on the last count: stop at end of
    line / at the next line start the way vim does for dw / d2w."""
    n = len(buf)
    if cur >= n:
        return n
    sclass = _vim_class(buf[cur], big)
    i = cur + 1
    if i >= n:
        return n
    if eol and (buf[i - 1] == "\n" or buf[i] == "\n"):
        return i
    if sclass != 0:
        while i < n and _vim_class(buf[i], big) == sclass:
            i += 1
            if i >= n:
                return n
            if eol and buf[i] == "\n":
                return i
    while i < n and _vim_class(buf[i], big) == 0:
        if buf[i] == "\n" and (i == 0 or buf[i - 1] == "\n"):
            break
        i += 1
        if i >= n:
            return n
        if eol and (buf[i - 1] == "\n" or buf[i] == "\n"):
            return i
    return i


def vim_word_end(buf, cur, big=False):
    """vim end_word(). Returns n when it ran off the end (caller clamps)."""
    n = len(buf)
    if cur >= n:
        return n
    sclass = _vim_class(buf[cur], big)
    i = cur + 1
    if i < n and sclass != 0 and _vim_class(buf[i], big) == sclass:
        while i < n and _vim_class(buf[i], big) == sclass:
            i += 1
    else:
        while i < n and _vim_class(buf[i], big) == 0:
            i += 1
        if i >= n:
            return n
        c = _vim_class(buf[i], big)
        while i < n and _vim_class(buf[i], big) == c:
            i += 1
    return i - 1


def vim_word_back(buf, cur, big=False):
    """vim bck_word(): empty lines count as words."""
    n = len(buf)
    if cur <= 0:
        return 0

    def cls(i):
        return 0 if i >= n else _vim_class(buf[i], big)

    i = cur - 1
    while cls(i) == 0:
        if buf[i] == "\n" and (i == 0 or buf[i - 1] == "\n"):
            return i
        if i == 0:
            return 0
        i -= 1
    c = cls(i)
    while i > 0 and cls(i - 1) == c:
        i -= 1
    return i


def vim_word_end_back(buf, cur, big=False):
    """vim bckend_word() for ge / gE (inclusive motion)."""
    n = len(buf)
    if cur <= 0:
        return 0

    def cls(i):
        return 0 if i >= n else _vim_class(buf[i], big)

    sclass = cls(cur)
    i = cur - 1
    if sclass != 0:
        while cls(i) == sclass:
            if i == 0:
                return 0
            i -= 1
    while cls(i) == 0:
        if buf[i] == "\n" and (i == 0 or buf[i - 1] == "\n"):
            break
        if i == 0:
            return 0
        i -= 1
    return i


def _vim_first_nonblank(buf, cur):
    ls, le = line_start(buf, cur), line_end(buf, cur)
    i = ls
    while i < le and buf[i] in " \t":
        i += 1
    return i if i < le else max(ls, le - 1)


def _vim_lines(buf):
    """[(start, end)] per line; end is the offset of its newline (or len)."""
    out, s = [], 0
    while True:
        e = buf.find("\n", s)
        if e < 0:
            out.append((s, len(buf)))
            return out
        out.append((s, e))
        s = e + 1


def vim_paragraph_motion(buf, cur, count, forward):
    """vim findpar() for } / {: (target, kind) or None when the count can't be met."""
    lines = _vim_lines(buf)
    last = len(lines) - 1
    curr = buf.count("\n", 0, cur)
    step = 1 if forward else -1
    for left in range(count - 1, -1, -1):
        did_skip, first = False, True
        while True:
            s, e = lines[curr]
            if e > s:
                did_skip = True
            if not first and did_skip and e == s:
                break
            nxt = curr + step
            if nxt < 0 or nxt > last:
                if left:
                    return None
                break
            curr, first = nxt, False
    s, e = lines[curr]
    if forward and curr == last and e > s:
        return e - 1, "incl"
    return s, "excl"


def _vim_paragraph_object(buf, cur, around):
    lines = _vim_lines(buf)
    last = len(lines) - 1

    def blank(i):
        return not buf[lines[i][0]:lines[i][1]].strip()

    idx = buf.count("\n", 0, cur)
    kind = blank(idx)
    first = last_i = idx
    while first > 0 and blank(first - 1) == kind:
        first -= 1
    while last_i < last and blank(last_i + 1) == kind:
        last_i += 1
    if around:
        j = last_i + 1
        if j <= last:
            kind2 = blank(j)
            while j < last and blank(j + 1) == kind2:
                j += 1
            last_i = j
        elif not kind:
            while first > 0 and blank(first - 1):
                first -= 1
    return lines[first][0], lines[last_i][1], True


def _vim_word_object(buf, cur, around, big, count):
    n = len(buf)
    if cur >= n or buf[cur] == "\n":
        return None
    ls, le = line_start(buf, cur), line_end(buf, cur)

    def cls(i):
        return _vim_class(buf[i], big)

    def run_end(i):
        c, j = cls(i), i
        while j < le and cls(j) == c:
            j += 1
        return j

    s = cur
    while s > ls and cls(s - 1) == cls(cur):
        s -= 1
    e = run_end(cur)
    if not around:
        for _ in range(count - 1):
            if e >= le:
                return None
            e = run_end(e)
        return s, e
    on_word = cls(cur) != 0
    trailing = False
    if on_word:
        trailing = e < le and cls(e) == 0
        if trailing:
            e = run_end(e)
    elif e < le:
        e = run_end(e)
    elif count > 1:
        return None
    for _ in range(count - 1):
        if e >= le:
            return None
        if cls(e) == 0:
            e = run_end(e)
            if e >= le:
                return None
        e = run_end(e)
        trailing = on_word and e < le and cls(e) == 0
        if trailing:
            e = run_end(e)
    if on_word and not trailing:
        t = s
        while t > ls and cls(t - 1) == 0:
            t -= 1
        if t > ls:
            s = t
    return s, e


def _vim_quote_object(buf, cur, quote, around):
    ls, le = line_start(buf, cur), line_end(buf, cur)
    idx = [
        i for i in range(ls, le)
        if buf[i] == quote and (i == ls or buf[i - 1] != "\\")
    ]
    pairs = list(zip(idx[0::2], idx[1::2]))
    pick = next((p for p in pairs if p[0] <= cur <= p[1]), None)
    if pick is None:
        pick = next((p for p in pairs if p[0] > cur), None)
    if pick is None:
        return None
    a, b = pick
    if not around:
        return a + 1, b
    e = b + 1
    if e < le and buf[e] in " \t":
        while e < le and buf[e] in " \t":
            e += 1
        return a, e
    s = a
    while s > ls and buf[s - 1] in " \t":
        s -= 1
    return s, b + 1


def _vim_bracket_object(buf, cur, pair, around):
    op, cl = pair
    n = len(buf)
    if cur < n and buf[cur] == op:
        s = cur
    else:
        s, depth, i = -1, 0, cur - 1
        while i >= 0:
            if buf[i] == cl:
                depth += 1
            elif buf[i] == op:
                if depth == 0:
                    s = i
                    break
                depth -= 1
            i -= 1
        if s < 0:
            s = buf.find(op, cur, line_end(buf, cur))
            if s < 0:
                return None
    depth, e = 0, -1
    for i in range(s + 1, n):
        if buf[i] == op:
            depth += 1
        elif buf[i] == cl:
            if depth == 0:
                e = i
                break
            depth -= 1
    if e < 0 or e < cur:
        return None
    return (s, e + 1) if around else (s + 1, e)


def vim_text_object(buf, cur, around, obj, count=1):
    """(start, end, linewise) half-open range of a vim text object, or None."""
    if obj in ("w", "W"):
        rng = _vim_word_object(buf, cur, around, obj == "W", count)
    elif obj in ('"', "'", "`"):
        rng = _vim_quote_object(buf, cur, obj, around)
    elif obj in _VIM_BRACKETS:
        rng = _vim_bracket_object(buf, cur, _VIM_BRACKETS[obj], around)
    elif obj == "p":
        return _vim_paragraph_object(buf, cur, around)
    else:
        return None
    return None if rng is None else (rng[0], rng[1], False)
