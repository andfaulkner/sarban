# ADF and attachment notes for jira-comment

Evidence gathered 2026-09-04 against `cloudbeds.atlassian.net`, read-only,
plus one write-and-delete self-test on 2026-09-08.

## Attachment id vs media id

`POST /rest/api/3/issue/{key}/attachments` returns objects like:

```json
{"id": "204278", "filename": "dev-tools-flag-toggle.png", "mimeType": "image/png",
 "content": "https://cloudbeds.atlassian.net/rest/api/3/attachment/content/204278"}
```

The numeric `id` is useless inside a comment body. Comments authored in the
Jira UI contain nodes shaped like this (taken from real PAYM comments):

```json
{"type": "mediaSingle", "attrs": {"layout": "center"},
 "content": [{"type": "media", "attrs": {"type": "file",
   "id": "c858309c-fa87-453e-ac02-269f870c23a3", "collection": ""}}]}
```

and, when the author resized the image:

```json
{"type": "mediaSingle", "attrs": {"width": 663, "widthType": "pixel", "layout": "align-start"},
 "content": [{"type": "media", "attrs": {"type": "file",
   "id": "f7b3607f-0a5a-4871-a9f5-5e1fd18a8b19", "alt": "image-20260904-151353.png",
   "collection": ""}}]}
```

`collection` is the empty string in every real comment inspected. `width` and
`height` on the media node are optional.

## Recovering the media UUID

```
GET /rest/api/3/attachment/content/204278   (do not follow redirects)
HTTP/2 303
location: https://api.media.atlassian.com/file/993f64b2-10e3-4bd2-b3fd-be54432ea62f/binary?token=...&dl=true&name=dev-tools-flag-toggle.png
```

The UUID in that Location is the media id. Cross-check: attachment `203411`
(`step-1-add-item-form.png`) redirects to `c858309c-fa87-453e-ac02-269f870c23a3`,
which is exactly the media id inside comment `523368` on PAYM-16447 where that
screenshot appears inline. `jira-attach.sh` performs this lookup per file.

## What is and is not verified

| Step | Status |
|------|--------|
| Upload via REST with `X-Atlassian-Token: no-check` and `-F file=@path;filename=name` | Verified in earlier use (the PAYM-16447 attachments were uploaded this way) |
| Media UUID via redirect | Verified read-only, matches UI-authored comments |
| MCP `addCommentToJiraIssue` accepts `contentFormat: "adf"` | Verified from the tool schema |
| Posting a comment containing `mediaSingle` with a recovered UUID, and Jira rendering it as `<img>` | Verified 2026-09-08 by `scripts/selftest.sh` on PAYM-13196 (comment and attachment deleted afterwards) |
| Wiki-markup `!file.png!` through the v2 comment endpoint | Not tested; not used by the skill |

## Known failure

Using the numeric attachment id (`"id": "204278"`) inside a media node fails
with `ATTACHMENT_VALIDATION_ERROR`. That is the error the first version of
this skill hit and wrongly concluded inline images were impossible.

## Environment facts that shaped the scripts

- The Bash sandbox allows outbound requests to `cloudbeds.atlassian.net`;
  disabling the sandbox is unnecessary.
- The sandbox denies writes under `.claude/skills/` and under the background
  job directory (`$CLAUDE_JOB_DIR`). Scratch output goes to `tmp/jira-comment/`.
- The permission classifier blocks shell commands that carry credentials
  inline. The scripts read `.env` themselves and hand curl a temporary netrc
  file, so nothing secret is on the command line.
- The workspace `.env` has `JIRA_EMAIL` and `JIRA_API_TOKEN`; there is no
  Slack token in the shell. Slack images are identified with the Slack MCP
  and fetched from the Desktop.
