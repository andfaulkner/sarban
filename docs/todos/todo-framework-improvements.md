# TODO - Sarban framework improvements

A list of possible improvements to the framework, from a read-only survey on 2026-12-07 (core CLI and setup; agents dashboard and chains; skills, rules, docs, tests and CI). Nothing here is built yet.

**Marks**
- `- [ ]` chosen to build.
- `- [ ] [review]` not decided; needs a look before anyone builds it.
- ✔ the claim was checked in the files by hand. Everything else was reported by the survey with a file and line and has not been re-checked.
- (?) nobody has verified this; check before acting.
- Size: **S** under half a day, **M** a day or two, **L** more.

Every item has a **Test** line: how to prove it works once built. New tests are Vitest projects in the existing style (TypeScript driving bash or Python), one folder per project under `tests/`.

**Before building anything:** take a baseline. Copy `HEAD` to a temp folder (`git archive HEAD | tar -x -C <tmp>`, link `node_modules`), run `npx vitest run --reporter=json` there outside the sandbox, and keep the result. Compare the final run against it so failures that were already there are told apart from new ones.

**Suggested build order for the chosen items:** A4, A7, A13, A14, A15, A17 → A8, A9, A10 → A11, A12 → A6 → C5 → E1, E2 → D1, D2 → L.

---

## A. Confirmed bugs

- [ ] [review] **A1 · The commit guard does not run for `git -C <repo> commit`** (S) ✔
  - Why: `scripts/hooks/pre-commit-guard.sh:17` runs only when the command contains the exact text `git commit`. `git -C repos/x commit …` has `-C repos/x` between the two words, so the hook exits at once and skips all three checks: staged nested repos, staged `.env` files, and lint. This is the form CLAUDE.md tells background jobs to use for child repos. The code that reads the `-C` folder is already on line 37; it is never reached.
  - Do: match `git`, an optional `-C <dir>`, then `commit`, at command position.
  - Test: in `tests/hooks`, a temp repo with a staged `.env`; the hook must exit 2 for `git commit -m x`, `git -C <dir> commit -m x`, `git -C "<dir with space>" commit` and `cd <dir> && git commit`; exit 0 for `git log --grep "git commit"` and `echo "git -C x commit"`.

- [ ] [review] **A2 · `REPO_SOURCES` in `.env` is ignored by setup** (S) ✔
  - Why: README, CLAUDE.md and `.env.example` say to set `REPO_SOURCES` and `REPO_EXTERNAL_FILE` in `.env`. `scripts/setup/setup.sh:352,457` reads them from the shell environment only; `.env` is read just for name, email, username and `GITHUB_ORG`. Following the docs gives the default `repos/` scan and no error.
  - Do: when the shell has not set them, read `REPO_SOURCES` and the `REPO_EXTERNAL_*` keys from `.env` with the existing `env_get` helper.
  - Test: in `tests/discover-repos`, a temp workspace whose `.env` sets `REPO_SOURCES=external` and an index file; `discover_repos` must find the external repos with a clean environment. A shell value must still win over `.env`.

- [ ] [review] **A3 · Chain Devin steps can hang on the workspace-trust prompt** (S) ✔
  - Why: `scripts/claude-chain:167` has `DEVIN_DEFAULT_ARGS="--permission-mode dangerous"`. `scripts/sb-bg:157` and `scripts/sb-agents-helper.py:655` also pass `--respect-workspace-trust false`.
  - Do: use the same default in all three; better, define it once (see C11).
  - Test: in `tests/claude-chain`, run a Devin step against `fake-devin-p.py` and assert the recorded argv has both flags. Add a test that the three files hold the same default string.

- [ ] **A4 · `./sb` and `sb-git` break under macOS's own bash 3.2** (S)
  - Why: `sb:389,420` use `${1,,}`; `scripts/sb-git:25` uses `declare -A`. `setup.sh:17-24` re-runs itself under a newer bash; these two do not.
  - Do: a shared `scripts/_bash4.sh`, sourced first thing in `sb` and `sb-git`. If bash is older than 4, re-run under `/opt/homebrew/bin/bash` or `/usr/local/bin/bash`; if neither exists, print a clear error and exit 1. A sourced file sees the caller's `$0` and `"$@"`, so the re-run keeps the arguments.
  - Test: in `tests/sb-menu`: `/bin/bash sb help` and `/bin/bash scripts/sb-git help` exit 0 (on macOS `/bin/bash` is 3.2; on Linux the test passes trivially). For the error path, source `_bash4.sh` with the candidate list pointed at paths that do not exist and a faked old version; expect exit 1 and the message. Check arguments with spaces survive the re-run.

- [ ] [review] **A5 · Setup writes missing `CLAUDE.md` files before the repo list they are chosen from** (S) ✔
  - Why: in `setup.sh` `main`, `generate_missing_claude_md` runs before `generate_repo_list`, and it reads `.claude/selected-repos.txt` (`generate-missing-claude-md.sh:41`). On a first run it does nothing; later it uses the old selection.
  - Do: move it after `generate_repo_list`. Update the step list in `.claude/rules/setup-script.md`.
  - Test: a test that reads the body of `main` and asserts the order. A temp-workspace run with a stubbed `claude` that records which repos it was asked about.

- [ ] **A6 · `./sb setup --defaults` still prompts** (S)
  - Why: `main` always calls `maybe_migrate_repos` (prompt at `migrate-repos.sh:646`); `setup_env` (`setup.sh:73`) and `setup_statusline` (`:1206`) prompt in every mode. With no terminal, `read` fails under `set -e` and setup aborts.
  - Do: in `--defaults` and `--all`: skip the migrate step; keep an existing `.env`, or write the detected values when there is none; skip the statusline step with a note, because it edits `~/.claude/settings.json`.
  - Test: in `tests/setup-env`, call each of the three functions in non-interactive mode with stdin from `/dev/null` under `set -e`; each must return 0 and not read. With an existing `.env`, the file is unchanged. With none, the six identity keys are written from detected values. The statusline step leaves a temp `HOME` untouched. Interactive mode still prompts (feed answers on stdin).

- [ ] **A7 · `./sb <cmd>` before setup, with no terminal, exits 0** (S) ✔
  - Why: `sb:40-43` prints a hint and exits 0, so Claude reads it as success.
  - Do: print the hint to stderr and exit 1 in that branch only.
  - Test: in `tests/sb-menu`, copy `sb` into a temp tree with no `.claude/selected-repos.txt`; `./sb status </dev/null` exits 1 with the hint on stderr. `./sb help` and the other "no setup needed" commands still exit 0.

- [ ] **A8 · Chain parser: a `##` inside a prompt renames the step; counts disagree; unknown keys vanish** (S)
  - Why: `scripts/claude-chain:704-707` treats any `## ` line in a step as its heading and drops the line. `scripts/sb-agents-chains.py:98` and `scripts/sb-agents-dash/pr_links.py:675` count steps with `text.count(separator)+1`, so a separator written inline in a prompt gives a count that differs from the names. The `case` at `claude-chain:674-683,718-725` has no default, so `efort: high` is dropped silently.
  - Do: in both the bash and Python parsers, a `## ` line is the step heading only when it is the first non-blank line of the step; later ones stay in the prompt. An unknown `key:` line after the heading is kept as prompt text, with a warning on stderr. Count separators as whole lines only. Check first that the preamble block itself has no `## ` line.
  - Test: shared fixture files in `tests/claude-chain/fixtures/` (heading inside prompt, inline separator, misspelled key, step with no heading, metadata then prompt). Each is run through `claude-chain --dry-run` and through `parse_step_names` / `read_chain_file`; both must give the same names and the same count, and the prompt must still contain the `## ` line. Assert the warning text for the misspelled key. Run every existing chain file under `docs/prompts/` through both parsers before and after and assert the names are unchanged.

- [ ] **A9 · A blocked Claude chain step is retried while the first agent keeps running** (S)
  - Why: `claude-chain:1095-1100` marks the step failed and says the agent "is still blocked"; the retry loop then launches a second agent. The Devin path stops the process first (`:1270`).
  - Do: in the retry loop, when another attempt will follow and the backend is Claude, run `claude stop <id>` on the earlier attempt and say so. When no retry is left, leave it running as now.
  - Test: in `tests/claude-chain`, a fake `claude` on `PATH` that logs each call and reports the first agent as blocked; set the blocked timeout to a few seconds. Assert the log order is launch, `stop <first id>`, launch. With `--retries 0`, assert no stop is sent. Run outside the sandbox (the suite uses `nohup`).

- [ ] **A10 · Chain tests write into the real `tmp/chain-runs/`** (S) ✔
  - Why: `tests/claude-chain/unit.test.ts:13-18` makes temp chain files but does not set `CHAIN_STATE_DIR`, and never removes the temp folders. 210 `test-chain-*` files are in `tmp/chain-runs/` now.
  - Do: set `CHAIN_STATE_DIR` to a temp folder in every chain test and remove temp folders in `afterAll`. Then delete the leaked `tmp/chain-runs/test-chain-*` files, only after checking each one names a `chain-test-` temp path.
  - Test: count the entries in `tmp/chain-runs/` before and after running `--project claude-chain --project chain-watch`; the count must not change. Add that check as a test in the project itself.

- [ ] **A11 · Seven dashboard Python suites are never run** (S)
  - Why: `tests/sb-agents/unit.test.ts` lists suites by hand. Not listed anywhere: `test_dash_clock.py`, `test_dash_discard_pending.py`, `test_dash_hide_done.py`, `test_dash_move.py`, `test_dash_sort_picker.py`, `test_dash_tooltip.py`, `test_dash_view_focus.py`.
  - Do: register the seven in the existing pattern. Add a guard test: every `tests/sb-agents/test_*.py` is named in some `*.test.ts`. If a suite has rotted, fix it when the fix is small; otherwise say so and leave it marked.
  - Test: run each of the seven directly with `python3` first and note the result. Then the guard test; prove it by adding a dummy `test_zzz.py` and seeing it fail.

- [ ] **A12 · PTY test wrappers pass on `SKIP`** (S) ✔
  - Why: `tests/sb-agents/{queue-chain,panel,queue-park,saved-views}.test.ts` accept `/ALL PASS|SKIP/`, so they pass wherever `ht` or tmux is missing, CI included.
  - Do: when the output says `SKIP`, call the test context's `skip()` so the run shows it as skipped. With `SB_REQUIRE_PTY_TESTS=1`, a skip is a failure.
  - Test: run the four wrappers with `PATH` trimmed so `ht` and tmux are missing: the report must show 4 skipped, 0 passed. Same again with `SB_REQUIRE_PTY_TESTS=1`: 4 failed. With the tools present, outside the sandbox: they pass.

- [ ] **A13 · Two skills use `tools:` in place of `allowed-tools:`** (S) ✔
  - Why: `.claude/skills/create-pr/SKILL.md:6` and `.claude/skills/git-wrap-changes/SKILL.md:5`. Skills take `allowed-tools`; `tools` is an agent field, so these pre-approvals are probably ignored.
  - Do: rename the key in both. Edit with the Edit tool: sandboxed Bash cannot write under `.claude/skills`.
  - Test: a frontmatter test over every `.claude/skills/*/SKILL.md` (following symlinks): the frontmatter parses, has `name` and `description`, and has no `tools:` key. Then run `/create-pr` once and confirm its git commands no longer ask for permission.

- [ ] **A14 · The token seeder runs on every tool call** (S) ✔
  - Why: `scripts/seed-gh-token-cache.sh` says "runOnce" but `.claude/settings.json:293` wires it to PreToolUse with an empty matcher. It runs `gh auth token` and rewrites `tmp/.gh-token-cache` each time, and writes the token before `chmod 600`.
  - Do: return at once when the cache exists, is not empty and is under 15 minutes old (`find <file> -mmin -15` works on BSD and GNU). Write with `umask 077` to a temp file, then rename. Fix the comment.
  - Test: in `tests/hooks`, copy the script into a temp tree with a fake `gh` on `PATH` that appends to a counter file. First run: one call, file mode 600, content correct. Second run: no new call. Backdate the file by 20 minutes (`touch -t`): one more call. With `gh` failing, an existing cache is left as it was. Time 20 runs and assert the cached path is well under 50 ms each.

- [ ] **A15 · `bash-guardrails.sh` blocks harmless commands with a `|` inside quotes** (S)
  - Why: its patterns allow a command after `|` (`bash-guardrails.sh:47-49`), so `grep 'a\|gh repo clone' file` reads as a `gh` call. It blocked the survey twice.
  - Do: before the command-position checks, replace each quoted string with a placeholder (one perl substitution over the whole text, single and double quotes, leftmost first). A placeholder, not an empty string, so `git -C "dir" reset --hard` still matches. The attribution-trailer check keeps reading the raw text, since the message is inside quotes.
  - Test: in `tests/hooks`, a table of commands with the expected exit code. Allowed: `grep 'x\|gh repo clone' f`, `grep "a\|npm ci" f`, `echo "git reset --hard"`, `git commit -m "mentions git reset --hard"`. Blocked: `git reset --hard`, `git -C "my dir" reset --hard`, `cd x && gh pr list`, `gh pr create --title "a | b"`, `npm ci`, `git commit -m "x\n\nCo-Authored-By: y"`. Each sandbox case is also run with `dangerouslyDisableSandbox: true` and must pass. Multi-line commands and heredocs get a case each.

- [ ] [review] **A16 · The morning briefing fails on macOS** (S)
  - Why: `scripts/briefing/generate-briefing.sh:261` uses `head -n -1`, which BSD `head` rejects; with a webhook set, `pipefail` ends the script before the notification. `install-launchd.sh` runs it under `/bin/bash` 3.2, which has no `mapfile` (`:95`).
  - Do: use `sed '$d'`; source `_bash4.sh` (A4).
  - Test: a new `tests/briefing` project: run the Slack-posting function with a stub `curl` and assert it reaches the end. `/bin/bash -n` is not enough; run the script with `/bin/bash` and stubbed tools.

- [ ] **A17 · `sb-worktree` and repo discovery use different worktree layouts** (S)
  - Why: `scripts/sb-worktree:137` creates `<repo>/.worktrees/<ticket>`. `derive_worktree_id` (`scripts/setup/_repo-utils.sh:84-98`) only knows `<repo>.worktrees/<branch>`, so a worktree made by `sb-worktree` and listed in the external index gets a bare name and a warning. The CLAUDE.md example path (`my-frontend-wt-fix-login`) has neither form.
  - Do: `derive_worktree_id` also accepts a path part that is exactly `.worktrees`, taking the part before it as the repo: `<repo>-wt-<name>`. Existing worktrees do not move. Fix the examples in CLAUDE.md and README.
  - Test: in `tests/discover-repos`: `/a/repos/my-repo/.worktrees/PROJ-1` → `my-repo-wt-PROJ-1`; nested `/a/my-repo/.worktrees/feat/x` → `my-repo-wt-feat-x`; the three existing sibling-layout cases unchanged; an orphan path still warns. End to end: `./sb worktree create` in a temp workspace, list the result in an index file, run discovery, assert the id.

- [ ] [review] **A18 · `sb-ticket switch` stashes dirty repos and never restores them** (S)
  - Why: `scripts/sb-ticket:419-420`; stash failures are ignored too.
  - Do: name the stash after the ticket being left, and pop it when switching back; or refuse to switch a dirty repo and say why.
  - Test: a new `tests/sb-ticket` project with temp repos: dirty a file, switch away and back, assert the change is restored and `git stash list` is empty.

- [ ] [review] **A19 · Small bugs in the context generators** (S)
  - Why: `generate-repo-oneliners.sh:123` (`grep -c … || echo 0` yields two lines and an arithmetic error); `generate-missing-claude-md.sh:142` always prints "(0 failed)"; `generate-integration-map.sh:116` counts the folder existing as success, so a cancelled run passes the skip check at `:51`.
  - Do: fix each; write the integration map to a temp folder and rename on success.
  - Test: a new `tests/context-generators` project with a stub `claude`: zero matches, a failing repo, and a run killed half way.

## B. Safety and guardrails

- [ ] [review] **B1 · Add deny rules; trim the allow list** (M) ✔
  - Why: `.claude/settings.json` has 278 allow rules and `"deny": []` (line 284). Allowed: `Bash(rm:*)`, `Bash(git:*)` (covers `push --force` and `clean -f`), `Bash(curl:*)`, `Bash(npm publish:*)`, `Bash(osascript:*)`. The only brake on destructive git is `bash-guardrails.sh`, which blocks `reset --hard` and one checkout form.
  - Do: deny force push, `git clean -f`, `npm publish`. Remove shell-fragment entries (`Bash(done)`, `Bash(for:*)`, `Bash(if:*)`), redundant pairs, and WebFetch domains from one company's stack.
  - Test: a settings lint test: the file parses; no allow entry is a bare shell keyword; the deny list holds the agreed patterns; no entry is both allowed and denied. By hand: ask a session to run `git push --force` and see it refused.

- [ ] [review] **B2 · Guard hooks pass everything when `jq` is missing** (S)
  - Why: every guard reads the command with `jq`; without it the command is empty and the hook exits 0 (`bash-guardrails.sh:15-16`, `pre-commit-guard.sh:15`). Setup checks only `git` and `gh` (`setup.sh:149-164`).
  - Do: hooks exit 2 with "install jq" when it is missing; setup checks for it. E2's doctor reports it in the meantime.
  - Test: in `tests/hooks`, run each guard with a `PATH` that has no `jq`: exit 2 and the message. `check_dependencies` fails without `jq`.

- [ ] [review] **B3 · Enforce the background-job commit rules in a hook** (S)
  - Why: CLAUDE.md forbids `git add -A`, `git add .`, `git commit -a` and a bare `git commit` in jobs. Nothing blocks them; the Stop hook only catches forgotten commits.
  - Do: block those forms in `bash-guardrails.sh` when `CLAUDE_JOB_DIR` is set.
  - Test: the A15 table run twice, with and without `CLAUDE_JOB_DIR`: blocked with, allowed without. `git commit -m x -- file` allowed in both.

- [ ] [review] **B4 · Rewrite `filesystem-boundaries.md`** (S)
  - Why: it allows edits only under `~/projects` and four other folders. That breaks a clone anywhere else and contradicts `./sb chain-install` and `sidekick install`, which write to `~/.local/bin` and `~/.claude`. It also has a `description:` key, which rules do not use.
  - Do: state it as "the workspace, the selected repos, and the install targets Sarban documents".
  - Test: no automated test; read it against the list of places the tooling writes (E2's footprint check gives that list).

- [ ] [review] **B5 · Generate `.devin/config.json` from the Claude settings** (M)
  - Why: it is a hand copy (236 allow, 53 deny) and has drifted: `mcp__atlassian__editJiraIssue` is in one and not the other. It also has deny rules the Claude file lacks.
  - Do: a small script that writes it from `.claude/settings.json` plus a Devin-only overrides file.
  - Test: a parity test that runs the script and fails when the committed file differs from its output.

- [ ] [review] **B6 · `file-guardrails.sh` only sees Edit and Write** (M)
  - Why: it checks `tool_input.file_path`, so `sed -i` or a redirect in Bash gets past `.claude/protected-paths.txt`.
  - Do: in the Bash guard, block commands that name a protected path together with a write form (`>`, `>>`, `sed -i`, `tee`, `mv`, `cp`, `rm`).
  - Test: in `tests/hooks`, a protected-paths file and a table of Bash commands, blocked and allowed.

- [ ] [review] **B7 · Git-credential setup changes every discovered repo** (S)
  - Why: `setup-git-credentials.sh:63-66` edits the `.git/config` of every repo found, by appending raw text; the `helper =` line clears inherited helpers (`:102`); worktrees are skipped (`:65`).
  - Do: selected repos only, through `git config`.
  - Test: temp repos, selected and not; assert only the selected ones change and `git config --get-all credential.helper` is what is expected.

- [ ] [review] **B8 · MCP defaults** (S)
  - Why: `enableAllProjectMcpServers: true` (`settings.json:286`), and `.mcp.json.example` ships an unpinned `npx -y @modelcontextprotocol/server-puppeteer`, which `docs/tools/web-scraping-options.md:74` calls archived.
  - Do: pin it or drop it; add the PinchTab entry that `setup.sh:166-168` says is there.
  - Test: a lint test: every `npx` entry in `.mcp.json.example` has a version.

- [ ] [review] **B9 · Tighten what `.gitignore` re-allows** (S) (?)
  - Why: all of `.claude/**` and `docs/**` is committable, so anything a plugin writes there can be committed by accident. `docs/prompts/chain-step-preamble.md` stays tracked only because it already is; there is no `!` line for it.
  - Do: list the allowed `.claude/` subfolders by name; add the `!` line.
  - Test: create a file at each path that should be ignored and assert `git check-ignore` says so; assert every tracked file is still not ignored.

- [ ] [review] **B10 · The `code-reviewer` agent can edit files** (S)
  - Why: its tools include Write and Edit; `security-auditor` is read-only.
  - Do: Read, Grep, Glob and Bash only.
  - Test: an agent frontmatter test: the file parses, has `name`, `description` and `model`, and reviewers have no write tools.

## C. Chains and background jobs

- [ ] [review] **C1 · One chain parser, plus `claude-chain --check`** (M)
  - Why: three hand-written parsers read chain files (the bash runner, `sb-agents-chains.py`, `sb-agents-dash/pr_links.py`) and they disagree, so the dashboard can show a different step count or names than the runner runs. Nothing checks a file before launch: a misspelled key is dropped and a step with no preamble still runs. A8 fixes the two worst bugs in place; this is the real cure.
  - Do: one Python parser that the runner, the launcher and the dashboard all call. `--check` reports unknown keys, a `##` inside a prompt, a missing preamble and empty steps. `/create-chain` runs it before launch.
  - Test: the A8 fixtures through the one parser from all three callers. `--check` on a good file exits 0; one fixture per kind of problem exits 1 with its message.

- [ ] [review] **C2 · Make the chain runner safe** (M)
  - Why: three gaps. A retry runs beside the blocked first attempt (A9 fixes this one). There is no time limit on a step: the wait loop is `while true` (`claude-chain:1030`). There is no signal handling: a killed runner leaves its step running with no owner, and the state file does not say where it stopped.
  - Do: a wall-clock limit per step (`timeout:` key and a flag); trap `INT` and `TERM`, write the state, and stop or hand off the running step.
  - Test: fake `claude` that never finishes: the step fails at the limit. Send `TERM` to the runner mid-step: the state file names the step and `--resume` picks it up.

- [ ] [review] **C3 · A machine-readable events file from the runner** (M)
  - Why: `chain-watch.py:260-333` learns what happened by scraping the runner's printed text; both find the job id as the first 8-hex token (`claude-chain:1410`).
  - Do: the runner appends JSONL events (step start, job id, attempt, result). The watcher and the dashboard read them.
  - Test: run a two-step chain with a fake `claude`; assert the event sequence. Change the runner's printed wording and assert `chain-watch status` still works.

- [ ] [review] **C4 · One "is this job done" implementation** (M)
  - Why: three exist: `claude-chain` `read_job_state` (`:968-1007`), `chain-watch.py` `job_info` (`:379-451`), and the helper's `job_activity`. Only the helper uses the exact turn hook. The runner also hard-codes `$HOME/.claude/jobs` (`:1024`) and ignores `SB_AGENTS_JOBS_DIR`.
  - Do: the chain tools ask the helper.
  - Test: a set of saved `state.json` and turn-record fixtures; all three callers must give the same answer for each.

- [ ] **C5 · Safe dashboard state files** (M) ✔
  - Why: prefs, pins, current, active, order and tag icons are written with a plain `open(...,"w")` and no lock (`sb-agents-dash/prefs.py:36-41`, `dash_init.py:412-441`, `constants.py:403-407`). Several dashboards can run at once. A read that catches a half-written file returns empty (`prefs.py:26-33`), and the next save makes the loss permanent. `read_queue` (`sb-agents-helper.py:3551`) and `read_pins` (`:1498`) do the same; `load_sidecar` (`:300`) raises on a corrupt file.
  - Do: add `write_json_atomic(path, data, **dump_args)` to the helper, in the pattern `save_sidecar` already uses (`:308`), with a per-process temp name. Use it for every plain JSON write in the dashboard parts. Readers that return empty on a corrupt file first copy it to `<name>.corrupt`. `load_sidecar` does the same and stops raising. Where one function reads, changes and writes, hold the existing `meta_lock`.
  - Not in scope: version fields. They change file formats that older installed `sbagents` bundles also read. See C14.
  - Test: `tests/sb-agents/test_state_files.py`, registered in `unit.test.ts`. (1) `json.dump` made to raise half way: the old file is intact and no temp file is left. (2) A corrupt prefs file: load returns defaults, `<name>.corrupt` holds the bad bytes, a later save does not remove it. (3) Two processes each writing 500 times while a third reads: every read parses. (4) Same three for the queue, pins and the sidecar. (5) A grep test: no `open(..., "w")` followed by `json.dump` is left in `scripts/sb-agents-dash/`. Then by hand in the real curses UI inside the tmux panel host (`sb-agents-ui`), not only `--render`: pin a job, change the sort, quit, reopen, and confirm both stuck; run two dashboards and change prefs in each.

- [ ] [review] **C6 · Retention and `./sb clean`** (M) ✔
  - Why: nothing prunes `tmp/chain-runs/` (225 entries), `queue-watch.log`, the archive log, `run.json`'s `earlier_logs` (`chain-watch.py:247`) or `~/.claude/jobs` (371 entries; archiving is manual).
  - Do: `./sb clean [--dry-run]` with an age for each kind, and an optional auto-archive age.
  - Test: a temp state tree with files of known ages; `--dry-run` lists exactly the old ones and removes nothing; a real run removes them and leaves running chains alone.

- [ ] [review] **C7 · Notify when a chain, queue step or job finishes or fails** (M)
  - Why: nothing does. The only notifications are Claude Code's own, handed to `terminal-notifier`.
  - Do: desktop notification first; a Slack DM as an option (the dashboard already holds a Slack token).
  - Test: a stub notifier on `PATH` that logs calls; run a chain to done and to failed and assert one call each with the right text. No call when the option is off.

- [ ] [review] **C8 · A file-claim list for parallel jobs** (M)
  - Why: jobs share one working tree and index. Two jobs editing one file has happened here before.
  - Do: a job records the files it is editing; a PreToolUse hook warns another job before it edits the same file.
  - Test: two fake job ids against a temp claims file: the second edit of a claimed file gets the warning, a different file does not, and a finished job's claims are released.

- [ ] [review] **C9 · A `check:` line per chain step** (S-M)
  - Why: a bad step feeds the next one. `preflight:` already runs a command before a step.
  - Do: a command that must pass after the step before the next one starts.
  - Test: a chain whose step 1 has `check: false`: step 2 never launches and the result says why. With `check: true` it runs.

- [ ] [review] **C10 · Parallel chain steps** (L)
  - Why: steps run strictly one after another (`claude-chain:1290`).
  - Do: a `parallel:` group with a join. Needs C8 first.
  - Test: a fake `claude` that records start and end times; steps in a group overlap, the step after the group starts only when all are done, and one failure fails the group.

- [ ] [review] **C11 · Remove Devin and Claude duplication in the launch path** (M)
  - Why: the Devin default args exist three times (the cause of A3). "Snapshot the session ids, launch, diff" is written in both `sb-bg:174-209` and `claude-chain:1143-1184`.
  - Do: `claude-chain` launches through `sb-bg`, or both source one file.
  - Test: the existing fake-Devin tests still pass; a grep test that the default args string appears once.

- [ ] [review] **C12 · Cheaper polling** (S-M)
  - Why: the activity pass parses `state.json` for every job folder every 5 s before checking which are alive (`sb-agents-helper.py:2359` runs before the test at `:2239`), and runs `ps` twice (`job_rows.py:21`). The chain runner starts the 6,400-line helper on each poll of a Devin step (`claude-chain:1227`).
  - Do: check liveness first; reuse the one `ps` result; cache the Devin state between polls.
  - Test: a temp jobs folder with 400 dead jobs and 3 live ones: count file reads per pass (patch `open`) before and after, and assert the rows are the same.

- [ ] [review] **C13 · A log and debug mode for the dashboard** (S)
  - Why: there is no log file; 42 `except Exception` blocks swallow errors; the live-map thread has no handler (`dash_reload.py:252-264`); the crash note is written only inside the panel host.
  - Do: a rotating log, a `threading.excepthook`, and `SB_AGENTS_DEBUG=1`.
  - Test: make the live-map function raise in a test: the log has the traceback and the dashboard keeps running.

- [ ] [review] **C14 · Version fields for state files that lack one** (M)
  - Why: `queue.json`, the sidecar, `groups.json`, pins, current, active, order, dash prefs and chain state files carry no version. Left out of C5 because older installed bundles read the same files.
  - Do: decide a migration rule first (readers accept both forms for one release).
  - Test: old-format and new-format fixtures both load; a newer version than the code knows is left untouched with a message.

## D. Context quality

- [ ] **D1 · Real staleness tracking for generated context** (M)
  - Why: `sb:58-85` looks only at the age (14 days) of two files, and only when `./sb` runs with no arguments in a terminal (`sb:708`). Missing files are skipped silently: this workspace has no `integration-map/` and nothing says so. `./sb regenerate-context` never refreshes `repo-oneliners.txt` or `base-branches.txt`.
  - Do:
    - New `scripts/context-status.sh` with `record <file>` and `check [--quiet|--hook]`.
    - `record` writes `.claude/context-manifest.tsv` (add it to `.gitignore`): for each generated file, the time and each selected repo's base-branch commit.
    - `check` reports `repo-details.md`, `repo-oneliners.txt`, `base-branches.txt` and `integration-map/` as ok, missing or stale, with the reason: the selected repo list changed; for repo-details and oneliners, a repo's `CLAUDE.md`, `README.md` or `package.json` changed on its base branch since the record; for the integration map, a repo's `package.json` or compose file changed, or its base branch moved 100+ commits (`SB_CONTEXT_STALE_COMMITS`); for base branches, a selected repo has no entry or its listed branch is gone; with no record, the old 14-day age rule.
    - Setup's generators and `regenerate-context.sh` call `record` after a successful write.
    - `./sb regenerate-context` gains `--status`, `--stale`, `--oneliners` and `--base-branches`. Base-branch detection moves out of `setup.sh` into a small shared script.
    - A SessionStart hook, `scripts/hooks/session-context-check.sh`, prints one line when something is stale or missing and nothing otherwise. Wire it in `.claude/settings.json`; if that file cannot be edited from a job, call it from `session-auth-check.sh`.
    - `sb`'s menu warning uses the same check.
  - Not in scope: regenerating one repo's section at a time. See D9.
  - Test: a new `tests/context-status` project. A temp workspace with real git repos (`git init`, a base branch, a commit). Cases: record then check is ok; change `CLAUDE.md` on the base branch → repo-details and oneliners stale, integration map ok; change it on a feature branch only → still ok; change `package.json` → all three stale; 100 empty commits → integration map stale, 99 → ok; add a repo to the selection → all stale with "repo list changed"; remove one → the same; delete a generated file → missing; no manifest and an old mtime → stale by age; a base-branches entry that names a deleted branch → stale. The hook prints nothing when ok, one line when stale, and exits 0 either way. With ten repos the hook finishes in under a second. `regenerate-context --stale` with a stub `claude` regenerates only the stale files and records them. By hand in this workspace: `./sb regenerate-context --status`.

- [ ] **D2 · Cut always-loaded context** (M) ✔
  - Why: `CLAUDE.md` is 3,723 words and the 12 unscoped rules add about 1,500, roughly 9-10k tokens in every session. The dashboard and chain internals (CLAUDE.md lines 55-69) and the directory tree and configuration sections (125-226) are needed only sometimes.
  - Do: nothing is deleted; text moves to files that load when needed.
    - Move the three dashboard and chain sections to a new `docs/reference/chains-and-global-tools.md`, and the directory tree, `REPO_SOURCES` and configuration sections to `docs/reference/workspace-layout.md`. Leave two or three lines and a link for each. Shorten the long rows of the command table and point to `./sb help`. Target: about 2,000 words.
    - Scope `lint-and-typecheck.md` to `repos/**` and `docs-convention.md` to `docs/**`, each with a one-line pointer left in CLAUDE.md, so repos outside `repos/` and brand-new docs are still covered.
    - Cut `browser-automation.md` to the rule itself; the command list is in the pinchtab skill.
    - Leave the two chain rules alone (171 words together): a path-scoped rule may not load before a new chain file is written (?).
  - Test: a new `tests/context-budget` project. (1) CLAUDE.md plus the unscoped rules stay under a word budget set just above the new total, so it cannot creep back. (2) Every file CLAUDE.md links to exists. (3) Every scoped rule has valid `paths:` frontmatter. (4) Nothing was lost: every `./sb` command, env var name and file path named in the old CLAUDE.md appears in the new CLAUDE.md or in a file it links to (compare against `git show HEAD:CLAUDE.md`). Then by hand: start a fresh session, read a file under `repos/` and confirm the lint rule loads; open a file under `docs/` and confirm the docs rule loads; ask for a chain and confirm `/create-chain` is still invoked.

- [ ] [review] **D3 · Make the code map readable** (M) ✔
  - Why: `docs/reference/sb-agents-code-map.md` is 127 lines but about 8,150 words; one line is a 2,546-word paragraph. Every dashboard change must read it first.
  - Do: a short index plus per-area files; tables in place of paragraphs.
  - Test: no line over a set length; every script under `scripts/sb-agents*` is named in the map (see D4).

- [ ] [review] **D4 · Guard the code map with a test** (S)
  - Why: it is missing 32 `SB_AGENTS_*` variables, 2 scripts (`chain-install.sh`, `hooks/notification-redirect.sh`) and 6 state files, and documents an events log that nothing writes.
  - Do: fill the gaps, then add the test.
  - Test: the test itself: every `SB_AGENTS_*` and `SB_CHAIN_WATCH_*` name read in the code appears in the map; every file in the map exists; every dashboard part is listed.

- [ ] [review] **D5 · One repo-details generator** (S)
  - Why: the prompt exists twice and has drifted. `setup.sh:1083` passes no repo paths, so it is wrong for repos outside `repos/`; `regenerate-context.sh:114-117` does pass them. The `repo-expert` skill hardcodes `repos/<name>/CLAUDE.md` (line 20).
  - Do: one script both call; `repo-expert` reads `selected-repo-paths.txt`.
  - Test: a stub `claude` that saves its prompt; from setup and from regenerate-context the prompt is the same and holds the external path.

- [ ] [review] **D6 · Test the routing promise** (M)
  - Why: the main claim is "enough context to tell which repos a ticket touches". Nothing measures it.
  - Do: a small file of past tickets with the repos they really changed, and a script that asks a cheap model to pick repos from the generated context and scores it. Run it after regenerating context, and use it to judge D2.
  - Test: the scorer itself is unit-tested with a stub model (perfect, empty and wrong answers). The real run is a number to watch, not a pass or fail.

- [ ] [review] **D7 · Shrink the skill listing** (S)
  - Why: skill descriptions total about 15,100 characters, loaded every session; the four PR-fix skills are about 1,000 each. `settings.local.json` already turns off 8 skills.
  - Do: with G1; cap descriptions at a set length.
  - Test: a test that no skill description is over the cap and the total is under a budget.

- [ ] [review] **D8 · Say so when a generated `CLAUDE.md` lands in a child repo** (S)
  - Why: setup writes one into each repo that lacks it, silently, leaving an untracked file there.
  - Do: print the list and suggest a line in `.git/info/exclude`.
  - Test: stub `claude`; assert the list is printed and names each repo written to.

- [ ] [review] **D9 · Regenerate context one repo at a time** (M)
  - Why: `repo-details.md` is one file from one model call, so one changed repo means regenerating all of it. Left out of D1.
  - Do: one section per repo, generated separately and joined.
  - Test: stub `claude`; change one repo; only that repo is asked about and the other sections are byte-for-byte the same.

## E. CLI

- [ ] **E1 · One command list in `sb`** (M) ✔
  - Why: each command is listed in four places in `sb` (the `run_command` case, `show_help`, the menu `_items`, and the 25-way "no setup needed" test at `sb:712`) and again in CLAUDE.md. They have drifted: `chain-pick`, `diff`, `log`, `checkout` and `pr` are not in help; `agents-cli`, `prs`, `jira`, `chain-watch`, `chain-install` and `agents-install` are not in the menu.
  - Do: one table at the top of `sb`: `name | group | needs setup | help text | menu label | menu text`. Generate `show_help`, the menu items and the "needs setup" test from it. The `run_command` case stays as code. Add `./sb commands` (tab-separated; `--names` for names only) and `./sb completion bash|zsh`. The menu gains an "Agents" group.
  - Test: in `tests/sb-menu`, with the existing menu tests moved onto the table. Every row has a case in `run_command`, and every case has a row. Help lists every row that has help text, and nothing else. `./sb commands --names` matches the table. Every `./sb x` in CLAUDE.md's command table is a real command. The completion script holds every name; source the bash one in a subshell and assert `COMPREPLY` for `./sb reg<TAB>`. Each "no setup needed" command exits without the setup hint in a temp tree with no selection; each other one prints it. By hand: `./sb` with no arguments in a real terminal; arrow keys, search and Tab sorting still work.

- [ ] **E2 · `./sb doctor`** (M)
  - Why: only the agents tool has one (`./sb agents-cli doctor`). Prerequisites are listed in the README and almost never checked; some failures are silent (see B2).
  - Do: new `scripts/sb-doctor`, written to run on bash 3.2 so it can report an old bash. One line per check (ok, warn or fail, with the fix); exit 1 on any fail; `--quiet` prints problems only. Checks: bash 4+ available; `git`, `jq`, `gh`, `claude`; Python 3.10+; Node 20+; `node_modules` present; tmux (warn only); `.env` exists and has no placeholder values left from `.env.example`; setup has run; each selected repo is on disk and is a git repo; each has a base branch; context status from D1; every hook script named in `.claude/settings.json` exists and is executable; the superpowers plugin is enabled (CLAUDE.md requires one of its skills); what is installed outside the repo (`~/.local/bin` links, global skills, sidekick copies, turn hooks), as information. No network calls. It does not look in `~/Library`, so the launchd briefing job is not checked.
  - Test: a new `tests/sb-doctor` project. A temp workspace (env override for the workspace root) and a temp `HOME`. A `PATH` of fake tools, each printing a chosen version. For every check, one case each for ok, warn and fail: tool missing, tool too old, `.env` missing, `.env` with a placeholder, selected repo not on disk, repo that is not git, no base-branch entry, hook script missing or not executable, plugin not enabled. Exit code is 1 when any check fails and 0 with warnings only. `--quiet` prints nothing when all is well. Run it under `/bin/bash` to prove the 3.2 path. By hand: `./sb doctor` in this workspace; every line must be true.

- [ ] [review] **E3 · Make `sb-git` friendlier to Claude** (M)
  - Why: colour codes are always on, even when piped (`sb-git:47-54`); git errors go to `/dev/null` (`:75`); repos missing on disk are skipped silently (`:111,146,188`); status is cut at 20 lines with no note (`:90,113`).
  - Do: colour off when not a terminal; report errors and missing repos; `--json` on status, branches and changes.
  - Test: a new `tests/sb-git` project with temp repos: piped output has no escape codes; a missing repo is named; `--json` parses and matches the repos' real state.

- [ ] [review] **E4 · Run multi-repo reads in parallel** (S)
  - Why: `status`, `branches`, `changes` and `log` go one repo at a time; `pull` is already parallel.
  - Do: the same pattern `pull` uses, with a cap on processes.
  - Test: output is the same and in the same order as the serial version across 10 temp repos; time it with a slowed `git` wrapper.

- [ ] [review] **E5 · One shared shell library** (M)
  - Why: colour variables are copied into 23 files and log helpers into 16. There are 10 `.env` parsers that treat `#` differently and 5 repo-path lookups; `what-next.py:157` splits on whitespace, so a path with a space breaks.
  - Do: `scripts/lib.sh` for colours, logging, `.env` reading, repo paths and file age.
  - Test: unit tests for the library (values with `#`, quotes, spaces; paths with spaces; BSD and GNU `stat`). Each converted script's existing tests still pass.

- [ ] [review] **E6 · Safer `sb git checkout`** (S)
  - Why: `sb-git:363` switches every repo with no dry run and hides why a repo failed; it does not fetch first.
  - Do: `--dry-run`, and print each failure's reason.
  - Test: temp repos, one dirty and one without the branch: dry run changes nothing and lists what would happen; the real run reports both reasons.

- [ ] [review] **E7 · `./sb upgrade` and `./sb uninstall`** (M)
  - Why: there is no documented way to pull updates without clobbering local edits to `.claude/settings.json`, and no single way to remove what Sarban put outside the repo.
  - Do: `upgrade` pulls and reports conflicts in local config; `uninstall` lists everything E2's footprint check finds and removes it on confirmation.
  - Test: a temp `HOME` with every install done; `uninstall --dry-run` lists all of it; the real run leaves the temp `HOME` as it began.

- [ ] [review] **E8 · Reach `work-tracker` from `./sb`, or drop it** (S)
  - Why: `sb ticket` reads `.claude/work-tracker/state.json`, but the sync is run by hand; `sync-all.sh:5` says it is parallel and is not.
  - Do: `./sb ticket sync`, or remove it if unused.
  - Test: with stub `gh` and a stub Jira endpoint, the sync writes the state file `sb ticket` expects.

## F. Tests, CI and lint

- [ ] [review] **F1 · Run everything in CI** (M) ✔
  - Why: the one workflow runs `--project sb-agents` only, of 20 projects. Its filter `scripts/sb-agents*` does not match files in `scripts/sb-agents-dash/` (GitHub's `*` stops at `/`; not tested on GitHub). It triggers on `scripts/hooks/**` without running the `hooks` project. There is no macOS job.
  - Do: run all projects; add a macOS job; set `SB_REQUIRE_PTY_TESTS=1` where the tools are installed (A12).
  - Test: open a PR that touches only `scripts/sb-agents-dash/prefs.py` and one that touches only a hook; both must trigger the workflow and run the right projects.

- [ ] [review] **F2 · Add shellcheck and ruff** (M; real modules for the dashboard is L)
  - Why: there is no linter config in the repo. The dashboard's 54 parts are loaded with `exec` into one namespace (`sb-agents-dash.py:275-281`), so a linter sees undefined names everywhere.
  - Do: shellcheck on all shell scripts; ruff with the shared names given as builtins, or turn the parts into modules.
  - Test: the linters run clean in CI. Shellcheck alone should flag A4, A16 and A19 before they are fixed, which is a fair check that it is configured.

- [ ] [review] **F3 · Find Python suites automatically** (S)
  - Why: the hand list is how A11 happened. A11 adds a guard; this removes the list.
  - Do: one generated test per `test_*.py`.
  - Test: add a new suite file and see it run with no other change.

- [ ] [review] **F4 · A config lint test** (M)
  - Why: nothing checks skill or agent frontmatter, the paths that skills and rules name, or the claim in CLAUDE.md that Vitest has "one project per folder under tests/" (false today).
  - Do: one `tests/config-lint` project; A13 and B10 add its first cases.
  - Test: the tests themselves; prove each by breaking a file on purpose.

- [ ] [review] **F5 · Test the untested scripts** (M)
  - Why: no test mentions `sb-git`, `sb-ticket`, `sb-worktree`, the context generators, `file-guardrails.sh`, `post-edit-typecheck.sh`, `session-auth-check.sh` or the six `fix-pr-checks` scripts.
  - Do: start with the two guard hooks, then `sb-git`.
  - Test: a list of scripts with no test, kept in a test that fails when a new script is added without one.

- [ ] [review] **F6 · Clear the carried test failures** (M) (?)
  - Why: status notes mention 8 to 14 failing tests carried from run to run (queue-move, global-exec, chain-launcher, `test_dash_nav.py`). Not re-run in this survey.
  - Do: run the baseline, then fix or delete each.
  - Test: a full run with zero failures, outside the sandbox.

- [ ] [review] **F7 · Split the big non-dashboard files** (L) ✔
  - Why: the 1000-line cap covers only dashboard parts. `sb-agents-helper.py` is 6,411 lines, `sb-agents-jira.py` 2,679, `sb-agents-attach.py` 1,699, `claude-chain` 1,484.
  - Do: split as the dashboard was split; extend `test_dash_parts.py`'s cap to them.
  - Test: the full `sb-agents` project before and after, plus the cap test.

- [ ] [review] **F8 · Speed up the PTY suites** (M)
  - Why: they take 2 to 7 minutes each (`queue-chain.test.ts` has a 420 s timeout).
  - Do: a separate slow project run before merge only, or shorter waits.
  - Test: wall-clock time of the default run before and after.

## G. Skills, agents and rules

- [ ] [review] **G1 · Merge the PR-fix skills** (M)
  - Why: `fix-pr-checks`, `fix-pr-loop`, `review-pr-and-fix-loop` and `dispatch-comment-fix` cover one problem; each description spends lines saying which of the others to use. `fix-pr-loop` reaches into `fix-pr-checks`' scripts through `$WS`.
  - Do: one skill with modes, or one shared script folder.
  - Test: the existing `fix-pr-loop` and `dispatch-comment-fix` projects still pass; a run of each mode against a test PR.

- [ ] [review] **G2 · Drop the `claude-expertise` snapshot** (S)
  - Why: it is a 976-line hand copy of the Claude Code docs, forced to load by `rules/skill-creation.md`, and it will age. Claude Code ships a `claude-code-guide` agent that reads the live docs.
  - Do: keep only what is specific to this repo; point the rule at the built-in agent.
  - Test: ask a fresh session to create a skill and confirm the frontmatter it writes passes the A13 test.

- [ ] [review] **G3 · Prune the generic agents** (S)
  - Why: twelve are stock personas (`php-pro`, `sql-pro`, `react-specialist` and others) that add little beyond "read CLAUDE.md"; some carry one company's stack. `agent-sources.md` omits `sidekick` and `skill-author`.
  - Do: keep the ones in use; have setup offer the rest by detected stack.
  - Test: the agent frontmatter test (B10); `agent-sources.md` lists every agent file.

- [ ] [review] **G4 · Fix skills that contradict CLAUDE.md** (S) ✔
  - Why: `/commit` does a bare `git commit` (forbidden in jobs); `git-wrap-changes` commits per file (CLAUDE.md says per logical change); `git-worktrees` never mentions `./sb worktree` and prefers built-in worktrees, against `no-top-level-worktrees.md`; the `integration-finder` agent writes mermaid while CLAUDE.md requires PlantUML.
  - Do: fix each text.
  - Test: a grep test for the specific phrases; read each once.

- [ ] [review] **G5 · Fix rules that contradict the setup** (S)
  - Why: `browser-automation.md` says PinchTab only, while settings allow claude-in-chrome and Puppeteer and `scrape-site` uses headless Chrome. `docs-convention.md` omits `docs/tools/` (exists), lists `docs/investigations/` (does not), and forbids `docs/superpowers/`, which the enabled plugin writes to.
  - Do: fix each; D2 already touches both files.
  - Test: a test that every folder named in `docs-convention.md` exists or is marked optional.

- [ ] [review] **G6 · Remove dead text and code** (S)
  - Why: `implement-ticket`'s "Future: Headless Mode" cites `scripts/auto-ship.sh`, which does not exist; `post-pr-to-channel.sh` has no callers; `setup-squad.sh` is a shim; `briefing/prompt.txt` is unused; `agents-sessionend-hook.sh` is not wired.
  - Do: delete each after one more grep for callers.
  - Test: the full suite still passes; `git grep` for each removed name is empty.

- [ ] [review] **G7 · Check the `/aiw:` names** (S) (?)
  - Why: CLAUDE.md tells Claude to run `/aiw:glossary-search`, but the plugin is in no marketplace (`extraKnownMarketplaces: {}`) and the skills load through symlinks under plain names.
  - Do: find out which name resolves in a live session and use that everywhere.
  - Test: invoke both names in a fresh session.

- [ ] [review] **G8 · Keep the global skills free of Sarban-only steps** (S)
  - Why: `feature-chain` assumes `./sb agents` (line 45), `./sb agents-cli list` (194) and `/aiw:glossary-search` (63), though it is installed for every repo.
  - Do: guard each with "in a Sarban workspace".
  - Test: a grep test over the three global skills for `./sb ` outside a guarded sentence; run `/feature-chain` in another repo.

- [ ] [review] **G9 · The PostToolUse formatter misses MultiEdit** (S)
  - Why: its matcher is `Edit|Write` (`settings.json:361`); the PreToolUse guard uses `Edit|Write|MultiEdit`. The script is named `post-edit-typecheck.sh` and only formats.
  - Do: add MultiEdit; rename the script.
  - Test: the settings lint test (B1) asserts the two matchers agree.

## H. Using it beyond one machine

Only worth doing if other people are meant to adopt Sarban.

- [ ] [review] **H1 · A release process** (S)
  - Why: `package.json` says 0.1.0; about 2,100 commits since that tag; the changelog's "Unreleased" has five lines. There is no LICENSE file though the package says ISC; `main` points at a missing `index.js`; `postinstall` runs patch-package with no `patches/` folder.
  - Do: fix the package fields, add the licence, tag a release.
  - Test: `npm pack --dry-run` is clean; `npm ci` in a fresh clone runs with no warning.

- [ ] [review] **H2 · Linux** (M)
  - Why: the README says Linux works, but `standup.sh:171` uses BSD `date -r`, `_github-utils.sh:101` uses BSD `stat -f` with no fallback, and CI runs one project there.
  - Do: after F1 and F2, fix what they surface.
  - Test: the full suite on the ubuntu runner.

- [ ] [review] **H3 · Remove personal leftovers** (S)
  - Why: home paths in six `docs/todos/` files; personal categories in `agent-categories.txt`; two hardcoded and different time zones in `standup.sh:255,391`; 16 internal plan files shipped to every user.
  - Do: move internal notes out of the committed tree or scrub them; read the time zone from the system.
  - Test: a grep test: no `/Users/` path in committed files.

- [ ] [review] **H4 · README gaps** (S)
  - Why: nothing on upgrading, on removing everything, or on the superpowers and tui-design plugins that CLAUDE.md and `curses-tui` need.
  - Do: three short sections; link E7.
  - Test: follow the README on a clean machine or container.

- [ ] [review] **H5 · Other providers** (L)
  - Why: GitHub, Jira and Slack are assumed throughout (15 files mention Jira).
  - Do: a thin provider layer for tickets and PRs. Only if someone needs it.
  - Test: the same test set run against a stub of each provider.

## I. New capabilities

- [ ] [review] **I1 · Cost per job and per chain** (M) (?)
  - Why: already listed in `todo.md` as "token burn rate". The helper reads transcripts turn by turn (`transcript_turns`, `sb-agents-helper.py:2399`); whether the entries carry usage numbers is not checked.
  - Do: check the transcript format first; then a column and a chain total.
  - Test: saved transcript fixtures with known totals.

- [ ] [review] **I2 · A history view** (M)
  - Why: nothing shows past jobs and chains: how long, how many retries, what failed. The archive log and chain logs hold most of it.
  - Do: pairs with C3.
  - Test: a fixture set of past runs rendered with `--render` and compared to a saved frame.

- [ ] [review] **I3 · A cross-repo change set** (M)
  - Why: `sb ticket`, `sb git pr` and work-tracker each show part of a ticket's state across repos.
  - Do: one command for a ticket's branches, PRs and checks together.
  - Test: temp repos and a stub `gh`; assert the joined table.

- [ ] [review] **I4 · A SessionStart summary** (S)
  - Why: a session starts with only the auth check. D1 adds a context line.
  - Do: one short block: selected repos, branches that differ from base, jobs that need you. Under 200 words, so it does not undo D2.
  - Test: the hook's output for a temp workspace, with a word-count limit.

## L. Housekeeping in `docs/todos/`

- [ ] **L1 · `todo.md` and `todo-sb-agents-changes.md` hold the same list twice**
  - Do: merge into one file, keeping whichever holds more, and delete the other.
  - Test: every line of the removed file is in the kept one (`grep -Fxvf`); no other file links to the removed name.

- [ ] **L2 · Items that look built are still open**
  - Why: semantic state detection (the turn hook), blocked-job surfacing (`attention_rank`) and the built-in slash commands (`BUILTIN_COMMANDS`, commit `d24a3fa6`) appear done.
  - Do: confirm each in the code, then tick it with the commit or function that proves it.
  - Test: each ticked line names a function or commit that exists (`git grep`, `git cat-file -e`).

- [ ] **L3 · `todo-agents-jira-tab-redesign.md` still says "Nothing below is built"**
  - Do: replace the header with what is built (phases 1 and 3) and what is deferred (phases 2 and 4), after checking each phase in the code.
  - Test: read the header against the code once more.

- [ ] [review] **L4 · Still open in the other todo files** (listed here so they are in one place; not repeated above)
  - `todo.md`: token burn rate (I1), `sb bg --cmd`, lifecycle hooks, Devin recovery after a restart, an agents daemon, PTY ownership, a multi-machine view, agent-to-agent messaging, a Linux pass of the suite.
  - `todo-agents-pr-job-links.md`: `agents-cli link` for PRs, branch matching by `head_ref`, a "jobs with PRs that need me" section.
  - `todo-agents-job-panel.md`: killing the wrapper leaves the job pane up; Shift-Tab no longer reaches Claude Code; the guide has no side-panel section.
  - `todo-agents-chain-launcher.md`: a queued chain's steps do not join the job group.
  - `todo-agents-queue-park.md`: parking at a position other than the end; parking a finished job.
  - `todo-agents-awake.md`: the `?` help does not mention the awake button.
  - `todo-sbagents-global-executable.md`: `--render` calls the real `devin` CLI; env vars override CLI flags.
  - `todo-scrape-site-deterministic.md`: the scope rule for deep URLs; `www.` and trailing-slash duplicates.
