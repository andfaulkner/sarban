# sb agents: changes to make

One list of what is left to build for `./sb agents` (dashboard, `agents-cli`, `bg`, attach). The full history of finished work is in `todo-agents-dashboard.md`. Items below link to the doc that holds the detail.

## Done today (2026-11-27)

New features added today. The Cloudbeds to Sarban migration is left out on purpose.

- [x] Right-click on a job or PR row opens the Actions menu as a modal box centred over the live dashboard, with the cursor moved to the row under the pointer [4e30a50]
- [x] Claude model picker lists Fable 5.2 (was 5.1) [4e30a50]
- [x] `Ctrl-S` in the prompt editor stashes the draft and clears the box; on an empty box it restores the stash, like Claude Code. The stash lasts for the dashboard's life and is off for masked (secret) fields. The dash clears IXON on its tty so Ctrl-S reaches the editor [b230ea9]
- [x] Prompt editor `/` autocomplete also offers Claude Code built-in commands (`/usage`, `/insights`, `/plugins`, `/cost`, `/context`, `/mcp`, `/doctor`, `/status`, `/model`, `/memory`, `/compact`, `/review`, `/init`) next to skills; a skill with the same name wins (`BUILTIN_COMMANDS`) [01cc408]

- [x] Submenus (action menu, fuzzy pickers, confirms, group / sort / effort / tag pickers, Settings and its sub-screens, Jira status menu and presets, prompt history) open as a framed box over the live dashboard instead of a blank screen (`_menu_frame`, `_menu_mouse`, `_paint_backdrop`); `SB_AGENTS_MODAL_MENUS=0` restores full screen. Viewers and editors (help, diffs, Jira ticket modal, queue editor) are unchanged

## To do

### Ship what is in the working tree

- [ ] Commit the built-in slash commands change, the chain editor to queue editor wording (`_action_queue_editor`, `QUEUE_EDITOR_FOOTER`) and its tests (`test_dash_editor_copy.py`, `test_dash_queue.py`)
- [ ] Update `docs/reference/sb-agents-code-map.md` and `sb-agents-guide.html` for the same changes (both already have edits in the working tree)

### Jobs and dashboard

From `docs/todos/todo.md`, "sb agents - Herdr-inspired improvements".

- [ ] Semantic state detection: read transcripts for tool calls in flight, permission prompts and `result:` lines instead of matching prose
- [ ] Blocked-job surfacing: a job waiting on input goes to the top with its own look
- [ ] Token burn rate: tokens per minute per job in the Jobs tab
- [ ] Mouse: clickable rows, tabs and scroll (partly done: tabs, top bar, right-click menu; check what is still missing)
- [ ] Generic agent launch: `./sb bg --cmd "aider ..."` to track any agent CLI, not only Claude and Devin
- [ ] Layout persistence: restore pinned positions, tab state and scroll after a restart
- [ ] Devin session recovery: reconnect orphaned Devin sessions after a machine restart
- [ ] Lifecycle hooks: on-job-start, on-job-done, on-state-change for external scripts

### Bigger pieces

- [ ] `sb agents daemon`: a small supervisor that owns the queue, PR polling and notifications and survives terminal close
- [ ] Process ownership for attach / detach: the dash or daemon holds the PTY so reattach is instant
- [ ] Multi-machine view: show a remote machine's jobs over SSH
- [ ] Agent-to-agent messaging: a file or socket channel so jobs can hand context to each other

### PR and job links

From `docs/todos/todo-agents-pr-job-links.md`.

- [ ] `./sb agents-cli link <job> <pr-url>` and `unlink`, called by `/create-pr` and `/ship`
- [ ] Match a job to a PR by branch (`branch_of_cwd` vs `head_ref`)
- [ ] Scan subagent / sidechain transcripts and chain step siblings for PR links; show them on the chain header
- [ ] PRs tab: "Jobs with PRs that need me" section above "My PRs"
- [ ] `R` skips PRs already `APPROVED`
- [ ] `d` on a job row under a PR duplicates it against the same PR
- [ ] PRs tab: section for merged / closed PRs with running jobs
- [ ] `P` with a count (`2P`) opens the Nth PR; `Shift-P` copies the URLs
- [ ] `pr:` token completion from the PR cache while typing
- [ ] Doctor: confirm or drop Jira-suggested links older than N days

### Tests and bugs

- [ ] Run the sb-agents suite on Linux (CI is ubuntu-latest; the attach PTY tests were only checked on macOS)
- [ ] Blank thread view on open: if a capture shows claude painting the transcript but the terminal blank, look at the dashboard to attach hand-off (alt-screen, mouse and paste modes). Captures land in `tmp/attach-debug/`
