# ADF and attachment notes for jira-comment

How Jira Cloud attachments map to inline images in a comment body. All ids,
file names and URLs below are made up; the shapes are what Jira returns.
`scripts/selftest.sh` re-checks the full round trip against your own site.

## Attachment id vs media id

`POST /rest/api/3/issue/{key}/attachments` returns objects like:

```json
{"id": "10001", "filename": "export-button.png", "mimeType": "image/png",
 "content": "https://your-org.atlassian.net/rest/api/3/attachment/content/10001"}
```

The numeric `id` is useless inside a comment body. Comments authored in the
Jira UI contain nodes shaped like this:

```json
{"type": "mediaSingle", "attrs": {"layout": "center"},
 "content": [{"type": "media", "attrs": {"type": "file",
   "id": "00000000-0000-0000-0000-000000000001", "collection": ""}}]}
```

and, when the author resized the image:

```json
{"type": "mediaSingle", "attrs": {"width": 663, "widthType": "pixel", "layout": "align-start"},
 "content": [{"type": "media", "attrs": {"type": "file",
   "id": "00000000-0000-0000-0000-000000000002", "alt": "image-20260101-120000.png",
   "collection": ""}}]}
```

`collection` is the empty string in UI-authored comments. `width` and
`height` on the media node are optional.

## Recovering the media UUID

```
GET /rest/api/3/attachment/content/10001   (do not follow redirects)
HTTP/2 303
location: https://api.media.atlassian.com/file/00000000-0000-0000-0000-000000000003/binary?token=...&dl=true&name=export-button.png
```

The UUID in that Location is the media id. Cross-check: the media id from the
redirect is the same id the Jira UI writes into a comment where that
screenshot appears inline. `jira-attach.sh` performs this lookup per file.

## What is and is not verified

| Step | Status |
|------|--------|
| Upload via REST with `X-Atlassian-Token: no-check` and `-F file=@path;filename=name` | Used by `jira-attach.sh` |
| Media UUID via redirect | Matches the ids Jira's UI writes into comments |
| MCP `addCommentToJiraIssue` accepts `contentFormat: "adf"` | Per the tool schema |
| Posting a comment containing `mediaSingle` with a recovered UUID, and Jira rendering it as `<img>` | Checked by `scripts/selftest.sh` on a scratch ticket (it deletes the comment and attachment afterwards) |
| Wiki-markup `!file.png!` through the v2 comment endpoint | Not tested; not used by the skill |

## Known failure

Using the numeric attachment id (`"id": "10001"`) inside a media node fails
with `ATTACHMENT_VALIDATION_ERROR`. Inline images need the media UUID.

## Environment facts that shaped the scripts

- The Bash sandbox allows outbound requests to your Jira site (`JIRA_DOMAIN`);
  disabling the sandbox is unnecessary.
- The sandbox denies writes under `.claude/skills/` and under the background
  job directory (`$CLAUDE_JOB_DIR`). Scratch output goes to `tmp/jira-comment/`.
- The permission classifier blocks shell commands that carry credentials
  inline. The scripts read `.env` themselves and hand curl a temporary netrc
  file, so nothing secret is on the command line.
- The workspace `.env` has `JIRA_EMAIL` and `JIRA_API_TOKEN`; there is no
  Slack token in the shell. Slack images are identified with the Slack MCP
  and fetched from the Desktop.
