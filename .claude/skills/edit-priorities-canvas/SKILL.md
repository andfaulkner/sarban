---
name: edit-priorities-canvas
description: >
  Edit a Slack canvas that tracks the user's work priorities. Enforces the
  exact formatting, tagging, voice, and structure conventions of the user's
  personal priorities document. Use this whenever the user asks to update,
  add to, or modify a Slack canvas/document with "Priorities" in the title.
when_to_use: >
  update priorities, edit priorities, add to priorities, update my priorities doc,
  update priorities canvas, slack priorities, modify priorities document,
  priorities doc, add item to priorities, move item to done
allowed-tools: >
  mcp__slack__slack_read_canvas mcp__slack__slack_update_canvas
  mcp__slack__slack_create_canvas
  mcp__slack__slack_read_channel mcp__slack__slack_search_public_and_private
  mcp__claude_ai_Atlassian__getJiraIssue
  mcp__claude_ai_Atlassian__searchJiraIssuesUsingJql
  Bash Read Grep Glob
---

# Edit Priorities Canvas

This skill governs how to read, write, and update a Slack canvas that tracks
the user's personal work priorities. The formatting rules below are
**authoritative** — follow them exactly. Do not improvise formatting, tags,
or structure.

## Canvas ID

The primary canvas is `F0A9U4M2STC` (title: "Andrew Priorities").

If the user references a different canvas, use that instead. Always
`slack_read_canvas` first to get current content and section IDs.

---

## Backup Protocol

**Before making ANY changes**, create a backup as a new Slack canvas:

1. Read the current canvas with `slack_read_canvas`
2. Create a new canvas with `slack_create_canvas`:
   - **Title**: `yyyy-mm-dd-bk-andrew-priorities` (e.g. `2026-05-26-bk-andrew-priorities`)
   - **Content**: The full current content (omit the `# Title` line — just
     the body from `## _Tasks_` onward)

Do NOT use local file backups. The backup must live in Slack.

---

## Jira Ticket Handling

When the user asks to include a Jira ticket:

1. **Always fetch the actual ticket** using `getJiraIssue` before adding it
2. Use the **ticket's real summary and type** — not branch names, PR titles,
   or assumptions about what the ticket might be
3. PR branch names often reuse ticket numbers for unrelated work — the Jira
   content is the source of truth
4. **Never add tickets that were not assigned to the user.** Check the
   `assignee` field. If a ticket was never assigned to the user, **do not
   add it** to the canvas. Instead, flag it: "PAYM-XXXXX was never assigned
   to you — should I still include it?" and wait for confirmation.
5. If a PR references a ticket that was never assigned to the user, push
   back and ask for clarification before adding anything.

---

## Document Structure (top to bottom)

```
# {Name} Priorities

## _Tasks_
{numbered list — active work}

## **_Ongoing experiments_**
{numbered list — side explorations}

::: {.callout}
## Legend
{tag definitions, one per line}
:::

---

{Breakages document link}

---

## **_Fully complete (no deployment, etc. required)_**
{numbered list — shipped work, newest first}

{closing note about date stamps}
```

### Section Headers

| Section              | Markdown                                                    |
|----------------------|-------------------------------------------------------------|
| Tasks                | `## _Tasks_`  (italic only)                                 |
| Ongoing experiments  | `## **_Ongoing experiments_**`  (bold italic)               |
| Fully complete       | `## **_Fully complete (no deployment, etc. required)_**`    |

Note: Slack's Canvas API normalizes `_italic_` to `*italic*` on save. This
is expected — both render identically. Always SEND underscore syntax; accept
that the API returns asterisk syntax.

---

## Status Tags

Every tag has an emoji and a bracketed label. The full set, with precise
definitions of what each status means in practice:

| Emoji                  | Tag        | Meaning                        | How to identify                                              |
|------------------------|------------|--------------------------------|--------------------------------------------------------------|
| :white_check_mark:     | `[DONE]`   | In production, tested          | Deployed and confirmed working                               |
| :truck:                | `[ND]`     | Needs deployment               | PRs merged but not yet in production                         |
| :deep_work_shovel:     | `[WIP]`    | Work in progress               | Branches exist in repos but no PR yet                        |
| :microscope:           | `[NR]`     | Needs review                   | PR is open but not yet reviewed or merged                    |
| 🧪                     | `[NT]`     | Needs testing                  | Deployed to staging, needs testing there                     |
| :eyes:                 | `[NC]`     | Needs confirmation             | In production but not yet confirmed working (rare)           |
| :linked_paperclips:    | `[NI]`     | Needs integration              | Published as a package but not yet installed in the consuming project (rare; only applies to payment-sdk and payment-tokenization in payment-sdk-workspaces) |

### Additional modifier tags (not emoji-prefixed)

- `[CONFIRM]` — deployment needs human verification that it's live
- `[WHISTLE]` — pertains to the Whistle (guest-facing) app
- `[DONE - MOSTLY]` — nearly complete with a known gap

Multiple tags can appear on one item: `:truck: **[ND] [CONFIRM]**`

### Legend Block

The Legend callout must have **one line per icon** so each definition is
readable. Format it exactly like this:

```
::: {.callout}
## Legend
:white_check_mark: = done
:truck: **[ND]** = needs deployment
:deep_work_shovel: **[WIP]** = in progress
:microscope: **[NR]** = needs review
🧪 **[NT]** = needs testing
:eyes: **[NC]** = needs confirmation
:linked_paperclips: **[NI]** = needs integration
:::
```

Do NOT collapse the legend into a single line. Each icon definition gets
its own line. Use **bulleted list syntax** (`- item`) inside the callout —
plain paragraph lines get collapsed to a single line by the API, but
bulleted lists preserve separate lines. The API normalizes `-` to `*` on
save, which renders identically.

---

## Top-Level Item Formatting (Tasks section)

### Standard pattern (most items)

```
:emoji: **[TAG]** Description or [Description as Jira link](url)
```

- Emoji is OUTSIDE the bold
- Bold wraps the `[TAG]` only
- ONE space between emoji and bold tag
- Description follows directly after the bold tag

Examples from the reference:
```
:microscope: **[NR]** [Fix misleading terminal registration instructions](url)
:truck: **[ND]** [CONFIRM] [Convert State field to State/Province](url) - across entire frontend
:eyes: **[NC]** Pay button ladda doesn't disappear after error on submit
:eyes: **[NC]** [Show user indication on card type error](url) (display error onscreen)
```

### Items without a status tag

Some items have no tag — they're backlog items or ideas not yet started:

```
[Replace custom translation module with i18next in payment-sdk](url)
Add simple tests to payment-sdk-workspaces confirming the localhost:3000 dev environment works
More work with Embedded SDK [finalize in production](url) - dependent on customer feedback]
```

No emoji, no bold, no tag. Just the description (optionally with a Jira link).

### Multiple tags on one item

```
:truck: **[ND] [CONFIRM]**  Description
:truck: **[ND]** [CONFIRM] [Description](url)
```

Both patterns exist — tags can be inside one bold block or the secondary tag
can be outside. Either is acceptable.

---

## Sub-Items

The **Fully Complete section is the primary style reference** for sub-items.
It has the most and richest examples. Study items #15, #16, #17, and #19
in Fully Complete for the canonical patterns.

Sub-items represent **deliverables, sub-tickets, blockers, or contextual
notes** — not granular implementation steps. Each sub-item must be
**self-contained**: a reader should understand what it means without needing
external context from planning docs, investigation notes, or internal labels.

### Sub-item status tags

Sub-items that represent **distinct deliverables with their own lifecycle**
(sub-tickets, PRs, version bumps) SHOULD have status tags following the
same rules as top-level items. Apply the tag that matches the sub-item's
current state (open PR → `:microscope: [NR]`, merged → `:truck: [ND]`, etc.).

This includes **individual PR links** listed as sub-items — each PR gets
its own status tag (e.g. `:microscope: **[NR]** [mfd-payments#574](url)`).

Sub-items that are **plain notes, action items, or future tasks** (no
branch, no PR, no ticket) do NOT get status tags.

### What sub-items DON'T have
3. **No em-dashes** (—) — use regular hyphens (-) if separating context.
4. **No internal/local labels** — never reference phase codes, milestone IDs,
   or labels from local planning docs (e.g., "R6", "R8", "Phase 3") that
   only exist in investigation notes. The priorities doc is standalone.
5. **No vague action words** — avoid generic terms like "Rollout",
   "Finalize", "Complete" without specifics. Say WHAT is being done WHERE.
6. **No compressed multi-task items** — don't combine unrelated tasks with
   `+` or `/`. Each sub-item should be one thing. "PHPUnit tests + E2E
   manual test" is two items, not one.
7. **No conditional prefixes** — avoid "After X:" or "Once Y:" as a lead-in.
   If it's blocked, say what it's waiting on. If it's just a future task,
   state the task directly.
8. **No raw class/variable names** — use plain descriptions, not internal
   code identifiers. "PHPUnit tests for VCC card validation (backend)" not
   "PHPUnit for VccValidationService". The reader shouldn't need to know
   the codebase to understand the item.
9. **No filler words** — don't start with "Still need", "Need to", "Should".
   The entire Tasks section is things that need doing. Just state the task.

### What sub-items CAN and SHOULD have

1. **Links** — include Jira links, PR links, Slack thread links where useful.
   Not every sub-item needs one, but DO include them when referencing a
   specific ticket, PR, or comment.
2. **Natural conciseness** — match the length to the complexity. Simple items
   can be 3-5 words. Complex items can be a full clause. Don't pad, don't
   strip useful detail. Avoid multi-sentence descriptions.
3. **Self-contained context** — if referencing a person's feedback, a comment,
   or a decision point, describe what the actual issue/question is, not just
   "check so-and-so's comment."
4. **ALL CAPS for emphasis** when needed: `TODO: CHECK THIS`
5. **Date stamps in brackets**: `[2026-04-28]`
6. **Curly braces for editorial asides**: `{no longer needed}`
7. **Personal notebook voice** — fragments, not formal sentences.
   Written for the author, not an audience.

### Reference examples from Fully Complete (the primary style guide)

**Sub-tickets with links** (items #15, #17):
```
1. :white_check_mark: **[DONE]** [Modify payment SDK v5 to work in booking engine](url)
2. :white_check_mark: **[DONE]** [Integrate payment SDK v5 into booking engine](url)
3. :white_check_mark: **[DONE]** Add to BENG as hotfix
    1. :white_check_mark: **[DONE]** [Add hotfix release behaviour to Payment SDK Github Actions](url)
    2. :white_check_mark: **[DONE]** **[ND]** Make actual changes in BENG as hotfix
4. **:white_check_mark: [DONE - MOSTLY]** Comprehensive testing - see [this Slack thread comment](url)
```

**Plain notes** (items #2, #8):
```
1. Get it functional: meet the loose "work effectively with the cloudbeds polyrepo setup" requirement
2. (it can always be improved, and will be over time)
1. Note: this is only available once it's in both BENG and Whistle
```

**Short tasks** (item #10 in Tasks):
```
1. Make a framework
2. Add a smoke test
```

**Blocker notes** (items #5, #6 in Tasks):
```
1. TODO: CHECK THIS - IT SHOULD BE OUT [2026-02-24]
1. Waiting on deployment to BENG & Whistle
```

---

## What "Done" Means

An item moves from Tasks to Fully Complete ONLY when it requires NO further
action from ANYONE:

- Code is merged AND deployed (or deployment is not applicable)
- No confirmation or verification pending
- No follow-up needed
- Not waiting on anyone else

Items that DO NOT qualify for Fully Complete:
- PR approved but not merged → stays in Tasks
- Merged but not deployed → stays with `[ND]` tag
- Deployed but not confirmed → stays with `[NC]` tag
- Has open follow-up work → stays in Tasks

When moving an item to Fully Complete:
1. Add `:white_check_mark: [DONE]` or `:white_check_mark: **[DONE]**` prefix
2. Add approximate completion date: `[2026-04-28]`
3. Place at the TOP of the Fully Complete list (newest first)
4. **Strip individual PR links and PR sub-items** — they are no longer
   relevant once the work is shipped. Keep sub-tickets (Jira links) and
   contextual notes, but remove PR-level detail.
5. Preserve any remaining sub-items (sub-tickets, notes) that were under it

---

## Voice and Writing Style

When editing any Slack canvas or status update, match the existing formatting
conventions exactly (plain ticket links with hyphen separators, no #103
prefixes or em dashes) and preserve the user's deliberate wording and tense.

The entire document is written in first-person personal shorthand:

- **Terse fragments**, not full sentences
- **Written for the author**, not an audience
- **Technical jargon** used without explanation
- **Parenthetical asides** for quick context: `(display error onscreen)`
- **Hyphens** to separate extra context: `- across entire frontend`
- **Curly braces** for editorial notes: `{no longer needed}`
- **No em-dashes** (—) — use regular hyphens (-)
- **Plain language over jargon** — "fix merge conflicts" not "needs rebase"
- **No bullet-point action plans** — this is a living priority list, not a project plan

---

## Slack Canvas API — Formatting Rules

### CRITICAL: Sub-item indentation

Use **4-space indentation** for nested list items. This is the only
indentation depth the Canvas API reliably interprets as nested lists.

```markdown
1. Top-level item
    1. First sub-item (4 spaces)
        1. Sub-sub-item (8 spaces)
    2. Second sub-item (4 spaces)
```

**Do NOT use 8-space indentation for first-level sub-items** — the Canvas
API treats 8+ spaces as code/paragraph continuation, flattening sub-items
onto the parent's line.

### CRITICAL: Numbered list group separation

The original canvas has intentional `1.` restarts that create visually
separate numbered list groups (e.g., the VCC epic is group 1, then
deployment items restart at 1, then WIP items restart at 1, etc.).

**The `update_canvas` replace action normalizes `1.` restarts into
sequential numbering.** Blank lines between groups are ignored. This is
a confirmed Slack Canvas API limitation for full-replace operations.

The canvas content is correct even with sequential numbering — the list
group separation is cosmetic. Numbered sub-items and nesting are preserved
correctly with 4-space indentation.

### Before any update

Always call `slack_read_canvas` first to get:
- Current content (to avoid clobbering changes)
- `section_id_mapping` (needed for targeted updates)

### Update strategies

**Full replace** (safest for multi-section changes):
- Use `action=replace` WITHOUT `section_id`
- OMIT the `# Title` — the API preserves the original title automatically
- Start content from `## _Tasks_`
- If you include a title, it gets DUPLICATED

**Section-targeted append** (for adding items):
- Use `action=append` with a section's `section_id`
- Works well for adding to the end of a list

**Section-targeted replace** (BANNED — never use):
- `action=replace` with `section_id` APPENDS instead of replacing,
  causing massive duplication of the entire document. This has been
  confirmed multiple times. **DO NOT USE IT. EVER.**
- **NEVER replace a section with empty content** — it deletes the
  section AND adjacent sections, causing data loss
- **NEVER run parallel section-targeted updates** — they race and
  silently drop content
- **ALWAYS use full replace** (`action=replace` without `section_id`)
  for ALL updates, no matter how small the change

### Known API behaviors

- `_italic_` input gets normalized to `*italic*` on save — both render the same
- Newlines inside callout blocks (`::: {.callout}`) may get collapsed to one line
- The Legend callout may need manual editing in the Slack UI for line breaks

### ToolSearch requirement

Before calling any `mcp__slack__*` tool, load its schema first:
```
ToolSearch query="select:mcp__slack__slack_read_canvas,mcp__slack__slack_update_canvas,mcp__slack__slack_create_canvas"
```

Before calling any `mcp__claude_ai_Atlassian__*` tool, load its schema:
```
ToolSearch query="select:mcp__claude_ai_Atlassian__getJiraIssue"
```

---

## Checklist Before Submitting a Canvas Update

1. Slack backup canvas created (`yyyy-mm-dd-bk-andrew-priorities`) — **NEVER skip this step, even for "small" changes**
2. Read the current canvas first (`slack_read_canvas`)
3. Jira tickets fetched and described using actual ticket content
3a. **Double-check ticket IDs** — similar ticket numbers (e.g., PAYM-16513 vs PAYM-16153) have been confused before. After fetching a ticket, verify the summary matches the user's intent before adding it. If anything looks off, ask.
4. Every top-level item in Tasks uses the correct tag pattern (or no tag)
5. Sub-items are deliverables, status notes, or blockers — not implementation steps
6. Sub-items use plain language (e.g., "fix merge conflicts" not "needs rebase")
7. Sub-items CAN have links, nested sub-items, and brief annotations
8. Items moving to Fully Complete have `:white_check_mark: [DONE]` and a date
9. Items NOT fully shipped stay in Tasks with the appropriate status tag
10. Full replace omits the title line
11. Sub-items use 4-space indentation (not 8-space)
12. No em-dashes anywhere — only regular hyphens
13. After submitting, read the canvas back to verify formatting is intact
