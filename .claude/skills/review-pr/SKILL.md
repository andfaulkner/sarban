---
name: review-pr
description: >
  Review a PR and write findings in Andrew's voice. Combines the full /cb:review
  pipeline (fetch diff, apply ai-pr-reviewer criteria, post to GitHub, label
  tracking, Slack reactions) with Andrew's writing style adapted for code review
  commentary. Results read like Andrew wrote every comment himself.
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

# Review PR in Andrew's Voice

This skill runs the full `/cb:review` pipeline, then rewrites every comment and
summary in Andrew's writing style before posting. The output should be
indistinguishable from a review Andrew wrote himself.

## Step 1: Run the Review

Invoke `/cb:review` with `$ARGUMENTS` (PR URL, Slack URL, file paths, or empty).
Let it complete fully through its own Steps 0-3 to produce the raw findings.

**Do NOT let it post to GitHub yet (Steps 4-6).** Capture the raw findings
(category, file, line, description, suggested fix, severity) as structured data
you'll rewrite in Step 2.

If `/cb:review` produces no findings, skip to Step 3 (clean PR path).

## Step 2: Rewrite Every Comment in Andrew's Voice

Take each finding from Step 1 and rewrite its body using the style rules below.
The technical substance must not change — same file, same line, same issue, same
suggested fix. Only the prose voice changes.

### Voice Rules for Review Comments

These are adapted from Andrew's Slack writing style for the review context.

**Structure:**
- Lead with the issue, then the reasoning. No throat-clearing.
- Keep it to 1-3 sentences per comment. Longer only if the fix needs explanation.
- If suggesting a code change, put the explanation before the suggestion block,
  not after.

**Tone:**
- Casual-professional. Contractions always (it's, that's, doesn't, shouldn't).
- Canadian spelling where applicable (behaviour, colour).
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
- Parenthetical asides for caveats: "(although this only affects the staging env)"

### Summary Rewrite

Rewrite the summary section the same way:
- Open with what the PR does in one sentence.
- State the main concern (if any) directly. No softening preamble.
- If clean, say so plainly: "LGTM, no major issues."
- Keep it to 2-4 sentences total.
- No "Overall, this is a solid PR" filler. If it's fine, it's fine.

## Step 3: Post to GitHub and Complete

Now run the posting steps from `/cb:review` (Steps 4-6) using the **rewritten**
comments and summary instead of the originals. This includes:
- Posting inline comments via the GitHub Reviews API (always `"event": "COMMENT"`)
- Comment deduplication against prior reviews if `HAS_PRIOR_REVIEW = true`
- Swapping PR labels (remove `ai-review-in-progress`, add `ai-reviewed`)
- Slack reactions if `SLACK_REACTIONS_ENABLED`

For clean PRs (no findings): still swap labels and add the `:seal_of_approval:`
reaction if Slack is enabled. Post a brief summary comment: "LGTM, no major
issues."

## Rules

- The technical substance of every finding must survive the rewrite unchanged.
  Same file, same line, same issue category, same severity, same suggested fix.
- Only the prose wrapping changes.
- If a finding's original wording already sounds like Andrew, leave it alone.
  Don't rewrite for the sake of rewriting.
- Never add findings that weren't in the original review.
- Never drop findings during the rewrite.
- Never use `APPROVE` or `REQUEST_CHANGES` event — always `COMMENT`.
