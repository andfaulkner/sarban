---
name: jira-comment
description: >
  Post a comment to a Jira issue, with screenshots attached and shown inline
  when needed. Use this whenever anything should be written onto a Jira
  ticket: testing evidence, verification notes, a status update, an answer to
  a question on the ticket, or images from Slack or the Desktop that belong on
  an issue. Also use it when another workflow needs to leave evidence on a
  ticket (for example after checking a flag on stage). It comments only; it
  never changes ticket status.
when_to_use: >
  comment on Jira, add Jira comment, post to ticket, attach screenshot to Jira,
  add image to Jira, post testing info to ticket, add note to Jira issue,
  put evidence on the ticket, update the ticket with results, reply on PAYM-1234,
  upload these screenshots to the ticket, document testing in Jira
argument-hint: "<ISSUE-KEY> [what to say] [image paths...]"
allowed-tools: Bash, Read, Glob, mcp__claude_ai_Atlassian__addCommentToJiraIssue, mcp__claude_ai_Atlassian__getJiraIssue, mcp__claude_ai_Atlassian__lookupJiraAccountId, mcp__slack__slack_read_file, mcp__slack__slack_read_thread
---

# Post a comment to a Jira issue

Invoked with: `$ARGUMENTS`

Helper scripts live in `.claude/skills/jira-comment/scripts/`. Run them from
the workspace root. They read `JIRA_EMAIL` and `JIRA_API_TOKEN` from the
workspace `.env` themselves, so no credential ever appears on a command line.
That matters: a curl with inline credentials gets blocked by the permission
classifier, which is why the old copy-paste curl approach kept failing. The
scripts run inside the normal Bash sandbox; do not disable it. Scratch files
go in `tmp/jira-comment/` (gitignored, always writable). The job directory is
not writable from Bash, so do not use `$CLAUDE_JOB_DIR`.

`cloudId` for every Atlassian MCP call is `cloudbeds.atlassian.net`.

## Pick the path

| Situation | Do |
|-----------|----|
| Text only | Post with the MCP tool, `contentFormat: "markdown"` |
| Text plus screenshots | Steps 1 to 5 below (attach, write markdown, convert to ADF, post as `adf`) |
| Atlassian MCP not connected | Same steps, but post with `scripts/jira-post-comment.sh` |

## 1. Gather

**Issue key.** If it came from context rather than from the user, confirm it
with `getJiraIssue` before posting anywhere.

**Content.** If the user wrote or dictated it, use it. If you are drafting it
yourself (from a Slack thread, a test run, a PR), show the draft and get a
go-ahead first unless the user said to post without review. A Jira comment is
visible to the whole ticket audience and notifies watchers.

**Images.** Sources, in order of reliability:

1. Paths the user gave you.
2. Desktop screenshots. macOS names them by capture time, so match them to
   when the user said they took them or to Slack message times:
   ```bash
   ls -t ~/Desktop/Screenshot*.png | head
   ```
3. Slack. `slack_read_file` shows the image in context so you can confirm
   which is which, but it cannot save the file and the shell has no Slack
   token. If an image exists only in Slack, ask the user to save it to the
   Desktop (drag it out of Slack) and continue from there.
4. An image pasted into the chat is in your context but not on disk, so it
   cannot be uploaded. Ask for the file path.

`Read` every image before uploading. The comment will make claims about what
the screenshot shows; confirm it shows that.

## 2. Attach

```bash
.claude/skills/jira-comment/scripts/jira-attach.sh PAYM-16447 --max-width 1600 \
  "~/Desktop/Screenshot 2026-09-04 at 14.54.09.png:flag-on-terminal-working.png" \
  "~/Desktop/Screenshot 2026-09-04 at 14.55.10.png:flag-off-terminal-absent.png"
```

`file:name` renames on upload. Use short, descriptive, lowercase-dash names
with no spaces; they appear in the attachment gallery and are what your
markdown references. `--max-width 1600` downscales Retina screenshots (often
2500+ px wide) so they read at a sane size inline; drop it when pixel detail
matters. The script prints JSON (`id`, `filename`, `mediaId`) and merges it
into `tmp/jira-comment/<ISSUE>-attachments.json`, which the converter reads
in step 4. It warns when the issue already has an attachment with that name;
pass `--reuse` to point at the existing one instead of uploading a duplicate.
`--dry-run` checks auth, issue, and files without uploading.

## 3. Write the comment

Write markdown to `tmp/jira-comment/<ISSUE>-comment.md`. Follow the plain
English rule: lead with the outcome, short sentences, no filler, no em dashes.
Link PRs, flags, and tickets (bare keys like `PAYM-16447` are auto-linked).
Put each image on its own line right after the step it proves:

```markdown
# Testing: terminal payments via Add Product (stage)
Property: Alona TEST onboarding US (335459). Flag `terminal-in-add-product`.
**Result:** works with the flag on; Terminal is hidden with the flag off.

## Flag ON
1. Open the Add Product drawer, pick a product
2. Select Terminal, click Process Payment
![Terminal shows in the Add Product drawer](flag-on-terminal-working.png)

## Flag OFF
- Terminal is absent from the payment method list
![Same drawer with the flag off](flag-off-terminal-absent.png){width=600}

## Not covered
- Refund flow (separate ticket)
```

Supported markdown: `#`/`##`/`###` headings (rendered as h3 to h5 so a
comment does not shout), paragraphs, `-` bullets and `1.` lists with two-space
nesting, fenced code blocks, `---`, `**bold**`, `` `code` ``, `[text](url)`,
bare URLs, `@[Name](accountId)` mentions (look the id up with
`lookupJiraAccountId`), and `![alt](filename.png){width=NNN}` image lines.
Tables are not supported; use a list. The filename in an image line must
match a name from step 2 exactly.

## 4. Convert and post

```bash
.claude/skills/jira-comment/scripts/md-to-adf.py --issue PAYM-16447 --compact \
  tmp/jira-comment/PAYM-16447-comment.md > tmp/jira-comment/PAYM-16447-comment.adf.json
```

Then call `mcp__claude_ai_Atlassian__addCommentToJiraIssue` with
`contentFormat: "adf"` and `commentBody` set to the file contents. Read the
file and pass the single JSON line through verbatim; do not retype, reflow,
or "tidy" it, since one altered UUID or bracket fails the whole post. To edit
an earlier comment instead, pass its `commentId`. Without the MCP connector,
post the same file with:

```bash
.claude/skills/jira-comment/scripts/jira-post-comment.sh PAYM-16447 tmp/jira-comment/PAYM-16447-comment.adf.json
```

For a text-only comment skip the converter and pass markdown straight to the
MCP tool with `contentFormat: "markdown"`.

## 5. Verify, then report

Read the comment back before claiming success:

```bash
.claude/skills/jira-comment/scripts/jira-post-comment.sh PAYM-16447 --show <commentId>
```

It prints the media node count and how many `<img>` tags Jira rendered. Those
two numbers should equal the number of images you embedded. Report the
focused link (`https://cloudbeds.atlassian.net/browse/PAYM-16447?focusedCommentId=<id>`),
the attachment names, and anything you did not verify.

## Guardrails

- Comment only. Never transition the ticket; status changes need
  human-witnessed testing and are the user's call.
- Never upload an image you have not looked at.
- Do not re-upload the same screenshot on a retry; use `--reuse`.
- If posting fails with `ATTACHMENT_VALIDATION_ERROR`, a media id is wrong or
  stale. Re-run `jira-attach.sh --reuse` to refresh the map and post again.
  If it still fails, post the markdown without image lines and name the files
  in the text instead (they stay visible in the attachment gallery).
- If the token is rejected (HTTP 401), tell the user to regenerate it at
  id.atlassian.com under API tokens and update `.env`. Do not try other routes.

## How inline images work (and what is verified)

Jira stores comments as ADF. An inline image is a `mediaSingle` node whose
media `id` is a media-services UUID, not the numeric attachment id the REST
API returns. That mismatch is why an earlier attempt failed with
`ATTACHMENT_VALIDATION_ERROR`. The UUID is recoverable: `GET
/rest/api/3/attachment/content/{id}` answers with a redirect whose Location
contains it, and that UUID matches exactly what Jira writes into comments
authored in the UI (checked against PAYM-16447). `jira-attach.sh` does this
for every file. Posting a comment with those nodes has not yet been exercised
end to end from this workspace; run `scripts/selftest.sh <scratch-issue> --yes`
once on a ticket only you watch to confirm, then delete this paragraph's
caveat. Details and evidence: `reference/adf-notes.md`.
