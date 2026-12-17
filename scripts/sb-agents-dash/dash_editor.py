# Part of scripts/sb-agents-dash.py: prompt editor.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashEditorMixin:
    # Visible height cap for the multiline editor box.
    MAX_EDIT_LINES = 8

    def _skills(self):
        """Lazily discovered slash-command names for autocompletion."""
        if getattr(self, "_skills_cache", None) is None:
            self._skills_cache = sorted(
                set(discover_skills()) | set(BUILTIN_COMMANDS)
            )
        return self._skills_cache

    def _skill_hints(self):
        """Lazily discovered {name: argument_hint} map for the popup."""
        if getattr(self, "_skill_hints_cache", None) is None:
            self._skill_hints_cache = {
                **BUILTIN_COMMANDS, **discover_skill_hints(),
            }
        return self._skill_hints_cache

    def _arg_hint_ghost(self, buf):
        """Ghost text for a completed /skill invocation, or empty string."""
        m = re.match(r"^/(\S+)\s*$", buf)
        if not m:
            return ""
        name = m.group(1)
        hint, _ = self._skill_hints().get(name, ("", ""))
        if not hint:
            return ""
        pad = "" if buf.endswith(" ") else " "
        return pad + hint

    def _editor_width(self):
        """Text columns available in the multiline editor box."""
        _, w = self.scr.getmaxyx()
        return max(10, w - 4)  # 2-col indent + right margin

    def _edit_text(
        self, label, multiline=False, allow_empty=False,
        required=False, confirm_cancel=False, hint="", initial="",
        complete_slash=False, allow_images=False, history=None,
        cancel_title="Cancel this new job?", editor_mode=None, mask=False,
        allow_templates=False, also_submit=(),
    ):
        """
        Full-featured text input with cursor editing. Returns the entered
        string (stripped), "" for a blank submit when allow_empty is set,
        or None when cancelled.

        Keys:
        - ←/→ move one char; alt-←/→ move one word; cmd-←/→ and
          shift-←/→ (also Home/End, Ctrl-A/E) jump to line start/end;
          Backspace/Delete edit at the cursor; alt-Backspace (or Ctrl-W)
          deletes the word before the cursor.
        - An escape sequence the editor doesn't recognise is shown in
          the flash line ("Unrecognised key: ESC…") so unusual terminal
          key encodings can be reported and mapped.
        - multiline: Enter (CR) submits; Shift-Enter inserts a newline.
          The editor pushes the kitty keyboard protocol (flag 1) while
          open so terminals with no Shift-Enter key mapping (iTerm2 ≥3.5
          once Claude Code stopped installing its LF mapping) send
          CSI 13;2u. Under that protocol arrows arrive as normal-mode
          CSI A-D, which terminfo lacks, so the editor decodes them itself.
          The legacy bare-LF mapping (the editor runs with
          nonl()), CSI 27;2;13~, ESC CR, Alt-Enter, Ctrl-J and Ctrl-N
          still insert a newline. Long lines soft-wrap at the box
          width and ↑/↓ move between visual rows.
        - required: a blank Enter is ignored instead of cancelling.
        - confirm_cancel: Esc asks "press y to discard" before returning
          None instead of cancelling immediately.
        - complete_slash: when the text starts with "/" and the cursor is
          in that first word, a popup lists matching skills/commands
          (see discover_skills). ↑/↓ pick, Tab or Enter accept (Enter
          submits once the word already is a listed name), Esc hides the
          popup until the word changes.
        - allow_templates: Ctrl-T opens the prompt-template picker and
          inserts the chosen template's text at the cursor.
        - Ctrl-S stashes the text (clears the box); on an empty box it
          restores the stash, like Claude Code. Kept for the dashboard's life.
        - also_submit: more key codes that submit like Enter (the view-name
          prompt passes Ctrl-S, so the save hotkey saves there too).
        - Ctrl-Y copies the whole text to the clipboard. Mouse reporting
          is off while the editor is open, so dragging over the box
          selects text the normal terminal way and Cmd-C copies it.
        - allow_images: Ctrl-V saves the clipboard image to a file and
          inserts an "[image: /path]" marker at the cursor (see
          clipboard_image_to_file); a paste that is just the path of an
          existing image file (a Finder drag-and-drop) becomes a marker
          too. Markers are highlighted in the box. _launch_job turns them
          into "[Image #N]" references for the job.
        - history: prompts, oldest first. ↑ in an empty box recalls the
          newest; while the recalled text is unmodified ↑/↓ (on its
          first/last visual row) step older/newer, and ↓ past the newest
          empties the box. Any edit leaves history browsing.
        - vim mode (Settings toggle, see resolve_editor_mode()): starts in INSERT;
          Esc enters NORMAL (see VimEditor) and Esc again cancels. Enter
          submits in every mode. Backspace/Ctrl-W in INSERT go through the
          engine (undoable, repeatable by `.`); NORMAL ignores the readline
          deletes. Single-line _input_prompt callers pass
          editor_mode="normal", so the pref only affects multiline editors.
        """
        buf, cur = initial, len(initial)
        mode_name = editor_mode if editor_mode is not None else resolve_editor_mode()
        vim = (
            VimEditor(initial, len(initial), multiline, remaps=vim_insert_remaps())
            if mode_name == "vim" else None
        )
        cursor_shape = 1
        hist_idx = hist_text = None
        ac_sel, ac_hidden_for = 0, None
        self._ac = None  # (candidates, selected) while the popup shows
        if not hasattr(self, "_ac_expand"):
            prefs = _load_dash_prefs()
            self._ac_expand = prefs.get("skill_desc_expanded", True)
        curses.curs_set(1)
        self._disable_mouse()
        if multiline:
            # The tty translates CR to LF by default, which makes Enter (CR)
            # and iTerm2's Shift-Enter mapping (bare LF) arrive as the same
            # byte. Turn that off so LF can mean newline and CR submit.
            curses.nonl()
            self._push_kitty_keys()
            self._keylog("multiline editor start (nonl)")
        submit_keys = (13, curses.KEY_ENTER) if multiline else (9, 10, 13, curses.KEY_ENTER)
        submit_keys += tuple(also_submit)  # checked before the keys' usual meaning

        def insert_at(text):
            nonlocal buf, cur
            if vim is None:
                buf = buf[:cur] + text + buf[cur:]
                cur += len(text)
                return
            vim.buf, vim.cur = buf, cur
            vim.insert_text(text)
            buf, cur = vim.buf, vim.cur

        def history_prev():
            nonlocal buf, cur, hist_idx, hist_text
            if history is not None and buf == "":
                if not history:
                    self.flash_msg = "No prior prompts"
                else:
                    hist_idx = len(history) - 1
                    buf = hist_text = history[hist_idx]
                    cur = len(buf)
                    self.flash_msg = self._history_flash(hist_idx, history)
                return True
            if hist_row == 0:
                if hist_idx == 0:
                    self.flash_msg = "Oldest prompt"
                else:
                    hist_idx -= 1
                    buf = hist_text = history[hist_idx]
                    cur = len(buf)
                    self.flash_msg = self._history_flash(hist_idx, history)
                return True
            return False

        def history_next():
            nonlocal buf, cur, hist_idx, hist_text
            if hist_row is None or hist_row != hist_last:
                return False
            if hist_idx == len(history) - 1:
                buf, cur, hist_idx, hist_text = "", 0, None, None
            else:
                hist_idx += 1
                buf = hist_text = history[hist_idx]
                cur = len(buf)
                self.flash_msg = self._history_flash(hist_idx, history)
            return True

        def snap_replaced_text(before):
            nonlocal buf, cur
            if buf != before:
                vim.buf, vim.cur = before, cur
                vim.set_text(buf, cur)
                vim.clamp_normal()
                buf, cur = vim.buf, vim.cur

        def recall(step):
            before = buf
            done = step()
            if done and vim is not None and vim.mode != "insert":
                snap_replaced_text(before)
            return done

        def vim_char(text):
            nonlocal buf, cur
            vim.buf, vim.cur = buf, cur
            if vim.mode == "insert":
                if text in ("\x7f", "\x17"):
                    vim.feed(text)
                else:
                    vim.insert_text(text)
                buf, cur = vim.buf, vim.cur
                return
            act = None
            for c in text:
                act = vim.feed(c) or act
            before = buf
            buf, cur = vim.buf, vim.cur
            if act == "history_prev":
                history_prev()
            elif act == "history_next":
                history_next()
            elif act == "help":
                self.flash_msg = (
                    "Vim NORMAL mode — Esc Esc cancels, Enter submits, i/a/o insert"
                )
            elif act == "search":
                self.flash_msg = (
                    "History search isn't available here — use ↑/k on an empty prompt"
                )
            elif act == "oldest":
                self.flash_msg = "Already at oldest change"
            elif act == "newest":
                self.flash_msg = "Already at newest change"
            if act in ("history_prev", "history_next"):
                snap_replaced_text(before)

        try:
            while True:
                cands = []
                draw_kw = {}
                if vim is not None:
                    vim.buf, vim.cur = buf, cur
                    vim.clamp_normal()
                    buf, cur = vim.buf, vim.cur
                    draw_kw = {
                        "mode_tag": vim.mode_tag(), "selection": vim.selection(),
                    }
                    want = 1 if vim.mode == "insert" else 2
                    if want != cursor_shape:
                        cursor_shape = want
                        try:
                            curses.curs_set(want)
                        except curses.error:
                            cursor_shape = 1
                token = (
                    slash_token(buf, cur)
                    if complete_slash and (vim is None or vim.mode == "insert")
                    else None
                )
                if token is not None and token != ac_hidden_for:
                    cands = match_skills(self._skills(), token)
                    ac_sel = min(ac_sel, max(0, len(cands) - 1))
                self._ac = (cands, ac_sel) if cands else None
                self._draw_editor(
                    label, buf, cur, multiline, hint, mask=mask, **draw_kw
                )
                ch = self._getch()
                if ch == -1:
                    try:
                        self._maybe_auto_refresh()
                        self._poll_mem_map()
                        Dashboard._poll_panel(self)
                        self._poll_awake()
                    except Exception:
                        pass
                    continue
                self._keylog(f"key ch={ch}")
                self.flash_msg = ""
                if ch == 27:
                    seq = self._read_escape_seq()
                    self._keylog(f"escape seq={seq!r}")
                    if seq == _PASTE_SEQ:
                        text = self._paste_buf or ""
                        self._paste_buf = None
                        img = pasted_image_path(text) if allow_images else None
                        if img:
                            buf, cur = insert_image_marker(buf, cur, img)
                            self.flash_msg = f"Attached image: {os.path.basename(img)}"
                            continue
                        if multiline:
                            text = text.replace("\r\n", "\n").replace("\r", "\n")
                        else:
                            text = text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
                        text = strip_control_chars(text)
                        nlines = text.count("\n")
                        insert_at(text)
                        if nlines > 0:
                            self.flash_msg = f"Pasted {nlines + 1} lines"
                        continue
                    decoded = self.decode_csi_key(seq)
                    if decoded is not None:
                        ch = decoded  # Ctrl+letter / Shift-Space under CSI-u: dispatch as the raw byte
                        if ch == 3:
                            raise KeyboardInterrupt  # the tty never saw ETX, so mirror _getch
                    elif (shifted := self.decode_shifted_key(seq)) is not None:
                        ch = shifted
                    elif (bare := self.decode_bare_key(seq)) is not None:
                        ch = bare  # terminfo lacks the normal-mode arrows the kitty protocol sends
                if vim is not None and vim.mode == "insert" and ch == curses.KEY_DC:
                    vim.buf, vim.cur = buf, cur
                    vim.begin_edit()
                hist_row = hist_last = None
                if history is not None and hist_idx is not None and buf == hist_text:
                    segs = wrap_segments(buf, self._editor_width())
                    hist_row, _ = cursor_rowcol(buf, segs, cur)
                    hist_last = len(segs) - 1
                if cands and ch in (curses.KEY_DOWN, curses.KEY_UP):
                    ac_sel = (ac_sel + (1 if ch == curses.KEY_DOWN else -1)) % len(cands)
                    continue
                if cands and ch == 4:  # Ctrl-D
                    self._ac_expand = not self._ac_expand
                    continue
                if cands and (ch == 9 or (
                        ch in submit_keys and token not in cands)):
                    # Accept the highlighted completion: replace the
                    # slash word with "/name " and continue editing.
                    end = re.match(r"/\S*", buf).end()
                    buf = "/" + cands[ac_sel] + " " + buf[end:].lstrip(" ")
                    cur = len(cands[ac_sel]) + 2
                    ac_sel = 0
                    continue
                if ch == 27:
                    # Replay a batched Esc + NORMAL keys ("Esc 0dw") one at a time;
                    # ESC b/f are iTerm2's ⌥←/⌥→, so they stay alt chords like ⌥⌫/⌥⏎.
                    if seq and vim is not None and seq[0] not in "[O" and not (
                        seq.startswith("<")
                        or seq in ("\x7f", "\x08", "\r", "\n", "b", "B", "f", "F")
                    ):
                        for code in reversed(self._esc_codes):
                            curses.ungetch(code)
                        seq = ""
                    elif seq.startswith("\x1b"):
                        seq = ""
                    alt = self.decode_alt_key(seq)
                    if seq == "" and cands:
                        ac_hidden_for = token  # hide popup, keep editing
                        continue
                    if seq == "" and vim is not None:
                        vim.buf, vim.cur = buf, cur
                        act = vim.feed("\x1b")
                        buf, cur = vim.buf, vim.cur
                        if act != "cancel":
                            continue
                        self._flush_keys()
                    if seq == "":
                        if not confirm_cancel or buf.strip() == "" or (initial and buf == initial):
                            self._flush_keys()
                            return None
                        if self._confirm(
                            cancel_title,
                            ["Your input will be discarded."],
                        ):
                            self._flush_keys()
                            return None
                    # Modified arrows ncurses didn't translate, in xterm
                    # CSI 1;<mod>D/C form: 2=shift, 3=alt/option,
                    # 9=cmd (iTerm2 reports ⌘ as the meta bit). ESC b/f
                    # are the readline-style alt keys.
                    elif (seq in ("b", "B") or seq.endswith("3D")
                            or alt in (ord("b"), ord("B"))):
                        cur = word_left(buf, cur)
                    elif (seq in ("f", "F") or seq.endswith("3C")
                            or alt in (ord("f"), ord("F"))):
                        cur = word_right(buf, cur)
                    elif seq.endswith(("2D", "9D", "<KEY_HOME>")) or seq in (
                            "[H", "OH", "[1~", "[7~"):
                        cur = line_start(buf, cur)  # shift/cmd-←, Home
                    elif seq.endswith(("2C", "9C", "<KEY_END>")) or seq in (
                            "[F", "OF", "[4~", "[8~"):
                        cur = line_end(buf, cur)  # shift/cmd-→, End
                    elif vim is not None and vim.mode != "insert" and (
                        seq in ("\x7f", "\x08", "<KEY_BACKSPACE>")
                        or seq.endswith(("27;2;127~", "127;2u"))
                        or alt in (127, 8)
                    ):
                        pass  # readline deletes would bypass vim's undo
                    elif seq in ("\x7f", "\x08", "<KEY_BACKSPACE>") or alt in (127, 8):
                        buf, cur = delete_word_left(buf, cur)  # alt-⌫
                    elif seq.endswith(("27;2;127~", "127;2u")):
                        if cur > 0:  # shift-⌫ acts as plain backspace
                            buf = buf[:cur - 1] + buf[cur:]
                            cur -= 1
                    elif multiline and (
                        seq in ("\r", "\n", "OM")
                        or seq.endswith(("13;2u", "27;2;13~"))
                        or alt == 13
                    ):
                        # Shift-Enter / Alt-Enter → newline
                        insert_at("\n")
                    else:
                        shown = seq.replace("\x1b", "ESC")
                        self.flash_msg = f"Unrecognised key: ESC{shown!r}"
                elif ch in submit_keys:
                    val = buf.strip()
                    if val or allow_empty:
                        return val
                    if not required:
                        return None
                elif ch in (10, 14) and multiline:  # LF (Shift-Enter, Ctrl-J) or Ctrl-N: newline
                    insert_at("\n")
                elif ch == 15 and multiline:  # Ctrl-O: model/effort override
                    self._pop_kitty_keys()  # the picker's key loop only reads legacy keys
                    curses.nl()  # the editor runs under nonl(): Enter would be 13, pickers expect 10
                    if getattr(self, "_job_backend", "claude") == "devin":
                        m = self._action_pick_job_devin_model()
                        if m is not None:
                            self._job_model_override = m
                            self._job_effort_override = ""
                            self.flash_msg = f"Session override: {model_display_name(m)}"
                    elif getattr(self, "_job_editor_modes", False):
                        # A Claude job's prompt: the picker has a Mode list too
                        m, e, mode = self._action_pick_job_model_effort(
                            mode=self._job_launch_mode())
                        if m is not None:
                            self._job_model_override = m
                            self._job_effort_override = e
                            kept = self._pick_job_launch_mode(mode)
                            dn = model_display_name(m)
                            self.flash_msg = (
                                f"Job override: {dn} {e}, "
                                f"{job_mode_label(self._job_launch_mode())} mode"
                                + ("" if kept else " (bypass declined)"))
                    else:
                        m, e = self._action_pick_job_model_effort()
                        if m is not None:
                            self._job_model_override = m
                            self._job_effort_override = e
                            dn = model_display_name(m)
                            self.flash_msg = f"Job override: {dn} {e}"
                    if getattr(self, "_job_editor_base", None) is not None:
                        # A job's prompt: the title names its new picks
                        label = self._job_editor_label(self._job_editor_base)
                    curses.curs_set(1)
                    self._disable_mouse()
                    curses.nonl()
                    self._push_kitty_keys()
                elif ch == 20 and allow_templates:  # Ctrl-T: insert a prompt template
                    self._pop_kitty_keys()
                    curses.nl()
                    tpl = self._pick_prompt_template()
                    curses.curs_set(1)
                    self._disable_mouse()
                    curses.nonl()
                    self._push_kitty_keys()
                    if tpl is not None:
                        insert_at(tpl["text"])
                        hist_idx = hist_text = None
                        self.flash_msg = f"Inserted template: {tpl['name']}"
                elif ch == 22 and allow_images:  # Ctrl-V: attach clipboard image
                    buf, cur = self._attach_clipboard_image(buf, cur)
                elif ch == 19 and mask:
                    self.flash_msg = "Stash is off for secret fields"
                elif ch == 19:  # Ctrl-S: stash the draft; on an empty box restore it
                    stashed = getattr(self, "_prompt_stash", None)
                    if buf.strip():
                        self._prompt_stash = (buf, cur)
                        buf, cur = "", 0
                        self.flash_msg = "Stashed prompt (Ctrl-S again to restore)"
                    elif stashed:
                        buf, cur = stashed
                        self._prompt_stash = None
                        self.flash_msg = "Restored stashed prompt"
                    else:
                        self.flash_msg = "Nothing stashed"
                    hist_idx = hist_text = None
                    if vim is not None:
                        vim.set_text(buf, cur)
                elif ch == 25 and mask:
                    self.flash_msg = "Copy is off for secret fields"
                elif ch == 25:  # Ctrl-Y: copy the whole text
                    self._copy_editor_text(buf)
                elif ch == 23:  # Ctrl-W: delete word left
                    if vim is None:
                        buf, cur = delete_word_left(buf, cur)
                    elif vim.mode == "insert":
                        vim_char("\x17")
                elif ch == 18 and vim is not None and vim.mode != "insert":
                    vim_char("\x12")
                elif vim is not None and vim.mode != "insert" and ch in (
                        127, curses.KEY_BACKSPACE, 8, curses.KEY_LEFT,
                        curses.KEY_RIGHT, curses.KEY_DC):
                    vim_char({curses.KEY_RIGHT: "l", curses.KEY_DC: "x"}.get(ch, "h"))
                elif vim is not None and ch in (127, curses.KEY_BACKSPACE, 8):
                    vim_char("\x7f")
                elif ch in (127, curses.KEY_BACKSPACE, 8):
                    if cur > 0:
                        buf = buf[:cur - 1] + buf[cur:]
                        cur -= 1
                elif ch == curses.KEY_DC:
                    if cur < len(buf):
                        buf = buf[:cur] + buf[cur + 1:]
                elif ch == curses.KEY_LEFT:
                    cur = max(0, cur - 1)
                elif ch == curses.KEY_RIGHT:
                    cur = min(len(buf), cur + 1)
                elif ch in (curses.KEY_SLEFT, curses.KEY_HOME, 1):
                    cur = line_start(buf, cur)
                elif ch in (curses.KEY_SRIGHT, curses.KEY_END, 5):
                    cur = line_end(buf, cur)
                elif ch == curses.KEY_UP and recall(history_prev):
                    pass
                elif ch == curses.KEY_DOWN and recall(history_next):
                    pass
                elif ch == curses.KEY_UP and multiline:
                    cur = visual_up(buf, cur, self._editor_width())
                elif ch == curses.KEY_DOWN and multiline:
                    cur = visual_down(buf, cur, self._editor_width())
                elif 32 <= ch <= 126:
                    if vim is not None:
                        vim_char(chr(ch))
                    else:
                        insert_at(chr(ch))
                elif utf8_tail_length(ch):
                    # A typed emoji or accented letter arrives as its
                    # UTF-8 bytes one getch at a time; read the rest.
                    text = self._read_utf8_tail(ch)
                    if vim is not None and text:
                        vim_char(text)
                    else:
                        insert_at(text)
                else:
                    # Terminfo-translated alt-arrows arrive as extended
                    # keycodes with no python constant — match by name.
                    try:
                        name = curses.keyname(ch)
                    except (ValueError, OverflowError):
                        name = b""
                    if name in (b"kLFT3", b"kLFT9"):
                        cur = word_left(buf, cur)
                    elif name in (b"kRIT3", b"kRIT9"):
                        cur = word_right(buf, cur)
        finally:
            if multiline:
                curses.nl()
                self._pop_kitty_keys()
            self._ac = None
            curses.curs_set(0)
            self._enable_mouse()

    @staticmethod
    def _history_flash(idx, history):
        return f"Prompt {idx + 1}/{len(history)} from history (↑ older · ↓ newer)"

    def _read_utf8_tail(self, lead):
        """
        Finish reading a UTF-8 character whose lead byte `lead` was just
        read. Returns the decoded character, or "" if the continuation
        bytes did not arrive (getch timeout) or were not valid UTF-8.
        """
        raw = bytes([lead])
        for _ in range(utf8_tail_length(lead)):
            nxt = self._getch()
            if not (0x80 <= nxt <= 0xBF):
                return ""
            raw += bytes([nxt])
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return ""

    def _copy_editor_text(self, buf):
        """Ctrl-Y in the editor: put the whole buffer on the clipboard."""
        if not buf:
            self.flash_msg = "Nothing to copy"
        elif _copy_to_clipboard(buf):
            n = buf.count("\n") + 1
            self.flash_msg = f"Copied prompt ({n} line{'s' if n != 1 else ''})"
        else:
            self.flash_msg = "Copy failed (pbcopy unavailable)"

    def _attach_clipboard_image(self, buf, cur):
        """
        Ctrl-V in an image-enabled editor: save the clipboard image (or
        reference the image file copied in Finder) and insert its
        [image: …] marker at the cursor. When the clipboard holds no
        image the reason is flashed and the text is left alone.
        """
        path, err = clipboard_image_to_file()
        if not path:
            self.flash_msg = err
            return buf, cur
        buf, cur = insert_image_marker(buf, cur, path)
        self.flash_msg = f"Attached image: {os.path.basename(path)}"
        return buf, cur

    def _wrap_text(self, text, width):
        """Word-wrap text into lines of at most `width` columns."""
        lines = []
        for chunk in text.split("\n"):
            while len(chunk) > width:
                brk = chunk.rfind(" ", 0, width + 1)
                if brk <= 0:
                    brk = width
                lines.append(chunk[:brk])
                chunk = chunk[brk:].lstrip()
            lines.append(chunk)
        return lines

    def _draw_completions(self, top, w):
        """Draw the slash-command popup in the rows above the editor box."""
        cands, sel = self._ac
        info = self._skill_hints()
        expand = getattr(self, "_ac_expand", True)
        rows = min(len(cands), max(0, top - 1))
        if rows <= 0:
            return
        desc_col = max((len(c) for c in cands[:rows]), default=0) + 5
        inner_w = w - 4
        sel_extra = 0
        if expand and 0 <= sel < rows:
            sel_hint, sel_desc = info.get(cands[sel], ("", ""))
            if sel_desc:
                desc_lines = self._wrap_text(sel_desc, inner_w)
                hint_lines = (
                    self._wrap_text(sel_hint, inner_w) if sel_hint else []
                )
                sel_extra = len(hint_lines) + len(desc_lines) + 1
        total_h = rows + sel_extra + 1
        first = top - total_h
        if first < 0:
            rows = max(1, rows + first)
            sel_extra = max(0, min(sel_extra, top - rows - 1))
            total_h = rows + sel_extra + 1
            first = max(0, top - total_h)
        h, _ = self.scr.getmaxyx()
        self._safe_addstr(h - 1, 0, " " * w)
        border = curses.color_pair(C_DIM)
        faint = curses.color_pair(C_DIM) | curses.A_DIM
        mode_tag = " ^D=details " if not expand else " ^D=compact "
        tip = " Tab/Enter ↑↓ Esc" + mode_tag
        pad = w - 2 - len(tip)
        top_line = "┌" + "─" * max(0, pad) + tip + "┐"
        self._safe_addstr(first, 0, top_line[:w], border)
        y = first + 1
        for i in range(rows):
            name = f"  /{cands[i]}"
            hint, desc = info.get(cands[i], ("", ""))
            is_sel = i == sel
            self._safe_addstr(y, 0, "│", border)
            if is_sel:
                self._safe_addstr(y, 1, " " * (w - 2), curses.A_REVERSE)
            else:
                self._safe_addstr(y, 1, " " * (w - 2))
            self._safe_addstr(y, w - 1, "│", border)
            name_attr = curses.A_REVERSE | curses.A_BOLD if is_sel else curses.color_pair(C_CYAN)
            self._safe_addstr(y, 1, name[: w - 4], name_attr)
            after_name = len(name) + 1
            if hint:
                if after_name < w - 4:
                    hint_attr = (
                        curses.A_REVERSE | curses.A_DIM if is_sel
                        else faint
                    )
                    self._safe_addstr(
                        y, after_name, hint[: w - after_name - 2],
                        hint_attr,
                    )
                after_name += len(hint) + 1
            if not (expand and is_sel and desc):
                dc = max(desc_col, after_name + 1)
                if desc and dc < w - 6:
                    avail = w - dc - 2
                    if avail > 8:
                        shown = (
                            (desc[:avail - 1] + "…")
                            if len(desc) > avail else desc
                        )
                        desc_attr = curses.A_REVERSE | curses.A_DIM if is_sel else faint
                        self._safe_addstr(y, dc, shown, desc_attr)
            y += 1
            if expand and is_sel and desc and sel_extra > 0:
                detail_lines = []
                if hint:
                    for hl in self._wrap_text(hint, inner_w):
                        detail_lines.append((hl, curses.color_pair(C_DIM)))
                for dl in self._wrap_text(desc, inner_w):
                    detail_lines.append((dl, faint))
                for line, line_attr in detail_lines[:sel_extra - 1]:
                    self._safe_addstr(y, 0, "│", border)
                    self._safe_addstr(y, 1, " " * (w - 2))
                    self._safe_addstr(y, w - 1, "│", border)
                    self._safe_addstr(
                        y, 3, line[:inner_w],
                        line_attr,
                    )
                    y += 1
                sep = "├" + "┄" * (w - 2) + "┤"
                self._safe_addstr(y, 0, sep[:w], faint)
                y += 1

    def _draw_editor(
        self, label, buf, cur, multiline, hint, mode_tag="", selection=None,
        mask=False,
    ):
        """
        Repaint the dashboard, then draw the input editor over the bottom
        of the screen with the terminal cursor at the edit position.
        Single-line inputs use the last row; multiline inputs use a boxed
        region that grows with the buffer (capped at MAX_EDIT_LINES, then
        scrolls to keep the cursor line visible).
        """
        (getattr(self, "_editor_backdrop", None) or self.draw)(flush=False)
        h, w = self.scr.getmaxyx()
        tag_text = f" -- {mode_tag} -- " if mode_tag else ""
        tag_attr = curses.A_BOLD | curses.color_pair(
            {"INSERT": C_GREEN, "NORMAL": C_YELLOW}.get(mode_tag, C_MAGENTA)
        )
        if not multiline:
            shown = "•" * len(buf) if mask else buf
            prefix = f" {label}: "
            max_text = max(10, w - len(prefix) - 2 - len(tag_text))
            off = max(0, cur - max_text + 1)
            self._safe_addstr(h - 1, 0, " " * w)
            self._safe_addstr(
                h - 1, 0, prefix,
                curses.color_pair(C_CYAN) | curses.A_BOLD
            )
            self._safe_addstr(
                h - 1, len(prefix), shown[off:off + max_text]
            )
            if selection:
                a, b = max(off, selection[0]), min(off + max_text, selection[1])
                if a < b:
                    self._safe_addstr(
                        h - 1, len(prefix) + display_width(shown[off:a]),
                        shown[a:b], curses.A_REVERSE,
                    )
            if tag_text:
                self._safe_addstr(h - 1, max(0, w - 1 - len(tag_text)), tag_text, tag_attr)
            cy, cx = h - 1, min(w - 1, len(prefix) + display_width(shown[off:cur]))
        else:
            width = self._editor_width()
            segs = wrap_segments(buf, width)
            cl, col = cursor_rowcol(buf, segs, cur)
            box_h = min(self.MAX_EDIT_LINES, max(3, len(segs)))
            top = max(0, h - box_h - 2)
            voff = max(0, cl - box_h + 1)
            has_popup = getattr(self, "_ac", None)
            if has_popup:
                self._draw_completions(top, w)
            if has_popup:
                sep = "└" + "─" * (w - 2) + "┘"
                sep_attr = curses.color_pair(C_DIM)
            else:
                sep = "─" * w
                sep_attr = curses.A_DIM
            self._safe_addstr(top, 0, sep[:w], sep_attr)
            self._safe_addstr(top + 1, 0, " " * w)
            self._safe_addstr(
                top + 1, 0, f" {label}",
                curses.color_pair(C_CYAN) | curses.A_BOLD
            )
            if hint:
                self._safe_addstr(
                    top + 1, min(len(label) + 3, w - 1), hint,
                    curses.color_pair(C_DIM) | curses.A_DIM
                )
            if tag_text:
                self._safe_addstr(
                    top + 1, max(0, w - 1 - len(tag_text)), tag_text, tag_attr
                )
            ghost = self._arg_hint_ghost(buf)
            marks = [(m.start(), m.end()) for m in _IMAGE_MARK_RE.finditer(buf)]
            mark_attr = curses.color_pair(C_MAGENTA) | curses.A_BOLD
            cy, cx = top + 2, 2
            for i in range(box_h):
                y = top + 2 + i
                li = voff + i
                self._safe_addstr(y, 0, " " * w)
                if li >= len(segs):
                    continue
                start, end, _ = segs[li]
                self._safe_addstr(y, 2, buf[start:end])
                for ms, me in marks:  # [image: …] markers stand out
                    a, b = max(start, ms), min(end, me)
                    if a < b:
                        self._safe_addstr(
                            y, 2 + display_width(buf[start:a]), buf[a:b], mark_attr
                        )
                if selection:
                    a, b = max(start, selection[0]), min(end, selection[1])
                    if a < b:
                        self._safe_addstr(
                            y, 2 + display_width(buf[start:a]), buf[a:b],
                            curses.A_REVERSE,
                        )
                if li == 0 and ghost:
                    gcol = 2 + display_width(buf[start:end])
                    if gcol < w - 2:
                        self._safe_addstr(
                            y, gcol, ghost[: w - gcol - 1],
                            curses.color_pair(C_DIM) | curses.A_DIM,
                        )
                if li == cl:
                    cy, cx = y, min(w - 1, 2 + col)
        try:
            self.scr.move(cy, cx)
        except curses.error:
            pass
        self.scr.refresh()
