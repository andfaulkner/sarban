# Payments Monthly Shareout Prep

permissions: auto

## 1 — Gather commits and PRs (deterministic script)

model: sonnet
effort: low

**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.

You are step 1 of a 4-step chain preparing material for the payments monthly shareout (covering work since {{SINCE}}). Your working directory is the ai-workspace root.

Run exactly this command (it overwrites and rebuilds the data doc; expect it to take a minute or two while it fetches the selected repos):

`scripts/gather-shareout-data.sh --since {{SINCE}} --out {{DOC_PATH}}`

The script deterministically collects all commits authored by the current developer ({{DEVELOPER}} — resolved from git config, all branches, no merges) across every selected workspace repo, and all PRs authored by the authenticated GitHub user in the org, writing them to `{{DOC_PATH}}`.

After it exits:

- If it exited 0: read the doc and confirm it contains both a `Commits by repo` section and a `Pull requests` section, then report the doc path, the commit/PR counts from the script's stdout, and any fetch-failure or truncation notes it printed.
- If it exited non-zero: report its stderr verbatim and stop. Do NOT attempt to gather the data yourself by other means — the whole point of the script is that gathering stays deterministic.

Do not analyze, filter, or rewrite any of the collected data.

-----[NEXT_PROMPT]-----

## 2 — Extract current shareout deck contents

model: sonnet
effort: low

**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.

You are step 2 of a 4-step chain preparing material for the payments monthly shareout. Working directory is the ai-workspace root.

The current WIP shareout deck is a Google Slides presentation:
- URL: {{DECK_URL}}
- Drive file ID: `{{DECK_ID}}`

Read the deck's current contents. Preferred path: use ToolSearch to load `mcp__claude_ai_Google_Drive__read_file_content` (and `mcp__claude_ai_Google_Drive__get_file_metadata`) and read the file by ID — Slides exports as plain text with one block per slide. Fallback if the Google Drive MCP is unavailable or returns insufficient-scope errors: use the `/pinchtab` skill (persistent logged-in profile — open {{DECK_URL}} and read each slide from the page text/accessibility snapshot; never Claude-in-Chrome, per the constraints above). If both paths fail, append the section anyway stating the deck could not be read and why, then finish — do not fail the chain.

Append an H2 section titled `Current deck contents` to `{{DOC_PATH}}` containing a slide-by-slide summary: slide number, slide title, and the bullets/content already present. Be faithful — later steps use this to avoid proposing duplicates. Note explicitly which slides (if any) already cover work done after {{SINCE}}.

Read-only with respect to the deck: do not edit the presentation.

-----[NEXT_PROMPT]-----

## 3 — Curate changes worth reporting to upper management

model: opus
effort: medium

**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.

You are step 3 of a 4-step chain preparing material for the payments monthly shareout. Working directory is the ai-workspace root.

Read `{{DOC_PATH}}` in full. It contains raw commits by repo, raw PRs, and a summary of the current shareout deck. Work only from what is in the doc — do not invent items, and do not re-run the gathering.

First, merge the commits and PRs into deduplicated work items: a PR and the commits behind it are one item; related PRs across repos for the same feature are one item.

Then select the items worth presenting to a **non-technical upper-management audience**. Include: user-visible features and UX improvements, customer/partner-facing changes, payments-flow and revenue-related work, compliance and accessibility work (e.g. WCAG), security improvements, and reliability wins with business impact. Exclude: refactors, dependency bumps, internal tooling, test-only changes, docs, and process work — unless the impact is genuinely outsized, in which case say why.

Append an H2 section titled `Shortlist for shareout`. For each selected item give:

- A plain-English name (no repo names, no acronyms like MFE/SDK/FF unless unavoidable — and expand them if used)
- One sentence on what changed, in business language
- One sentence on why management should care (customer impact, risk reduced, revenue enabled)
- Status: shipped / in review / in progress
- Whether the current deck already covers it (cite the slide from the deck-contents section)
- Supporting links (PR URLs)

Order the shortlist by likely interest to management, highest first. Also add a short `Excluded` subsection (H3) listing notable work you deliberately left out and the one-line reason, so the human can override.

-----[NEXT_PROMPT]-----

## 4 — Propose final deck changes

model: opus
effort: high

**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.

You are step 4 (final) of a 4-step chain preparing material for the payments monthly shareout. Working directory is the ai-workspace root.

Read `{{DOC_PATH}}` in full — especially the deck-contents summary and the shortlist section. Work only from the doc.

Append a final H2 section titled `Proposed deck changes` — a concrete, actionable proposal for edits the user should make to the shareout deck ({{DECK_URL}}). Do NOT edit the deck itself; this is a proposal for a human to apply.

Produce a numbered list of proposed edits. For each:

1. **Where**: the target slide (reference existing slides by number/title from the deck summary), or "new slide, after slide X"
2. **Proposed content**: a suggested slide title and 2-4 bullet points, written final-draft quality for a non-technical executive audience — outcomes and impact, not implementation. No repo names, ticket numbers, or engineering jargon in the slide copy itself.
3. **Why it earns the spot**: one line
4. **Sources**: PR/commit links (these go in the proposal for the user's reference, not on the slide)

Also include, where applicable:

- An `Update or remove` subsection for existing deck content that is stale or superseded
- A `Left out` subsection restating what was deliberately excluded (from the shortlist's Excluded list, plus anything you'd cut further) with reasons

End your final message with the doc path and a 3-5 line executive summary of the month so the user gets the headline without opening the file.
