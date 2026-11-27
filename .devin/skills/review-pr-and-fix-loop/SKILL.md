---
name: review-pr-and-fix-loop
description: >
  Review a PR in the user's voice (the full review-pr pipeline: review
  criteria, comments rewritten in their style, posted to GitHub with optional
  label tracking and Slack reactions), then run
  fix-pr-loop on the same PR so the
  review's own findings, every other review thread (Devin, Unblocked,
  Copilot/Advanced Security, humans) and the failing checks all get fixed,
  pushed and resolved, looping until pr_state.py reports clean. Carries the
  review into the loop: its threads are always work (never "author replied
  last"), and the loop's first self-review covers only commits made after the
  review. Pushing to a PR someone else authored needs an explicit yes.
  Takes one PR URL. TRIGGER when: the user says "review and fix this PR",
  "review it then clean it up", "review in my voice and get it green",
  "review then loop", or pastes a PR link and wants both a posted review and
  a mergeable PR at the end. NOT for a review only (review-pr / code-review), a
  fix pass with no posted review (fix-pr-loop), or a single thread
  (dispatch-comment-fix).
argument-hint: <pr-url>
---

# Review PR, then fix it until clean

Two phases on one PR: `review-pr` posts the review, `fix-pr-loop` drives the
PR to clean. This skill only adds the glue the two need to work as one run;
each phase's own SKILL.md stays the single copy of its workflow.

Invoke a phase by running its skill (Devin: the `skill` tool with
`review-pr` / `fix-pr-loop`; Claude Code: `/review-pr` / `/fix-pr-loop`).
`review-pr` runs in a forked context under Claude Code, so nothing it
derived carries over; everything Phase 2 needs is re-read from GitHub.

**Input:** `$ARGUMENTS` - a GitHub PR URL (`owner/repo#N` also works).
Anything else (Slack URL, file paths, empty) stops with one line pointing at
`review-pr`, which handles those inputs on its own.

`WS` is the Sarban workspace root (the directory holding `./sb`); `FPC` is
`$WS/.claude/skills/fix-pr-checks/scripts`; `FPL` is
`$WS/.devin/skills/fix-pr-loop/scripts`. `gh` does not run inside the Bash
sandbox; run every script with the sandbox disabled.

---

## Step 0: Snapshot before the review

Parse `$ARGUMENTS` into `OWNER/REPO`, `PR_NUMBER`, `PR_URL`, then record, in
this order:

```
VIEWER=$(gh api user --jq .login)
T0=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh pr view PR_URL --json author,headRefOid,isDraft,title   # -> PR_AUTHOR, REVIEW_SHA
python3 $FPL/pr_state.py OWNER/REPO#PR_NUMBER --pretty     # -> STATE_PRE
```

Print one line: `reviewing <title> @ REVIEW_SHA · author: PR_AUTHOR · checks:
P pass / F fail / N pending · threads: U unresolved`.

`T0`, `VIEWER` and `REVIEW_SHA` are how Phase 2 tells the review's threads
and the reviewed diff apart from everything else on the PR, so take them
before the review posts anything.

---

## Phase 1: Review

Run `review-pr` with `PR_URL` and let it finish completely, including its
Step 3 (posting the rewritten comments as one review, plus the label swap and
Slack reaction when those apply). Do not
hold back the post: Phase 2 works from the threads on GitHub, and the posted
review is the record of what the loop then changed.

When it returns, fetch what it posted:

```
bash $FPC/fetch-pr-comments.sh OWNER/REPO PR_NUMBER > "$TMPDIR/after-review.json"
```

`REVIEW_THREADS` = `threads[]` with `author == VIEWER` and `created_at >=
T0` (ids and `first_comment_id`). Print `review posted: K inline findings`
(`K` may be 0 - a clean review still posts the "LGTM" summary and the loop
still runs for checks and other reviewers' threads).

If `review-pr` failed outright (no review posted, error), stop and report;
do not run the loop on a PR whose review never landed.

---

## Gate: whose branch is this

If `PR_AUTHOR != VIEWER`, Phase 2 would push commits onto someone else's
branch. Ask once (Devin: `ask_user_question`; Claude Code:
`AskUserQuestion`): **fix on their branch** (default off) / **stop after the
review**. In a non-interactive run (`./sb bg`, `devin -p`, `claude -p`, a
chain) nobody can answer: stop here, report Phase 1, and say the loop was
skipped because the PR belongs to `PR_AUTHOR`.

If `PR_AUTHOR == VIEWER`, continue without asking.

---

## Phase 2: Fix loop

Run `fix-pr-loop` with `PR_URL`, following its SKILL.md in full, with these
three adjustments carried in from Phase 1. State them to yourself before its
Step 0 so they are in force from the first pass:

1. **`REVIEWED_SHA` starts at `REVIEW_SHA`, not `""`.** Phase 1 already
   reviewed the whole diff with the same review criteria the loop's
   Step 4 would apply, so the first self-review covers only
   `REVIEW_SHA..HEAD` (commits made during or after the review). If the
   head did not move, the first pass has no self-review diff and that is
   correct.

2. **`REVIEW_THREADS` are always on the work list.** When
   `PR_AUTHOR == VIEWER`, `fetch-pr-comments.sh` marks them
   `needs_action: false` with the reason "author replied last - verify the
   reply is true, then resolve", because the reviewer and the author are the
   same login. For these threads that reading is wrong: the review comment
   is the ask, not an answer. Triage each by its content with the loop's
   normal clear / ambiguous / already-satisfied / wrong split, fix the clear
   ones, and resolve a thread only after the push that satisfies it, with a
   reply written as the author (Step 5 of fix-pr-loop). Never resolve one of
   these threads on the grounds that the author had the last word.

3. **One fix can close several threads.** A Phase 1 finding that restates
   an open Devin / Unblocked / Copilot thread at the same location is one
   change; after the push, reply to and resolve every thread that change
   satisfies, the review's included.

Everything else - conflicts first, asking about ambiguity in one batch per
pass, `pr_state.py --wait` as the only polling, stall and 6-pass checkpoint,
the `clean: true` exit - is fix-pr-loop's and is not restated here.

---

## Report

fix-pr-loop's Step 7 report, with a **Review** section in front of it:

- **Review**: findings posted (count, link to the review), summary line it
  posted, labels swapped, Slack reaction if any.
- then **Clean / Stopped**, **Checks**, **Threads**, **Self-review**,
  **Needs you** as fix-pr-loop defines them. In **Threads**, mark which
  resolved or parked threads came from the Phase 1 review so the reader can
  see how much of the review the loop closed itself.

If the run stopped at the gate, the report is the **Review** section plus
one line on why the loop did not run.

---

## Rules

- Snapshot `T0`, `VIEWER` and `REVIEW_SHA` before the review posts; they
  are the only way to tell the review's threads and diff apart afterwards.
- Phase 1 posts; Phase 2 fixes. The review is never withheld to make the
  loop shorter, and self-review findings in the loop are never posted.
- Never push to a branch whose PR author is not `VIEWER` without an explicit
  yes; non-interactive runs stop after the review.
- A review thread authored by the PR author is an ask, not a reply; it is
  resolved only once its fix is on the remote.
- Each phase's SKILL.md is authoritative for its own steps; this file only
  carries state between them and does not override their rules.
