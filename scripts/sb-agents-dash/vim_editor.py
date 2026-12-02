# Part of scripts/sb-agents-dash.py: VimEditor.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class VimEditor:
    """Modal editing state machine mirroring Claude Code's vim mode.

    Pure: callers feed one character at a time and read back buf / cur /
    mode. feed() returns an action string for things the host must do
    ("history_prev", "history_next", "help", "search", "cancel", "oldest", "newest")
    or None.
    """

    def __init__(self, buf="", cur=0, multiline=True, remaps=None):
        self.buf = buf
        self.cur = cur
        self.multiline = multiline
        self.remaps = dict(remaps or {})
        self.mode = "insert"
        self.pending = ""
        self.register = ""
        self.register_linewise = False
        self.last_find = None
        self.last_change = None
        self.undo = []
        self.redo = []
        self.anchor = 0
        self.remap_pending = None
        self.remap_time = 0.0
        self.want = None
        self._next_want = None
        self._last_cur = cur
        self._typed = ""
        self._ins_count = None
        self._ins_cur = None
        self._black_hole = False
        self._keep_black_hole = False
        self._op_motion_pos = 0
        self._insert_snap = False
        self._rec = None
        self._replaying = False

    # ── public helpers ────────────────────────────────────────────────

    def mode_tag(self):
        return {
            "insert": "INSERT", "normal": "NORMAL",
            "visual": "VISUAL", "vline": "V-LINE",
        }[self.mode]

    def clamp_normal(self):
        if self.mode == "insert":
            return
        n = len(self.buf)
        self.cur = max(0, min(self.cur, n))
        if n == 0:
            self.cur = 0
            return
        ls, le = line_start(self.buf, self.cur), line_end(self.buf, self.cur)
        top = le if self.mode in ("visual", "vline") else max(ls, le - 1)
        self.cur = min(self.cur, top)

    def selection(self):
        if self.mode not in ("visual", "vline"):
            return None
        s, e, _ = self._visual_range()
        return s, e

    def insert_text(self, text):
        self._restart_insert_if_moved()
        if not self.multiline:
            text = text.replace("\n", "")
            if not text:
                return
        if self.mode != "insert" or not self._insert_snap:
            self._snap()
            self._insert_snap = self.mode == "insert"
        if self.mode == "insert" and len(text) == 1 and self.remaps \
                and not self._replaying:
            if self._try_remap(text):
                return
        self.buf = self.buf[:self.cur] + text + self.buf[self.cur:]
        self.cur += len(text)
        if self.mode == "insert":
            self._typed += text
            if self._rec is not None:
                self._rec[1] += text
        self._ins_cur = self.cur

    def begin_edit(self):
        if self.mode == "insert" and not self._insert_snap:
            self._snap()
            self._insert_snap = True

    def set_text(self, buf, cur):
        self._snap()
        self.buf, self.cur = buf, cur

    def feed(self, key):
        res = self._feed(key)
        self._last_cur = self.cur
        return res

    def _feed(self, key):
        if self.mode == "insert":
            if key == "\x1b":
                self._escape_insert()
            elif key == "\x7f":
                self._insert_backspace()
            elif key == "\x17":
                self._insert_delete_word()
            else:
                self.insert_text(key)
            return None
        if self.cur != self._last_cur:
            self.want = None
        if key == "\x1b":
            if self.pending:
                self.pending = ""
                return None
            if self.mode != "normal":
                self.mode = "normal"
                self.clamp_normal()
                return None
            return "cancel"
        self.pending += key
        self._next_want = None
        self._keep_black_hole = False
        if self.mode == "normal":
            res = self._normal(self.pending)
        else:
            res = self._visual(self.pending)
        if res is _VIM_WAIT:
            return None
        self.pending = ""
        self.want = self._next_want
        if not self._keep_black_hole:
            self._black_hole = False
        self.clamp_normal()
        return res

    # ── insert mode ───────────────────────────────────────────────────

    def _untype(self, k):
        self._typed = self._typed[:max(0, len(self._typed) - k)]
        if self._rec is not None and self._rec[1]:
            self._rec[1] = self._rec[1][:max(0, len(self._rec[1]) - k)]

    def _restart_insert_if_moved(self):
        if self._ins_cur is not None and self.cur != self._ins_cur:
            self._typed = ""
            self._ins_count = None
            if self._rec is not None:
                self._rec[1] = ""

    def _insert_backspace(self):
        self._restart_insert_if_moved()
        self.begin_edit()
        self.remap_pending = None
        if self.cur <= 0:
            return
        self.buf = self.buf[:self.cur - 1] + self.buf[self.cur:]
        self.cur -= 1
        self._untype(1)
        self._ins_cur = self.cur

    def _insert_delete_word(self):
        self._restart_insert_if_moved()
        self.begin_edit()
        self.remap_pending = None
        buf, cur = delete_word_left(self.buf, self.cur)
        removed = self.cur - cur
        self.buf, self.cur = buf, cur
        self._untype(removed)
        self._ins_cur = self.cur

    def _try_remap(self, ch):
        now = time.monotonic()
        pend = self.remap_pending
        self.remap_pending = None
        if pend and now - self.remap_time <= _VIM_REMAP_WINDOW \
                and self.remaps.get(pend + ch) == "<Esc>" \
                and self.cur > 0 and self.buf[self.cur - 1] == pend:
            self.buf = self.buf[:self.cur - 1] + self.buf[self.cur:]
            self.cur -= 1
            self._untype(1)
            if self.undo and self.undo[-1][0] == self.buf:
                self.undo.pop()
            self._escape_insert()
            return True
        if any(k[0] == ch for k in self.remaps):
            self.buf = self.buf[:self.cur] + ch + self.buf[self.cur:]
            self.cur += 1
            self._typed += ch
            if self._rec is not None:
                self._rec[1] += ch
            self._ins_cur = self.cur
            self.remap_pending = ch
            self.remap_time = now
            return True
        return False

    def _repeat_counted_insert(self):
        if self._ins_count is None or not self._typed:
            return
        kind, cnt = self._ins_count
        typed = self._typed
        for _ in range(cnt - 1):
            b = self.buf
            if kind in "oO" and self.multiline:
                le = line_end(b, self.cur)
                self.buf = b[:le] + "\n" + typed + b[le:]
                self.cur = le + 1 + len(typed)
            else:
                self.buf = b[:self.cur] + typed + b[self.cur:]
                self.cur += len(typed)

    def _escape_insert(self):
        self._repeat_counted_insert()
        self._ins_count = None
        self.mode = "normal"
        self.remap_pending = None
        self._insert_snap = False
        if self._rec is not None:
            self.last_change = (self._rec[0], self._rec[1])
            self._rec = None
        if self.cur > line_start(self.buf, self.cur):
            self.cur -= 1
        self.clamp_normal()

    def _begin_insert(self, snapped):
        self.mode = "insert"
        self._insert_snap = snapped
        self.remap_pending = None
        self._typed = ""
        self._ins_count = None
        self._ins_cur = self.cur

    # ── undo / registers ──────────────────────────────────────────────

    def _snap(self):
        self.undo.append((self.buf, self.cur))
        if len(self.undo) > _VIM_UNDO_MAX:
            del self.undo[0]
        self.redo.clear()

    def _set_reg(self, text, linewise):
        if self._black_hole:
            return
        if not self.multiline:
            text, linewise = text.replace("\n", ""), False
        self.register, self.register_linewise = text, linewise

    def _record(self, keys):
        if self._replaying:
            return
        if self.mode == "insert":
            self._rec = [keys, ""]
        else:
            self.last_change = (keys, "")
            self._rec = None

    def _record_visual(self, meta, keys):
        self._record(("\x00visual",) + meta + (keys,))

    # ── motions ───────────────────────────────────────────────────────

    def _line_number_start(self, num):
        b, pos = self.buf, 0
        for _ in range(max(0, num - 1)):
            le = line_end(b, pos)
            if le >= len(b):
                break
            pos = le + 1
        return pos

    def _find(self, kind, ch, cnt, repeat=False):
        b, c = self.buf, self.cur
        ls, le = line_start(b, c), line_end(b, c)
        if kind in "ft":
            p = c
            if repeat and kind == "t" and b[c + 1:c + 2] == ch:
                p = c + 1
            for _ in range(cnt):
                p = b.find(ch, p + 1, le)
                if p < 0:
                    return None
            return (p if kind == "f" else p - 1), "incl"
        p = c
        if repeat and kind == "T" and c > ls and b[c - 1] == ch:
            p = c - 1
        for _ in range(cnt):
            p = b.rfind(ch, ls, p)
            if p < 0:
                return None
        return (p if kind == "F" else p + 1), "excl"

    def _vertical(self, k, cnt, vis):
        b, c = self.buf, self.cur
        ls = line_start(b, c)
        want = self.want if self.want is not None else c - ls
        t_ls = ls
        for _ in range(cnt):
            if k == "j":
                e = line_end(b, t_ls)
                if e >= len(b):
                    break
                t_ls = e + 1
            else:
                if t_ls == 0:
                    break
                t_ls = line_start(b, t_ls - 1)
        self._next_want = want
        if t_ls == ls:
            return c
        t_le = line_end(b, t_ls)
        if want >= _VIM_EOL and vis:
            return t_le
        return min(t_ls + want, max(t_ls, t_le - 1))

    def _motion(self, m, count, op):
        """(target, kind) with kind in excl/incl/line, or None if invalid."""
        b, c = self.buf, self.cur
        n = len(b)
        ls, le = line_start(b, c), line_end(b, c)
        cnt = count or 1
        k = m[0]
        vis = self.mode in ("visual", "vline")
        if k == "h" or k == "\x7f":
            return max(ls, c - cnt), "excl"
        if k in "l ":
            return min(c + cnt, le if (op or vis) else max(ls, le - 1)), "excl"
        if k in "jk":
            return self._vertical(k, cnt, vis), "line"
        if k in "wW":
            big = k == "W"
            t = c
            for i in range(cnt):
                t = vim_word_forward(b, t, big, eol=bool(op) and i == cnt - 1)
            return t, "excl"
        if k in "eE":
            t = c
            for _ in range(cnt):
                t = vim_word_end(b, t, k == "E")
            return t, "incl"
        if k in "bB":
            t = c
            for _ in range(cnt):
                t = vim_word_back(b, t, k == "B")
            return t, "excl"
        if m in ("ge", "gE"):
            t = c
            for _ in range(cnt):
                t = vim_word_end_back(b, t, m == "gE")
            return t, "incl"
        if k == "0":
            return ls, "excl"
        if k == "$":
            t_ls = ls
            for i in range(cnt - 1):
                e = line_end(b, t_ls)
                if e >= n:
                    if i == 0:
                        return None
                    break
                t_ls = e + 1
            t_le = line_end(b, t_ls)
            if op:
                return t_le, "eol"
            self._next_want = _VIM_EOL
            return (t_le if vis else max(t_ls, t_le - 1)), "excl"
        if k == "^":
            return _vim_first_nonblank(b, c), "excl"
        if k == "G" or m == "gg":
            if k == "G":
                pos = line_start(b, n) if count is None else self._line_number_start(count)
            else:
                pos = self._line_number_start(count or 1)
            return _vim_first_nonblank(b, pos), "line"
        if k in "{}":
            return vim_paragraph_motion(b, c, cnt, k == "}")
        if k in "fFtT" and len(m) == 2:
            self.last_find = (k, m[1])
            return self._find(k, m[1], cnt)
        if k in ";,":
            if not self.last_find:
                return None
            kind, ch = self.last_find
            if k == ",":
                kind = kind.swapcase()
            return self._find(kind, ch, cnt, repeat=True)
        return None

    def _op_target(self, key, m, count):
        """Range (s, e, linewise) for operator `key` + motion `m`."""
        b, c = self.buf, self.cur
        self._op_motion_pos = c
        if key == "c" and m in ("w", "W") and c < len(b) and not b[c].isspace():
            big = m == "W"
            t = c
            for i in range(count or 1):
                at_end = (
                    t + 1 >= len(b)
                    or _vim_class(b[t + 1], big) != _vim_class(b[t], big)
                )
                if i == 0 and at_end:
                    continue
                t = vim_word_end(b, t, big)
            return c, min(len(b), t + 1), False
        res = self._motion(m, count, True)
        if res is None:
            return None
        t, kind = res
        if t == c and m[0] in "jkhbB\x7f":
            return None
        if kind == "line":
            self._op_motion_pos = t
            return min(c, t), max(c, t), True
        lo, hi = min(c, t), max(c, t)
        if kind == "incl":
            return lo, min(len(b), hi + 1), False
        if kind == "eol":
            return lo, hi, False
        if hi > lo and b[hi - 1] == "\n":
            in_indent = not b[line_start(b, lo):lo].strip(" \t")
            self._op_motion_pos = t
            return lo, hi - 1, in_indent
        return lo, hi, False

    # ── operators ─────────────────────────────────────────────────────

    def _apply_op(self, op, s, e, linewise, visual=False):
        b = self.buf
        n = len(b)
        if op in _VIM_CASE_OPS:
            if linewise:
                s, e = line_start(b, s), line_end(b, e)
            seg = b[s:e]
            seg = seg.lower() if op == "gu" else (
                seg.upper() if op == "gU" else seg.swapcase())
            self._snap()
            self.buf = b[:s] + seg + b[e:]
            self.cur = s
            return
        if (op == "d" and not linewise and not visual and "\n" in b[s:e]
                and not b[line_start(b, s):s].strip(" \t")
                and not b[e:line_end(b, e - 1)].strip(" \t")):
            e, linewise = e - 1, True
        if linewise:
            s, e = line_start(b, s), line_end(b, e)
            if op == "c":
                self._snap()
                self._set_reg(b[s:e] + "\n", True)
                self.buf = b[:s] + b[e:]
                self.cur = s
                self._begin_insert(True)
                return
            incl_nl = e < n
            self._set_reg(b[s:e + 1] if incl_nl else b[s:e] + "\n", True)
            if op == "y":
                col = self.cur - line_start(b, self.cur)
                self.cur = min(s + col, line_end(b, s))
                return
            self._snap()
            if incl_nl:
                nb, cur = b[:s] + b[e + 1:], s
            elif s > 0:
                nb = b[:s - 1]
                cur = line_start(nb, s - 1)
            else:
                nb, cur = "", 0
            self.buf = nb
            self.cur = _vim_first_nonblank(nb, cur) if nb else 0
            return
        self._set_reg(b[s:e], False)
        if op == "y":
            self.cur = s
            return
        self._snap()
        self.buf = b[:s] + b[e:]
        self.cur = s
        if op == "c":
            self._begin_insert(True)

    def _indent_lines(self, first, last, dedent, times=1):
        b = self.buf
        s = line_start(b, first)
        lines = b[s:line_end(b, last)].split("\n")
        for _ in range(times):
            out = []
            for ln in lines:
                if dedent:
                    if ln.startswith("\t"):
                        ln = ln[1:]
                    else:
                        strip = len(ln) - len(ln.lstrip(" "))
                        ln = ln[min(strip, len(_VIM_INDENT)):]
                elif ln:
                    ln = _VIM_INDENT + ln
                out.append(ln)
            lines = out
        self._snap()
        self.buf = b[:s] + "\n".join(lines) + b[line_end(b, last):]
        self.cur = _vim_first_nonblank(self.buf, s)

    def _join(self, count, spaces=True):
        snapped = False
        for _ in range(max(1, count - 1)):
            b = self.buf
            le = line_end(b, self.cur)
            if le >= len(b):
                return
            if not snapped:
                self._snap()
                snapped = True
            if not spaces:
                self.buf = b[:le] + b[le + 1:]
                self.cur = le
                continue
            j = le + 1
            while j < len(b) and b[j] in " \t":
                j += 1
            no_space = (
                j >= len(b) or b[j] in "\n)"
                or le == line_start(b, le) or b[le - 1] in " \t"
            )
            self.buf = b[:le] + ("" if no_space else " ") + b[j:]
            self.cur = le

    # ── normal mode ───────────────────────────────────────────────────

    @staticmethod
    def _split_count(p):
        i = 0
        while i < len(p) and p[i].isdigit() and not (p[i] == "0" and i == 0):
            i += 1
        return (int(p[:i]) if i else None), p[i:]

    def _normal(self, p):
        c1, rest = self._split_count(p)
        if not rest:
            return _VIM_WAIT
        k = rest[0]
        if k in _VIM_NORMAL_PREFIX:
            if len(rest) < 2:
                return _VIM_WAIT
            if k == '"':
                self._black_hole = rest[1] == "_"
                self._keep_black_hole = True
            return None
        if k in "dcy><":
            return self._normal_operator(p, k, c1, rest[1:])
        cnt = c1 or 1
        if k in "fFtTr" and len(rest) < 2:
            return _VIM_WAIT
        if k == "g":
            if len(rest) < 2:
                return _VIM_WAIT
            g2 = rest[:2]
            if g2 in _VIM_CASE_OPS:
                return self._normal_operator(p, g2, c1, rest[2:])
            if g2 == "gJ":
                if self.multiline:
                    self._join(max(2, cnt), spaces=False)
                    self._record(p)
                return None
            if g2 not in ("gg", "ge", "gE"):
                return None
        if k in _VIM_MOTION_KEYS:
            t = self._motion(rest, c1, False)
            if t is None:
                return None
            if k in "jk" and t[0] == self.cur:
                return "history_next" if k == "j" else "history_prev"
            self.cur = t[0]
            return None
        if k == "D" or k == "C":
            return self._normal((str(c1) if c1 else "") + k.lower() + "$")
        if k == "Y":
            return self._normal((str(c1) if c1 else "") + "yy")
        if k == "?":
            return "help"
        if k == "/":
            return "search"
        if k == "v" or k == "V":
            self.anchor = self.cur
            self.mode = "visual" if k == "v" else "vline"
            return None
        if k == "u":
            if not self.undo:
                return "oldest"
            self.redo.append((self.buf, self.cur))
            self.buf, self.cur = self.undo.pop()
            return None
        if k == "\x12":  # Ctrl-R
            if not self.redo:
                return "newest"
            self.undo.append((self.buf, self.cur))  # not _snap(): must keep the redo stack
            if len(self.undo) > _VIM_UNDO_MAX:
                del self.undo[0]
            self.buf, self.cur = self.redo.pop()
            return None
        if k == ".":
            self._repeat(c1)
            return None
        return self._normal_edit(p, k, c1, cnt, rest)

    def _repeat(self, count=None):
        if not self.last_change:
            return
        keys, ins = self.last_change
        if isinstance(keys, tuple):
            self._repeat_visual(keys, ins)
            return
        if count:
            keys = str(count) + keys.lstrip("0123456789")
            self.last_change = (keys, ins)
        self.pending = ""
        self._replaying = True
        try:
            for ch in keys:
                self.feed(ch)
            if self.mode == "insert":
                if ins:
                    self.insert_text(ins)
                self.feed("\x1b")
        finally:
            self._replaying = False

    def _repeat_visual(self, keys, ins):
        _, mode, nlines, ncols, opkeys = keys
        b, c = self.buf, self.cur
        lines = _vim_lines(b)
        ts, te = lines[min(b.count("\n", 0, c) + nlines, len(lines) - 1)]
        if mode == "vline":
            self.cur = min(ts + c - line_start(b, c), max(ts, te - 1))
        elif nlines == 0:
            self.cur = min(c + ncols, line_end(b, c))
        else:
            self.cur = min(ts + ncols, te)
        self.anchor = c
        self.mode = mode
        self.pending = ""
        self._replaying = True
        try:
            for ch in opkeys:
                self.feed(ch)
            if self.mode == "insert":
                if ins:
                    self.insert_text(ins)
                self.feed("\x1b")
        finally:
            self._replaying = False

    def _normal_edit(self, p, k, c1, cnt, rest):
        b, c = self.buf, self.cur
        n = len(b)
        ls, le = line_start(b, c), line_end(b, c)
        if k == "x":
            if c >= le:
                return None
            self._apply_op("d", c, min(le, c + cnt), False)
            self._record(p)
        elif k == "X":
            d = min(cnt, c - ls)
            if d <= 0:
                return None
            self._apply_op("d", c - d, c, False)
            self._record(p)
        elif k == "r":
            ch = rest[1]
            if c + cnt > le or (ch == "\n" and not self.multiline):
                return None
            self._snap()
            self.buf = b[:c] + ch * cnt + b[c + cnt:]
            self.cur = c + cnt - 1
            self._record(p)
        elif k == "s":
            self._apply_op("c", c, min(le, c + cnt), False)
            self._record(p)
        elif k == "S":
            return self._normal((str(c1) if c1 else "") + "cc")
        elif k in "iIaA":
            if k == "I":
                i = ls
                while i < le and b[i] in " \t":
                    i += 1
                self.cur = i
            elif k == "a":
                self.cur = min(c + 1, le) if le > ls else c
            elif k == "A":
                self.cur = le
            self._begin_insert(False)
            self._ins_count = (k, cnt) if cnt > 1 else None
            self._record(p)
        elif k in "oO":
            self._snap()
            if self.multiline:
                if k == "o":
                    self.buf = b[:le] + "\n" + b[le:]
                    self.cur = le + 1
                else:
                    self.buf = b[:ls] + "\n" + b[ls:]
                    self.cur = ls
            else:
                self.cur = le if k == "o" else ls
            self._begin_insert(True)
            self._ins_count = (k, cnt) if cnt > 1 else None
            self._record(p)
        elif k in "pP":
            self._paste(k, cnt)
            self._record(p)
        elif k == "J":
            if not self.multiline:
                return None
            self._join(max(2, cnt))
            self._record(p)
        elif k == "~":
            if c >= le:
                return None
            e = min(le, c + cnt)
            self._snap()
            self.buf = b[:c] + b[c:e].swapcase() + b[e:]
            self.cur = min(e, max(ls, le - 1))
            self._record(p)
        else:
            return None
        return None

    def _paste(self, k, cnt):
        b, c = self.buf, self.cur
        reg = self.register
        if not reg:
            return
        ls, le = line_start(b, c), line_end(b, c)
        self._snap()
        if self.register_linewise:
            body = reg[:-1] if reg.endswith("\n") else reg
            if k == "p":
                ins = ("\n" + body) * cnt
                self.buf = b[:le] + ins + b[le:]
                self.cur = _vim_first_nonblank(self.buf, le + 1)
            else:
                ins = (body + "\n") * cnt
                self.buf = b[:ls] + ins + b[ls:]
                self.cur = _vim_first_nonblank(self.buf, ls)
            return
        pos = c + 1 if (k == "p" and le > ls) else c
        ins = reg * cnt
        self.buf = b[:pos] + ins + b[pos:]
        self.cur = pos if "\n" in ins else pos + len(ins) - 1

    def _normal_operator(self, p, op, c1, tail):
        j = 0
        while j < len(tail) and tail[j].isdigit() and not (
                tail[j] == "0" and j == 0):
            j += 1
        c2 = int(tail[:j]) if j else None
        mot = tail[j:]
        if not mot:
            return _VIM_WAIT
        count = (c1 or 1) * (c2 or 1) if (c1 or c2) else None
        b, c = self.buf, self.cur
        if mot == op[-1]:
            first = c
            last = c
            if (count or 1) > 1 and line_start(b, line_down(b, c)) == line_start(b, c):
                return None
            for _ in range((count or 1) - 1):
                nxt = line_down(b, last)
                if line_start(b, nxt) == line_start(b, last):
                    break
                last = nxt
            if op in (">", "<"):
                self._indent_lines(first, last, op == "<")
            else:
                self._apply_op(op, first, last, True)
            if op != "y":
                self._record(p)
            return None
        shift = op in (">", "<")
        if mot[0] in "ia":
            if len(mot) < 2:
                return _VIM_WAIT
            rng = vim_text_object(b, c, mot[0] == "a", mot[1], count or 1)
            if rng is None:
                return None
            if shift:
                self._indent_lines(rng[0], max(rng[0], rng[1] - 1), op == "<")
            else:
                self._apply_op(op, rng[0], rng[1], rng[2])
                if op == "y" and rng[2]:
                    self.cur = rng[0]
        else:
            if mot[0] in "fFtT" and len(mot) < 2:
                return _VIM_WAIT
            if mot[0] == "g" and len(mot) < 2:
                return _VIM_WAIT
            tgt = self._op_target(op, mot, count)
            if tgt is None:
                return None
            if shift:
                last = tgt[1] if tgt[2] else max(tgt[0], tgt[1] - 1)
                self._indent_lines(tgt[0], last, op == "<")
            else:
                self._apply_op(op, tgt[0], tgt[1], tgt[2])
                if op == "y" and tgt[2] and self._op_motion_pos < c:
                    self.cur = self._op_motion_pos
        if op != "y":
            self._record(p)
        return None

    # ── visual mode ───────────────────────────────────────────────────

    def _visual_range(self):
        b = self.buf
        lo, hi = min(self.anchor, self.cur), max(self.anchor, self.cur)
        if self.mode == "vline":
            return line_start(b, lo), line_end(b, hi), True
        return lo, min(len(b), hi + 1), False

    def _visual_meta(self, lo, hi):
        nlines = self.buf.count("\n", lo, hi)
        if self.mode == "vline":
            return (self.mode, nlines, 0)
        ncols = hi - lo if nlines == 0 else hi - line_start(self.buf, hi)
        return (self.mode, nlines, ncols)

    def _visual(self, p):
        c1, rest = self._split_count(p)
        if not rest:
            return _VIM_WAIT
        k = rest[0]
        if (k in _VIM_VISUAL_PREFIX or k in "fFtTrgia") and len(rest) < 2:
            return _VIM_WAIT
        if k in _VIM_VISUAL_PREFIX:
            if k == '"':
                self._black_hole = rest[1] == "_"
                self._keep_black_hole = True
            return None
        if k == "g":
            g2 = rest[:2]
            if g2 in _VIM_CASE_OPS:
                k = g2[1]
            elif g2 not in ("gg", "ge", "gE"):
                return None
        b = self.buf
        if k in "ia":
            rng = vim_text_object(b, self.cur, k == "a", rest[1], c1 or 1)
            if rng is not None and rng[1] > rng[0]:
                if rng[2]:
                    self.mode = "vline"
                    self.anchor, self.cur = rng[0], line_start(b, rng[1])
                else:
                    self.mode = "visual"
                    self.anchor, self.cur = rng[0], rng[1] - 1
            return None
        if k in _VIM_MOTION_KEYS:
            t = self._motion(rest, c1, False)
            if t is not None:
                self.cur = t[0]
            return None
        if k == "o":
            self.anchor, self.cur = self.cur, self.anchor
            return None
        if k in "vV":
            target = "visual" if k == "v" else "vline"
            self.mode = "normal" if self.mode == target else target
            return None
        s, e, linewise = self._visual_range()
        lo, hi = min(self.anchor, self.cur), max(self.anchor, self.cur)
        meta = self._visual_meta(lo, hi)
        ls_, le_ = line_start(b, lo), line_end(b, hi)
        record = True
        if k in "dx":
            self.mode = "normal"
            self._apply_op("d", s, e, linewise, visual=True)
        elif k in "DX":
            self.mode = "normal"
            self._apply_op("d", ls_, le_, True)
        elif k in "yY":
            record = False
            if k == "Y":
                s, e, linewise = ls_, le_, True
            self.mode = "normal"
            self._apply_op("y", s, e, linewise)
            self.cur = s
        elif k in "cs":
            self.mode = "normal"
            self._apply_op("c", s, e, linewise)
        elif k in "CSR":
            self.mode = "normal"
            self._apply_op("c", ls_, le_, True)
        elif k == "p":
            self._visual_paste(s, e, linewise)
        elif k == "r":
            self.mode = "normal"
            if rest[1] == "\n" and not self.multiline:
                return None
            self._snap()
            rep = "".join(ch if ch == "\n" else rest[1] for ch in b[s:e])
            self.buf = b[:s] + rep + b[e:]
            self.cur = s
        elif k in "~uU":
            self._snap()
            seg = b[s:e]
            seg = seg.swapcase() if k == "~" else (
                seg.lower() if k == "u" else seg.upper())
            self.buf = b[:s] + seg + b[e:]
            self.cur, self.mode = s, "normal"
        elif k in "<>":
            self.mode = "normal"
            self._indent_lines(s, max(s, e - 1) if not linewise else e,
                               k == "<", c1 or 1)
        elif k == "J":
            self.mode = "normal"
            if self.multiline:
                joinable = line_end(b, s) < len(b)
                if joinable or not self._replaying:
                    self.cur = s
                if joinable:
                    self._join(max(2, b.count("\n", lo, hi) + 1))
        else:
            return None
        if record:
            self._record_visual(meta, p)
        return None

    def _visual_paste(self, s, e, linewise):
        b = self.buf
        reg, reg_lw = self.register, self.register_linewise
        if not reg:
            self.mode = "normal"
            return
        self._snap()
        old = b[s:e]
        self._set_reg(old + ("\n" if linewise else ""), linewise)
        if reg_lw and not linewise:
            body = reg[:-1] if reg.endswith("\n") else reg
            self.buf = b[:s] + "\n" + body + "\n" + b[e:]
            self.cur = _vim_first_nonblank(self.buf, s + 1)
            self.mode = "normal"
            return
        text = reg.rstrip("\n") if (reg_lw or linewise) else reg
        self.buf = b[:s] + text + b[e:]
        if linewise:
            self.cur = _vim_first_nonblank(self.buf, s)
        else:
            self.cur = s + max(0, len(text) - 1) if text else s
        self.mode = "normal"
