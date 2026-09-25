# Fix Claude Code background agent notification click errors

## Problem

When a Claude Code background agent sends a notification (either via the PushNotification tool or via Claude Code's built-in "Claude is waiting for your input" notification), clicking the notification opens a new iTerm2 tab and runs:

```
cd /Users/andrew.faulkner/projects/cloudbeds && claude --resume <full-session-uuid>
```

This fails in two ways:
1. **Running bg agent**: `Session <id> is currently running as a background agent (bg). Use 'claude agents' to find and attach to it, or add --fork-session to branch off a copy.`
2. **Completed/cleaned-up bg agent**: `No conversation found with session ID: <id>`

The correct command for running bg agents is `claude attach <short-id>` (first 8 chars of the UUID). For completed agents, the user should be shown the agent dashboard (`claude agents` or `./cb agents`).

## What I've tried

### Approach 1: Notification hook (partially works, can't suppress default)

Created a `Notification` hook in `.claude/settings.json` that fires when any notification is sent. The hook sends a replacement notification via `terminal-notifier` with a click action that runs `claude attach <job-id>` in iTerm2.

**Files created:**
- `scripts/hooks/notification-redirect.sh` — Notification hook
- `scripts/hooks/notification-open-job.sh` — Helper script called by terminal-notifier on click

**Settings change** (`.claude/settings.json`):
```json
"Notification": [
  {
    "matcher": "",
    "hooks": [
      {
        "type": "command",
        "command": "\"$CLAUDE_PROJECT_DIR/scripts/hooks/notification-redirect.sh\"",
        "timeout": 5
      }
    ]
  }
]
```

**Finding:** The hook fires correctly (confirmed via debug logging). `terminal-notifier` sends the replacement notification. BUT exit code 1 from the Notification hook does NOT suppress Claude Code's built-in notification. The Notification hook is post-hoc — the notification has already been sent by the time the hook fires. The user sees BOTH notifications and clicks the broken default one.

### Approach 2: PreToolUse hook for PushNotification (only catches tool calls)

Added a `PreToolUse` matcher for `PushNotification` in settings.json. Exit code 1 from PreToolUse DOES block the PushNotification tool from executing.

**Finding:** This only blocks notifications sent via the PushNotification tool (i.e., when the model explicitly calls it). Claude Code's built-in notifications ("Claude is waiting for your input", "Claude needs your input") bypass the tool system entirely — they fire from internal code. The Notification hook fires for these, but can't suppress them.

**Evidence from debug log:**
```
[Notification] sending: ... -message Claude is waiting for your input ...
```
This is a built-in notification, not from PushNotification tool.

### Approach 5: bash function + PATH ordering (CURRENT FIX — 2026-08-20, later same day)

A second real-world click still failed after Approach 4. Two wrong assumptions fell:

1. **The user's login shell is bash, not zsh** (`SHELL=/bin/bash`). All the zsh wiring
   (`.zshrc` function, `.zprofile` prepend) never runs in the click's login bash.
2. **A pre-existing `claude()` function already existed** in
   `~/scripts/bash/claude-code.sh` (sourced by `.bash_profile` → `.bashrc` →
   `portable_bashrc_additions.sh`). It ran `command claude "$@"`, which resolves via
   PATH — where nvm's bin (prepended by `.bash_profile`'s nvm lines) precedes
   `~/.local/bin` (whose `~/.local/bin/env` prepend is guarded and skips when an
   inherited PATH already contains it behind nvm). So every click hit the raw binary.

Also learned: the notification click is handled by `~/Applications/Claude Code URL
Handler.app` (URL scheme `claude-cli://`), whose executable is a symlink straight to
claude.exe; the CLI's deep-link code then opens the terminal command.

**Fix:**
- `~/scripts/bash/claude-code.sh` — the existing `claude()` function now delegates to
  `~/.local/bin/claude` by explicit path (falls back to `command claude` if absent).
- `~/.bash_profile` — appended an **unconditional** `export PATH="$HOME/.local/bin:$PATH"`
  at the end, so even non-function invocations resolve the wrapper first.
- `~/.zprofile` — the guarded prepend from Approach 4 made unconditional (same
  inherited-PATH hole).

**Verified in a clean login bash (`env -i bash -lc`, the click context):** `claude` is
the delegating function; PATH has `~/.local/bin` first; both real-world failing commands
now rewrite correctly (`--resume 972798e7-…` → `attach 972798e7`; `--resume 4253c917-…`,
no job dir/transcript → `agents`); `claude --version` passes through to the real binary.

### Approach 4: PATH-shadowing binary wrapper (zsh-only wiring — superseded by Approach 5, wrapper itself still the core)

A real-world click proved Approach 3 insufficient: the click still hit the raw binary.

**Root cause:** the notification click runs its command in a **login, non-interactive**
shell (`zsh -lc` style). That shell sources `~/.zprofile` — where nvm loads and puts the
real `claude` on PATH — but never sources `~/.zshrc`, so the shell-function wrapper does
not exist there. Confirmed empirically: `zsh -lc 'whence -v claude'` → nvm binary;
`env -i zsh -lc 'echo $PATH'` → nvm bin first, `~/.local/bin` absent entirely.

**Fix (shell-agnostic):**
- `~/.local/bin/claude` — executable wrapper that shadows the real binary. Resolves the
  real `claude` by walking PATH and skipping itself, applies the redirect logic
  (job dir → `attach <short-id>`; UUID with no job dir and no transcript → `agents`
  dashboard; `--fork-session` present → never hijack), then `exec`s the real binary.
- `~/.zprofile` — appended a guarded PATH prepend of `~/.local/bin` **after** the nvm
  lines, so the wrapper wins in login shells (the click context).
- `~/scripts/claude-resume-fix.sh` — reduced to a thin function that delegates to
  `~/.local/bin/claude` (covers interactive shells where `nvm use` re-prepends nvm's
  bin ahead of `~/.local/bin`).
- `scripts/hooks/notification-open-job.sh` — recreated (had been deleted in 94465a4);
  `notification-redirect.sh`'s terminal-notifier `-execute` pointed at it, so the
  replacement notification's click was silently dead.

**Verified:**
- Stub-binary tests (wrapper first on PATH, stub as "real"): attach rewrite,
  transcript passthrough, dashboard fallback, `--fork-session` guard, passthrough of
  other subcommands, bare `--resume`, `-r` — all correct.
- Clean login shell (`env -i zsh -lc`): `command -v claude` → `~/.local/bin/claude`,
  and `claude --version` execs through to the real binary.
- Interactive zsh: function delegates to the wrapper, `claude --version` works.

### Approach 3: Shell wrapper (SUPERSEDED — insufficient alone, see Approach 4)

Created `~/scripts/claude-resume-fix.sh` — a shell function that wraps `claude`. When `--resume <id>` is called, it extracts the short ID (first 8 chars before the first hyphen) and checks if `~/.claude/jobs/<short-id>/` exists. If so, it redirects to `claude attach <short-id>`.

Added `source ~/scripts/claude-resume-fix.sh` to `~/.zshrc` (line 63).

This works because the notification click opens a new iTerm2 tab (which sources ~/.zshrc) and runs `claude --resume <id>`. The wrapper intercepts this.

**Critical bug found and fixed:** the original version resolved the real binary with
`real_claude="$(command -v claude)"`. Inside a function named `claude`, `command -v claude`
returns the *function name* (`claude`), not the binary path — in both zsh and bash. So
`"$real_claude" "$@"` re-invoked the function, causing infinite recursion on **every**
`claude` invocation in any shell that sourced the wrapper. Fixed by executing through
`command claude ...`, which bypasses function lookup entirely.

**Fallback added** for cleaned-up sessions: if the id is UUID-shaped, has no job dir, and no
transcript exists under `~/.claude/projects/*/<uuid>.jsonl`, the wrapper opens `claude agents`
(the dashboard) instead of letting `--resume` fail with "No conversation found".

**Verified** (stub binary on PATH, zsh and bash, plus interactive `zsh -ic` function-load check):
1. Job dir exists → `claude attach <short-id>` ✓
2. Transcript exists, no job dir → normal `claude --resume <uuid>` ✓
3. Neither (cleaned-up bg agent) → `claude agents` ✓
4. Other subcommands / `--resume` with no id / `--resume --fork-session` → pass through untouched ✓

**Caveat:** any terminal opened while the *old* (recursive) version was live has the broken
function in memory — run `source ~/scripts/claude-resume-fix.sh` there or open a fresh tab.

## Key technical findings

### How Claude Code sends notifications

- **PushNotification tool**: The model calls this tool explicitly. Can be blocked via PreToolUse hook.
- **Built-in notifications**: Claude Code sends these internally (e.g., "Claude is waiting for your input" when a bg agent needs a decision). These bypass the tool system. The Notification hook fires for them but can't suppress them.
- **Auth notifications**: Uses `osascript -e 'display notification "Your Claude assistant needs re-authentication" with title "Claude"'` — these are fire-and-forget, no click action.
- **Notification sender ID**: `com.anthropic.claudecode`

### Notification click mechanism

The click handler opens a new iTerm2 tab and runs:
```bash
cd <project_dir> && claude --resume <full-session-uuid>
```

### Session ID structure

- Full UUID: `48aacbc3-1f1a-4a62-931f-b1e577bf4a55`
- Short job ID (first segment): `48aacbc3`
- Job directory: `~/.claude/jobs/48aacbc3/`
- `claude --resume` uses the full UUID
- `claude attach` uses the short ID

### Hook behavior

| Hook Event | Exit 1 Effect | Fires for built-in notifications? |
|---|---|---|
| `PreToolUse` (PushNotification) | Blocks the tool call | No — only tool calls |
| `Notification` | No effect (post-hoc) | Yes |

### Environment variables available in hooks

- `CLAUDE_JOB_DIR` — set when running as a bg agent (e.g., `~/.claude/jobs/48aacbc3`)
- `CLAUDE_CODE_SESSION_ID` — full session UUID
- `CLAUDE_PROJECT_DIR` — project root
- Notification hook stdin JSON: `{"message": "...", "notification_type": "push_notification", "hook_event_name": "Notification", "session_id": "...", ...}`

## Current state of files

### `~/scripts/claude-resume-fix.sh` (new)
Shell function wrapper — intercepts `claude --resume` for bg agents.

### `~/.zshrc` (modified)
Added at the end: `[[ -f "$HOME/scripts/claude-resume-fix.sh" ]] && source "$HOME/scripts/claude-resume-fix.sh"`

### `scripts/hooks/notification-redirect.sh` (new, in ai-workspace)
Notification hook — sends parallel terminal-notifier notification with correct click action. Exits 0 (can't suppress default).

### `scripts/hooks/notification-open-job.sh` (new, in ai-workspace)
Helper for terminal-notifier click — opens iTerm2 tab with `claude attach`.

### `.claude/settings.json` (modified)
Added Notification hook entry.

## What still needs work

1. **Real-world click confirmation** — Approach 3 failed a real click (login non-interactive shell, see Approach 4). Approach 4 is verified in that exact shell context (`env -i zsh -lc`), but one real notification click should still confirm end-to-end.
2. ~~Completed/cleaned-up sessions~~ — **Done.** Wrapper opens `claude agents` when neither a job dir nor a transcript exists for the UUID.
3. **Duplicate notifications** — the user still gets TWO notifications (default + terminal-notifier). With the binary wrapper working, the terminal-notifier duplicate (Notification hook in `.claude/settings.json` + `scripts/hooks/notification-redirect.sh`) may now be removable since the default notification's click works correctly. Note: the `PreToolUse`→`PushNotification` wiring of `notification-redirect.sh` is effectively a no-op (the hook reads `message` from top-level stdin JSON, but PreToolUse nests it under `tool_input`).
4. ~~Non-shell contexts~~ — **Resolved by design.** The binary wrapper intercepts any invocation that resolves `claude` via PATH, regardless of shell type or interactivity.

---

## 2026-09-03 — Working end-to-end fix: open in a TAB of the existing window

The remaining gap ("click still opens a new window, then a second tab") is
now closed. The click still lands in the throwaway iTerm2 window Claude Code
creates, but the work is moved into a tab of the user's existing window and
the throwaway is hidden.

### Pieces

- `scripts/hooks/notification-open-job.sh` (rewritten) — opens `claude
  attach <id>` in a new tab of the frontmost OTHER iTerm2 window, brings it
  forward, and closes the throwaway window it was invoked from. Shared by
  both the native-click path (via the wrapper) and the terminal-notifier
  click. Exit codes: 0 = tab opened (window id on stdout); 3 = we are the
  only window, caller should attach in place; 1 = failure.
- `~/.local/bin/claude` (wrapper) — the attach branch now calls the opener
  when `ITERM_SESSION_ID` is set; on rc 0 it exits (its shell ends, the
  opener hides the throwaway), on rc 3/1 it falls back to `attach` in place.
  Backup at `~/.local/bin/claude.bak-2026-09-03`.
- `scripts/hooks/notification-redirect.sh` — reads `message` from top level
  or `tool_input` (PreToolUse), and its terminal-notifier click runs the
  same opener.

### Two iTerm2 AppleScript rules that were the whole problem

1. **Use the literal `tell application "iTerm"`.** `tell application id
   "com.googlecode.iterm2"` (or a name held in a variable) resolves without
   loading iTerm's terminology, so `tabs of <window>` fails with -1700
   "can't make tabs … into type specifier". This is why every earlier
   iteration that enumerated tabs silently fell through to opening a new
   window.
2. **Materialise the window-id list.** `set wids to id of windows` then
   iterate `wids`, referencing each window as `window id (wid as integer)`.
   Iterating `windows`/`id of windows` inline yields references that will
   not coerce (-1700 again).

### Closing the throwaway window

`close (window id X)` sets the window `visible=false` (the user sees it go)
but leaves a 0-tab window object in iTerm's scripting list. On profiles that
keep a window open after its shell exits, `close` alone can leave it
visible; ending the sessions first, then closing the window, hides it in
both cases. The lingering invisible object is harmless — `pick-target`
skips 0-tab windows and `find-own` matches on a live session — and clears on
iTerm restart.

### Verified

- 26-check behavioural suite with a fake osascript
  (`tests/cb-agents/test_notification_open.py`, wired into vitest as
  `tests/cb-agents/notification.test.ts`): find-own/pick-target/open-tab/
  create-window/close/run-in-place/custom-command/usage.
- Live against real iTerm2: a simulated throwaway window; the opener opened
  a new tab in the user's existing window (tab count +1), returned that
  window's id, and hid the throwaway (`visible=false`).

### Not yet witnessed

A real notification click from a live bg agent. Every component up to and
including the iTerm2 manipulation is verified; the physical click needs a
human.

## Update 2026-09-25: clicks open the job through `./cb agents`

The tab opened by a notification click now runs `cb agents --open <job-id>`
instead of `claude attach <job-id>`. The dashboard hands straight off to the
supervised `claude attach` (the same path as opening a job from the table),
so pressing ← inside the job lands on the `./cb agents` table with that job
selected rather than on Claude's built-in `claude agents` view.

- `scripts/hooks/notification-open-job.sh` builds the `cb agents --open`
  command (`CB_BIN` overrides the `cb` path; `CLAUDE_BIN` is no longer read).
- `scripts/cb-agents-dash.py` gained `--open <id>`; `scripts/cb-agents`
  strips the flag after the first launch so the loop doesn't reopen the job.
- The `~/.local/bin/claude` wrapper is unchanged. Its fallbacks (opener
  reports we are the only iTerm2 window, or the opener is missing) still run
  `claude attach` in place, so ← goes to `claude agents` on those paths.
