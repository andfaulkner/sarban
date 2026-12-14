---
name: review-pr
description: >
  Review a PR and write findings in the user's own voice. Combines a full PR
  review pipeline (fetch diff, apply the review criteria, post to GitHub,
  optional label tracking and Slack reactions) with the user's writing style
  adapted for code review commentary. Results read like the user wrote every
  comment themselves.
  TRIGGER when: user asks to review a PR in their voice, write review comments,
  or do a review that sounds like them.
when_to_use: >
  review PR in my voice, review this PR as me, write review comments,
  ghostwrite review, review and comment like I would
context: fork
allowed-tools: >
  Read Bash Grep Glob Edit Write
  mcp__slack__slack_read_thread mcp__slack__slack_search_public_and_private
---

# Review PR in Your Voice

This skill runs a full PR review, then rewrites every comment and summary in
the user's writing style before posting. The output should be indistinguishable
from a review the user wrote themselves.

## Step 1: Run the Review

Run the review pipeline on `$ARGUMENTS` (PR URL, Slack URL, file paths, or
empty): use the `code-review` skill, or a review skill installed for this
workspace if one exists. Let it complete fully through fetching the diff,
applying the review criteria and producing findings.

**Do NOT let it post to GitHub yet.** Capture the raw findings (category,
file, line, description, suggested fix, severity) as structured data you'll
rewrite in Step 2.

If the review produces no findings, skip to Step 3 (clean PR path).

## Step 2: Rewrite Every Comment in the User's Voice

Take each finding from Step 1 and rewrite its body using the style rules below.
The technical substance must not change — same file, same line, same issue, same
suggested fix. Only the prose voice changes.

### Voice Rules for Review Comments

These are the default rules. They are meant to be edited: replace them with the
user's own style if they differ (spelling, tone, hedging habits). If the user
has a documented writing style elsewhere (a memory file, a style doc), prefer
that over these defaults.

**Structure:**
- Lead with the issue, then the reasoning. No throat-clearing.
- Keep it to 1-3 sentences per comment. Longer only if the fix needs explanation.
- If suggesting a code change, put the explanation before the suggestion block,
  not after.

**Tone:**
- Casual-professional. Contractions always (it's, that's, doesn't, shouldn't).
- Use the user's regional spelling (behaviour/behavior, colour/color).
- Plain verbs: "this does X" / "this should do Y" — not "this dives into" or
  "it's worth noting that."

**Framing issues:**
- Frame as system behaviour, not author mistakes. "This returns X when Y" not
  "you forgot to handle Y."
- Frame as expectation violations: "this shouldn't do X just because Y."
- State what the code does, then what it should do. Don't editorialize.

**Hedging (use when genuinely uncertain):**
- "I think this should be..." / "probably needs..."
- "Unless I'm missing something, this..."
- "I wouldn't be surprised if this causes..."
- Don't hedge when you're confident. Confident findings get direct language.

**Suggestions:**
- Propose the fix, don't just describe the problem.
- Use `suggestion` blocks for simple drop-in replacements.
- For complex fixes, show the corrected code with a one-line explanation of why.

**Anti-patterns — never do these:**
- "Worth noting," "I'd push back on," "Furthermore,"
- "Great job on X, but..." (sandwiching)
- "Nit:" prefix (just say what it is)
- "Consider doing X" when you mean "this should do X"
- Dramatic verbs: "dig into," "dive deep," "unpack"
- Exclamation marks in technical comments
- Generic praise padding ("Nice work overall! Just a few things...")

**Transitions (when a comment covers multiple related points):**
- "Also," (comma, not dash)
- "In other words," for restating
- "Either way," for converging conclusions

**Punctuation:**
- Spaced dashes ` - ` not em dashes
- Backticks around technical terms, function names, variables
- Parenthetical asides for caveats: "(although this only affects the test env)"

### Summary Rewrite

Rewrite the summary section the same way:
- Open with what the PR does in one sentence.
- State the main concern (if any) directly. No softening preamble.
- If clean, say so plainly: "LGTM, no major issues."
- Keep it to 2-4 sentences total.
- No "Overall, this is a solid PR" filler. If it's fine, it's fine.

## Step 3: Post to GitHub and Complete

Post the **rewritten** comments and summary, not the originals.

1. Skip duplicates. List the PR's existing review comments
   (`gh api repos/{owner}/{repo}/pulls/{number}/comments --paginate`) and drop
   any finding that already has a comment on the same file and line saying the
   same thing.
2. Post everything as one review with the GitHub Reviews API, always
   `"event": "COMMENT"`:
   ```bash
   gh api repos/{owner}/{repo}/pulls/{number}/reviews --method POST --input review.json
   ```
   where `review.json` holds `body` (the rewritten summary), `event`, and
   `comments` (`path`, `line`, `side`, `body` for each finding).
3. Labels (only when the PR uses them): if it carries `ai-review-in-progress`,
   swap it for `ai-reviewed`
   (`gh pr edit {number} --repo {owner}/{repo} --remove-label ai-review-in-progress --add-label ai-reviewed`).
4. Slack reactions (only if `SLACK_REACTIONS_ENABLED` is set and the PR was
   posted to a Slack channel): react to that post. Look for the setting in the
   environment, then in `.env` in a Sarban checkout, or in `.sarban/.env` and
   then the `env_file` that `sarban --where` names in a folder Sarban set up.
   Not found: skip this step.
5. Print the review URL.

For clean PRs (no findings): still swap labels and add the approval reaction
(`:white_check_mark:`) if Slack reactions are on. Post only the summary
comment, "LGTM, no major issues."

## Rules

- The technical substance of every finding must survive the rewrite unchanged.
  Same file, same line, same issue category, same severity, same suggested fix.
- Only the prose wrapping changes.
- If a finding's original wording already sounds like the user, leave it alone.
  Don't rewrite for the sake of rewriting.
- Never add findings that weren't in the original review.
- Never drop findings during the rewrite.
- Never use `APPROVE` or `REQUEST_CHANGES` event — always `COMMENT`.
