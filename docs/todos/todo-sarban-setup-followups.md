# Sarban setup follow-ups: chains from a release install, and the loose ends

## Goal

The setup feature (`docs/todos/todo-sarban-project-setup.md`, release `v0.2.0`) closed with six points listed as "not as asked, or not checked". Each was checked against the code on 2026-12-13. This work fixes the ones that are real, checks the one that was never seen running, and leaves the rest alone with the reason written down. It ends with release `v0.2.1`, because the main fix only reaches people who install from a release.

## The six points, and the verdict on each

| # | Point | Verdict | Why |
|---|---|---|---|
| 1 | Chain skills are not in the kit; a release-only install cannot run chains | **Real. Fix.** | The bundle already ships `scripts/claude-chain`, `scripts/chain-watch.py` and `docs/prompts/chain-step-preamble.md`, but `sarban` has no `chain` word, nothing puts `claude-chain` or `chain-watch` on `PATH`, and `/create-chain` and `/feature-chain` tell the user to run `./sb chain-install` from a checkout they do not have. |
| 2a | `review-pr` is left out of the kit | **Real, small. Fix.** | The reasons given were wrong on a second read. Its Slack step runs "only if `SLACK_REACTIONS_ENABLED` is set", its voice rules are generic defaults the skill says to edit, and it needs nothing from a checkout. |
| 2b | The specialist agents go only into polyrepo workspaces | **Not an issue. Leave.** | Each one is written for "a polyrepo ecosystem" and reads `.claude/repo-details.md` and `.claude/integration-map/`, which only a polyrepo root has. In a single repo they would point at files that are not there. |
| 3 | The pane zoom during a setup run was never seen on a real tmux host | **Unknown. Check, fix if broken.** | Only unit tests with a fake backend cover it. Also: four `narrow:` scenarios in `tests/sb-agents/integration_panel.py` fail on this machine (tmux 3.8), and failed the same way before the setup feature (`90c1b95c`). They exercise the same zoom calls, so they are looked at in the same step. |
| 4 | The repo selector and the clone browser read `/dev/tty`; only the PTY test drives them | **Not an issue. Leave.** | Reading the terminal is what a key-driven selector does. A run with no terminal already takes the defaults (`setup-polyrepo.sh` line 128), and `--defaults`, `--select`, `--clone`, `--clone-url` cover scripted runs. A PTY test is the right kind of test for raw key handling. |
| 5 | An interrupted polyrepo run leaves empty `repos/` and `.claude/` folders and `.sarban/.env` | **Real, small. Fix.** | Ctrl-C at the first prompt leaves three things in a folder the user backed out of. Worst case: a person confirms polyrepo in their codebase by mistake, cancels, and finds new folders in it. |
| 6 | CI runs only the `setup-project` tests in the new job, not `sbagents` | **Real, small. Fix.** | No workflow runs `tests/sbagents/`, and `release.yml` publishes the bundle those tests cover. |

## Scope

In: points 1, 2a, 3, 5, 6 above; the docs that describe them; release `v0.2.1`.

Out: points 2b and 4. Chains for Devin from a release install beyond what already works. A PR or a merge to `main`. Any change to how a Sarban checkout runs chains (`./sb chain`, `./sb chain-install` keep working as they do).

## Assumptions

- The user said earlier in this session, on 2026-12-13: "Publish a real release. And allow pushes in this session, and for all subagents". A patch release for these fixes is read as covered by that. Only the release step pushes.
- The `narrow:` panel failures were not in the user's list. They are in scope only as part of point 3, because the setup zoom uses the same panel calls and the same test harness. If the cause is outside our code (a tmux 3.8 change we cannot work around), the step records what it found and stops there.
- A kit copy of a skill must not get in the way of the live link a checkout user already has from `./sb chain-install`. So setup does not offer the chains group to a person whose user-level skills folder already has `create-chain`.
- `v0.2.1` is tagged on the `sarban-setup` branch, as `v0.2.0` was.

## Repos and branches

Only the Sarban workspace repo, `/Users/andfaulkner/projects/ai-tools/sarban`, in place on the current branch `sarban-setup`. No worktree. Steps 1 to 4 do not push. Step 5 pushes the branch and the tag `v0.2.1`. No PR.

## Commit format

`type(scope): description`, lines under 100 characters, no ticket ID, no `Co-Authored-By` or other trailers. Scopes: `setup`, `agents`, `package`, `ci`. Other jobs share this working tree: name your files on both commands (`git add -- <file>…`, then `git commit -m "…" -- <file>…`). Never `git add -A`, `git add .`, `git commit -a`, a bare `git commit` or `git stash`.

Sandboxed Bash cannot write under `.claude/skills`: change files there with the Edit and Write tools.

## Design

Read first: `docs/reference/sb-agents-code-map.md` and the Design section of `docs/todos/todo-sarban-project-setup.md` (the words *code root*, *root*, *kit*, *record* mean the same here).

### Part A: chains from a release install (point 1), and `review-pr` (point 2a)

**`sarban chain` and `sarban chain-watch`** in `scripts/sbagents.py` (keep its syntax valid for Python 3.9):
- `sarban chain <args>` runs `bash <code root>/scripts/claude-chain <args>`; `sarban chain-watch <args>` runs `python3 <code root>/scripts/chain-watch.py <args>`. Add both to the known words and to `USAGE`.
- The project is what the runner already works out from the current folder (`claude-chain --where`). Check what that is in a polyrepo root that is not a git repo. If the runner cannot find a project there, `sarban chain` sets `CHAIN_ROOT` to the set-up root (`setup state --json`), the same folder the dashboard's Chains button uses. Do not edit `scripts/claude-chain` or `scripts/chain-watch.py` unless this cannot be done outside them, and then change as little as possible and run their tests.

**`claude-chain` and `chain-watch` on `PATH`** from `scripts/sbagents-install.py`:
- On install, write two small shim files beside `sbagents` in the bin dir: `claude-chain` and `chain-watch`. Each is `#!/bin/sh`, a marker comment (`# sarban-shim`), and one line that runs the `sarban` beside it: `exec "$(dirname "$0")/sarban" chain "$@"` (and `chain-watch`). A shim does not point into the code root, so it survives a new bundle version.
- Never replace something that is not our own shim: an existing symlink (from `./sb chain-install`) or any other file stays, and the install says so in one line. `--force` does not change that for a symlink into a live checkout. A shim of ours is rewritten.
- `--status` lists each of the two names: `shim`, `link to <target>`, `missing` or `other file`. `--uninstall` removes only our own shims.
- `scripts/chain-install.sh`: when the target name holds one of our shims (the marker), replace it with the symlink without `--force`. `--uninstall` there leaves a shim alone.
- `scripts/install.sh` prints the two names in its closing lines.

**The two skills**, `.claude/skills/create-chain/SKILL.md` and `.claude/skills/feature-chain/SKILL.md`: the "find the runner" part gains one case and loses its dead end. If `claude-chain` is not on `PATH` and this is not a Sarban workspace: use `sarban chain` and `sarban chain-watch` when `sarban` is on `PATH`; only when that is missing too, tell the user to install Sarban (the release `install.sh`, or `./sb chain-install` from a checkout). Both skills must stay correct inside the checkout and free of Sarban-only assumptions (they are also linked into `~/.claude/skills` for every repo).

**The kit** (`scripts/setup/kit.json`):
- New group `chains`, both types, default yes, not required: `.claude/skills/create-chain` and `.claude/skills/feature-chain`. `project_kit` in `scripts/setup/_project-common.sh` does not offer it, and says why in one line, when `${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/create-chain` exists (a checkout user's live link).
- `pr` group gains `.claude/skills/review-pr`, and its title names `/review-pr`. In the skill, the one line about `.env` becomes right for both places (a Sarban checkout reads its `.env`; a set-up folder reads the setting the way the kit's other skills do, or skips the step). Keep the change to a few lines.
- The rule templates (`scripts/setup/templates/rule-sarban-*.md.tmpl`) already say chain files go in `docs/prompts/`; add how to run one (`claude-chain <file>`, or `sarban chain <file>`).
- The payload follows `kit.json` by itself. Check with `--list-payload`.

Tests:
- `tests/sbagents/sbagents.test.ts`: `sarban chain --where` and `sarban chain-watch --help` from an unpacked bundle in a temp git repo; `sarban chain <file> --dry-run` on a two-step chain file there; the install writes both shims, a shim runs (`<bin>/claude-chain --where`), an existing symlink is kept, `--status` names each state, `--uninstall` removes shims and keeps a foreign file.
- `tests/claude-chain` or a new case beside the `chain-install` tests: `chain-install.sh` replaces our shim and keeps a foreign file.
- `tests/sb-agents/test_setup_kit.py`: the `chains` group and `review-pr` are in the kit, every `src` exists and is a real path.
- `tests/setup-project/single.test.ts`: a run installs the chain skills; with a user-level `create-chain` present (temp `HOME`) the group is skipped and the reason is printed.

### Part B: the zoom on a real tmux host (point 3)

What the code does today: `_setup_run` in `scripts/sb-agents-dash/dash_setup.py` (near line 306) calls `_setup_zoom_in()`, which calls `zoom_active()` in `scripts/sb-agents-panel.py` when the side panel is open and the window is not zoomed, and `_setup_zoom_out()` (`zoom("off")`) after the run.

1. **See it.** Add a scenario to `tests/sb-agents/integration_panel.py` (it already runs a real dashboard on a private tmux socket through `DashHost`; `panel.test.ts` runs it) or to `integration_setup.py` if that fits better: a wide window, a job open in the side panel (two panes), the dashboard focused, Setup started with `SB_AGENTS_SETUP_BIN` pointing at a stub. The stub writes what it sees to a file: `tmux display -p '#{window_zoomed_flag} #{pane_width} #{window_width}'` for its own pane, then writes a record and exits. Checks: during the run the window is zoomed and the stub's pane is as wide as the window; after Enter the window is not zoomed, both panes are back, the panel still shows the same job, the dashboard has the focus and shows `Rerun setup`. Add a second run that ends with Ctrl-C: the zoom is still put back.
2. **Two cases the code may get wrong.** Check each on the real host and fix what is broken, with a test:
   - The window is already zoomed on the job's pane when Setup starts (a narrow window, or the user zoomed). `_setup_zoom_in` returns false then, so the setup program would run in a pane the user cannot see. The dashboard's pane must be the one shown for the run, and the earlier view put back after.
   - `_setup_zoom_out` runs `zoom("off")` whatever happened in between. If the user un-zoomed by hand during the run, it must not zoom anything.
3. **The four failing `narrow:` scenarios** (`scenario_dash_narrow`, line 947: after Shift-Tab the dashboard should be the active, zoomed pane, but the state still shows the job's pane). Find the cause with evidence: is it the host (`scripts/sb-agents-panel.py`, the key bindings the host sets), the test's timing, or a tmux 3.8 change? Use the `superpowers:systematic-debugging` skill. Fix it when the bug is ours. Do not weaken a check to make it pass. If it cannot be fixed in our code, write what you found and how to reproduce it.

If a fix changes what the dashboard draws, run the `verify-tui` skill.

### Part C: an interrupted run leaves nothing behind (point 5)

`scripts/setup/_project-common.sh` already has an `EXIT` trap, `_project_cleanup` (line 222), set at line 215. `setup-polyrepo.sh` makes `repos/`, `.claude/` and `.sarban/` at line 291, and `project_settings` makes `.sarban/.env`.

Rule: when a run ends without having written its record in this run, remove what this run created and nothing else:
- Before making a folder or the folder file, note whether it existed (`_project_made <path>`).
- In `_project_cleanup`, only when no record was written by this run: `rmdir` each folder this run made if it is still empty (deepest first; never `rm -r`); remove `.sarban/.env` if this run made it and it holds no setting (only comment lines); then `.sarban/.gitignore` and `.sarban/` under the same rule.
- A rerun that is interrupted removes nothing: everything existed before it.
- A run that ends normally keeps everything, as now.

Tests in `tests/setup-project/` (no terminal: end the run early by closing stdin at a prompt that has no default, or with a stub that fails, or by sending `INT` to the script): a first polyrepo run interrupted in an empty folder leaves the folder empty; the same in a folder that already had `.claude/settings.json` keeps `.claude/` and that file; an interrupted first single-repo run leaves no `.sarban/`; an interrupted rerun changes nothing; a file the user put in `repos/` during the run keeps `repos/`.

### Part D: CI (point 6)

- `.github/workflows/sb-agents-tests.yml`: add `scripts/sbagents*`, `scripts/install.sh`, `scripts/package-release.sh`, `scripts/claude-chain`, `scripts/chain-watch.py`, `scripts/chain-install.sh`, `scripts/sarban-project.sh` and `tests/sbagents/**` to both path lists, and a job `sbagents` that runs `npx vitest run --project sbagents --reporter=default` (Node 22, `npm ci`, Python 3.12).
- `.github/workflows/release.yml`: run `--project sbagents` beside `--project setup-project`, before the build, so a failure publishes nothing. Add `sarban chain --where` to the smoke test after the install.
- The `sbagents` tests have only run on macOS. Read them for things that differ on Linux (`/bin/bash` being 3.2, `stat`, `sed -i`, `shasum`, `/private/var` paths, `mktemp`) and fix what would fail. If Docker is running (`docker info`), run the project once in a `node:22` container with Python and git to be sure; if it is not, say so. The release workflow is then the first Linux run.

### Part E: docs

README (the install section, the `sarban` command list, the kit's groups, "what setup writes", what an interrupted run leaves), `CLAUDE.md` ("Chains from any repo" and "Setup in other folders": the two new words, the shims, the `chains` kit group), `docs/reference/sb-agents-code-map.md` (the launcher's words, the shims, the installer's `--status`), `./sb help` if it lists the installer's behaviour. Check each claim against the code.

## Steps

Each step first reads this doc and checks what is already done (`git log --oneline -30`, the Status sections, the files it is to make). Each step ends by appending a section to Status (what was done, what was assumed, anything left) and committing its work, the status section included.

1. **Chains from a release install, and `review-pr`** (Part A). Checks: `python3 -m py_compile scripts/sbagents.py scripts/sbagents-install.py`; `bash -n scripts/chain-install.sh`; `/bin/bash -n scripts/install.sh`; `npx vitest run --project sbagents --project setup-project`; `npx vitest run --project sb-agents tests/sb-agents/setup-state.test.ts`; `npx vitest run --project claude-chain --project chain-watch` (sandbox disabled).
2. **The zoom on a real tmux host** (Part B). Checks: `npx vitest run --project sb-agents tests/sb-agents/panel.test.ts tests/sb-agents/dash-setup.test.ts tests/sb-agents/setup-integration.test.ts` (sandbox disabled); then the whole `sb-agents` project.
3. **Interrupted runs and CI** (Parts C and D). Checks: `for f in scripts/setup/*.sh; do bash -n "$f" || echo "FAIL $f"; done`; `npx vitest run --project setup-project --project sbagents`; both workflow files parse (`python3 -c "import yaml,sys; [yaml.safe_load(open(f)) for f in sys.argv[1:]]" .github/workflows/*.yml`, or `ruby -ryaml` when PyYAML is missing).
4. **Docs, then check everything** (Part E). Run every Vitest project that needs no Docker, with the sandbox disabled. Build a bundle and, with a temp `HOME`, cache, config and bin dir, install it with `--from-bundle` and check by hand: `claude-chain --where` and `chain-watch --help` work through the shims; in a new temp git repo `sarban setup --type single --defaults --no-ai` installs the chain skills and `review-pr`; `sarban chain <file> --dry-run` lists a chain's steps there; an interrupted first polyrepo run leaves the folder as it was. Compare the result with this doc point by point. Write a status that ends with one clear line: `Ready to release` or `Not ready to release: <why>`.
5. **Release `v0.2.1`**: stop if step 4's status does not say `Ready to release`. Check `gh repo view andfaulkner/sarban --json visibility` says `PUBLIC`. Set `package.json` (and the root entries of `package-lock.json`) to `0.2.1` by hand, never `npm version`. Add the `v0.2.1` entry to `CHANGELOG.md` in the file's own form. Commit. `git push origin sarban-setup`. Tag `v0.2.1` on that commit and push only that tag. Find the run (`gh run list --workflow release.yml --limit 1 --json databaseId,status,headBranch`) and wait for it (`gh run watch <id> --exit-status`, 30 minutes at most). Check the release has `sarban`, `install.sh` and `SHA256SUMS`. Then install it for real into temp folders (temp `HOME`, `--bin-dir <temp>`): `sarban --version` names `v0.2.1`, `<temp>/claude-chain --where` works, and `sarban setup --type single --defaults --no-ai` in a new temp git repo exits 0. Write the last status section.

## Risks

- **The shims and `./sb chain-install` fight over two file names.** The rule is fixed above: a symlink or a foreign file always wins over a shim; a shim never replaces either. Test both orders (install then chain-install; chain-install then install).
- **Never the real install.** No test or step writes to the real `~/.local/bin`, `~/.cache`, `~/.config` or `~/.claude`: pass `--bin-dir <temp>` and set `HOME`, `SBAGENTS_CACHE_DIR`, `SBAGENTS_CONFIG_DIR`, `CLAUDE_CONFIG_DIR`, `SB_AGENTS_CLAUDE_HOME`, `SB_AGENTS_CLAUDE_SETTINGS` to temp paths. Never call the real `claude`, `gh` or `npm install -g` from a test.
- **The runner runs this chain.** `scripts/claude-chain` and `scripts/chain-watch.py` are in use while the steps run. Avoid editing them. If Part A truly needs a change in one, keep it small and backward compatible, and run `npx vitest run --project claude-chain --project chain-watch`.
- **The clean-up deletes.** `_project_cleanup` may only `rmdir` an empty folder it made and remove the one settings file it made when that holds no setting. No `rm -r`, no glob. A test proves a user's file survives.
- **tmux tests on a private socket only.** Never touch the user's own tmux server (`sb-agents-ui`): use the harness's private socket, as `integration_panel.py` does.
- **Linux.** If the release workflow fails on a real portability bug, fix it; do not weaken a test. Never move or delete a pushed tag and never push other tags. A failed run publishes nothing: fix the cause and release the next patch version (`v0.2.2`). After two failed tries, stop and say exactly what failed.
- **A step cannot ask.** If this doc is unclear, choose the most reasonable reading, write the assumption in your status section and carry on.

## Status

## Status — 2026-12-13 — step 1: chains from a release install, and `review-pr` (Part A)

Done, all of Part A:
- `scripts/sbagents.py`: `chain` runs `bash <code root>/scripts/claude-chain`, `chain-watch` runs `python3 <code root>/scripts/chain-watch.py`. Both are in the known words and in `USAGE`. Still parses as Python 3.9 (`ast.parse(..., feature_version=(3, 9))`).
- The project for `sarban chain`. In a polyrepo root that is not a git repo, the runner alone already picks the root (the current folder). From a folder below the root it would pick that folder. So `chain_env()` sets `CHAIN_ROOT` to the set-up root (`setup state --json`, any done project record) when the caller set no `CHAIN_ROOT` and the folder is not in a git work tree. It also sets `CHAIN_CMD=sarban chain` for the runner's resume hints when `claude-chain` is not on `PATH` and `sarban` is. `scripts/claude-chain` and `scripts/chain-watch.py` are unchanged.
- `scripts/sbagents-install.py` writes the shims `claude-chain` and `chain-watch` beside `sbagents`: `#!/bin/sh`, a `# sarban-shim` line, and `exec "$(dirname "$0")/sbagents" <word> "$@"`. A symlink or any other file at either name is kept with a one-line `kept` note, with or without `--force`. Our own shim is rewritten (`already exists` when unchanged). `--status` prints `chain <path>: shim | link to <target> | missing | other file`; only `missing` makes it exit 1, as a missing alias does. `--uninstall` removes only our shims, also when `sbagents` is already gone.
- `scripts/chain-install.sh` has a new state, `shim`: install replaces our shim with its link without `--force` (`replaced … (a sarban shim)`), `--uninstall` leaves it alone, and `--status` names it.
- `scripts/install.sh` names `claude-chain` and `chain-watch` (and `sarban chain`, `sarban chain-watch`) in its closing lines.
- The "find the runner" part of `create-chain` and `feature-chain`: checkout scripts first, then `sarban chain` / `sarban chain-watch` when `sarban` is on `PATH`, and only then "install Sarban" (the release `install.sh`, or `./sb chain-install`).
- `scripts/setup/kit.json`: a new group `chains` (both types, default yes, not required: `create-chain`, `feature-chain`) placed after `sidekick`, and `review-pr` in `pr`, with `/review-pr` in its title. `project_kit` skips `chains` with one `info` line when `${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/create-chain` exists (a link or a folder). Both rule templates now say how to run a chain. `--list-payload` lists the three skills.
- `review-pr`: the Slack step says where to look for `SLACK_REACTIONS_ENABLED` (the environment, then a checkout's `.env`, or a set-up folder's `.sarban/.env` and then the `env_file` that `sarban --where` names), and to skip the step when it is not found.

Assumptions and departures from the plan:
- **A shim runs `sbagents`, not `sarban`.** Both are the same program, but a foreign `sarban` can sit beside it (the install keeps one unless `--force`), and a shim must never run that. `sbagents` is always ours once the install got past it.
- The `chains` skip runs in bash (`project_kit`), not in `kit-groups`, so `kit-groups` still lists every group. A rerun skips it the same way.
- The verdicts on points 2b and 4 still hold. Nothing here touched them.

Tests added or changed:
- `tests/sbagents/sbagents.test.ts`, new describe "chains from the bundle and the installed shims": `chain --where`, a two-step `--dry-run` and `chain-watch --help` from the bundle copy; the polyrepo root (from the root and from `docs/prompts`, a caller's `CHAIN_ROOT` wins, no record means the current folder); both shims written, run off `PATH` and through `PATH`, `--status`, a missing shim fails status; a symlink and a foreign file kept with and without `--force`, and kept by `--uninstall`; both orders with `chain-install.sh`. The first installer test now expects the two shims in the bin folder.
- `tests/claude-chain/global.test.ts`: `chain-install.sh` replaces our shim, refuses a foreign file, `--uninstall` leaves a shim; both skills name the `sarban` fallback.
- `tests/sb-agents/test_setup_kit.py`: the `chains` group and `review-pr`, real folders, the skills and templates name `sarban chain`.
- `tests/setup-project/single.test.ts`: a run installs the chain skills and `review-pr`; with a user-level `create-chain` (a link in the temp `HOME`, or a folder under `CLAUDE_CONFIG_DIR`) the group is skipped and the reason printed. The tests that answer the kit questions by position got the extra answer (single and polyrepo), and the harness clears `CLAUDE_CONFIG_DIR`.

Checks run, all passing: `python3 -m py_compile scripts/sbagents.py scripts/sbagents-install.py`; `bash -n scripts/chain-install.sh`; `/bin/bash -n scripts/install.sh`; `npx vitest run --project sbagents` (48), `--project setup-project` (86); `npx vitest run --project sb-agents tests/sb-agents/setup-state.test.ts` (3), plus `dash-setup.test.ts` and `anywhere.test.ts`; `npx vitest run --project claude-chain --project chain-watch` with the sandbox disabled (58).

Commits: while this step ran, something else in the shared working tree committed each changed file a few seconds after it was saved (`21eedad0` to `3610613a`, 12 commits). Every one holds only this step's files and HEAD matches what was written. Some use scopes outside the plan's list (`sbagents`, `chain-install`, `install`, `skills`, `chain`). They were left as they are: rewriting history in a shared tree is worse than the scope names. Next steps should expect the same.

For step 4 (docs): README still says the chain skills and `/review-pr` are not copied ("Limits Outside a Checkout", and the "What Claude Code Loads Here" intro). The kit tables in "Set Up Any Folder", the install section, `CLAUDE.md` and the code map do not mention the shims, the two new words or the `chains` group yet.

## Status — 2026-12-13 — step 2: the zoom on a real tmux host (Part B)

All on tmux 3.8, on private sockets (`sb-panel-test-*`); the user's `sb-agents-ui` server was never touched.

**1. The setup run seen on a real host.** New scenarios in `tests/sb-agents/integration_panel.py` (run by `panel.test.ts`): `scenario_dash_setup_zoom`, `scenario_dash_setup_zoomed_job`, `scenario_dash_setup_narrow`. They use `DashHost` with a stub setup (`SB_AGENTS_SETUP_BIN`) that logs `#{window_zoomed_flag} #{pane_width} #{window_width} #{pane_id} #{pane_active}` for its own pane, waits while a `stub-wait` file exists, then writes the record. `DashHost` gained `extra_env`, `click_at` and `click_text`.
- What the host showed (160 columns, job open, dashboard focused): during the run the window is zoomed on the dashboard's pane and the program is 160 columns wide. After Enter both panes are back, the panel has the same job and the same width (96), and the dashboard has the focus. A rerun stopped with Ctrl-C ends the same way.
- One departure from the plan's check: after the run the Models row does **not** show `Rerun setup` with a job open. The dashboard pane is 63 columns there, and the button is the first item dropped on a narrow row (as designed; ` Setup ` fits, ` Rerun setup ` does not). The scenarios check the flash (`Setup finished: single` / `Setup did not finish`) instead, start reruns from the empty-space menu (right-click, type `rerun setup`), and check `Rerun setup` in the narrow-window scenario, where the dashboard is shown full width.

**2. The two cases.**
- Probe first (`tmux -f /dev/null` on a private socket): tmux keeps the zoom on the active pane. `select-pane -t`, `select-pane -L`, `last-pane` and `select-pane -t :.+` all un-zoom; `select-pane -Z` moves the zoom to the newly active pane. So a key typed into the client can reach the dashboard only while the window is not zoomed or is zoomed on the dashboard's pane.
- *Already zoomed when Setup starts.* A narrow window (100 columns): the dashboard's pane is the zoomed one, the run uses it at full width, and the view is unchanged after; this was already right. The window zoomed on the **job's** pane can happen only when keys reach the hidden dashboard (`send-keys`). On the real host the old code then ran the program in the hidden 63-column pane (stub saw `1 63 160 %0 0`). **Fixed.**
- *The layout changed during the run.* Un-zooming by hand (Ctrl-Shift-↓) was already right: `zoom("off")` does nothing on a window that is not zoomed. But a user who went to the job and zoomed it during the run (Ctrl-Shift-→, Ctrl-Shift-↑) lost that zoom at the end of the run. **Fixed.**
- The fix (`scripts/sb-agents-dash/dash_setup.py`): `_setup_zoom_in` returns the view to put back (`"split"` or `"panel"`; `None` when nothing changed). From a job zoom, `focus("dash")` leaves that zoom before `zoom_active`. `_setup_zoom_out(restore)` acts only while the window is still zoomed on the dashboard's pane: it un-zooms, then zooms the job again for `"panel"`. Real-host tests: parts 3 and 4 of `scenario_dash_setup_zoom`, and `scenario_dash_setup_zoomed_job`. Unit tests in `test_dash_setup.py` (`RunTests`): zoomed on the job, un-zoomed by hand, job zoomed by hand, panel closed during the run, a failed zoom, plus the old cases with a second state read.

**3. The four `narrow:` failures.** Cause: ours, in the test, not tmux 3.8. `65447382` (2026-12-08) made Shift-Tab pass through to the job by default (`@sb_panel_shift_tab` 0), and the other Shift-Tab scenarios were given `panel.set_shift_tab(True, …)`, but `scenario_dash_narrow` was not. Its first Shift-Tab therefore went to the job and every later key landed one pane off, including the final `q` (typed into the job, so the quit check got `None`). Evidence: the failing states show the job still active after Shift-Tab, then the dashboard after Ctrl-Alt-→ (a wrap-around from the job), and so on. The scenario now turns the setting on before its first Shift-Tab, as a user would. No check was changed; all 8 `narrow:` checks pass. The verdict in the table ("failed the same way before the setup feature") is right, and the cause predates it.

Also: the code map's `dash_setup.py` row describes the new rule and the new scenarios. Nothing that the dashboard draws changed, so `verify-tui` was not run.

Checks run, all passing (sandbox disabled): `python3 -m py_compile scripts/sb-agents-panel.py scripts/sb-agents-dash.py scripts/sb-agents-dash/*.py`; `npx vitest run --project sb-agents tests/sb-agents/panel.test.ts tests/sb-agents/dash-setup.test.ts tests/sb-agents/setup-integration.test.ts` (3 files); `npx vitest run --project sb-agents` (16 files, 269 tests).

Commits: as in step 1, something in the shared tree committed each file a few seconds after it was saved (`c6c36845`, `37eb8ad1` to `89bf881b`), with scope `sbagents`. Each holds only this step's files. They were left as they are.

## Status — 2026-12-13 — step 3: interrupted runs and CI (Parts C and D)

**Part C: an interrupted run leaves nothing behind.** In `scripts/setup/_project-common.sh`:
- `_project_made PATH` notes PATH in `PROJECT_MADE` when it does not exist yet. `setup-polyrepo.sh` calls it for `repos/`, `.claude/` and `.sarban/` before its `mkdir`. `_project_folder_file` calls it for `.sarban/`, `.sarban/.gitignore` and `.sarban/.env`, so `setup-single.sh` is covered through `project_settings`.
- `project_record` sets `PROJECT_RECORD_WRITTEN=1` once the record is written.
- `_project_cleanup` (the EXIT trap) now ends with `_project_undo`. That function does nothing when the record was written or when this is a rerun (`PROJECT_RERUN=1`). Otherwise it goes through `PROJECT_MADE` from the last item back: a folder is removed only with `rmdir` (so only when empty), and a file only when `_project_unused_file` says it holds nothing (`.env`: only comment or blank lines; `.gitignore`: only `*`). No `rm -r`, no glob.
- Found on Linux: the first version of `_project_unused_file` used `$(cat …)` and `$(basename …)`. In the EXIT trap after a SIGINT, bash 5.2 (Debian) failed those, so `.sarban/.gitignore` and `.sarban/` stayed. macOS bash 5.3 did not show it. The check now uses builtins only (`${path##*/}`, `read`).
- Tests, `tests/setup-project/interrupt.test.ts` (6). A new harness helper, `Sandbox.interrupt`, starts the script in its own process group with stdin open. When stderr shows the first settings question it sends SIGINT to the group and closes stdin. Closing stdin covers the bash race where a SIGINT lands just before `read` blocks: the trap stays pending until input comes, and bash runs it before the next command. One full-suite run hung on exactly that race before the fix. The cases:
  - A first polyrepo run in an empty folder leaves it empty.
  - A `.claude/settings.json` that was there before is kept.
  - A file put in `repos/` during the run keeps `repos/`.
  - A `.sarban/.env` that gained a setting is kept.
  - A first single-repo run leaves no `.sarban/` and the repo byte for byte as before.
  - An interrupted rerun changes nothing.

  With `_project_undo` switched off, 5 of the 6 fail. The rerun case passes either way, as it should.

**Part D: CI.**
- `.github/workflows/sb-agents-tests.yml`: both path lists now also have `scripts/sbagents*`, `scripts/install.sh`, `scripts/package-release.sh`, `scripts/claude-chain`, `scripts/chain-watch.py`, `scripts/chain-install.sh`, `scripts/sarban-project.sh` and `tests/sbagents/**`. A new job, `sbagents`, runs `npx vitest run --project sbagents --reporter=default` (Node 22, `npm ci`, Python 3.12).
- `.github/workflows/release.yml`: the test step runs `--project setup-project --project sbagents` before the build, so a failure publishes nothing. After the single-repo setup, the smoke test runs `sarban chain --where` and `claude-chain --where` (the installed shim) in that repo.
- Linux review of `tests/sbagents/sbagents.test.ts` and the scripts it runs: nothing to fix. `install.sh` and `package-release.sh` already fall back to `sha256sum`. Git identities are set where a commit is made. `/usr/bin/true` exists on Ubuntu, and no test uses `stat`, `sed -i` or `/private` paths.
- Docker was running (Colima). The checked-out files went into a `node:22` container (Debian 12, arm64, bash 5.2.15, Python 3.11.2, git 2.39.5, plus `jq`), committed into a new git repo there and run as the non-root `node` user: `npx vitest run --project setup-project --project sbagents` gave **6 files, 140 tests passed**. The earlier container runs are what found the `.gitignore` bug above. Without `jq`, `single.test.ts` "installs at local scope…" fails: `setup_plugins` reads `enabledPlugins` with `jq`. GitHub's `ubuntu-latest` has `jq`, so this is a container gap, not a CI failure. Note for the docs step: plugin setup silently says "No plugins declared" when `jq` is missing.

Verdicts: points 2b and 4 were not touched. Nothing found here contradicts them.

Checks, all passing: `for f in scripts/setup/*.sh; do bash -n "$f" || echo "FAIL $f"; done` (no FAIL); `npx vitest run --project setup-project --project sbagents` (6 files, 140 tests; run 7 times on macOS, 3 of them in parallel, plus once in the Linux container). Both workflow files parse as YAML. PyYAML is not installed here, so the check used `ruby -ryaml`. One local full run before the stdin fix had one failure, which was not captured; six runs since have been clean.

Commits: as in steps 1 and 2, something in the shared tree committed each file a few seconds after it was saved (`666081f2` to `4357c1ac`). Each holds only this step's files. A short-lived test edit that switched `_project_undo` off was never committed (`git log -S` finds it in no commit). The Linux check's copy and logs are in `tmp/linux-check/` (local only).

For step 4 (docs): the README "what an interrupted run leaves" text and the `setup-polyrepo.sh` order in `.claude/rules/setup-script.md` (the `mkdir` step now notes what it makes) should say that a first run that stops before its record takes back the empty folders and the comment-only settings file it made.

## Status — 2026-12-13 — step 4: docs, then check everything (Part E)

**Docs (Part E).** Each claim was checked against the code, and the commands it names were run from a built bundle (below).
- `README.md`: `jq` is needed for the plugin step of setup. Chains From Any Repo has two new paragraphs: chains without a checkout (the shims, `sarban chain`, the Chains kit group, `CHAIN_ROOT` outside git), and which of the shims and `./sb chain-install` links wins. The dashboard section, Install From a Release, `--status`, `--force` and uninstall now name the shims. The single-repo table has the Chains group and `review-pr`. There is a new "If you stop a run" part. The `sarban` commands table has `chain` and `chain-watch`. "Limits Outside a Checkout" no longer says the chain skills and `/review-pr` are not copied. "What Claude Code Loads Here" lists them.
- `CLAUDE.md`: a paragraph in "Chains from any repo" (the two words, the shims, which wins, the tests), the kit groups and the interrupted-run rule in "Setup in other folders", and the shims in the `chain-install` and `agents-install` rows.
- `docs/reference/sb-agents-code-map.md`: the `chains` group, the `project_kit` skip, `_project_undo`, `interrupt.test.ts`, the launcher's `chain` / `chain-watch` with `chain_env()`, the installer's `SHIMS`, `--status` words and `--uninstall`, and the shims in the `tests/sbagents` row.
- `.claude/rules/setup-script.md`: the `_project_made` step in the polyrepo order, and how `_project_undo` works (builtins only in the trap), as step 3 asked.
- `./sb help`: the `agents-install` row names the shims.
- Found while checking: `sarban install --help` did not mention the shims, and said `--force` moves aside "a file that is not ours", but it never moves a `claude-chain` or `chain-watch`. Both fixed in `scripts/sbagents.py`.

**Tests.** Every Vitest project that needs no Docker, one by one, with the sandbox disabled: `unit` 16, `clone-repos` 27, `sb-menu` 20, `discover-repos` 42, `setup-env` 59, `setup-project` 92, `standup` 59, `standup-async` 74, `what-next` 23, `sb-agents` 269, `sbagents` 48 (run again after the last `sbagents.py` change: 48), `dispatch-comment-fix` 2, `scrape-site` 4, `fix-pr-loop` 2, `claude-chain` 45, `chain-watch` 13, `hooks` 19, `statusline` 18. All passed. `e2e` skipped its one test, as it does inside any Claude session (it needs the real `claude`). `integration` and `install-pinchtab` need Docker and were not run. With no failures, nothing had to be compared with `b034d2f5`.

**Hand checks.** A bundle built from HEAD, installed with `--from-bundle` into temp `HOME`, cache, config and bin folders, run with `SBAGENTS_SOURCE=bundle` so the unpacked copy ran, not the checkout, and with stub `claude`, `gh`, `npm`, `pinchtab` first on `PATH`:
- The install wrote `sbagents`, the `sarban` link and both shims. `--status` printed `chain …: shim` for both and exited 0. With `chain-watch` replaced by a symlink, `--status` printed `link to <target>` and `--uninstall` removed only `sbagents`, `sarban` and the `claude-chain` shim, and kept the link.
- `claude-chain --where` (through the shim) named the temp git repo as the project and the runner in the unpacked copy. `chain-watch --help` printed its usage. Both exited 0.
- In a new temp git repo, `sarban setup --type single --defaults --no-ai` exited 0 and installed `create-chain`, `feature-chain` and `review-pr` (groups `core,sidekick,chains,pr`).
- `sarban chain <file> --dry-run` on a two-step chain there listed `[1/2] Step one` and `[2/2] Step two`, and so did `claude-chain`.
- `sarban setup --type polyrepo` in an empty folder, stopped with SIGINT at the first settings question: exit 130, and the folder was still empty.

**The plan, point by point.**
- Verdicts: points 1, 2a, 3, 5 and 6 are done as the table says. Nothing found contradicts 2b or 4, and they were not touched.
- Part A: as planned, with the departure step 1 recorded (a shim runs `sbagents`, not `sarban`). Every test the plan names exists: `sbagents.test.ts` "chains from the bundle and the installed shims" (6 cases, both orders), `global.test.ts` (shim replaced, foreign file kept, `--uninstall` leaves a shim), `test_setup_kit.py` `test_chains_group_and_review_pr`, `single.test.ts` (chain skills and `/review-pr`; the skip with its reason).
- Part B: the three scenarios in `integration_panel.py`, the two fixes, and the `narrow:` cause, as step 2 recorded.
- Part C: the rule and the five named cases, plus one more (`interrupt.test.ts`, 6 cases).
- Part D: both workflows as planned. The release smoke test runs `sarban chain --where` and `claude-chain --where`.
- Part E: done above.
- Missing or different: nothing beyond the departures already recorded in steps 1 and 2.

Commits: as in the earlier steps, the shared tree's auto-committer committed each file a few seconds after it was saved (`d8f0b1f8` to `42a8bdb1`). Each commit holds only this step's files. Some use the scope `readme`. They were left as they are. The temp folders of the hand checks are under the sandbox temp folder and were not committed.

Ready to release

## Status — 2026-12-13 — step 5: release `v0.2.1`

Released: https://github.com/andfaulkner/sarban/releases/tag/v0.2.1 (tag `v0.2.1` on `0678f8d1`).

- Checks before the release: step 4 ends `Ready to release`; `gh repo view` says `PUBLIC`; `--list-payload` lists 145 files, all tracked, and no `.env` but `.env.example`.
- Version: `package.json` and the two root entries of `package-lock.json` set to `0.2.1` by hand. The shared tree's auto-committer committed that as `156a928b` (`chore: bump version to 0.2.1`) a moment after the edit. The `CHANGELOG.md` entry is `0678f8d1`.
- Pushed `sarban-setup` (`156a928b..0678f8d1`) and only the tag `v0.2.1`.
- Release workflow run `49215291978` passed on the first try. Every step was green: tag check, setup and sbagents tests, build, smoke test, publish. The only annotation is GitHub's Node 20 deprecation notice for `actions/*@v4`/`v5`. The release has `sarban`, `install.sh` and `SHA256SUMS`.
- Real install from `releases/latest/download/install.sh`, into temp `HOME`, cache, config, Claude folders and `XDG_CONFIG_HOME`, with stub `claude`, `gh`, `npm` and `pinchtab` first on `PATH`, using `--bin-dir <temp>/bin`:
  - The checksum matched. The install wrote `sbagents`, the `sarban` link and the `claude-chain` and `chain-watch` shims.
  - `sarban --version` printed `release: v0.2.1` and `commit: 0678f8d`.
  - In a new temp git repo, `claude-chain --where` named that repo as the project and the runner in the unpacked cache copy. `chain-watch --help` printed its usage. Both exited 0.
  - `sarban setup --type single --defaults --no-ai < /dev/null` exited 0 and wrote `.sarban/setup.json` (`type: single`). It installed `create-chain`, `feature-chain` and `review-pr`, with `commit`, `create-pr`, `fix-pr-checks` and `fix-pr-loop`.
- Nothing failed. No `v0.2.2` was needed.
