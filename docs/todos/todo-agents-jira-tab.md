# cb agents: Jira tab

Plan for a third tab in the `./sb agents` dashboard (`scripts/sb-agents-dash.py`)
that shows the current user's Jira tickets as a kanban board, lets them be
edited in place (status, assignee, description, fields), and ties them to the
jobs and PRs the dashboard already knows about. Written 2026-10-08 as the input
to an implementation chain; nothing below is built yet.

## 1. Goal and scope

The dashboard already answers "what are my agents doing" (Jobs tab) and "what
is waiting on me in GitHub" (PRs tab). The third question of a working day -
"what tickets am I on, what state are they in, and what do I need to move" -
still means a browser tab and the `/my-jira-tickets` skill. The Jira tab puts
the tickets assigned to the user into one curses screen as columns by status
(Ready for Development, In Progress, Blocked, In Review, Stage, Deploying,
Deployed, Done, plus Other), navigable with the arrow keys, with the same
multi-select, pin / current tiers, filter, `?` help, settings and `--render`
surfaces the other two tabs have.

It is not a read-only view. From the board the user can open a ticket in the
browser, expand its description in place, edit the description with the
existing prompt editor, change status through the ticket's real transitions,
reassign it with a user picker, and open a modal that edits summary, priority,
labels and the checkbox / select custom fields `editmeta` says are editable.
Tickets reassigned away stay visible for a while so the hand-off is not lost
from view. Everything goes through a thin REST client that reuses the
`JIRA_EMAIL` / `JIRA_API_TOKEN` pair already in the workspace `.env`.

The second half of the value is the bridge to the rest of the dashboard: the
Jira key already links jobs to PRs (`JIRA_KEY_RE` in `sb-agents-helper.py`);
the same key links a ticket card to its PRs (CI / review state from the PRs
cache) and to the jobs working on it, and `n` launches an "implement this
ticket" job with the ticket's content as the prompt. Out of scope: creating
tickets (that is `/cb:spec-assistant`), sprint planning / ranking, worklogs,
attachments, and anything that writes to Jira without the user pressing a key
in the TUI (the data layer never auto-transitions or auto-assigns).

## 2. Data layer

All Jira I/O lives in a new module `scripts/sb-agents-jira.py` (see §4),
loaded by the dash the way `sb-agents-helper.py` is (`importlib`, `_jira`).
It is curses-free so it unit-tests in isolation.

### 2.1 Auth and base URL

- Credentials: `JIRA_EMAIL` + `JIRA_API_TOKEN`, process env first, else the
  workspace `.env` via the dash's existing `read_env_file(workspace_env_path())`
  (`SB_AGENTS_ENV_FILE` overrides the file). Missing either → the tab shows
  one line, `jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env`, and never calls
  out. The reader moves from the dash into the helper (`_helper.env_value`)
  so both modules share it.
- HTTP Basic (`Authorization: Basic base64(email:token)`), `Accept` /
  `Content-Type: application/json`, `urllib.request` with a 20 s timeout
  (30 s for search pages). No third-party deps - the dash has none.
- Base URL `https://cloudbeds.atlassian.net`, overridable with
  `SB_AGENTS_JIRA_BASE_URL` (tests point it at a local `http.server`).
- Identity: `GET /rest/api/2/myself` once per cache lifetime →
  `{accountId, displayName, emailAddress}` stored in the cache; used to tell
  "mine" from "reassigned away" without re-querying.

### 2.2 REST API version: v2 (wiki markup), not v3 (ADF) - decision

Jira Cloud serves the same resources at `/rest/api/2/` and `/rest/api/3/`;
the difference is the body format of rich-text fields: v3 returns and expects
Atlassian Document Format (a JSON tree - `{"type":"doc","version":1,
"content":[…]}`, confirmed on PAYM-17456), v2 returns and expects Jira wiki
markup (a string - confirmed with `GET /rest/api/2/search/jql?fields=
description`, which returned a plain `str`). Everything else (status,
transitions, editmeta, assignee, user search, labels, options) is identical.

Tradeoff:

| | v3 / ADF | v2 / wiki markup |
|---|---|---|
| In-place description edit in the prompt editor | needs an ADF⇄text converter we write and maintain; anything outside the subset we implement (tables, panels, media, mentions, expand, status lozenges, nested lists) is flattened or lost on save | the editor shows the markup Jira users already know (`h2.`, `*bold*`, `{code}`, `[text\|url]`); Jira's own converter does the round trip server-side |
| Read-only display | `expand=renderedFields` gives HTML (still needs stripping) or our converter | light regex render (`h2.` → bold, `{code}` → indented, `*x*` → bold) |
| Comments (add) | ADF body | plain / wiki string |
| Longevity | Atlassian's recommended version for new integrations | still fully supported on Cloud, no sunset announced; `search/jql` exists in both |
| Code / tests | converter + its tests (~300 lines) | none |

Decision: **v2 for every issue read and write** (search, issue GET/PUT,
editmeta, transitions, assignee, comments, user search). One version, no
converter. The existing skill's v3 search is untouched; it reads no rich
text. The client exposes `get_description(key)` / `set_description(key,
text)` / `add_comment(key, text)` so a later switch to ADF is one module
change. Known loss: ADF-only nodes (media, expand, inline cards) degrade in
wiki markup the way Jira's converter degrades them - before the first edit of
a description that contains `!…!` (media) or `{adf}` blocks, the dash warns
once ("has media / rich blocks; editing here may flatten them - continue?").

### 2.3 Endpoints used

| Purpose | Call | Notes |
|---|---|---|
| Identity | `GET /rest/api/2/myself` | once; cached |
| Board tickets | `GET /rest/api/2/search/jql?jql=…&fields=…&maxResults=100[&nextPageToken=…]` | response is `{issues, isLast, nextPageToken?}` (no `total`); loop until `isLast` |
| One ticket (modal refresh, after a write) | `GET /rest/api/2/issue/{key}?fields=<same list>` | |
| Edit fields | `PUT /rest/api/2/issue/{key}` body `{"fields": {...}}` or `{"update": {"labels": [{"add": "x"}]}}` | 204 on success; 400 body `{errorMessages: [], errors: {field: msg}}` |
| What is editable | `GET /rest/api/2/issue/{key}/editmeta` | `fields.<id>.{name, required, schema{type, items, custom}, operations[], allowedValues[]}`; cached per `(project, issuetype)` for 1 h |
| Transitions | `GET /rest/api/2/issue/{key}/transitions` → `POST` same URL `{"transition": {"id": "…"}}` | PAYM lists two transitions to the same destination (`In Review` id 91 and `In Review (2)` id 201): dedupe by `to.name`, display the destination, never the button label |
| Assign | `PUT /rest/api/2/issue/{key}/assignee` `{"accountId": "…"}`; `{"accountId": null}` unassigns | 204 |
| User picker | `GET /rest/api/2/user/assignable/search?issueKey={key}&query={q}&maxResults=20` | returns only users who may be assigned; works with the user token (confirmed 200) |
| Comments | `GET /rest/api/2/issue/{key}/comment?orderBy=-created&maxResults=25`; `POST …/comment` `{"body": "<wiki>"}` | |
| Sprint join (optional, §5.9) | `GET /rest/agile/1.0/board?projectKeyOrId={project}` → `GET /rest/agile/1.0/board/{id}/sprint?state=active` → `POST /rest/agile/1.0/sprint/{id}/issue` `{"issues": ["KEY"]}` | confirmed reachable (200) |

Search field list (`JIRA_FIELDS`): `summary,status,issuetype,priority,
assignee,reporter,labels,created,updated,resolutiondate,project,parent,
description,customfield_10100,customfield_10105,customfield_12021` - that is
Flagged (`multicheckboxes`, the one value is `Impediment`; this is what Jira
boards mean by "blocked"), Sprint (`gh-sprint`; an array of `{id, name,
state}`), and Feature Flag (text). Field ids are constants at the top of the
module with a comment naming them, overridable through the columns config
file (§2.6) because other Jira sites number them differently. Description is
fetched with the list (one ticket's wiki text is a few KB; 70 tickets is well
under a megabyte) so expand is instant; comments and editmeta are lazy.

### 2.4 JQL and the Done window

Base query:

```
(assignee = currentUser() OR key in (<watched>))
AND (resolution = Unresolved OR resolutiondate >= -14d)
ORDER BY Rank ASC
```

- `watched` is the key list from `jira-pins.json` (§2.7); omitted when empty.
- Done / Closed / Done - Deployed tickets are bounded by resolution date:
  default 14 days, pref `jira_done_days` (settings) and env
  `SB_AGENTS_JIRA_DONE_DAYS`; `0` hides the Done column's contents entirely.
  Unresolved tickets in a `done`-category status (it happens) are included
  by the first clause regardless.
- `ORDER BY Rank` gives board order inside each column; sort modes (§5.6)
  re-sort client-side.

### 2.5 Sync model and cache

Cache file `~/.claude/aiw-agents-jira.json` (`SB_AGENTS_JIRA_CACHE`), atomic
write like `save_prs_cache`:

```json
{
  "version": 1,
  "base_url": "https://cloudbeds.atlassian.net",
  "identity": {"accountId": "712020:…", "displayName": "Andrew Faulkner", "emailAddress": "…"},
  "jql": "<base query actually used>",
  "full_synced_at": "2026-10-08T09:00:00Z",
  "synced_at": "2026-10-08T09:12:00Z",
  "issues": {
    "PAYM-17456": {
      "key": "PAYM-17456", "id": "123456", "project": "PAYM",
      "summary": "…", "status": "In Progress", "status_category": "indeterminate",
      "type": "Bug", "priority": "Major", "labels": ["x"],
      "assignee": {"accountId": "…", "displayName": "…"}, "reporter": {…},
      "created": "…", "updated": "…", "resolved": null,
      "parent": {"key": "PAYM-17000", "summary": "…"},
      "sprint": {"id": 1234, "name": "PAYM 2026-20", "state": "active"},
      "flagged": true, "feature_flag": "payments.foo",
      "description": "h2. Context\n…", "url": "https://cloudbeds.atlassian.net/browse/PAYM-17456",
      "fetched_at": "…"
    }
  },
  "ghosts": {"PAYM-17300": {"reason": "reassigned", "to": "Jane Doe", "at": "…"}},
  "hidden": {"PAYM-17300": "<updated stamp when hidden>"},
  "editmeta": {"PAYM/Bug": {"fetched_at": "…", "fields": {…}}},
  "comments": {"PAYM-17456": {"fetched_at": "…", "items": [...]}},
  "assignees_recent": [{"accountId": "…", "displayName": "…"}],
  "error": {"kind": "auth|rate|net", "msg": "…", "at": "…", "retry_at": "…"}
}
```

Sync kinds (all in a background thread, applied on the idle tick exactly like
`_fetch_prs` / `_poll_prs_fetch`):

- **Full sync**: the base query, all pages. Runs when the tab is first shown
  and the cache's `full_synced_at` is older than `JIRA_FULL_SYNC_SECS`
  (900 s), on `R`, and after the watch list or the Done window changes. It
  replaces `issues` (keys that vanished become ghosts if they were mine - see
  §3.7 - or are dropped if they were not).
- **Incremental sync**: `(assignee = currentUser() OR key in (<all cached
  keys>)) AND updated >= "<synced_at - 2 min, formatted yyyy-MM-dd HH:mm>"`,
  merged over the cache. The `key in (cached)` half is what catches a ticket
  reassigned away or resolved outside the window: it comes back with a new
  assignee / resolution and the ghost rules apply. Runs every
  `JIRA_REFRESH_SECS` = 120 s while the Jira tab is visible
  (`SB_AGENTS_JIRA_REFRESH_SECS`; 0 = off), every 600 s on the other tabs
  (so PR badges and notifications stay fresh), and on `r`.
- **Reconcile**: every full-sync interval, a keys-only page walk
  (`fields=key`) of the base query so tickets deleted or moved out of reach
  disappear. Folded into the full sync - it is the same query with fewer
  fields, so the full sync simply is the reconcile.
- **After a write** (transition, assign, PUT, comment): one `GET /issue/{key}`
  and merge; the optimistic local change is kept until that lands and rolled
  back if the GET disagrees or the write failed.

Cost: a full sync is 1 + ceil(n / 100) calls; incremental is 1 call. The
dash makes no Jira call while another is in flight (same single-thread guard
as `_prs_fetch_in_flight`).

Error handling (`error` block in the cache, mirrored to `self.jira_error`):

- `401` / `403`: `kind=auth`, status line `jira: 401 - check JIRA_API_TOKEN
  (r=retry)`, automatic syncs stop until `r`. Writes are refused locally with
  the same message.
- `429`: read `Retry-After` (seconds; default 60), set `retry_at`, status line
  `jira: rate limited, retry in 42s`, no automatic call before `retry_at`,
  never a retry loop. Also honoured when `X-RateLimit-Remaining: 0` arrives
  on a 2xx (Jira sends it ahead of a 429): the next automatic sync waits for
  `X-RateLimit-Reset`.
- Network / timeout / 5xx: `kind=net`, cached data stays on screen with the
  `cached 7m ago` age in the title row; next automatic sync after a doubling
  back-off (120 s → 240 s → … capped at 900 s) that resets on success.
- Write errors (`400`, `409`, `404`): flash the first `errorMessages[]` entry
  or `errors.<field>` message (truncated to the width), roll back the
  optimistic change, keep the modal / menu open when there is one.

### 2.6 Status → column map

Statuses actually present on the user's board today (72 tickets, PAYM /
CAB / SEC / BENG): Ready for Development 17, Staged 8, Product Definition 7,
In Progress 7, In Review 6, Staging 6, In Refinement 6, Done 4, Closed 3,
Pending 3, Deployed 2, Done - Deployed 2, Backlog 1. PAYM's workflow also has
Open, To Do and Deploying. There is **no "Blocked" status** in PAYM; blocked
is the `Flagged = Impediment` field, so the Blocked column is derived from it.

Default map (`JIRA_COLUMNS`, in display order; matching is case-insensitive
on the status name):

| id | Header | Statuses |
|---|---|---|
| `ready` | Ready | Ready for Development |
| `progress` | In Progress | In Progress, In Development |
| `blocked` | Blocked | any status named Blocked / On Hold / Impeded, **or** any ticket with `flagged` true (its real status shows as a badge on the card) |
| `review` | In Review | In Review, Code Review |
| `stage` | Stage | Staged, Staging, Testing, QA, Ready for QA |
| `deploying` | Deploying | Deploying |
| `deployed` | Deployed | Deployed |
| `done` | Done | Done, Done - Deployed, Closed, Resolved, plus any unmatched status whose `statusCategory.key` is `done` |
| `other` | Other | everything else (Backlog, To Do, Open, Pending, Product Definition, In Refinement, …); the card shows the status name |

`Other` is a real column (hideable like the rest), not a dustbin: the user has
16 tickets in those statuses today. Override file
`~/.claude/aiw-jira-columns.json` (`SB_AGENTS_JIRA_COLUMNS`):

```json
{
  "columns": [
    {"id": "ready", "title": "Ready", "statuses": ["Ready for Development", "To Do"]},
    …
  ],
  "blocked_by_flag": true,
  "field_ids": {"flagged": "customfield_10100", "sprint": "customfield_10105", "feature_flag": "customfield_12021"}
}
```

Any key may be omitted; unknown column ids are accepted (they get a column);
the eight required ids plus `other` are always present (filled from the
defaults when missing) so hidden-column prefs stay valid. The file is
re-read on `R` and listed under `S` → "Jira columns" (edit-in-place of the
status lists is §5.6; phase 1 just reads the file).

### 2.7 Other state files

- `jira-pins.json` next to `pins.json` in the jobs dir:
  `{"pinned": [keys], "current": [keys], "watched": [keys]}` - mirrors
  `pr-pins.json`; pruned of keys that have not been in the cache for 30 days.
- Sidecar (`~/.claude/aiw-agents-meta.json`) per job: `jiraLinks` /
  `jiraUnlinks` key lists, the exact shape of `prLinks` / `prUnlinks`.
- Dash prefs (`~/.claude/aiw-dash-prefs.json`): `jira_hidden_columns`,
  `jira_collapsed_columns`, `jira_done_days`, `jira_sort`, `jira_card_lines`,
  `jira_filters` (last-used project / sprint / type preset),
  `jira_ghost_ttl_mins`, `jira_hide_empty_columns`, `jira_notify_watched`.

## 3. UI spec

### 3.1 Tab and layout

- `TAB_JIRA = "jira"` appended to `TABS`; title strip `1:Jobs  2:PRs  3:Jira`;
  `3` jumps to it, `[` / `]` cycle through it. `--tab jira` starts on it.
  Counts in the title row: `17 ready  7 in progress  2 blocked  6 review  14
  stage  … [N selected]`, then `synced 42s ago · auto:120s` (or `cached 7m
  ago`, `syncing…`, `jira: <error>`).
- The board replaces the column header + rows area (y = 2 … h-2). Row 1 is
  the filter / flash line as on the other tabs. Row h-1 is the footer.
- **Visible columns** = `JIRA_COLUMNS` order minus `jira_hidden_columns`
  minus (when `jira_hide_empty_columns`, default on) columns with no cards
  after filtering. Each column has a 1-cell gutter; width is
  `max(JIRA_COL_MIN = 24, (w - gutters) // n_visible)` capped at
  `JIRA_COL_MAX = 60`. When `n_visible × 24 + gutters > w` the board scrolls
  horizontally: `jira_hscroll` (first visible column index) moves so the
  cursor column is always fully on screen, and `‹` / `›` markers at the
  edges of the header row say more columns exist that way.
- Column header (y = 2): `In Progress (7)` bold; the cursor column's header
  is bold + underline (same as the active sort column on the Jobs tab); a
  collapsed column (§5.6) is a 3-cell strip `│7│` with its title vertical
  letters dropped - just the count.
- Separator (y = 3): `─` under each column, `┼`-free, gutters blank.
- Cards start at y = 4. Each column keeps its own vertical scroll offset
  (`jira_vscroll[col_id]`), clamped so the cursor card is visible when the
  cursor is in that column.

### 3.2 Card

Three rows per card by default (`jira_card_lines` = 2 → key line + the summary
word-wrapped over 2 rows, the second ellipsised if it still overflows; 1 = key
+ summary on one line for dense boards; 3 = adds the links line always):

```
🔥● PAYM-17456 ⚠B  3d  MC#2674✓ ⚙2         ← line 1: tier glyph, selection dot, key, badges
   Fix webhook retries for 3DS declines     ← lines 2-3: summary word-wrapped over 2 rows,
   when the issuer times out…                  the second fitted with "…"
   MC#2674✓~ PSW#547●  jobs: 2 working     ← line 4 only in 3-line mode or when expanded
```

Line 1, left to right, each dropped from the right when the column is too
narrow (never the key): tier glyph `🔥` / `📌` when pinned or current; `●` when
multi-selected; one space after the markers when there are any, so a plain
card's key sits at the column's left edge; the key, bold (colour by priority, §5.5);
badges: type glyph (`✹` Bug, `☐` Task, `▲` Story, `◆` Epic, `↳` Sub-task,
`◇` other), priority letter (`B`/`C`/`M` for Blocker / Critical / Major in
red; Standard blank; `m`/`t` Minor / Trivial dim), `⚑` when flagged, `◷`
when stale (§5.5), `↷` for a ghost (§3.7), `👁` watched-not-mine; age since
`updated` right-aligned (`3d`, `5h`, `12m`); then, if there is still room,
the first linked PR label with its CI glyph (`MC#2674✓`, from the PRs cache
through the Jira-key bridge, §5.1) and `⚙N` = N linked jobs, `⚙N!` when one
is `blocked`.

Line 2: `summary` through `_fit(width - 3)`. In the `blocked` column line 2
is prefixed with the real status in brackets (`[In Review] summary…`); in
`other` likewise with the status name.

Cursor card: both lines in reverse video (same as job rows). Selected cards
keep the `●`. A card's `id` for the selection set is its key.

Expanded card (§3.5) adds up to `JIRA_EXPAND_LINES` = 12 wrapped lines of the
rendered description below line 2, indented 3 cells, dim; a 13th line
`… (Enter for the full ticket)` when truncated. Column heights are
independent, so expanding a card only moves cards in its own column.

### 3.3 Navigation and selection

State on the `Dashboard`: `jira_col` (visible-column index), `jira_row`
(per column: `{col_id: row index}`), `selected` (keys; the per-tab
`_tab_state` tuple grows a fifth slot for `(jira_col, jira_row)` so switching
tabs restores the board position), `jira_hscroll`, `jira_vscroll`,
`jira_expanded` (set of keys), `jira_ghosts_session` (set of keys), the sync
thread / result / announce triple and `jira_error`.

| Key | Moves |
|---|---|
| `↓` / `↑` | next / previous card in the column (wraps nowhere; stops at the ends) |
| `→` / `←` | next / previous visible column, landing on the card whose top line is nearest the current card's screen y (so moving across a board of unequal columns feels like a grid); on an expanded card `←` first collapses it (same convention as chains and PRs) |
| `Ctrl-D` / `Ctrl-U`, `Shift+↓` / `Shift+↑` | 10 cards down / up in the column |
| `PgDn` / `PgUp` | one screen of cards |
| `Home` / `End` | first / last card in the column |
| `Tab` / `Shift-Tab` | same as `→` / `←` (Tab is sort on the Jobs tab; the Jira tab has its own keymap, see §3.4) |
| `Space` | toggle the card in `selected`; the cursor does not move |
| `Esc` | clear the selection if any, else ask before quitting (as elsewhere) |
| wheel | moves the cursor in the column under the mouse pointer |
| click | see §3.9 |

Selection target rule, used by every hotkey below: `_jira_targets()` returns
the selected cards in board order if `selected` is non-empty, else the
cursor card - the exact `_pr_targets` contract. Keys that cannot sensibly
act on several tickets (expand, edit description, modal, status menu,
assignee picker) act on the cursor card and say so in the flash when a
selection exists ("Acting on PAYM-17456 (cursor); 3 selected ignored") -
except status and assignee, which apply the chosen transition / user to
every selected ticket after a `_confirm` listing them (bulk move to In
Review, bulk hand-off to a colleague are the two real use cases).

### 3.4 Hotkeys

The Jira tab gets its own handler, `_handle_jira_key`, dispatched from
`_handle_key` after the global `1` / `2` / `3` / `[` / `]` block, exactly as
`_handle_prs_key` is. So a key may mean something else on the Jobs or PRs tab
without conflict; the table notes where the Jira meaning differs from an
existing tab so the help text can say so. Where the same key exists on a
sibling tab with a compatible meaning (`o`, `y`, `/`, `r`, `e`/`E`, `←`, `v`,
`L`, `P`, `n`, `c`/`t`/`p`/`+`/`-`, `S`, `?`, `m`, `q`) the Jira tab keeps
that meaning.

| Key | Action | Multi-select | Phase |
|---|---|---|---|
| `Enter` / click key or summary | Open the ticket detail modal (§3.6) | cursor only | 4 (Enter opens the browser until the modal exists) |
| `o` | Open ticket(s) in the browser (`open_urls`) | yes | 1 |
| `O` | Open every ticket in the cursor column (confirms) | n/a | 6 |
| `e` | Expand / collapse the description in place | cursor only | 2 |
| `E` | Expand / collapse all cards (toggles; remembers nothing) | n/a | 2 |
| `←` on an expanded card | Collapse (never expands) | cursor only | 2 |
| `D` | Edit the description in the prompt editor, save with PUT (§3.5) | cursor only | 2 |
| `v` | Comments pane: read the newest 25, `a` adds one (§5.7) | cursor only | 2 |
| `s` / click status cell | Status menu of allowed transitions → POST (§3.7) | yes, with confirm | 3 |
| `a` / click assignee badge | Assignee picker (§3.8) | yes, with confirm | 3 |
| `A` | Assign to me (no picker; confirms when > 1) | yes | 3 |
| `H` | Hide a ghost / Done ticket now (§3.7) | yes | 3 |
| `w` | Watch / unwatch: keep a ticket on the board even when not assigned to me (`jira-pins.json` `watched`) | yes | 7 |
| `W` | Watch a ticket by key (prompt; validates with one GET) | n/a | 7 |
| `n` | New job "Implement <KEY>" with the ticket as the prompt, editor pre-filled, job linked to the ticket (§5.3) | one opens the editor; several confirm and launch one each | 5 |
| `Ctrl-N` | Same, as an interactive Devin session | cursor only | 5 |
| `L` | Link / unlink a job to the ticket (fuzzy job picker, ✓ = linked) | yes (one picker, applies to all) | 5 |
| `P` | Open the PR(s) linked to the ticket(s) in the browser | yes | 5 |
| `J` | Jump to the Jobs tab filtered to `jira:<KEY>` | cursor only | 5 |
| `y` | Copy key(s), one per line | yes | 1 |
| `Y` | Copy URL(s) | yes | 1 |
| `c` / `t` or `p` / `+` / `-` | Current 🔥 / pin 📌 / promote / demote, hoisted to the top of their column; `jira-pins.json` | yes | 6 |
| `/` or `f` | Filter (fuzzy over key, summary, labels, status, assignee, sprint, linked PR / job names; `-word` excludes; tokens `type:bug`, `pri:major`, `label:x`, `sprint:active`, `proj:PAYM`, `pr:any`/`pr:none`, `job:any`/`job:none`, `flag:any`) | n/a | 1 (tokens 6) |
| `F` | Filter presets picker: project, sprint, type, mine / watched / ghosts (§5.4) | n/a | 6 |
| `S` | Settings; new items "Jira columns", "Jira: done window", "Jira: card lines", "Jira: ghost TTL" | n/a | 1 (first item) |
| `x` | Collapse / expand the cursor column to a count strip (§5.6) | n/a | 6 |
| `r` | Incremental sync now | n/a | 1 |
| `R` | Full sync (also re-reads the columns file) | n/a | 1 |
| `?` | Help (Jira sections, §3.10) | n/a | 1 |
| `m` | Top processes (as elsewhere) | n/a | 1 |
| `q` / `Esc` | Quit after confirming (Esc clears a selection first) | | 1 |

Collision notes for the help text: on the Jobs tab `a` archives, `d`
duplicates, `s` sorts, `x` deletes, `w` wraps the name, `H` is unused; on the
PRs tab `s` opens the Slack thread. None of those fire on the Jira tab
because `_handle_jira_key` owns the key. `D` and `H` are chosen as capitals
so a Jobs-tab reflex (`d` = duplicate, `h` = nothing) cannot edit or hide a
ticket by accident. `J` is new everywhere.

Footer (fits 180 cells, truncated to `w` like the others):

```
 1/2/3=tabs  ←→↑↓=move  Space=sel  Enter=details  o=open  e=desc  D=edit  s=status  a=assign  A=me  n=implement  L=link job  P=PRs  /=filter  r=sync  ?=help  q=quit
```

### 3.5 In-place expand and edit (phase 2)

- `e` toggles `key ∈ jira_expanded`. The card grows by the rendered
  description: `render_wiki_lines(text, width - 3)` → `h1.`-`h6.` lines bold
  without the prefix, `*bold*` bold, `{{mono}}` and `{code}` … `{code}`
  blocks dim with a 2-cell indent, `[text|url]` → `text` underlined (the
  URL is dropped on screen; the modal shows it), `* ` / `# ` list markers
  kept, `{noformat}` as code, `----` → a dim rule, blank lines collapsed to
  one. Capped at 12 lines + the "…" line. An empty description expands to
  one dim line `(no description)`.
- `D` opens `_edit_text("Edit description — PAYM-17456", multiline=True,
  initial=<wiki text>, confirm_cancel=True, allow_images=False,
  complete_slash=False, hint=JIRA_DESC_EDITOR_HINT)` - the prompt editor
  with its word movement, soft wrap, Shift-Enter newlines, Ctrl-Y copy, and
  bracketed paste. The hint line says `Jira wiki markup · Enter=save ·
  Shift-Enter=newline · Esc=discard`. Note the editor's Enter-submits
  convention is kept on purpose (same muscle memory as the job prompt;
  Shift-Enter / Ctrl-J for newlines).
- Save: `PUT /issue/{key}` `{"fields": {"description": text}}`; on 204 the
  card's description is replaced locally, `updated` bumped, the card
  re-expanded if it was, flash `Saved description for PAYM-17456`; one
  follow-up GET merges Jira's canonical copy. On error the editor reopens
  with the text intact and the error flashed (the pattern `_edit_and_launch`
  uses for a missing image).
- Unchanged text → no call, flash `No changes`.
- Conflict guard: if the ticket's `updated` in the cache is older than 10
  minutes, the dash does the GET first and reopens the editor on the fresh
  text if it differs (flash `Description changed on Jira - reloaded`).
- Media / ADF-only warning (§2.2) before the editor opens, once per key per
  session; `S` → "Jira: warn before editing rich descriptions" turns it off.

### 3.6 Ticket detail modal (phase 4)

Opened by `Enter` or a click on the key / summary. Full-screen like the
settings and picker screens (the dashboard has no windowed modals; every
"modal" is a full-screen loop with its own key handler - this one is
`_jira_modal(key)`). Layout:

```
 PAYM-17456  Bug · Major · In Progress · PAYM 2026-20 · updated 3d ago         [o=browser]
 ─────────────────────────────────────────────────────────────────────────────
 Summary      Fix webhook retries for 3DS declines                              ← Enter: single-line editor
 Status       In Progress                      ▸ s / Enter: transition menu
 Assignee     Andrew Faulkner                  ▸ a / Enter: picker
 Priority     Major                            ▸ Enter: ◂ Blocker Critical [Major] Standard Minor Trivial ▸
 Labels       payments, 3ds                    ▸ Enter: comma-separated editor (add/remove diff → update ops)
 Parent       PAYM-17000 Webhook hardening     (read-only; Enter opens it in the modal)
 Flagged      [x] Impediment                   ▸ Space toggles (multicheckboxes)
 Quality Ch.  [ ] Unit tests  [x] E2E  [ ] …   ▸ ←/→ moves between boxes, Space toggles (multiselect)
 Red Alert?   ( ) Yes  (•) No                  ▸ ←/→ picks (select)
 Feature Flag payments.foo                     ▸ Enter: single-line editor (textfield)
 Links        MC#2674 ✓ A   PSW#547 ●          ▸ Enter opens; jobs: 2 (J jumps)
 ─────────────────────────────────────────────────────────────────────────────
 Description  (D=edit · e=expand/collapse)
   h2. Context
   …
 ─────────────────────────────────────────────────────────────────────────────
 Comments (3)  (v=all · a=add)
   Jane Doe · 2d ago: …
 ↑/↓=field  Enter=edit  Space=toggle  s=status  a=assign  D=desc  v=comments  o=browser  Esc=close (unsaved → asks)
```

Editing model:

- Fields come from two lists: the fixed set (summary, status, assignee,
  priority, labels, parent, description) and then every `editmeta` field
  whose schema is `option` (select; rendered as radio boxes when ≤ 6
  `allowedValues`, as a picker list otherwise), `array/option`
  (`multicheckboxes` and `multiselect`; rendered as `[ ]` boxes, wrapped
  across lines), `string` with `custom` ending `textfield` (single-line
  editor), `number` (single-line editor, validated), or `array/string`
  labels-type. Everything else editmeta lists (dates, users other than
  assignee, versions, components, sprint, team, timetracking, attachment,
  issuelinks) is shown read-only with its current value and a dim
  `(edit in browser)`; the brief asked for checkbox / multi-select custom
  fields and those are covered. A field with `operations == []` is
  read-only.
- Field cursor `↑` / `↓`; `Enter` edits the field under the cursor in its
  widget; `Space` toggles a box; `←` / `→` move between boxes / radio
  options on the current field. Boxes and radios are also clickable
  (`row_of` map like the group-mode picker).
- Changes are staged in `pending = {field_id: value}` and shown with a `*`
  before the label; the title row says `3 unsaved`. `Ctrl-S` or `Enter` on
  the `[ Save ]` line at the bottom sends **one** `PUT /issue/{key}` with
  `{"fields": {...}}` for `set`-able fields and `{"update": {"labels":
  [{"add":..},{"remove":..}]}}` for labels (Jira accepts `fields` and
  `update` in one body as long as a field is in only one of them). Status
  and assignee are not staged - they are their own endpoints and apply
  immediately through the status menu / picker (§3.7, §3.8), because a
  transition can change which fields are editable.
- `Esc` with pending changes asks `Discard 3 unsaved changes? (y)`; without,
  closes. After a successful save the modal stays open on the refreshed
  ticket and flashes `Saved summary, labels, Flagged`.
- `o` opens the browser, `y` copies the key, `[` / `]` move to the previous /
  next card in the same column without closing the modal (so a review of a
  column is one pass).
- Allowed values and editability come from `editmeta`, cached per
  `project/issuetype` for an hour, re-fetched on a 400 that names a field.

### 3.7 Status menu, and keeping tickets visible

Status menu (`s`, or a click on the status badge / the `[In Review]` prefix
of a blocked card; `_jira_status_menu(keys)`): a centred list in the style of
`_confirm`, one row per **destination** status - `GET /transitions`,
deduplicated by `to.name` keeping the transition whose `name == to.name`
(else the lowest id), sorted in `JIRA_COLUMNS` order, then the rest
alphabetically. Rows show `→ In Review` and dim `(via "In Review (2)")` when
the button label differs. `↑` / `↓` / digits / click pick, `Enter` applies,
`Esc` cancels. Applying = `POST /transitions` `{"transition": {"id"}}`;
success moves the card to its new column immediately (optimistic), keeps the
cursor on it (column changes, `jira_row` follows), flashes `PAYM-17456 → In
Review`; the follow-up GET confirms. A transition that returns 400 with
required-field errors flashes `Needs fields (Resolution): o to finish in the
browser` - the modal is not reused for transition screens in this plan
(open question, §7). With several targets: the menu is built from the
intersection of their transition destinations (empty → flash `No common
transition for 3 tickets`), one `_confirm` lists the tickets, then one POST
per ticket; failures are reported per key in the flash.

Keeping tickets visible after they leave the query (`reassigned` or newly
resolved outside the Done window, or a watched ticket unwatched) - the three
mechanisms the brief asks for and how they combine:

1. **Session**: a ticket that was on the board in this `./sb agents` process
   and then dropped out of the base query (detected on sync: present in
   `issues` before, absent or no longer mine after) is added to
   `jira_ghosts_session` (in-memory) and to `ghosts` in the cache with
   `reason` (`reassigned`, `resolved`, `unwatched`) and `at`.
2. **TTL**: `ghosts[key].at + jira_ghost_ttl_mins` (default 10, setting +
   `SB_AGENTS_JIRA_GHOST_TTL_MINS`) - this is what survives a restart: a
   ghost re-appears after reopening the dash while the TTL has not run out.
3. **Hide key**: `H` on a ghost removes it from both sets and writes
   `hidden[key] = <updated stamp>`; it is not shown again until the ticket's
   `updated` changes (then `hidden` is cleared for the key because something
   happened). `H` on a Done-column ticket does the same (hides it until it
   changes) - a way to clear the Done column without shrinking the window.

Visible iff `(key ∈ ghosts_session OR ttl not expired) AND key ∉ hidden`.
In words: while the dash stays open the ticket stays until `H`; after a
restart it stays for the rest of the TTL unless `H` was pressed. Ghosts
render dim with `↷ Jane Doe` after the key (the new assignee's first name /
"unassigned" / "resolved") in the column of their last known status; they
are read-only for everything except `o`, `y`, `Y`, `w` (watching a ghost
converts it into a watched ticket and it stops being a ghost), and `H`.
Pinned / current / watched tickets never ghost. Reassigning *in the dash*
(§3.8) pre-registers the ghost before the sync sees it, so the card never
flickers out.

### 3.8 Assignee picker

`a` (or click on the assignee badge in the modal; the board card does not
show the assignee because it is me, except on ghosts and watched tickets):
`_fuzzy_pick("Assign PAYM-17456", …)`, the existing full-screen picker, with
entries in this order: `● Me (Andrew Faulkner)`, `○ Unassigned`, up to 10
`assignees_recent` from the cache (people picked before, newest first, plus
reporters / assignees seen on the board), then live results from
`user/assignable/search?issueKey=…&query=<typed>` fetched 300 ms after the
last keystroke (one request in flight at a time; the picker re-renders when
it lands - `_fuzzy_pick` gains an optional `fetch(query)` callback for
this). Each row: `displayName  <emailAddress, dim>`; `✓` marks the current
assignee. `Enter` → `PUT /issue/{key}/assignee` → flash `PAYM-17456 → Jane
Doe`; the ghost rule from §3.7 kicks in when the new assignee is not me.
`A` is the shortcut for the first entry. With several targets the picker
runs once and a `_confirm` lists the tickets. The chosen user is pushed to
`assignees_recent` (capped at 20).

### 3.9 Mouse

`_on_mouse` gains a Jira branch before the row loop (the board is not
row-based): hit-testing uses a `jira_hits` list rebuilt by `_draw_jira`, one
entry per drawn element `(y0, y1, x0, x1, kind, payload)`:

- column header → move the cursor to that column (double-click: `x`
  collapse);
- key or summary cell → cursor there + modal (Enter) - phase 1 opens the
  browser;
- status badge (blocked / other prefix) → status menu;
- assignee / ghost badge → assignee picker;
- PR label → open that PR; `⚙N` → `J` (Jobs tab filtered);
- expanded description area → toggles the expand;
- `‹` / `›` edge markers → scroll the board one column;
- wheel over a column → that column's cursor moves 3 cards.

### 3.10 Help screen

`HELP_JIRA_SECTIONS` in the shape of `HELP_PRS_SECTIONS`, returned by
`_help_sections()` when `tab == TAB_JIRA`, after `HELP_TABS` (whose first
row becomes `1 / 2 / 3`, `Jobs tab / PRs tab / Jira tab`). Sections: "Board"
(navigation, Space, filter tokens, sync keys, auto interval, cache path,
column map file), "Ticket" (Enter, o, e/E/←, D, v, y/Y), "Change" (s, a, A,
H, the three keep-visible rules in one line each), "Jobs & PRs" (n, Ctrl-N,
L, P, J, what a `MC#2674✓~` badge means), "Prioritise" (c, t/p, +/-, w/W),
"Elsewhere" (S, m, ?, q). Every line is one tuple so the test that greps
the help for each key in the footer keeps passing.

## 4. Architecture

### 4.1 Where the code lives

- **`scripts/sb-agents-jira.py`** (new, ~900 lines by the end of phase 7,
  curses-free): everything that can be tested without a terminal.
  - `JiraClient(base_url, email, token, opener=urllib.request.urlopen,
    now=time.time)`: `get`, `put`, `post` returning `(status, json | None,
    headers)`, never raising for HTTP errors (returns the status) and
    raising only `JiraError(kind, msg)` for transport problems; the 429 /
    `X-RateLimit` bookkeeping (`retry_at`); `search(jql, fields)` paging;
    `issue`, `editmeta`, `transitions`, `transition`, `assign`,
    `assignable_users`, `comments`, `add_comment`, `update_fields`,
    `set_description`, `myself`, agile `active_sprint(project)`,
    `add_to_sprint`.
  - Pure functions: `normalize_issue(raw, field_ids)`, `load_columns_config`
    / `default_columns()`, `column_for(issue, columns, blocked_by_flag)`,
    `build_board(issues, columns, hidden, filter, pins, ghosts, now)` →
    `{col_id: [card dicts]}` plus counts, `card_lines(card, width, lines)`,
    `render_wiki_lines(text, width)`, `filter_matches(card, query)` with the
    token grammar, `dedupe_transitions(raw)`, `ghost_visible(key, ghosts,
    hidden, session, ttl, now)`, `plan_sync(cache, now, visible)` →
    `"full" | "incremental" | None`, `merge_sync(cache, issues, identity,
    kind, now)` (computes new ghosts), `implement_prompt(issue, pr_labels)`,
    `jira_links_map(jobs, sidecar, issues, prs)` (the ticket ↔ job ↔ PR
    bridge, §5.1), `notifications_for(before, after, watched)`.
  - Cache: `jira_cache_path()`, `load_jira_cache()`, `save_jira_cache()`
    (atomic), `load_jira_pins` / `save_jira_pins`.
  - Rendering for `--render`: `format_board_plain(board, hyperlinks)` and
    JSON.
- **`scripts/sb-agents-dash.py`**: `TAB_JIRA`, the `Dashboard` state and
  `_switch_tab` / `_tab_state` growth, `_start_jira_sync` /
  `_poll_jira_sync` (idle tick, after `_poll_prs_fetch`), `_draw_jira`
  (called from `draw()` where the PRs branch picks its header),
  `_handle_jira_key`, `_jira_targets`, the modal, status menu, assignee
  picker, comments pane, the `_on_mouse` branch, `HELP_JIRA_SECTIONS`,
  settings items, `_maybe_auto_refresh` Jira interval, `--tab jira` render
  path in `main()`, `--jira-from-cache`, `--hyperlinks`.
- **`scripts/sb-agents-helper.py`**: `env_value()` (moved from the dash),
  `read_jira_pins`, `JIRA_LINK_KEYS` sidecar handling shared with
  `agents-cli doctor` / `link` / `jira-for` (phase 5/7),
  `prune_jira_links_cache` on archive / delete.
- **`cb`**: `jira)` case (`--render --tab jira --jira-from-cache "$@"`), the
  help row, and `jira` added to the no-setup-check list on line ~763.
- **`CLAUDE.md`**: the runtime-state paragraph gains the Jira cache, pins
  and columns files; the file-map table gains `scripts/sb-agents-jira.py`.

Why a separate module and not the helper: the helper is imported by the CLI
for every subcommand (`list`, `tag`, …); loading HTTP / Jira code there slows
and widens every call for no benefit, and the helper is already 2.9k lines.
The dash imports the new module the same way it imports the helper
(`_spec = spec_from_file_location("jira", SCRIPT_DIR / "sb-agents-jira.py")`),
and the helper imports it lazily inside the two CLI subcommands that need it.

### 4.2 Tab state object

```python
# Dashboard.__init__
self.jira = _jira.JiraState(
    cache=_jira.load_jira_cache(),           # dict from §2.5 (or fresh)
    pins=_jira.load_jira_pins(self.jobs_dir),  # {"pinned","current","watched"}
    columns=_jira.load_columns_config(),      # §2.6
    hidden=set(prefs.get("jira_hidden_columns", [])),
    collapsed=set(prefs.get("jira_collapsed_columns", [])),
)
self.jira_col, self.jira_row = 0, {}          # cursor
self.jira_hscroll, self.jira_vscroll = 0, {}
self.jira_expanded = set()
self.jira_ghosts_session = set()
self.jira_board = {}                          # build_board() output, rebuilt in _rebuild_rows
self.jira_hits = []                           # mouse hit boxes from the last draw
self._jira_thread = self._jira_result = None  # background sync
self._jira_announce = False
self.jira_error = ""
```

`JiraState` is a small dataclass-like holder in the module so tests can build
one without a `Dashboard`. `_rebuild_rows` on the Jira tab sets
`self.rows = []` (nothing row-based) and `self.jira_board = build_board(…)`;
`_settle_cursor` / `_clamp_scroll` are skipped and `_jira_clamp()` keeps
`jira_col` / `jira_row` inside the board (a card that vanished moves the
cursor to the next card in the column, else the previous, else the nearest
non-empty column - the `_settle_cursor` rule in two dimensions).

### 4.3 `--render --tab jira`

`main()` grows a branch next to the PRs one: `--jira-from-cache` reads the
cache (prints `No Jira cache yet - open ./sb agents and press 3` to stderr
when absent), otherwise runs a full sync synchronously and saves it. Output
is one section per visible column (kanban side-by-side is unreadable in a
pipe) in `JIRA_COLUMNS` order:

```
## In Progress (7)
  PAYM-17456  Bug  Major     3d  Fix webhook retries for 3DS declines        MC#2674✓  jobs:2
  …
```

`--hyperlinks auto|always|never` (default `auto` = when stdout is a tty)
wraps the key in OSC 8 (`\x1b]8;;<url>\x1b\\KEY\x1b]8;;\x1b\\`), the same
sequence `my-jira-tickets.sh` emits. `--render-json` prints the board as
`{col_id: [card]}`. `--filter` applies the same grammar as `/`. `./sb jira`
= `--render --tab jira --jira-from-cache` plus pass-through args.

### 4.4 Env overrides

| Variable | Default | Purpose |
|---|---|---|
| `SB_AGENTS_JIRA_CACHE` | `~/.claude/aiw-agents-jira.json` | cache file |
| `SB_AGENTS_JIRA_COLUMNS` | `~/.claude/aiw-jira-columns.json` | status → column map |
| `SB_AGENTS_JIRA_BASE_URL` | `https://cloudbeds.atlassian.net` | tests / other sites |
| `SB_AGENTS_JIRA_REFRESH_SECS` | `120` | incremental interval on the tab; 0 = off |
| `SB_AGENTS_JIRA_FULL_SYNC_SECS` | `900` | full sync interval |
| `SB_AGENTS_JIRA_DONE_DAYS` | `14` | Done window (pref wins when set) |
| `SB_AGENTS_JIRA_GHOST_TTL_MINS` | `10` | keep-visible TTL (pref wins) |
| `SB_AGENTS_ENV_FILE` | workspace `.env` | already exists; credentials |
| `SB_AGENTS_JIRA_NOTIFY` | `1` | desktop notifications for watched tickets (phase 7); 0 = off |

Tests set `SB_AGENTS_JIRA_CACHE`, `SB_AGENTS_JIRA_COLUMNS` and
`SB_AGENTS_ENV_FILE` to temp paths in `unit.test.ts` (next to the existing
`SB_AGENTS_PR_LINKS_CACHE` line) so no suite reads the real `.env` or writes
the real cache.

### 4.5 Test strategy

Python `unittest` suites under `tests/sb-agents/`, each run by one `it(...)`
in `unit.test.ts` (`execaSync("python3", [SUITE])`, `expect(stderr)
.toContain("OK")`), the pattern every `test_dash_*.py` uses:

- `tests/sb-agents/fake_jira.py` (shared helper, not a suite): a scripted
  in-process Jira. `FakeJira(issues=[…], transitions={…}, editmeta={…},
  users=[…])` records every request (`fake.calls`: method, path, query,
  body) and answers from its tables; `fake.fail_next(status, body)` and
  `fake.rate_limit(retry_after)` script errors. It plugs in as the client's
  `opener` (returns an object with `status`, `headers`, `read()`), so
  `JiraClient` is exercised end-to-end including auth header, query encoding
  and pagination. A second mode starts it as a real `http.server` on
  `127.0.0.1:0` for the three tests that need the actual socket path
  (timeouts, connection refused, `SB_AGENTS_JIRA_BASE_URL`).
- `test_jira_client.py` (phase 1): auth header; `search` paging with
  `nextPageToken` / `isLast`; 401 → `kind=auth`; 429 + `Retry-After` →
  `retry_at`, no second call; `X-RateLimit-Remaining: 0`; transport error →
  `JiraError`; `transition`, `assign`, `update_fields` bodies; `set_description`
  sends the wiki string; `add_comment`; `assignable_users` query.
- `test_jira_board.py` (phase 1, grows): `normalize_issue` on a captured
  v2 payload fixture (`fixtures/jira-issue-v2.json`, scrubbed); every
  default status → column, Flagged → blocked with status badge, unknown
  done-category → done, unknown other → other; columns file override and
  defaults back-fill; `build_board` ordering (current → pinned → rank),
  hidden / empty columns, filter tokens; `card_lines` at widths 24 / 40 / 60
  with badge dropping; `render_wiki_lines`; `plan_sync` / `merge_sync`
  (ghost creation on reassign / resolve / unwatch, TTL expiry, `H` hidden
  cleared on `updated` change); `dedupe_transitions` on the real PAYM list;
  `format_board_plain` with and without OSC 8.
- `test_dash_jira.py` (phase 1, grows): a `make_dash(tab=TAB_JIRA)` like
  the one in `test_dash_prs.py` with a `FakeJira` client injected
  (`d.jira.client = …`); tab switch and `_tab_state` round trip; `3` / `]`;
  arrow navigation across unequal columns and `Tab`; Space + `_jira_targets`;
  `o` uses the injected opener; `/` filter; `r` / `R` plan the right sync and
  `_poll_jira_sync` applies it keeping the cursor; hidden columns setting
  round-trips through a temp prefs file; `?` sections contain every footer
  key; `draw()` smoke on a `Mock` screen at 80 / 120 / 200 columns (no
  exceptions, every column header written); `--render` text and JSON via
  `main()` with `SB_AGENTS_JIRA_CACHE` pointing at a fixture.
- Later phases extend `test_dash_jira.py` (or split `test_dash_jira_edit.py`,
  `test_dash_jira_modal.py`, `test_dash_jira_links.py` when a file passes
  ~600 lines): the editor is driven with the key-feeding `FakeScreen` used
  by `test_dash_editor_history.py`; the status menu / picker / modal loops
  are driven by scripted `_getch` sequences; every write asserts the exact
  request the fake recorded and the optimistic + rollback paths.
- Live smoke (manual, noted in each phase's status section as the existing
  docs do): `./sb agents`, `3`, move, `e`, `s` on a scratch ticket - never
  part of the vitest run.

`npx vitest run --project sb-agents` must stay green after every phase; the
baseline today is 174/174 (per `todo-agents-dashboard.md`).

## 5. Additional features

Each is a paragraph: UI location, data source, persistence. Phase numbers
refer to §6.

### 5.1 Ticket ↔ job ↔ PR bridge (phase 5)
Reuses the Jira-key bridge. `jira_links_map(jobs, sidecar, issues, prs)`
returns `{key: {"jobs": [(job_id, source)], "prs": [(url, source)]}}`: a job
links to a ticket when its sidecar `jiraLinks` names the key (`manual`), its
name / prompt contains the key (`name`), or the branch in its `cwd` does
(`branch`; `branch_of_cwd` already exists) - `jiraUnlinks` removes an auto
link; a PR links when its title or `head_ref` contains the key (the existing
`_jira_pr_index`). Cards show the first PR label with CI glyph and `⚙N`; the
modal lists all. The Jobs tab gains a `jira:` filter token (`jira:PAYM-17456`,
`jira:any`, `jira:none`) and the PRs tab's `/` matches ticket keys through the
same map. Persistence: sidecar lists; the derived map is recomputed in
`_recompute_pr_links` (it already walks jobs + PRs) so there is no new cache.

### 5.2 PR state on the card (phase 5)
From `aiw-agents-prs.json` only (no extra GitHub calls): the first linked
PR's `ci` / `review_decision` / `mergeable` through `pr_checks_text` logic
reduced to one glyph (`✓` green mergeable, `✗` red, `●` yellow pending, `·`
unknown) plus `A`/`C` when reviewed; a merged PR (tombstoned in the Slack
store, or absent from an open-PR fetch while linked manually) shows `⇡`.
Cards whose ticket is In Review with no PR get a dim `no PR` hint in the
badge slot - the mismatch `/cb-squad-reports:reviews` nags about.

### 5.3 Dispatch a job from a ticket (phase 5)
`n`: `implement_prompt(issue, prs)` builds
`[<KEY>] Implement <KEY>: <summary>\n\nJira: <url>\nStatus: … · Priority: … ·
Type: …\nLinked PRs: …\n\n## Description\n<wiki text>` - the `[KEY]` prefix
is a valid `sb bg` category (`JIRA_KEY_RE` in `scripts/sb-bg`) and
`split_category` keeps it as the job category, so the job auto-links back by
name. When `/implement-ticket` is in `discover_skills()` the first line is
`/implement-ticket <KEY>` instead and the ticket text follows as context.
One target opens `_edit_and_launch` pre-filled (editable, images allowed);
several confirm and launch one job each. `Ctrl-N` does the same through
`_launch_devin`. The new job gets `jiraLinks: [KEY]` in its sidecar entry via
`_launch_job(..., link_jira_key=KEY)` (a sibling of `link_pr_url`).
Persistence: sidecar; prompt history records the prompt as usual.

### 5.4 Filter presets (phase 6)
`F` opens a picker (the group-mode picker layout) with sections Project
(keys seen in the cache with counts), Sprint (`active` / `future` / `none` /
each sprint name seen), Type, and Scope (mine / watched / ghosts / all).
Choosing one sets the corresponding filter token(s) in `self.search` (so the
filter line shows `proj:PAYM sprint:active` and `/` can refine it). The last
preset is remembered in `jira_filters` and re-applied on start; `Esc` in the
picker clears the preset. Data source: the cached issues only.

### 5.5 Priority, type, age colouring and stale indicator (phase 6)
Key colour by priority: Blocker / Critical red bold, Major yellow, Standard
default, Minor / Trivial dim. Type glyphs as in §3.2. Age (`updated`) dim
under 2 days, default 2-7 days, yellow over 7, and `◷` plus red age when a
ticket in `progress` / `review` has not been updated for `JIRA_STALE_DAYS` =
5 (`S` → "Jira: stale after N days"). Ghosts and hidden-soon tickets dim.
Blocked column cards get a red `⚑`. All of it in `card_lines` as
`(text, tone)` segments so `--render` can map tones to ANSI the way
`format_pr_row_plain` does.

### 5.6 Board ergonomics (phase 6)
`x` collapses the cursor column to a 3-cell count strip (and `x` again
expands it; a click on the strip expands); persisted in
`jira_collapsed_columns`. `S` → "Jira columns" lists every column with `[✓]`
visible, `[-]` collapsed, Space cycles, and an `e` sub-screen edits a column's
status list in a single-line editor (comma-separated) and writes the columns
file. `S` → "Jira: sort within column" = rank (default) / priority / updated
/ created, pref `jira_sort`; `s` is taken, so sorting lives in settings and
in a click on the board's title-row `sort:` label. `O` opens every ticket in
the cursor column after a confirm. `jira_hide_empty_columns` toggle in `S`.

### 5.7 Comments (phase 2)
`v` opens `_jira_comments(key)`: a scrollable full-screen pane (the
`_view_thread` loop with a static list) showing the newest 25 comments
(`author · age`, body through `render_wiki_lines`), newest last, `G` jumps to
the end; `a` opens the prompt editor (`Add comment — PAYM-17456`, multiline,
wiki hint) and `POST`s it; the pane refreshes from the response. Comments are
cached per key with `fetched_at` and re-fetched when older than 5 minutes or
on `r` inside the pane. The modal's Comments section is the same data,
limited to the last 3.

### 5.8 Watching tickets not assigned to me (phase 7)
`w` toggles the cursor ticket in `watched`; `W` prompts for a key (or a Jira
URL - the key is extracted), validates it with one `GET /issue/{key}?fields=
summary`, adds it and triggers an incremental sync. Watched tickets join the
base query through `key in (…)`, carry `👁` and show their assignee's first
name on line 1 (`👁 jane`). Unwatching a ticket that is not mine turns it
into a ghost (`unwatched`) so it fades out rather than vanishing. The
`F` Scope preset isolates them.

### 5.9 Sprint join on In Progress / In Review (phase 7)
Cloudbeds convention: a ticket moving to In Progress or In Review joins its
project's active sprint. When `S` → "Jira: add to active sprint on In
Progress / In Review" is on (default **on**, confirm-per-transition the first
time per session), a transition into those two columns looks up the active
sprint - from the issue's own `sprint` field if active, else from another
cached issue of the same project with an active sprint, else
`GET /rest/agile/1.0/board?projectKeyOrId=` → `/sprint?state=active` (cached
per project for an hour) - and calls `POST /rest/agile/1.0/sprint/{id}/issue`.
Failure is a flash, never a rollback of the transition.

### 5.10 `./sb jira` and OSC 8 (phase 1)
Described in §4.3. `./sb jira --filter 'proj:PAYM sprint:active'` is the
non-interactive view; `./sb jira --json` for scripts; links clickable in
iTerm2.

### 5.11 Desktop notifications for watched tickets (phase 7)
After each sync, `notifications_for(before, after, watched ∪ pinned ∪
current)` yields `(key, "In Review → Staged")` for status changes and `(key,
"assigned to Jane Doe")` for assignee changes on those tickets. Delivered
through `terminal-notifier -title "PAYM-17456 → Staged" -subtitle "<summary>"
-open "<url>"` when it is installed (the same binary
`notification-redirect.sh` relies on), else `osascript -e 'display
notification …'` via the dash's `_osascript`; at most one notification per
key per 10 minutes; `SB_AGENTS_JIRA_NOTIFY=0` or the `S` toggle silences
them. Notifications fire only from syncs the dash performed (never from
`--render`).

### 5.12 Hygiene (phase 7)
`agents-cli doctor` gains: dead `jiraLinks` (key no longer in the cache and
a one-shot `GET` says 404), ghosts past TTL still in the cache, `hidden`
entries older than 30 days, `watched` keys that 404; `--fix` prunes them.
`agents-cli link <job> <KEY>` / `unlink` and `agents-cli jira-for <job>`
(prints the job's first linked key) so skills can register the ticket they
work on - the counterpart of the PR `link` idea in
`todo-agents-pr-job-links.md`. Archive / delete prune the job's `jiraLinks`.

### 5.13 Dropped
- An embedded Jira *create ticket* form - the spec skills own creation and
  the required-field matrix per project is large.
- Rank / drag-and-drop ordering inside a column - mouse drag is unreliable
  in curses and `/pm:jira-rank` exists.
- Time tracking / worklogs, attachments, issue links editing - read-only in
  the modal with "edit in browser".
- Per-transition screens with required fields inside the TUI - flash + open
  in browser (see §7).

## 6. Implementation phases

Each phase is one PR against `main` of ai-workspace, ends with
`npx vitest run --project sb-agents` green and `./sb agents` working on all
three tabs, and appends a dated status section to this file.

### Phase 1 - data layer + read-only kanban tab + `./sb jira`

Files: `scripts/sb-agents-jira.py` (new), `scripts/sb-agents-dash.py`,
`scripts/sb-agents-helper.py` (`env_value`), `cb`, `CLAUDE.md`,
`tests/sb-agents/fake_jira.py`, `tests/sb-agents/fixtures/jira-issue-v2.json`,
`tests/sb-agents/test_jira_client.py`, `test_jira_board.py`,
`test_dash_jira.py`, `tests/sb-agents/unit.test.ts`.

Build: `JiraClient` (get / search paging / myself; error kinds; 429 and
rate-limit headers), `normalize_issue`, columns config + defaults + the
status → column map with Flagged → blocked, `build_board`, `card_lines`
(`render_wiki_lines` is phase 2; phase 1 draws no description text), cache
load / save,
`plan_sync` / `merge_sync` (full + incremental; ghost *detection* lands here
but ghosts are simply kept visible for the session - the TTL / `H` rules are
phase 3), `format_board_plain` + OSC 8. Dash: `TAB_JIRA`, `3`, tab strip,
`_tab_state` fifth slot, `JiraState`, background sync on first show + `r` /
`R` + `_maybe_auto_refresh` interval, `_draw_jira` with horizontal scroll and
per-column vertical scroll, `_handle_jira_key` with navigation, Space, `o`,
`y` / `Y`, `/` (free text + `-word`), `S` → "Jira columns" (hide / show
only), `HELP_JIRA_SECTIONS`, footer, mouse: header click, card click (opens
the browser for now), wheel. `main()`: `--tab jira`, `--jira-from-cache`,
`--hyperlinks`; `cb jira`.

Acceptance: `./sb agents --tab jira` shows the user's tickets in the right
columns within 100 ms from cache and refreshes in the background; a missing
token shows the one-line hint and makes no call; `./sb jira` prints the
sections with clickable keys in iTerm2; hidden columns persist across
restarts; 401 / 429 / offline each degrade as §2.5 says; the Jobs and PRs
tabs are unchanged (`test_dash_prs.py`, `test_dash_nav.py` pass untouched).

Tests: the phase-1 lists in §4.5 (client ≥ 12 cases, board ≥ 25, dash ≥ 20),
all wired into `unit.test.ts`; `SB_AGENTS_JIRA_*` / `SB_AGENTS_ENV_FILE` set
at the top of `unit.test.ts`.

### Phase 2 - description in place + comments

Files: `sb-agents-jira.py` (`set_description`, `comments`, `add_comment`,
`render_wiki_lines` final, media warning detector), `sb-agents-dash.py`
(`e` / `E` / `←`, `D`, `v`, hint constants), `test_jira_board.py`,
`test_dash_jira.py` (or `test_dash_jira_edit.py`).

Build: §3.5 expand and edit including the conflict guard and the error
reopen; §5.7 comments pane. Card heights become variable: `_draw_jira` and
the hit list handle expanded cards; `jira_vscroll` clamps on line counts.

Acceptance: `e` shows the description under the card without moving other
columns; `D` round-trips a description through the fake with the exact
`{"fields": {"description": "<text>"}}` body and the rolled-back path on
400; `v` lists comments newest last and `a` posts one; an unchanged edit
makes no request.

Tests: render cases for headings / lists / code / links / rules; expand
toggles and `E`; editor save / no-change / error-reopen / conflict reload;
comments fetch + cache TTL + post.

### Phase 3 - status transitions, assignee, keep-visible rules

Files: `sb-agents-jira.py` (`transitions`, `dedupe_transitions`,
`transition`, `assign`, `assignable_users`, `ghost_visible`, ghost
bookkeeping in `merge_sync`, `hidden` handling, `assignees_recent`),
`sb-agents-dash.py` (`s` + click, `a` / `A`, `H`, status menu, picker with
`fetch` callback in `_fuzzy_pick`, bulk confirm paths, settings "Jira: ghost
TTL" and "Jira: done window"), tests.

Build: §3.7 and §3.8 in full; the three visibility rules and their
combination; `jira_ghosts_session`; the settings items.

Acceptance: `s` lists destinations once each (the PAYM duplicate case),
applies the transition, moves the card and keeps the cursor on it; a failed
transition rolls the card back; `a` finds a user by typing and the ticket
turns into a dim `↷ jane` ghost that survives a restart within the TTL and
disappears on `H`; bulk `s` / `a` with 3 selected tickets confirms once and
issues three requests.

Tests: dedupe on the real transition list fixture; optimistic + rollback;
intersection menu for multi-select; picker ordering and debounced fetch;
ghost matrix (session × TTL × H × restart) as a table-driven test; `A`.

### Phase 4 - ticket detail modal

Files: `sb-agents-jira.py` (`editmeta` cache, `editable_fields(editmeta)`
→ widget descriptors, `build_update_body(pending, editmeta)`),
`sb-agents-dash.py` (`_jira_modal`, widgets, `[`/`]` paging, Enter rebinding
from browser to modal, click on key / summary), tests
(`test_dash_jira_modal.py`).

Build: §3.6 in full.

Acceptance: Enter opens the modal on the cursor ticket; summary, priority,
labels, Flagged (multicheckboxes), Quality Check (multiselect), Red Alert?
(select) and Feature Flag (textfield) are editable; one Save sends one PUT
whose body matches the fake's expectation (`fields` + `update.labels`
add/remove); read-only fields say so; Esc with pending changes asks; status
and assignee open the phase-3 menus from inside the modal.

Tests: widget derivation from the captured PAYM editmeta fixture (schema →
widget per field, `operations == []` → read-only); body builder for each
widget type; modal key loop: stage, save, discard, paging; click map.

### Phase 5 - jobs and PRs bridge, dispatch

Files: `sb-agents-jira.py` (`jira_links_map`, `implement_prompt`),
`sb-agents-dash.py` (card badges, `n` / `Ctrl-N` / `L` / `P` / `J`,
`_launch_job(link_jira_key=)`, Jobs-tab `jira:` token, PRs-tab filter
through the map, `_recompute_pr_links` extension), `sb-agents-helper.py`
(`jiraLinks` prune on archive / delete), tests (`test_dash_jira_links.py`).

Build: §5.1, §5.2, §5.3; the modal's Links section.

Acceptance: a job named `[PAYM-17456] …` and a PR titled `… PAYM-17456 …`
both show on the card without any manual step; `L` links / unlinks through
the sidecar; `n` on a ticket opens the editor with the generated prompt and
the launched job carries `jiraLinks: ["PAYM-17456"]` and category
`PAYM-17456`; `P` opens the PRs; `J` lands on the Jobs tab with
`jira:PAYM-17456` in the filter; `jira:none` on the Jobs tab lists jobs with
no ticket.

Tests: map building from jobs / sidecar / PR cache fixtures with every
source and unlink; prompt text with and without `/implement-ticket`
installed; launch argv and sidecar write (the `_launch_job` seam the PR fix
tests use); token filter on the Jobs tab; PRs-tab filter by key.

### Phase 6 - prioritise, colour, filter presets, board ergonomics

Files: `sb-agents-jira.py` (sort modes, tones, token grammar completion,
collapsed columns in `build_board`), `sb-agents-dash.py` (`c` / `t` / `p` /
`+` / `-`, `jira-pins.json`, `F` picker, `x`, `O`, settings sub-screens
for columns editing / sort / stale days / card lines / hide-empty), tests.

Build: §5.4, §5.5, §5.6, the rest of the `/` tokens, pins.

Acceptance: pinned / current cards hoist within their column and persist;
`F` sets and remembers a preset; priority / age / stale colouring visible in
the TUI and as ANSI in `./sb jira`; `x` collapses a column and the board
re-flows; `S` edits a column's status list and the file round-trips.

Tests: pins file round trip and hoist order; every token; tone mapping;
collapse + hscroll interplay at 80 columns; settings sub-screens with a
temp prefs file (the `test_dash_settings.py` approach).

### Phase 7 - watching, notifications, sprint join, hygiene

Files: `sb-agents-jira.py` (`notifications_for`, agile sprint helpers),
`sb-agents-dash.py` (`w` / `W`, notification dispatch, sprint-join setting),
`sb-agents-helper.py` + `scripts/sb-agents` (`doctor` checks, `link` /
`unlink` / `jira-for` subcommands), `tests/sb-agents/test_cli_doctor_jira.py`,
`test_dash_jira.py` additions, `CLAUDE.md`.

Build: §5.8, §5.9, §5.11, §5.12.

Acceptance: a watched ticket shows with `👁` and its assignee, unwatch fades
it out as a ghost; a status change on a watched ticket between two syncs
produces exactly one notification (fake notifier records it) with the URL
as the click target; moving a ticket to In Progress with the setting on
adds it to the active sprint through the agile endpoint (fake records the
call) and a failure there leaves the transition in place; `agents-cli
doctor` reports and `--fix` prunes dead links and stale ghosts; `agents-cli
link <job> PAYM-1` writes `jiraLinks`.

Tests: notification diffing and throttling; sprint lookup order (own field →
sibling issue → board API) and failure isolation; doctor checks as in
`test_cli_doctor_prs.py`; CLI link / unlink / jira-for.

## 7. Assumptions and open questions

Decisions taken without being able to ask:

- **REST v2 over v3** for all issue traffic (§2.2) to avoid writing an ADF
  converter; confirmed live that v2 `search/jql`, `user/assignable/search`
  and the agile board endpoint answer 200 with the user's token. If Atlassian
  announces a v2 sunset, the client boundary is the switch point.
- **"Blocked" is derived from `Flagged = Impediment`** (plus any status
  literally named Blocked / On Hold); PAYM has no Blocked status. A flagged
  ticket leaves its status column for Blocked and carries its status as a
  badge. Toggle `blocked_by_flag: false` in the columns file to keep flagged
  tickets in their status column with a `⚑`.
- **"Stage/Staging" is one column** holding both `Staged` and `Staging`
  (both are live in PAYM today), plus the QA-flavoured statuses.
- **Done window = 14 days** by resolution date; `Done - Deployed` and
  `Closed` count as Done.
- **"Other" is a visible ninth column** rather than an invisible bucket,
  because 16 of the user's 72 tickets sit in Product Definition / In
  Refinement / Pending / Backlog today.
- **Enter opens the modal, `o` the browser** - the PRs tab's Enter opens
  the browser only because it has no detail view. Phase 1 binds Enter to
  the browser until the modal exists (phase 4), then rebinds.
- **The Jira tab has its own keymap** (`_handle_jira_key`), so `a` / `s` /
  `x` / `w` / `d` mean Jira things there; capitals for the two destructive-ish
  keys (`D` edit, `H` hide).
- **Status and assignee apply immediately**; the modal stages everything
  else for one PUT. Mixing both in one "save" would need transition-screen
  handling.
- **Keep-visible = (session OR TTL) AND NOT hidden**, TTL 10 minutes,
  persisted in the cache; pinned / current / watched never ghost.
- **Field ids** (`customfield_10100` Flagged, `customfield_10105` Sprint,
  `customfield_12021` Feature Flag) are the Cloudbeds site's, confirmed on
  PAYM-17456; they are overridable in the columns file.
- **Description is fetched with the list** (one search, no per-ticket GET on
  expand); editmeta and comments are lazy.
- **No Jira write without a keypress**; the only automatic writes are the
  optional sprint join (§5.9, confirmed per session) and nothing else.
- **Multi-select semantics**: status / assign / open / copy / pin / link /
  dispatch act on the selection; expand / edit / modal / comments act on the
  cursor and say so.
- **Transition screens with required fields are not handled in the TUI**;
  the dash flashes the missing field and `o` finishes in the browser.
- **Sprint-join default on** because it is the written Cloudbeds convention;
  it asks the first time per session.
- **No new dependencies**: `urllib`, `json`, `threading`, `curses` only, as
  the dash today.

Open questions for whoever reviews phase 1:

1. Should the `Other` column be hidden by default for users whose boards are
   small, or should `jira_hide_empty_columns` be enough? (Plan: visible,
   auto-hidden when empty.)
2. Is a 2-line card the right default, or should wide terminals (≥ 200
   cells) default to 1 line? (Plan: 2, pref to change.)
3. Should `n` prefer `/implement-ticket` or `/cb:tandem` when both are
   installed? (Plan: `/implement-ticket`, then a plain prompt; `tandem`
   assigns and transitions on its own, which the dash user may not want.)
4. Transition screens: worth a generic required-fields prompt in a later
   phase (`Resolution` is the common one on Done / Closed)?
5. Should the incremental sync also run while the Jobs tab is active at the
   120 s cadence, for fresher card badges on the Jobs tab's future
   `Ticket` column? (Plan: 600 s off-tab.)
6. Cache the whole wiki description for every ticket - fine at 72 tickets;
   if someone has 500, cap descriptions at 8 KB each and fetch the rest on
   expand.

## Status — 2026-10-08 — step 1: plan the Jira tab

Wrote this document from a read of `CLAUDE.md`, the three sibling todo docs,
the tab / keymap / prefs / picker / editor / render / mouse / auto-refresh
code paths in `scripts/sb-agents-dash.py`, the `.env` reader, sidecar and
`JIRA_KEY_RE` bridge in `scripts/sb-agents-helper.py`,
`.claude/skills/my-jira-tickets/my-jira-tickets.sh`, and the vitest wiring
in `tests/sb-agents/unit.test.ts` + `test_dash_prs.py`.

Verified against Jira with read-only GETs using the `.env` credentials (no
ticket was modified; probe files were deleted): the statuses actually on the
user's board (72 tickets; no `Blocked` status exists in PAYM, `Flagged =
Impediment` is the blocked marker; `Staged` and `Staging` both exist;
`Done - Deployed` and `Closed` are done-category), the `editmeta` shape and
field ids (`customfield_10100` multicheckboxes Flagged, `customfield_10105`
Sprint, `customfield_12021` Feature Flag, `Quality Check` multiselect,
`Red Alert?` select), the duplicate-destination transition list (`In Review`
id 91 and `In Review (2)` id 201), that v3 returns ADF and v2 returns wiki
markup strings for `description`, that `/rest/api/{2,3}/search/jql` pages
with `nextPageToken` / `isLast` (no `total`), and that
`user/assignable/search` and `/rest/agile/1.0/board` answer 200.

Decisions the next step must keep: REST v2 (wiki markup) throughout, a new
curses-free `scripts/sb-agents-jira.py` module imported like the helper, a
tab-scoped keymap, Blocked derived from Flagged, the 14-day Done window, the
(session OR TTL) AND NOT hidden visibility rule, and the seven phases in §6 -
phase 1 is the data layer + read-only board + `./sb jira`, each later phase is
one PR verifiable with `npx vitest run --project sb-agents`.

Nothing was committed. Next: step 2 turns §6 into a `./sb chain` prompt file
(one step per phase, each step pointed at this document).

## Status — 2026-10-08 — step 2: display the plan and generate the implementation chain

Wrote the implementation chain
`docs/prompts/agents-jira-tab-impl-2026-10-08-prompt.md` (H1 "Agents Jira Tab
Implementation", `category: C`, `backend: devin`, no `model` / `effort` /
`permissions` / `cwd`): **8 steps** - one per phase of §6, headed with the
phase name, plus a final "Verify and summarise" step. Every step body opens
with the chain-step preamble copied verbatim from
`docs/prompts/chain-step-preamble.md` (all 8 blocks byte-identical to the
source), then a self-contained brief for a fresh `devin -p` session: read this
doc first, implement exactly phase N, the phase's file list, acceptance
bullets and tests, the verification commands (`python3 -m py_compile` of the
three scripts, the phase's python suites, `npx vitest run --project
sb-agents`), the git rules (branch `feat/NOTICKET-agents-jira-tab`, stage only
own files, `feat(agents): …` under 100 chars, no AI trailers, no
`--no-verify`, no push / PR / Jira / Slack, `.env` read-only, GETs only
against real Jira, writes only against `tests/sb-agents/fake_jira.py`), and
the requirement to append a dated status section here.

Verified: `./sb chain docs/prompts/agents-jira-tab-impl-2026-10-08-prompt.md
--dry-run` exits 0, lists all 8 steps with `backend: devin` and no warnings;
`grep -c 'BEGIN CHAIN-STEP-PREAMBLE'` = 8; 7 `-----[NEXT_PROMPT]-----`
delimiters.

Nothing was committed. Next: step 3 launches the implementation chain with
`./sb chain docs/prompts/agents-jira-tab-impl-2026-10-08-prompt.md --stop-on-fail`.

## Status — 2026-10-08 — step 3: launch the implementation chain

Re-validated `./sb chain docs/prompts/agents-jira-tab-impl-2026-10-08-prompt.md
--dry-run`: exit 0, all 8 steps `backend: devin`, no warnings - the chain file
needed no changes.

Launched the implementation chain detached from this session
(`subprocess.Popen(..., start_new_session=True)`, stdin closed, stdout/stderr
appended to the launch log) so it outlives this step:

- Command: `./sb chain docs/prompts/agents-jira-tab-impl-2026-10-08-prompt.md
  --stop-on-fail --fresh`
- Launch time: 2026-10-08 19:16:34 EDT (2026-10-08T23:16:34Z)
- Launcher pid: 49292 (`bash scripts/claude-chain …`, own session group)
- Launch log: `tmp/chain-runs/agents-jira-tab-impl-launch.log`
- Within ~10 s the log showed `Chain: Agents Jira Tab Implementation (8
  steps)`, `[1/8] Phase 1 - data layer + read-only kanban tab + ./sb jira`,
  `launching...`, `session: changeable-gateway` (the step-1 Devin session) and
  `status: running`. Step-1 session log:
  `tmp/chain-runs/logs/agents-jira-tab-impl-2026-10-08-prompt-3313e31a-step1-20261008-191635.log`.

The chain runs for hours and was deliberately not awaited here. To follow it:

- `./sb agents` - the eight steps appear under the chain name "Agents Jira
  Tab Implementation" (job names `[C] Agents Jira Tab Implementation [N/8] …`).
- `tail -f tmp/chain-runs/agents-jira-tab-impl-launch.log` - per-step
  launch / session / status lines and the final chain summary.
- Chain state file (written once step 1 finishes):
  `tmp/chain-runs/agents-jira-tab-impl-2026-10-08-prompt-3313e31a.state`.

With `--stop-on-fail` the chain halts at the first step that does not end
with a `result:` line or reports failure; each phase appends its own dated
status section here as it completes. Nothing was committed by this step.

## Status — 2026-10-08 — step 1: Phase 1 - data layer + read-only kanban tab + ./sb jira

Built on branch `feat/NOTICKET-agents-jira-tab` (from `feat/add-devin` HEAD
`1691403`). Commits `42e8d72` … `936fe90` plus the closing docs commit; the
workspace has an auto-committer that committed each file as it landed, so the
history is many small `feat:` / `test:` / `refactor:` commits rather than one
`feat(agents):` commit - every line is under 100 chars and carries no AI
trailer; history was not rewritten.

What was built:

- `scripts/sb-agents-jira.py` (~950 lines, curses-free, imported by the dash
  via importlib like the helper; it does NOT import the helper - credentials
  come through `jira_credentials(env_value)` with `_helper.env_value` passed
  in). `JiraClient` (`request` / `get` / `put` / `post` / `myself` / `search`
  paging over `nextPageToken` + `isLast` / `issue`; statuses returned, never
  raised; `JiraError(kind="net"|"timeout")` for transport; 429 `Retry-After`
  and `X-RateLimit-Remaining: 0` + `X-RateLimit-Reset` → `client.retry_at`;
  paging stops once `retry_at` is set and flags `search_incomplete`),
  `error_kind`, `normalize_issue`, `DEFAULT_COLUMNS` / `default_columns` /
  `default_columns_config` / `load_columns_config` (required ids back-filled),
  `column_for` (Flagged → blocked, done-category → done, else other),
  `filter_matches` (free text + `-word`, substring), `build_board` →
  `{"columns": [{id,title,cards}], "counts": {col_id: n}, "total": n}` with
  cards = issue + `col` / `tier` / `ghost` / `status_badge`, `card_lines`
  (2-line and 1-line cards, badges dropped from the right, key never),
  `format_board_plain` (OSC 8 `\x1b]8;;url\x1b\\KEY\x1b]8;;\x1b\\`),
  `fresh_cache` / `load_jira_cache` / `save_jira_cache` (atomic) /
  `load_jira_pins`, `base_jql`, `incremental_jql`, `plan_sync`,
  `record_sync_error` (net back-off 120→240→480→900), `merge_sync` (ghost
  detection: full-sync vanish of a mine/watched key, incremental reassign),
  `perform_sync` (runs HTTP; returns a result dict), `apply_sync_result`
  (merge or record error + save; returns the flash text), `error_status_text`,
  `JiraState(cache, columns, hidden, collapsed, pins, client)`. Env overrides:
  `SB_AGENTS_JIRA_CACHE`, `_COLUMNS`, `_BASE_URL`, `_REFRESH_SECS`,
  `_OFFTAB_REFRESH_SECS` (new, 600), `_FULL_SYNC_SECS`, `_DONE_DAYS`,
  `_GHOST_TTL_MINS`.
- `scripts/sb-agents-helper.py`: `read_env_file` / `workspace_env_path` /
  `env_value` moved here; the dash aliases them (`_env_value`).
- `scripts/sb-agents-dash.py`: `TAB_JIRA`, `TABS` of three, `3` / `[` / `]`,
  `1:Jobs  2:PRs  3:Jira` strip, `_tab_state` fifth slot `(jira_col,
  jira_row)` (legacy 4-tuples accepted), `_init_jira`, `_start_jira_sync(kind,
  announce, force)` / `_poll_jira_sync` / `_jira_sync_in_flight` on the idle
  tick, `_maybe_auto_refresh` Jira branch, `_draw_jira` (horizontal scroll via
  `_jira_layout`, `‹` / `›` markers, per-column `jira_vscroll` via
  `_jira_card_vscroll`, `jira_hits` for the mouse), `_jira_title_counts` /
  `_jira_title_opts`, `_handle_jira_key`, `_jira_move_row` / `_jira_move_col`
  (nearest screen y), `_jira_cursor_card` / `_jira_cursor_key` /
  `_jira_select_key` / `_jira_clamp`, `_jira_targets`, `_jira_toggle_select`,
  `_action_jira_open`, `_action_jira_copy`, `_jira_mouse`,
  `_settings_jira_columns` (S → "Jira columns", pref `jira_hidden_columns`),
  `HELP_JIRA_SECTIONS`, `JIRA_FOOTER`, `--jira-from-cache`, `--hyperlinks`,
  the `--render --tab jira` branch in `main()`.
- `cb`: `jira)` case, help row, no-setup-check entry. `CLAUDE.md`: file-map
  row, command-table row, runtime-state sentence.

Tests: `tests/sb-agents/fake_jira.py` (opener + `serve()` http.server mode,
`fail_next`, `rate_limit`, `set_headers`, `incremental_keys`),
`fixtures/jira-issue-v2.json` (one live GET of PAYM-17456, scrubbed; Flagged /
Sprint / Feature Flag were null on the real ticket and were added by hand),
`test_jira_client.py` 31, `test_jira_board.py` 65, `test_dash_jira.py` 44, all
wired into `unit.test.ts` with `SB_AGENTS_JIRA_CACHE` / `_COLUMNS` /
`SB_AGENTS_ENV_FILE` set to temp paths. `npx vitest run --project sb-agents`:
181 passed (the pre-chain baseline was 178 on this branch, not the 174 the
plan quotes; +3 new `it`s). `./sb jira --hyperlinks never` with no cache prints
`No Jira cache yet - open ./sb agents and press 3` to stderr, exit 0.

Assumptions / deviations from the plan:

- **Incremental JQL uses a relative window** `updated >= -Nm` (N = minutes
  since `synced_at` + 2) instead of an absolute `"yyyy-MM-dd HH:mm"` stamp:
  Jira evaluates absolute stamps in the user's profile timezone, which would
  have skipped recent updates for anyone not on UTC.
- A v2 `assignee` carries no `emailAddress`; `normalize_issue` stores
  `{accountId, displayName}` only.
- Off-tab auto-sync (600 s) runs only once the Jira tab has been shown in this
  process or a cache with `synced_at` exists, so a user who never opens the tab
  pays nothing.
- A forced sync happens only through `r` / `R` (they clear the recorded error
  first); the empty-cache "full" sync is decided by `plan_sync`, so an auth /
  rate block is never bypassed by the idle tick.
- `r` / `R` with no credentials flash the hint and make no call.
- `search_incomplete` (paging stopped by a 429 mid-way) is reported as a rate
  error rather than merged as a partial full sync (which would have ghosted
  every missing ticket).
- Ghosts (phase 1 = detection only) stay in `cache["issues"]` and render dim
  with `↷ <name>` in the column of their last status; they are dropped on the
  next full sync that does not see them as mine. TTL / `H` are phase 3.
- `test_dash_prs.py::TabSwitchTests.test_keys_switch_and_wrap` was updated for
  the three-tab cycle (the only change in that file).
- `JIRA_FOOTER` is ~110 cells and is clipped to the width like the other
  footers (at 80 columns `r=sync` is off-screen).
- The `cb` help string and the CLAUDE.md row avoid a bare `|` inside the table.

For phase 2 (expand / edit description, comments):

- Card height is the constant `JIRA_CARD_LINES` (2) in `_draw_jira`,
  `_jira_card_vscroll` (cards per screen = `avail // JIRA_CARD_LINES`), the
  `jira_hits` rectangles and the PgUp/PgDn page size; expanding needs a
  per-card height function in all four places. `jira_expanded` (set of keys)
  already exists on the Dashboard and is restored in `_init_jira`.
- Cursor = `jira_col` (index into `jira_board["columns"]`) + `jira_row[col_id]`;
  use `_jira_cursor_card()` / `_jira_cursor_key()` / `_jira_select_key(key)`.
  Rebuild via `_rebuild_rows()` (sets `self.rows = []` and
  `self.jira_board = self._jira_build_board()`).
- Writes should go through `JiraClient.put` / `post` (exist, untested against
  the fake yet) and follow with `client.issue(key, jira_fields(...))` +
  `normalize_issue` merged into `self.jira.cache["issues"]` then
  `save_jira_cache`.
- `render_wiki_lines` does not exist yet (phase 2); `card_lines` draws no
  description text.
- `JiraState.collapsed` is loaded from `jira_collapsed_columns` but unused.

## Status — 2026-10-08 — step 2: Phase 2 - description in place + comments

Built on branch `feat/NOTICKET-agents-jira-tab` on top of the Phase 1 commits
(`d10a3e3`). As in Phase 1 the workspace auto-committer landed each file as it
changed, so the work is nine small commits rather than one `feat(agents):`
commit: `19c3291`, `5a7e7b6`, `3959770`, `cf2b75d`, `b3ae408`, `e56cd61`,
`feeb941`, `c86da76`, `c095857` (every line under 100 chars, no AI trailers,
history not rewritten). Nothing was pushed; no PR; no real Jira write - every
PUT / POST in the tests hit `tests/sb-agents/fake_jira.py`.

What was built:

- `scripts/sb-agents-jira.py`: constants `JIRA_EXPAND_LINES` 12,
  `JIRA_COMMENTS_MAX` 25, `JIRA_COMMENTS_TTL_SECS` 300,
  `JIRA_DESC_CONFLICT_SECS` 600; `JiraClient.set_description(key, text)`
  (`PUT /rest/api/2/issue/{key}` with exactly `{"fields": {"description":
  text}}`), `comments(key)` (`GET …/comment?orderBy=-created&maxResults=25`,
  normalised, returned newest LAST), `add_comment(key, text)` (`POST …/comment`
  `{"body": text}`; returns the normalised comment on 200/201, the raw error
  payload otherwise); pure helpers `normalize_comment`, `write_error_message`
  (first `errorMessages[]`, else first `errors.<field>`, else `HTTP n`),
  `has_rich_blocks` (`!media!` or `{adf|panel|expand`), `comments_fresh`,
  `line_text`, and `render_wiki_lines(text, width)` → list of visual lines,
  each a list of `(text, style)` segments with style in `""` / `bold` / `dim` /
  `underline`: `h1.`-`h6.` bold without the prefix, `*bold*` (word-boundary
  only), `{{mono}}` dim, `{code}` / `{noformat}` blocks (incl. `{code:lang}`
  and the one-line `{code}x{code}` form; unterminated runs to the end) as dim
  2-cell-indented rows with no inline parsing, `[text|url]` and `[http…]`
  underlined, `{color}` tags dropped, `* ` / `# ` / `- ` list markers kept,
  `----` → dim `─` rule, blank lines collapsed to one and trimmed at both ends,
  word-wrap at the last space within the width (continuation rows drop leading
  spaces), empty → one dim `(no description)`.
- `scripts/sb-agents-dash.py`: `JIRA_DESC_EDITOR_HINT`,
  `JIRA_COMMENT_EDITOR_HINT`, footer now `… e=desc  D=edit  v=comments …
  S=settings …`; `_edit_text` gained `cancel_title=` (default unchanged).
  Variable-height cards: `_jira_expanded_lines` (memoised per `(key, width,
  updated)` in `_jira_render_memo`, cleared on each board rebuild),
  `_jira_card_height`, `_jira_card_vscroll(col_id, cards, is_cursor, avail,
  col_w)` advancing the first visible card until the cursor card's lines fit,
  `_jira_draw_segments`, `_draw_jira` drawing up to 12 rendered lines indented
  3 (dim; reversed on the cursor card) plus `… (Enter for the full ticket)`
  when truncated, and a `desc` hit rectangle (click toggles the expand) ahead
  of the `card` hit. Keys: `e` toggle (cursor card), `E` all-visible toggle,
  `←` collapses an expanded cursor card before moving columns, `D`
  `_action_jira_edit_description`, `v` `_action_jira_comments`.
  `_jira_write_ready` refuses writes with no card / no client / an `auth`
  error / a ghost; `_jira_multi_note` flashes `Acting on <KEY> (cursor); N
  selected ignored`. `D`: conflict guard (cache `updated` older than 10 min →
  `GET /issue/{key}` first, `Description changed on Jira - reloaded` when it
  differs), rich-blocks `_confirm` once per key per session gated by pref
  `jira_warn_rich_desc` (S → "Jira: warn before editing rich descriptions"
  toggles it), editor loop: unchanged → `No changes` and no request; 200/204
  → local description + `updated` replaced, cache saved, board rebuilt with the
  cursor kept, `Saved description for <KEY>`, then one follow-up GET merged;
  any other status / transport error → `jira: <message>` flashed and the
  editor reopens with the text intact (nothing local changes before the 204,
  so the 400 path is a no-op rollback). `v`: `_jira_comments(key)` pane in the
  `_view_thread` loop shape (`←`/`h`/`q`/Esc back, `j`/`k`/PgUp/PgDn/`g`/`G`,
  newest last and pinned to the end on open, `r` re-fetch, `o` browser, `a`
  add via the prompt editor → POST, appended to the cached list without a
  re-fetch, `Comment added to <KEY>`); comments cached per key under
  `cache["comments"][key] = {"fetched_at", "items"}` and re-fetched when older
  than 5 min. Help "Ticket" section gained `e / E`, `← on an expanded card`,
  `D`, `v`; settings menu gained the warning toggle after "Jira columns".
- Tests: `fake_jira.py` gained `raw_comment`, `FakeJira(comments=)`, and
  routes for `PUT /issue/{key}` (204 only for the exact description body, 400
  otherwise), `GET /issue/{key}/comment` (honours `orderBy=-created` and
  `maxResults`), `POST /issue/{key}/comment` (201 + the stored comment).
  `test_jira_client.py` 31 → 37, `test_jira_board.py` 65 → 86 (render /
  rich-blocks / error-message / comment helpers), `test_dash_jira.py` stays
  44 (`make_dash` takes `issues=` / `comments=`), new
  `tests/sb-agents/test_dash_jira_edit.py` 33 (expand / `E` / `←` / cap /
  vscroll / click; editor save, no-change, Esc, error-reopen, conflict reload,
  ghost / no-client / auth refusals, multi-select note; rich warning once per
  key and pref-off; comments load / TTL / `r` / post / post-error / ghost
  read-only / load error; settings toggle and menu reach; help rows) wired
  into `unit.test.ts` as "Jira tab edit/comments unit tests pass".
  `npx vitest run --project sb-agents`: 182 passed (181 after Phase 1).
  `./sb jira --hyperlinks never` exits 0.

Assumptions / deviations:

- The `_edit_text` contract strips the returned text, so a description whose
  first or last line is indented loses that indentation on save; "unchanged"
  is judged against `text0.strip()`. A blank submit (`allow_empty` False) is a
  cancel, so a description cannot be emptied from the TUI.
- A successful description PUT accepts 200 as well as 204.
- The closing `{code}` / `{noformat}` tag is matched anywhere in a line; text
  after it renders as a normal line. Blank lines inside a code block are
  dropped.
- `render_wiki_lines` wraps with its own `_wrap_chars` (never one cell past the
  width, leading spaces dropped on continuation rows) rather than the dash's
  `wrap_segments`.
- PgUp / PgDn still page by `avail // JIRA_CARD_LINES` cards (an approximation
  once cards are expanded); `jira_vscroll` stays a first-visible-card index,
  clamped so the cursor card's line count fits.
- The follow-up GET after a save is synchronous (one 20 s-timeout request on
  the UI thread), not a background sync.
- Ghosts can view comments (`v`) but `a` and `D` are refused.
- The comments pane shows a `(no comments)` line and keeps stale cached items
  when a re-fetch fails (the error is flashed).
- No live smoke against the real site was run in this unattended step (GETs
  only would have been allowed; none were needed - the payload shapes came
  from the plan doc).

For phase 3 (transitions, assignee, keep-visible rules):

- Write refusal + multi-select note live in `_jira_write_ready(card)` /
  `_jira_multi_note(key)`; reuse them for `s` / `a` / `A` / `H`.
- `_jira_merge_issue(key)` does the post-write `GET /issue/{key}` + normalise
  + cache save and returns the issue (None on any failure);
  `_jira_reselect(key)` rebuilds the board and re-places the cursor.
- `_jira.write_error_message(status, data)` is the flash text for 400 / 404 /
  409 bodies; `JiraClient.put` / `post` return `(status, payload, headers)`.
- `_edit_text(..., cancel_title=…)` exists for any further editors;
  `_confirm(title, items)` is the dialog used for the rich-blocks warning.
- `_jira_card_for(key)` finds a card by key across visible columns.
- `jira_expanded` membership survives a rebuild, so a card re-expands itself
  after any cache merge; keep that when moving cards between columns.
- Ghosts (`card["ghost"]`) are still detection-only; TTL / `H` / `hidden` are
  phase 3 as planned.

## Status — 2026-10-08 — step 3: Phase 3 - status transitions, assignee, keep-visible rules

Built on branch `feat/NOTICKET-agents-jira-tab` on top of the Phase 2 commits
(`d2a44b1`). The workspace auto-committer again landed each file as it changed,
so the work is 14 small commits rather than one `feat(agents):` commit:
`0ccd4b0` (fixture), `068afac`, `dd727ee`, `db4a33b`, `677ecdd`, `5877000`,
`8ceb3dd`, `5edc424`, `19efd8f`, `100ff80`, `8ad8c9c`, `08bd264`, `09b2b69`,
`30ae79c` (every line under 100 chars, no AI trailers, history not rewritten),
plus the closing docs commit. Nothing pushed; no PR. The only real-site call
was one `GET /rest/api/2/issue/PAYM-17456/transitions` to capture the fixture;
every POST / PUT in the tests hit `tests/sb-agents/fake_jira.py`.

What was built:

- `tests/sb-agents/fixtures/jira-transitions-paym.json`: the live PAYM-17456
  transition list (`self` / `iconUrl` URLs stripped, otherwise verbatim): nine
  transitions; `In Review` twice (`201 "In Review (2)"` listed *before*
  `91 "In Review"`), and `In Progress` reachable only through
  `191 "In Progress (2)"` - the "label differs from destination" case.
- `scripts/sb-agents-jira.py`: `JiraClient.transitions(key)`,
  `transition(key, id)` (`POST …/transitions` `{"transition": {"id": "…"}}`),
  `assign(key, account_id)` (`PUT …/assignee` `{"accountId": id|null}`),
  `assignable_users(key, query, max_results=20)` (`GET
  /rest/api/2/user/assignable/search?issueKey&query&maxResults`); pure
  `dedupe_transitions(raw, config)` → one `{id, name, to, category, via}` per
  destination, keeping `name == to.name` else the lowest numeric id, ordered by
  the position of the destination in the flattened column status lists (so
  `Done` precedes `Closed`), unmatched statuses last alphabetically;
  `common_destinations(per_key)` (intersection in the first key's order),
  `needs_fields_message(data)` (`Needs fields (resolution): o to finish in the
  browser` from a 400 `errors` dict - field ids, not display names, since
  editmeta is phase 4), `ghost_visible(key, ghosts, session, ttl_mins, now)`,
  `is_hidden(issue, hidden)`, `prune_hidden(cache)` (drops `hidden` entries
  whose stamp no longer equals the issue's `updated`, or whose key is gone),
  `push_recent_assignee(cache, user, cap=20)` (newest first, dedup by
  accountId), `first_name`. `build_board(..., hidden_keys=None,
  ghost_session=(), ghost_ttl_mins=None)` skips hidden issues and, **only when
  `ghost_ttl_mins` is not None**, ghosts that are neither in the session set
  nor inside the TTL (`None` keeps the old "every ghost visible" behaviour for
  callers that do not enforce the rules). `merge_sync(..., protected=(),
  session=(), ttl_mins=None, done_days=None)`: `never_ghost = watched ∪
  protected` is the data-driven "pinned / current / watched never ghost" rule
  (the dash passes `pinned ∪ current` from `jira-pins.json`); a full sync also
  keeps an old issue that is a visible ghost (session or TTL) so the
  15-minute full sync does not erase a hand-off the user is still looking at;
  `cache["jql"]` honours `done_days`; `prune_hidden` runs after every merge.
  `apply_sync_result` passes all of it through.
- `scripts/sb-agents-dash.py`: `jira_ghost_ttl` / `jira_done_days` read from
  prefs in `_init_jira` (class defaults for tests), `_jira_protected_keys()`,
  the board / sync / render paths pass `hidden_keys`, `ghost_session`,
  `ghost_ttl_mins`, `protected`, `done_days`; `_poll_jira_sync` keeps
  `jira_ghosts_session ⊆ cache["ghosts"]`; `_jira_merge_issue` prunes
  `hidden` after the GET. Keys: `s` `_action_jira_status` → one transitions
  GET per target (`_jira_write_targets` refuses ghosts / no client / auth
  error up front), `_jira_status_menu(keys, per_key, dests)` full-screen list
  (`Move PAYM-2 (In Progress) →` / `Move 3 tickets →`; rows ` 1  → In Review`
  with dim ` (via "In Review (2)")` when the label differs; ↑/↓/j/k move,
  `1`-`9` move the cursor, Enter applies, click applies, Esc/q cancel), one
  `_confirm` for several targets, then `_jira_apply_transition` per key:
  optimistic `status` / `status_category` / `updated` + `_jira_reselect`
  (cursor follows the card into its new column), `POST`, 200/204 → save +
  follow-up `GET /issue/{key}` merged, else restore the deep-copied issue and
  flash `needs_fields_message` or `jira: <write_error_message>`; multi flash
  `Moved N → In Review; failed KEY (msg)`. Click on the `[Status]` prefix of a
  blocked / other card (`status` hit rectangle) opens the menu. `a`
  `_action_jira_assign()` → `_jira_pick_assignee` through `_fuzzy_pick` with
  rows `✓ ● Me (<name>)`, `○ Unassigned`, up to 10 `assignees_recent`, then
  live results; `A` = `_action_jira_assign(to_me=True)` (no picker; on a mixed
  selection acts only on the tickets not already mine and confirms when more
  than one; all mine → `<KEY> is already yours` / `All N already yours`, no
  request); `_jira_apply_assign` optimistic assignee + `updated`, ghost
  pre-registered (`reason reassigned`, `to` = name or `unassigned`, `at` now)
  and added to the session set unless the key is watched / pinned / current,
  assigning to me clears the ghost; `PUT`; success pushes the person to
  `assignees_recent` (not me / unassigned) and merges the GET; failure
  restores issue, ghost entry and session membership; flashes `PAYM-2 → Jane
  Doe` / `→ Unassigned` / `→ me`; multi: picker once, `_confirm` lists the
  keys, `Assigned N → Jane Doe; failed …`. `H` `_action_jira_hide`: acts on
  ghosts and Done-column cards only (`H hides ghosts and Done tickets only`
  otherwise), writes `hidden[key] = updated`, drops the ghost + session entry,
  deselects, rebuilds (the cursor settles on the neighbour), flashes `Hidden
  KEY until it changes`. `_fuzzy_pick(..., fetch=None, ident=None,
  footer=None)` + `PICK_FETCH_DEBOUNCE_SECS = 0.3`: `label` may return
  `(text, attr)` segments (email drawn dim), `fetch(query)` runs on a daemon
  thread 300 ms after the last keystroke for a non-empty query, one in flight,
  newest query wins when the current one lands, results appended after the
  fuzzy matches and deduped by `ident`; the live thread is exposed as
  `_pick_fetch_thread` for tests; the match count is `len(entries)`. Footer
  gained `s=status  a=assign  A=me  H=hide`; help gained a "Change" section
  (s, a, A, H, the three keep-visible rules one line each). Settings: "Jira:
  ghost TTL" (`jira_ghost_ttl_mins`, via `_input_prompt`, whole number ≥ 0)
  and "Jira: done window" (`jira_done_days`; a changed value starts a forced
  full sync with the new window).
- Tests: `fake_jira.py` gained `FakeJira(transitions=, users=)` (default
  transitions = the fixture, per-key dict accepted; default users Me / Jane /
  Bob with emails) and routes for `GET`/`POST …/transitions` (POST validates
  the id against the issue's list, applies `to`, 204; else 400 `Transition id
  is not valid`), `PUT …/assignee` (exact `{"accountId"}` body; unknown →
  400 `assignee: User does not exist`), `GET user/assignable/search`
  (substring over name / email, `maxResults`). New
  `tests/sb-agents/test_jira_change.py` 25 (dedupe on the fixture, ordering,
  lowest-id fallback, `common_destinations`, `needs_fields_message`,
  `ghost_visible` table, hidden / prune, recent assignees, `build_board`
  keep-visible, `merge_sync` session / TTL / protected / prune / done_days,
  client bodies) and `tests/sb-agents/test_dash_jira_change.py` 29 (menu rows
  + apply + cursor follow + follow-up GET, digit pick, Esc, needs-fields and
  transport rollback, ghost refusal, bulk after one confirm, empty
  intersection, one-of-three failing, badge click; live search debounced to
  one request, row order / `✓`, unassign, failure restore, `A` single + bulk,
  bulk picker, pinned never ghosts; one fetch in flight / newest wins; `H` on
  ghost / Done / plain and hidden cleared by an incremental sync with a new
  `updated`; the ghost matrix session × TTL × H × restart as a table; full
  sync keeps a session ghost and drops an expired one; settings round trip
  through the temp prefs file and the menu; help). Both wired into
  `unit.test.ts`. `test_jira_client.py` 37, `test_jira_board.py` 86,
  `test_dash_jira.py` 44, `test_dash_jira_edit.py` 33 unchanged in count.
  `npx vitest run --project sb-agents`: **184 passed** (182 after Phase 2).
  `./sb jira --hyperlinks never` exits 0.

Assumptions / deviations:

- "Optimistic" means the local cache is changed and the board rebuilt before
  the request is sent; the request itself is synchronous on the UI thread
  (same as the phase-2 description save), so there is no interim redraw - the
  observable guarantee is the rollback, which the tests assert.
- `dedupe_transitions` ranks by position in the flattened column status lists
  rather than by column index, so the plan's "In Review, Deploying, Done,
  Closed" order holds (`Done` before `Closed` inside the Done column).
- `needs_fields_message` names the field ids Jira returns (`resolution`), not
  display names; the modal (phase 4) has editmeta and can map them.
- `A` on a mixed selection skips the tickets already assigned to me and
  confirms only the rest.
- Live user search runs only for a non-empty query (no request on opening the
  picker); the debounce test patches `PICK_FETCH_DEBOUNCE_SECS` to 0.1.
- Two phase-2 tests that built ghosts with no `at` now add the key to
  `jira_ghosts_session` (the TTL rule would otherwise hide them);
  `test_draw_at_widths` expects `r=sync` in the footer from 200 columns (the
  footer is now 186 cells and clips below that).
- Bulk `s` / `a` leave the selection in place afterwards.
- No live smoke against the real site beyond the single transitions GET.

For phase 4 (ticket detail modal):

- Call the status menu as the board does: `per_key = {key:
  _jira.dedupe_transitions(client.transitions(key)[1], self.jira.columns)}`,
  `dests = _jira.common_destinations(per_key)`, `dest =
  self._jira_status_menu([key], per_key, dests)`, then
  `self._jira_apply_transition(key, entry, focus_key)` (returns None on
  success, else the flash text); or simply call `_action_jira_status()` after
  `_jira_select_key(key)` - it handles refusals, the menu, the confirm and the
  flashes. Likewise `_action_jira_assign()` / `_action_jira_assign(to_me=True)`,
  or `user = self._jira_pick_assignee([key])` +
  `self._jira_apply_assign(key, user, focus_key)` for a custom flow.
- Both apply helpers end with `_jira_merge_issue(key)` + `_jira_reselect`, so
  the modal must re-read `self.jira.cache["issues"][key]` after calling them
  (the dict object is replaced, not mutated).
- `_fuzzy_pick(fetch=, ident=, footer=)` and segment labels are generic - the
  modal's assignee row can reuse `_jira_pick_assignee`.
- `_jira_write_ready(card)` / `_jira_write_targets()` are the refusal gates;
  ghosts (`card["ghost"]`) stay read-only except `o` / `y` / `Y` / `H`.
- `needs_fields_message` is where a required-fields transition screen would
  hook in (open question §7.4).

## Status — 2026-10-08 — step 4: Phase 4 - ticket detail modal

Built on branch `feat/NOTICKET-agents-jira-tab` on top of the Phase 3 commits
(`84d29d7`). The workspace auto-committer again landed each file as it changed,
so the work is 11 small commits rather than one `feat(agents):` commit:
`706c2e3` (fixture), `d0ffb8f`, `9166361`, `a69b44c`, `7996a94`, `9d1bd13`,
`fb71f08`, `988c6a1`, `bd487bc`, `5d6d5bf`, `9b569e4` (every line under 100
chars, no AI trailers, history not rewritten), plus the closing docs commit.
Nothing pushed; no PR. The only real-site call was one
`GET /rest/api/2/issue/PAYM-17456/editmeta` to capture the fixture; every PUT
in the tests hit `tests/sb-agents/fake_jira.py`.

What was built:

- `tests/sb-agents/fixtures/jira-editmeta-paym.json`: the live PAYM-17456
  editmeta, scrubbed (`self` / `iconUrl` / `autoCompleteUrl` / `avatarUrls`
  dropped) and trimmed to 20 of the 55 fields with long `allowedValues` lists
  cut (Quality Check 28 → 6, Responsibility 41 → 8, Components 24 → 2):
  issuetype (`operations: []`), parent, summary, description, assignee,
  priority (6 values), labels, Flagged (`multicheckboxes`, Impediment id
  10000), Quality Check (`multiselect`), Red Alert? (`select`, Yes 13450 / No
  13451), Responsibility (`select`, 8 values, required), Feature Flag
  (`textfield`), Story Points (`number`), Epic/Theme (custom `labels`),
  Release Schedule (`date`), Escalation Created By (`user`), Notes for QA
  (`textarea`), Sprint (`array/json`), components, timetracking.
- `scripts/sb-agents-jira.py`: constants `JIRA_EDITMETA_TTL_SECS` 3600,
  `JIRA_RADIO_MAX` 6, `JIRA_MODAL_DESC_LINES` 6, `JIRA_PRIORITY_DEFAULT`,
  `JIRA_FIXED_FIELDS`, `JIRA_MODAL_SKIP` (issuetype, comment, attachment,
  issuelinks, timetracking, worklog); `normalize_issue` now keeps every raw
  `customfield_*` value under `issue["custom"]`; `JiraClient.editmeta(key)`
  (`GET …/editmeta` → `(200, fields)`, else `(status, error body)`) and
  `update_fields(key, body)` (`PUT /rest/api/2/issue/{key}` with the body as
  given); pure `editmeta_key` (`PROJECT/Type`), `editmeta_fresh`,
  `widget_for(fid, meta)` → `readonly | text | number | labels | radio |
  picker | checkboxes` from schema + operations (`operations == []` → readonly;
  `priority` → radio; `option` → radio when ≤ 6 values else picker;
  `array/option` → checkboxes for both multicheckboxes and multiselect;
  `array/string` → labels; `string` system or `:textfield` → text, other
  custom strings such as textarea → readonly; `number` → number; user / date /
  issuelink / json / component / version / team → readonly), `option_list`,
  `editable_fields(meta, field_ids)` → descriptors `{id, name, widget,
  options, required, fixed, readonly_reason}` with the fixed seven first
  (summary text, status, assignee, priority radio with editmeta names else the
  defaults, labels, parent read-only, description) then every editmeta field
  in server order minus the fixed / skipped ids, `readonly_reason` =
  `(read-only)` for `operations == []`, `(edit in browser)` for unsupported
  schemas; `extra_fields_for(descs)` (the custom ids added to the issue GET);
  `current_value(issue, desc)` (canonical shapes: checkboxes = sorted option
  ids, radio / picker = option id or None, priority = name, labels = list,
  number / text raw), `display_value`, `raw_display` (str / number / dict
  value-name-displayName-key-id / list), `parse_number` (int when integral,
  None for blank, ValueError otherwise), `parse_labels` (commas / whitespace,
  deduped), `build_update_body(pending, descs, original)` → `{"fields": …}` for
  text (custom `""` → null), number, priority `{"name"}`, option `{"id"}` /
  null, checkboxes `[{"id"}…]`, and `{"update": {<labels field>: [{"add"}…,
  {"remove"}…]}}` from the diff against `original` - a labels-type field only
  ever goes to `update`, so no id is ever in both; `error_field_ids(data)`,
  `field_error_text(status, data, descs)` (maps `errors.<fid>` to the display
  name: `Red Alert?: Option id 'x' is not valid`).
- `scripts/sb-agents-dash.py`: `Enter` and a click on a card now open the
  modal, `o` alone opens the browser (footer `Enter=details  o=open`; help
  "Ticket" rows split, new "Details" help section with one row per modal key);
  `JIRA_MODAL_FOOTER`; `_jira_merge_issue(key, extra_fields=())` adds the ids
  to the GET and carries over `custom` values the fresh payload did not return
  (so the phase-3 helpers' plain GETs do not wipe modal values);
  `_jira_editmeta(issue, force=False)` cached under
  `cache["editmeta"]["PROJECT/Type"] = {"fetched_at", "fields"}` for 1 h,
  flashes `jira: <msg>` and returns the stale copy (or None) on failure;
  `_action_jira_modal()` (cursor card + the multi-select note);
  `_jira_modal(key)` full-screen loop (outer `while key` so `[` / `]` switch
  tickets in place) with `_jira_modal_open` (editmeta → descriptors → one
  `GET /issue/{key}` with the custom ids → `SimpleNamespace` state: issue,
  descs, extras, originals, pending, cursor, sub, scroll, expanded),
  `_jira_modal_rows` (header `KEY  Type · Priority · Status · Sprint · updated
  Nd ago`, right-aligned `N unsaved` + `[o=browser]`; one row per editable
  field plus read-only rows only when fixed (Parent) or carrying a value (so
  Sprint shows `(edit in browser)` while the 30-odd valueless read-only PAYM
  fields stay out); `*` before a pending label; radios `(•) Yes  ( ) No` and
  boxes `[x] Impediment` wrapped across continuation rows with a `box` hit per
  token; pickers show the value + dim `▸ Enter: choose`; `[ Save ]` row; dim
  rule; `Description  (D=edit · e=expand/collapse)` capped at 6 rendered lines
  + `… (e to expand)`; `Comments (N)  (v=all)` with the last 3 cached comments
  or `(v to load)`), `_jira_modal_draw` (cursor row reverse-video, scroll
  clamped to the cursor row, `self.jira_modal_hits = [(y, x0, x1, kind,
  payload)]`), keys: ↑/↓/j/k/PgUp/PgDn/Home/End over the fields + Save row,
  `←`/`→` move the highlighted box (radios pick as they move), Space toggles /
  picks, Enter per widget (`_input_prompt` for text / number / labels with
  `Summary is required` and `<name>: not a number` validation, radio pick or
  clear when not required, `_fuzzy_pick` with a `(none)` row for non-required
  pickers, checkbox toggle, status / assignee / description hand off to the
  phase-3 flows through `_jira_modal_phase3` which empties `self.selected`
  around the call and re-reads the issue after, read-only rows flash
  `<name> is read-only` / `<name>: edit in browser`), `Ctrl-S` (19, also via
  `decode_csi_key`) or Enter on `[ Save ]` → `_jira_modal_save`: one
  `update_fields` PUT, 200/204 → pending cleared, one issue GET with the
  extras, board rebuilt, `Saved Summary, Labels, Flagged…`; 400 naming a field
  → editmeta re-fetched once, descriptors rebuilt, pending kept, flash with the
  display name; any other failure → flash, pending kept, modal open. `s` / `a`
  / `A` / `D` / `e` / `v` / `o` / `y`, `[` / `]` previous / next card in the
  same column (asks before discarding), `Esc` / `q` → `Discard N unsaved
  change(s)?` `_confirm` listing the field names when pending, else close.
  Mouse: box / radio clicks toggle or pick, a click on the status or assignee
  row opens the phase-3 menu / picker, a click on `[ Save ]` saves. Every
  staging action is gated by `_jira_write_ready` (ghosts, no client, auth
  error flash instead of staging).
- Tests: `fake_jira.py` gained `default_editmeta()`, `raw_issue(custom=)`,
  `FakeJira(editmeta=)` (plain fields dict or per-key), `GET …/editmeta`, and
  a general `PUT /issue/{key}` validator (keys ⊆ {fields, update}; a field in
  both → 400; `fields.<fid>` needs `set` and a schema-shaped value - priority
  `{"name"}`, option `{"id"}` in allowedValues, array/option list of `{"id"}`,
  string, number, array/string; `update.<fid>` needs add / remove and applies
  `{"add"}` / `{"remove"}` ops; stores, bumps `updated`, 204). The phase-2
  description-only PUT still returns 204 through the same path.
  `test_jira_board.py` 86 → 104 (widget table over the fixture, descriptor
  order / reasons / required / priority defaults, `extra_fields_for`, values
  and display, `parse_number` / `parse_labels`, body per widget incl. clearing,
  labels diff, never-both, `field_error_text`, `custom` in `normalize_issue`),
  `test_jira_client.py` 37 → 38 (`editmeta` + `update_fields`), new
  `tests/sb-agents/test_dash_jira_modal.py` 30 (Enter opens / `o` browser;
  editmeta cached once per type and the issue GET carries the custom ids;
  rows; stage seven fields then one PUT with the exact `fields` +
  `update.labels` body, follow-up GET, flash, no discard prompt; labels add +
  remove; toggle twice → nothing pending; Esc asks and can stay / discards
  without a PUT; read-only flashes; Story Points validation; blank summary;
  Responsibility picker; nothing to save; 400 naming a field re-fetches
  editmeta once and keeps pending; other failure keeps the modal open; `[` /
  `]` paging incl. ask-first and declined; status menu inside the modal with
  the selection ignored and restored; unassign → ghost → edits refused; `A`;
  `D`; click map (box, radio, status row, Save); ghost read-only; no client;
  editmeta 500 fallback; `e`; `y` / `o` / `v`; cached comments shown without
  a fetch), wired into `unit.test.ts` as "Jira tab modal unit tests pass".
  `test_dash_jira.py` 44 unchanged in count: `test_card_click_opens_modal`
  replaces the browser assertion, the footer-key map uses `Enter`, and the
  open-URL test presses `o`. `npx vitest run --project sb-agents`:
  **185 passed** (184 after Phase 3). `./sb jira --hyperlinks never` exits 0.

Assumptions / deviations:

- Read-only editmeta fields are listed in the modal only when the issue
  carries a value for them (plus Parent always); PAYM's editmeta has ~55
  fields and listing every valueless one would bury the editable rows. Their
  values arrive through the same single issue GET (`extra_fields_for`).
- Comments in the modal come from the cache only (no fetch on open); the
  heading says `(v=all)` rather than `(v=all · a=add)` because `a` is the
  assignee picker inside the modal.
- Priority is sent as `{"name": …}` (its option id is the name) so the default
  list works without editmeta; custom options go as `{"id": …}`.
- A required select (Responsibility) has no `(none)` picker row and cannot be
  cleared; a non-required radio is cleared by picking its selected option
  again.
- `JiraClient.editmeta` returns the error body on non-200 so the flash can
  name the problem (`jira: boom`), unlike `transitions()`.
- `Ctrl-S` may be swallowed as XOFF by some terminals; Enter on `[ Save ]` is
  the fallback and the footer lists both.
- The post-save GET and the editmeta GET are synchronous on the UI thread, as
  the phase-2/3 writes are.
- No live smoke against the real site beyond the single editmeta GET.

For phase 5 (jobs and PRs bridge, dispatch):

- The modal's **Links section slot** is between the last field row and the
  `[ Save ]` row in `_jira_modal_rows` (`scripts/sb-agents-dash.py`): append a
  row with `field=None` (not navigable) or a dedicated `"links"` field value if
  Enter should open the PR; hits use the same `(x0, x1, kind, payload)` tuples
  and `_jira_modal` dispatches on `kind`.
- Card badges go in `_jira.card_lines` / `_badges`; the modal header can take
  the first PR label after `updated`.
- `issue["custom"]` is the place to read extra fields without another GET;
  `_jira_merge_issue(key, extra_fields)` fetches more when needed.
- `_jira_modal_phase3(st, action)` is the pattern for running any board
  action (e.g. `n` dispatch, `L` link) from inside the modal with the
  selection suppressed and the issue re-read afterwards.

## Status — 2026-10-08 — step 5: Phase 5 - jobs and PRs bridge, dispatch

Built on branch `feat/NOTICKET-agents-jira-tab` on top of the Phase 4 commits
(`49dd92b`). The workspace auto-committer again landed each file as it changed,
so the work is 16 small commits rather than one `feat(agents):` commit:
`762335b`, `2f413b5`, `3b244fa`, `afb09a9`, `68e560a`, `8984031`, `fe36100`,
`60124f5`, `4a08025`, `bb2a3ec`, `84491df`, `fefba7b`, `fcbae92`, `2130aed`,
`5904b61`, `880622e` (every line under 100 chars, no AI trailers, history not
rewritten), plus the closing docs commit. Nothing pushed; no PR; no Jira call
of any kind (the payload shapes came from the plan doc and the PR cache).
Nothing was launched: every dispatch test goes through the `_launch_job` /
`_edit_and_launch` seams or a mocked `subprocess.run`.

What was built:

- `scripts/sb-agents-jira.py`: `JIRA_KEY_RE` (local copy; the module still
  imports neither the helper nor the dash); `jira_links_map(jobs, sidecar,
  issues, prs, name_of=None, branch_of=None)` → `{key: {"jobs": [(job_id,
  source)], "prs": [(url, source)]}}` - job sources `manual` (sidecar
  `jiraLinks`) > `name` (display name + `intent`) > `branch` (`branch_of(cwd)`,
  cached per cwd; the dash passes `branch_of_cwd`), `jiraUnlinks` drops any
  non-manual link; PR sources `title` / `head_ref`, URLs deduped across kinds,
  issues excluded; every issue key gets an entry even when empty, and keys seen
  only on jobs / PRs are kept (the `jira:none` token needs them).
  `build_board(..., links=)` attaches `card["links"]` (the dash's display dict
  `{"prs": [(label, url)], "jobs": N, "blocked": N, "working": N}`);
  `_badges` adds the first PR label, else dim-less `no PR` on `review` cards,
  then `⚙N` / `⚙N!`; `links_line(card)` (`MF#234✓A MC#7✗  jobs: 2 · 1
  working · 1 blocked`, or `(no PRs or jobs)`) and `card_lines(..., lines=3)`
  appends it; `implement_job_name(issue)` (`Implement KEY: summary`[:60]) and
  `implement_prompt(issue, pr_labels, skills=())` (`[KEY] Implement KEY:
  summary` or `[KEY] /implement-ticket KEY` when the skill is installed, then
  `Jira:` / `Status · Priority · Type` / `Linked PRs:` / `## Description`);
  `format_board_plain` appends the first label and `jobs:N`.
- `scripts/sb-agents-helper.py`: `JIRA_LINK_KEYS`, `toggle_jira_link(meta,
  key, auto_linked)` (shape of `toggle_pr_link` without the "suggested"
  branch), `prune_jira_links(sidecar, ids)` (called in `cmd_archive` before
  `save_sidecar`; the archived entry keeps `archivedAt` / `originalName`).
- `scripts/sb-agents-dash.py`: `pr_card_glyph(pr)` (`✓` / `✗` incl.
  CONFLICTING / `●` / `·` + `A` / `C`; `⇡` for a merged / closed / missing PR;
  `""` for issues); class attrs `jira_links`, `jira_card_links`,
  `jira_keys_by_job`, `jira_keys_by_pr`; `_recompute_jira_links()` at the end
  of `_recompute_pr_links` (labels `abbrev#n` + glyph via `pr_abbrevs` /
  `pr_by_url`, job states via `_helper.effective_state`), also run when
  `_poll_mem_map` adopts a new activity map and after every `_poll_jira_sync`;
  `_jira_build_board` passes `links=`; `_jira_card_base_lines` (3 when the
  card is expanded) feeds `_jira_card_height` and `_draw_jira`, which also
  registers `pr` (open that PR) and `jobs` (→ `J`) hit rectangles found by
  locating the badge text in line 1; keys `n` `_action_jira_implement()`
  (ghosts skipped; one → `_edit_and_launch("Implement KEY — prompt",
  initial=prompt, name=…, link_jira_key=KEY)`, several → `_confirm` then
  `_launch_job(KEY, name, body-without-prefix, link_jira_key=KEY)` each,
  stopping on `Launch failed`), `Ctrl-N` `_action_jira_implement(devin=True)`
  (cursor card, `devin CLI not found` guard, `_edit_and_launch(...,
  backend="devin")`), `L` `_action_jira_link_job()` (`_pick_job` with `✓` on
  linked jobs, one picker for a selection, `_apply_jira_link_toggles` →
  sidecar `jiraLinks` / `jiraUnlinks`, `Linked <job> → KEY` / `Unlinked …`),
  `P` `_action_jira_open_prs()`, `J` `_action_jira_jump_jobs()` (switch to the
  Jobs tab, `search = "jira:KEY"`); `_edit_and_launch(link_jira_key=)` →
  `_launch_job(link_jira_key=)` appends the key to the new job's `jiraLinks`;
  Jobs tab: `FILTER_TOKEN_PREFIXES` gains `jira`, `job_matches_jira_token`
  (`none` / `any` / exact key / bare project `PAYM` / substring),
  `enrich_job(..., jira_keys=)` adds `jira_keys` (also in the fuzzy haystack),
  `prepare_rows(..., jira_keys=)`; PRs tab: `build_pr_rows(..., jira_keys=)`
  and `_pr_matches` match `jira_text`; modal: `Links` row (field `"links"`,
  PR labels as `pr` hits, `jobs: N · …`, Enter / `P` open the PRs, `n`, `L`
  via `_jira_modal_phase3`, `J` closes the modal and jumps), header shows the
  first PR label, `isinstance(cur, int)` guards replace the `cur != "save"`
  checks; archive paths call `prune_jira_links` / pop `JIRA_LINK_KEYS`
  (`_archive_devin_row`); footer `n=implement  L=link job  P=PRs  J=jobs`,
  modal footer likewise, help "Jobs & PRs" section and a `jira:` row in the
  Jobs-tab help.
- Tests: new `tests/sb-agents/test_dash_jira_links.py` **69** (map sources +
  unlinks, glyph matrix, prompt with / without the skill, board / card badges /
  drop order / `no PR` rule / 3-line / plain render, dash acceptance - a job
  named `[PAYM-2] …` and a PR titled `… PAYM-2 …` both on the card with no
  sidecar, `n` single / bulk / declined / failure / ghost / Ctrl-N, real
  `_launch_job` argv + on-disk sidecar `{"category": "PAYM-2", "jiraLinks":
  ["PAYM-2"]}`, `_edit_and_launch` pass-through, `L` link / unlink /
  unlink-auto / bulk / cancel, `P`, `J` + cursor restore, Jobs-tab token,
  PRs-tab `/` by head_ref key, modal links row + keys + click, mouse hits,
  `toggle_jira_link` / `prune_jira_links` / `_archive_devin_row`, help),
  wired into `unit.test.ts` as "Jira tab jobs/PRs bridge unit tests pass";
  `test_dash_pr_state.py` 54 unchanged in count (two `_launch_job` asserts
  now include `link_jira_key=None`). `test_jira_board` 104, `test_dash_jira`
  44, `test_dash_jira_edit` 33, `test_dash_jira_change` 29,
  `test_dash_jira_modal` 30, `test_dash_pr_links` 47,
  `test_dash_pr_links_sources` 25, `test_dash_pr_grouping` 59 all unchanged
  and green. `npx vitest run --project sb-agents`: **186 passed** (185 after
  Phase 4). `./sb jira --hyperlinks never` exits 0.

Assumptions / deviations:

- `jira_card_links` has an entry for every board ticket (not only linked
  ones) so a review card with nothing linked can show `no PR` and an expanded
  card can show `(no PRs or jobs)`; the modal's Links row is still omitted
  when nothing is linked.
- Badges are plain text, so `no PR` is not dim yet (tones are phase 6).
- `jira_links_map` does not depend on the issue list beyond seeding empty
  entries, so it is recomputed with the PR links (jobs / PR cache changes),
  on activity-map changes (blocked / working counts) and after a Jira sync -
  no new cache file.
- `_poll_mem_map` guards the recompute with `hasattr(self,
  "_recompute_jira_links")` because `test_dash_activity` / `test_dash_devin`
  drive it on bare fake objects.
- `⇡` (merged) is reachable only through a PR dict with `state` MERGED /
  CLOSED or a URL missing from `pr_by_url`; today's auto links come from the
  open-PR cache, so it is effectively latent until manual ticket↔PR links or
  tombstones feed the map.
- `J` always flashes `Jobs tab filtered to jira:KEY` (it overwrites the
  multi-select note). The flagged-blocked column still uses the `review` id
  check for `no PR`, i.e. a flagged In Review ticket sitting in Blocked shows
  no hint.
- Card badge hit rectangles are located by searching the badge text in line
  1 (no hit when the badge was dropped for width).
- `cmd_archive`'s prune call has no direct test; `prune_jira_links` and
  `_archive_devin_row` are covered.
- No live smoke against the real site or a real `claude --bg` in this
  unattended step.

For phase 6 (prioritise, colour, filter presets, board ergonomics):

- `card_lines` still returns plain strings; the tone work should turn
  `_badges` entries into `(text, tone)` segments - the `no PR` badge wants
  `dim`, `⚙N!` wants the blocked colour, PR glyph `✓` / `✗` / `●` green / red
  / yellow.
- `card["links"]` is the per-card display dict; `self.jira_links` the raw
  map; `self.jira_keys_by_job` / `self.jira_keys_by_pr` the inverted indexes.
  `_recompute_jira_links()` is the single place that rebuilds all of them.
- The 3-line card (`jira_card_lines` pref) only needs
  `_jira_card_base_lines` to return 3 when the pref is set - `card_lines(...,
  3)` and the height / hit arithmetic already handle it.
- `filter_matches` in the jira module is still free text + `-word`; the
  `pr:any` / `pr:none` / `job:any` / `job:none` tokens from §3.4 can read
  `card["links"]`.
- `_jira_mouse` handles `pr` and `jobs` hits; `‹` / `›`, header, card, desc
  and status hits are unchanged.

## Status — 2026-10-08 — step 6: Phase 6 - prioritise, colour, filter presets, board ergonomics

Built on branch `feat/NOTICKET-agents-jira-tab` on top of the Phase 5 commits
(`2811a4f`). The workspace auto-committer again landed each file as it changed,
so the work is 12 small commits rather than one `feat(agents):` commit:
`34cdd26`, `15141dc`, `cd34340`, `ca95a29` (data layer + its tests), `a8f6868`,
`efe34c9`, `0e9232b`, `7a02db1`, `877d7bd`, `8cd0be7`, `b970328`, `dbbf959`
(dash + its tests), plus the closing docs commit (every line under 100 chars,
no AI trailers, history not rewritten). Nothing pushed; no PR; no Jira call of
any kind (no HTTP at all in this step - the payload shapes were already in the
cache fixtures).

What was built:

- `scripts/sb-agents-jira.py`: constants `JIRA_STALE_DAYS` 5, `JIRA_SORT_MODES`
  (`rank` / `priority` / `updated` / `created`), `JIRA_CARD_LINE_CHOICES`,
  `JIRA_PINS_PRUNE_DAYS` 30, `PRIORITY_RANK` / `PRIORITY_TONE` /
  `PRIORITY_LETTER_TONE`, `TONE_ANSI`, `PRESET_PREFIXES` (`proj:` `sprint:`
  `type:` `is:`), `FILTER_TOKEN_PREFIXES`; pref readers `jira_stale_days`
  (pref `jira_stale_days` / `SB_AGENTS_JIRA_STALE_DAYS`), `jira_sort_mode`
  (`jira_sort`), `jira_card_lines_pref` (`jira_card_lines`), `jira_hide_empty`
  (`jira_hide_empty_columns`, default on). `sort_cards(cards, mode, now)` -
  tier first (🔥 2 → 📌 1 → 0, stable) then rank = cache order, priority =
  Blocker…Trivial (unknown = Standard), updated / created newest first (None
  last). `build_board(..., sort_mode, collapsed, identity)`: the card (col /
  tier / ghost / links / status_badge) is built BEFORE `filter_matches` so the
  tokens can read it; each column dict carries `"collapsed"`; a collapsed
  column survives `hide_empty` when empty. Token grammar: `parse_filter` →
  `(negate, prefix | None, value)` with a leading `-` negating a word OR a
  token and double-quoted values (`sprint:"PAYM 2026-20"`); `filter_matches
  (card, query, identity, watched)` with `type:` / `pri:` (equal or prefix,
  so `type:sub`), `label:`, `proj:`, `sprint:active|future|none|<name
  substring>`, `pr:any|none`, `job:any|none`, `flag:any|none|<substring>`,
  `is:mine|watched|ghost|all`; an unknown prefix is a plain word; a known
  prefix with no value is ignored. Preset helpers `preset_tokens`,
  `strip_prefix`, `set_token` (replaces the same-prefix token; `is:all` just
  strips `is:`), `clear_presets`, `preset_sections(issues, pins, ghosts,
  identity)` → Project (count desc) / Sprint (active, future, none always,
  then names) / Type / Scope (mine, watched, ghosts, all). Tones:
  `card_segments(card, width, lines, selected, now, stale_days)` → per line a
  list of `(text, tone)`; `card_lines` now joins them (identical text /
  widths as before); `_badges` returns `(text, tone)`; key tone by priority
  (Blocker / Critical `red_bold`, Major `yellow`, Minor / Trivial `dim`, ghost
  `dim`), letters `B`/`C`/`M` red and `m`/`t` dim, `⚑` red in the blocked
  column, new `◷` badge (red) + red age when `is_stale` (progress / review
  card untouched ≥ `stale_days` days; 0 disables), `age_tone` dim < 2 d /
  default / yellow > 7 d, PR label green ✓ / red ✗ / yellow ● / dim ⇡,
  `no PR` dim, `⚙N!` red, `[Status]` prefix dim, whole ghost card dim.
  `ansi(text, tone)` + `format_board_plain(..., ansi=False, stale_days)`
  (ANSI around key, priority, age + ` ◷`, PR label, `↷`; OSC 8 sits inside
  the ANSI wrapper; a collapsed column prints `## Title (N) [collapsed]`
  only). Pins: `load_jira_pins` also returns `"seen"` when present,
  `save_jira_pins` (atomic), `pin_tier`, `prune_jira_pins(pins, cache, now,
  days)` → `(pins, dropped)` - keys in the cache refresh `seen`, a missing key
  without a stamp gets a grace stamp, a key missing > 30 d is dropped from all
  three lists. Columns file: `save_columns_config` (atomic, round-trips
  through `load_columns_config`), `parse_status_list`.
- `scripts/sb-agents-dash.py`: prefs `jira_sort`, `jira_stale_days`,
  `jira_card_lines`, `jira_hide_empty_columns`, `jira_filters` read in
  `_init_jira`; a non-empty `jira_filters` seeds `_tab_state[TAB_JIRA]` so
  the preset is the Jira search on the first switch ("re-applied on start").
  Keys: `c` current / `t` or `p` pin / `+` `-` tier (`_commit_jira_pins` →
  `save_jira_pins` in the jobs dir, selection cleared, cursor kept on its
  key; same flash texts as the PR tab with "ticket(s)"), `F`
  `_action_jira_presets` (group-mode-picker layout with dim section headers,
  `◂ current` on active tokens, viewport scrolling; Enter / click / `l` / →
  apply `set_token`, bare Esc clears every preset token, `q` cancels; both
  paths persist `jira_filters` = the preset tokens of the search), `x`
  `_jira_toggle_collapse` (pref `jira_collapsed_columns`, cursor stays on the
  column id), `O` `_action_jira_open_column` (`_confirm` listing the keys →
  `open_urls`). A confirmed `/` search on the Jira tab also persists
  `jira_filters`. Layout: `_jira_packer(w)` / `_jira_layout(w)` →
  `(slots [(col_index, x0, width)], has_left, has_right)`; collapsed columns
  are `max(3, len(count) + 2)`-cell strips, normal columns share `max(24,
  min(60, (w - gutters - strips) // n_normal))`; packing starts at
  `jira_hscroll`, pulls `first` back to the cursor column and advances it
  until the cursor column is packed, so the cursor column is always on
  screen. `_draw_jira` draws a strip as `│N│` (bold, underlined when it is
  the cursor column), a `─` rule and dim `│` edges, registers `header` and
  `strip` hits (click expands; double-click on a normal header collapses);
  cards go through `card_segments` → `_jira_draw_card_line` (whole line in
  the base attr, toned segments overdrawn: red / red+bold / yellow / green
  colour pairs, dim, bold). `_jira_cursor_card()` is None on a collapsed
  column (card actions need a visible card; `x` / `O` still work). Title row:
  `sort:<mode>` before the sync text with `_jira_sort_span`; a click on it
  (`_jira_mouse`, row 0) cycles the mode (`_jira_set_sort` persists
  `jira_sort`, keeps the cursor key). Settings: "Jira columns" rows `[✓]` /
  `[-]` collapsed / `[ ]` hidden with a dim status-list preview, Space /
  Enter cycle visible → collapsed → hidden, `e` edits the status list in
  `_input_prompt` (comma-separated → `parse_status_list` →
  `save_columns_config`); "Jira: sort within column" (`_fuzzy_pick` with `✓`
  on the current mode), "Jira: stale after N days" (`_settings_jira_number`),
  "Jira: card lines" (cycles 1 → 2 → 3), "Jira: hide empty columns" toggle.
  `_jira_card_base_lines` honours the pref (3 always; 1 unless expanded).
  `_poll_jira_sync` prunes pins and rewrites `jira-pins.json` when the lists
  or `seen` changed. `--render --tab jira`: `--color auto|always|never`
  (ANSI when stdout is a tty), pins loaded from the jobs dir (hoist in `./sb
  jira`), `sort_mode` / `hide_empty` / `stale_days` from prefs, collapse
  ignored. Footer gains `c=current  t=pin  +/-=tier  F=presets  x=collapse
  O=open col`; help gains a "Prioritise" section (c, t/p, +/-, F, x, O, sort,
  colours), the token list on the `/ or f` row and the new settings on `S`.
- Tests: `test_jira_board.py` 104 → 155 (sort modes + hoist, collapsed
  columns, every token positive / negative incl. quoted sprint names and
  combinations, preset helpers / sections, tone per priority / age / stale /
  PR glyph, segments ⇔ lines equality and widths, ANSI render incl. OSC 8
  nesting and byte-identical plain output, pins round trip / prune / tier,
  columns file round trip / `parse_status_list`); new
  `tests/sb-agents/test_dash_jira_board.py` 43 (pins keys on cursor and
  selection, hoist order, file written and re-loaded, cursor kept, `Already
  current`, pinned ghost protected, prune on sync; tone attrs in `draw()`
  with `color_pair` patched to distinct values; collapse + hscroll at 80 /
  100 / 120 with 0 / 1 / 3 collapsed columns, `‹` / `›`, strip / header /
  double-click; `O` accepted / declined / empty; `F` apply / accumulate /
  replace / quoted sprint / Esc clears / `q` / seeded on start; sort via
  setter, title click and settings picker; settings sub-screens with the temp
  prefs + columns files; `--render --color`; help coverage) wired into
  `unit.test.ts` as "Jira tab prioritise/board ergonomics unit tests pass".
  `test_dash_jira.py` stays 44 but four lines moved: the `_jira_layout`
  unpacking, the footer `r=sync` check (200 → 260 columns - the footer is
  now ~250 cells), the `cached` title check draws at 200 columns (the
  `sort:rank` label took its room at 120), and the columns-settings test
  presses Space twice to reach hidden (Space now cycles through collapsed).
  `test_dash_jira_edit.py` indexes the new layout tuple. `npx vitest run
  --project sb-agents`: **187 passed** (186 after Phase 5). `./sb jira
  --hyperlinks never --color never` exits 0.

Assumptions / deviations:

- Scope presets use `is:mine` / `is:watched` / `is:ghost` / `is:all` tokens
  (the plan names the scopes but no token); `is:all` is the "clear scope"
  value and matches everything.
- `created` / `updated` sort newest first; `rank` is the cache's insertion
  order (full sync = Jira Rank; an incremental sync appends new keys).
- Sprint names containing spaces are quoted in the token (`sprint:"PAYM
  2026-20"`); the tokenizer keeps quotes in `preset_tokens` / `strip_prefix`
  output and an unbalanced quote runs to the end.
- A `prune_jira_pins` pass refreshes `seen` for every pinned key that is in
  the cache, so the pins file is rewritten on most syncs while any pin exists
  (a tiny atomic write next to the cache write that every sync does anyway).
- `Esc` in the `F` picker clears the presets as the plan says; `q` is the
  cancel that leaves the search alone.
- Card lines are drawn as one whole-line write plus toned overdraws so the
  earlier hit-rectangle and marker tests that read whole-line text keep
  passing; the per-tone attributes are the same as per-segment drawing.
- `--render` ignores collapsed columns (a TUI concept) - `format_board_plain`
  can render `[collapsed]` headers but the CLI passes `collapsed=()`.
- `_settings_jira_number` already said "minutes" for the TTL pref and "days"
  otherwise, so stale days needed no change there.
- No live smoke against the real site or a real terminal in this unattended
  step.

For phase 7 (watching, notifications, sprint join, hygiene):

- `jira-pins.json` already has the `watched` list (and a `seen` map that
  `prune_jira_pins` maintains); `w` / `W` should go through
  `save_jira_pins(self.jobs_dir, pins)` + `_rebuild_rows()` and trigger an
  incremental sync (`_start_jira_sync("incremental", force=True)`) because
  `watched` joins the base JQL. `is:watched` and the `F` Scope rows already
  read the list; the `👁` badge / assignee first name on line 1 goes in
  `_badges` as a `(text, tone)` tuple.
- `preset_sections` counts `watched` and `ghost` from the pins / cache, so
  the Scope rows need no change.
- Notifications: diff `before` / `after` in `_poll_jira_sync` (the cache is
  replaced there; snapshot `issues` before `apply_sync_result`);
  `_jira_protected_keys()` ∪ `pins["watched"]` is the key set the plan names.
- Sprint join hooks into `_jira_apply_transition` after a 2xx when the
  destination column is `progress` / `review`; `S` items follow the
  `_settings_jira_hide_empty` toggle shape.
- `agents-cli doctor` / `link` / `unlink` / `jira-for`: the helper has
  `JIRA_LINK_KEYS`, `toggle_jira_link`, `prune_jira_links`; the jira module
  must stay import-free of the helper (the helper imports it lazily).

## Status — 2026-10-08 — step 7: Phase 7 - watching, notifications, sprint join, hygiene

Built on branch `feat/NOTICKET-agents-jira-tab` on top of the Phase 6 commits
(`56bb193`). The workspace auto-committer again landed each file as it changed,
so the work is 12 small commits rather than one `feat(agents):` commit:
`b590512`, `cf1def4`, `4affa4f`, `4a927d0` (data layer, fake, dash),
`4e3caa6`, `3fc9cd0`, `1de0eee`, `7b62725` (helper, `sb-agents`, doctor suite),
`7b9d52f`, `77fc426`, `65287d7`, `e70a292` (dash tests, vitest wiring), plus the
closing docs commit (every line under 100 chars, no AI trailers, history not
rewritten). Nothing pushed; no PR; no Jira call of any kind - the agile payload
shapes came from the plan doc (§2.3), every GET / POST in the tests hit
`tests/sb-agents/fake_jira.py`, and no desktop notification was fired (tests
inject `d._jira_notifier`).

What was built:

- `scripts/sb-agents-jira.py`: constants `JIRA_NOTIFY_WINDOW_SECS` 600,
  `JIRA_SPRINT_CACHE_SECS` 3600, `JIRA_HIDDEN_PRUNE_DAYS` 30; `fresh_cache`
  gains `"sprints": {}`; pref readers `jira_notify_enabled(prefs)` (env
  `SB_AGENTS_JIRA_NOTIFY=0` wins, else pref `jira_notify_watched`, default on)
  and `jira_sprint_join(prefs)` (pref `jira_sprint_join`, default on);
  `extract_jira_key(text)` (key, lowercase key or Jira URL → `PAYM-17456`);
  `JiraClient.active_sprint(project)` (`GET /rest/agile/1.0/board?projectKeyOrId`
  → first board → `GET /board/{id}/sprint?state=active` → first `{id, name}`;
  `(200, None)` when there is no board / sprint) and `add_to_sprint(id, keys)`
  (`POST /rest/agile/1.0/sprint/{id}/issue` `{"issues": [...]}`); pure
  `issue_active_sprint`, `sibling_active_sprint(issues, project, exclude_key)`,
  `cached_sprint(cache, project, now)` → `(found, sprint)` (a cached `id: None`
  means "looked up, none active"), `remember_sprint`, `column_id_for_status`;
  `notifications_for(before, after, keys)` → `[(key, "In Review → Staged")]`,
  `"assigned to Jane Doe"` / `"unassigned"`, both joined with ` · `, only for
  keys present in both snapshots; `notification_title(key, text)` (`KEY →
  Staged` or `KEY assigned to …`); `throttle_notifications(items, sent, now)`
  (one per key per 10 min, returns a new `sent` map); `build_board` stamps
  `card["watched"]` / `card["mine"]` and `_badges` adds `👁` (+ the assignee's
  first name or `unassigned` when the ticket is not mine) after the ghost badge;
  hygiene `stale_ghost_keys`, `stale_hidden_keys`, `prune_cache_keys` (drops the
  ghost and, when the issue is not mine and not watched / pinned / current, the
  issue too).
- `scripts/sb-agents-dash.py`: `_deliver_jira_notification(title, subtitle,
  url)` (`terminal-notifier -title -subtitle -open` when installed, else
  `osascript display notification` through `_osascript`), `_jira_notify(items)`
  (uses the injectable `self._jira_notifier`); `_poll_jira_sync` snapshots
  `issues` before `apply_sync_result` and, on an ok sync with notifications
  enabled, diffs watched ∪ pinned ∪ current, throttles through
  `self._jira_notified`, and delivers (never from `--render`, which does not go
  through `_poll_jira_sync`). Keys: `w` `_action_jira_watch` (selection or
  cursor, ghosts allowed; watching drops any ghost, unwatching a ticket that is
  not mine and not pinned / current registers a `{"reason": "unwatched", "to":
  <assignee>}` ghost in the cache and the session set; pins saved to
  `jira-pins.json`, cache saved, board rebuilt with the cursor kept, incremental
  sync forced; flashes `Watching KEY` / `Unwatched KEY` / `Watching N, unwatched
  M ticket(s)`), `W` `_action_jira_watch_key` (`_input_prompt`, key extracted
  from a key or URL, `Not a Jira key: …`, `Already watching KEY`, one `GET
  /issue/{key}` → `KEY not found on Jira` on 404, else the issue is normalised
  into the cache, watched, selected, and an incremental sync starts). Sprint
  join: `_jira_apply_transition` calls `_jira_sprint_join_after(key, status)`
  after the 2xx and before the follow-up GET; it returns a note that
  `_action_jira_status` appends to the flash (`PAYM-2 → In Review · added to
  PAYM 2026-20`, or `… · sprint: <msg>`); the setting must be on and the
  destination must map to the `progress` / `review` column; the first time per
  session a `_confirm` asks, the answer is remembered for the session (declined
  → `sprint join off for this session`, no further asks); lookup order own
  active sprint (no POST at all) → sibling cached issue of the project → cache
  `sprints[project]` (1 h) → board API (result, including "none", remembered);
  a failed POST / lookup is only a note - the transition is never rolled back.
  Settings "Jira: add to active sprint on In Progress / In Review" (pref
  `jira_sprint_join`, resets the session answer) and "Jira: notify on
  watched/pinned ticket changes" (pref `jira_notify_watched`; the env override
  still wins and is named in the flash). Footer gains `w=watch  W=watch key`;
  help gains `w`, `W`, the notifications row (Prioritise) and the sprint-join
  row (Change).
- `scripts/sb-agents-helper.py` + `scripts/sb-agents`: `_jira_module()` lazy
  importlib loader (the module is never imported at helper import time) and
  `_make_jira_client(jira)` (None without credentials; the test seam);
  `_doctor_jira(sidecar, sidecar_path, jobs_dir, issues)` wired into
  `cmd_doctor` after the abbreviation check: skipped entirely when there is no
  synced cache, no `jiraLinks` / `jiraUnlinks` and no watched key; reports
  `Jira cache has N ghost(s) past the TTL` (TTL from the dash prefs file / env)
  and `… N hidden entr(y/ies) older than 30 days` with one `Prune …` fix; for
  keys unknown to the cache it makes one `GET /issue/{key}?fields=summary` each
  (no credentials → dim `Jira link check skipped: no credentials`; a transport
  error or any non-200/404 status → `skipped: <msg>` / `skipped: HTTP n`, so a
  rate limit never counts as "dead") and reports `Sidecar has N Jira link(s) to
  missing tickets` (fix removes them from every `jiraLinks` / `jiraUnlinks`,
  deleting emptied lists / metas) and `jira-pins.json watches N missing
  ticket(s)` (fix rewrites `watched`). Subcommands `link <job> <KEY>` (adds to
  `jiraLinks`, clears the key from `jiraUnlinks`, prints `Linked <id8> → KEY`),
  `unlink <job> <KEY>` (removes from `jiraLinks` and records the key in
  `jiraUnlinks` so a name / branch auto link is suppressed too), `jira-for
  <job>` (manual > name > branch through `jira_links_map`; a sidecar-only id
  such as a Devin session prints its first `jiraLinks` entry; nothing printed
  when none, exit 0). Keys are upper-cased and validated with `JIRA_KEY_RE`;
  an unknown job or a bad key exits 1 on stderr. `scripts/sb-agents` lists the
  three in its header comment and `show_help`.
- `CLAUDE.md`: the runtime-state "Jira tab:" sentence names `jira-pins.json`,
  the `link` / `unlink` / `jira-for` subcommands, the doctor pruning and
  `SB_AGENTS_JIRA_NOTIFY=0`.
- Tests: `fake_jira.py` gained `FakeJira(boards=, sprints=)` (default board 7
  for PAYM with one active sprint 1234 "PAYM 2026-20"), `sprint_adds`, and the
  agile routes (`GET board?projectKeyOrId`, `GET board/{id}/sprint?state=`,
  `POST sprint/{id}/issue` validating the exact body, 404 for an unknown sprint
  / issue, writing the issue's sprint field). New
  `tests/sb-agents/test_cli_doctor_jira.py` 20 (doctor dead links with and
  without `--fix` and the GETs made only for unknown keys, no credentials,
  stale ghosts + hidden incl. keeping a fresh ghost / a mine issue / a recent
  hidden stamp, watched 404, clean cache; CLI `link` / idempotent / clears
  unlinks / `unlink` / bad key / unknown job / `jira-for` manual, name,
  unlinked, sidecar-only; pure `extract_jira_key`, `notifications_for`,
  `notification_title`, `throttle_notifications`, `stale_*_keys`,
  `prune_cache_keys`) wired into `unit.test.ts` as "CLI doctor Jira checks and
  link/unlink/jira-for unit tests pass". `test_dash_jira.py` 53 → 76
  (`WatchTests`: watch / unwatch ghost / mine / ghost conversion / multi / no
  target / `W` by URL with exactly one GET before the sync search / rejections /
  Esc / `key in (…)` in the full-sync JQL / `is:watched`; `NotifyTests`: status
  change delivers once with the URL, no change → nothing, throttle within 10
  min then re-allowed, both changes → one notification titled `KEY → Staged`,
  unwatched ticket → nothing, pinned → delivered, `jira_notify` off, env
  override, `--render` never notifies; `SprintJoinTests`: own active sprint →
  no agile call, sibling → POST only, board API → GETs + POST + cache then no
  GETs on the next ticket, POST 400 → transition stays and note recorded,
  setting off, declined once / accepted once → no second ask, Done → no call,
  `s` end-to-end flash, settings toggle; `WatchHelpTests`). `test_jira_board`
  155, `test_dash_jira_change` 29, `test_dash_jira_board` 43,
  `test_cli_doctor_prs` 19 unchanged in count. `npx vitest run --project
  sb-agents`: **188 passed** (187 after Phase 6). `./sb jira --hyperlinks never
  --color never` exits 0.

Assumptions / deviations:

- `W` validates with one `GET /issue/{key}` carrying the full `JIRA_FIELDS`
  list rather than `?fields=summary`: the incremental sync it triggers is
  bounded by `updated >= -Nm`, so a ticket that has not changed recently would
  never arrive through it - the validation GET is what puts the card on the
  board.
- `👁` is shown on every watched card; the assignee's first name is appended
  only when the ticket is not mine (§3.2 says "watched-not-mine" for the glyph;
  the glyph alone on a watched ticket of mine says why it will notify). The
  badge sits after type / priority / flag / stale / ghost and is dropped at the
  24-cell minimum column width like the other right-hand badges.
- Sprint-join confirm: the first answer per session is remembered either way -
  "yes" joins silently afterwards, "no" skips joins for the rest of the session
  (`sprint join off for this session`) instead of asking on every transition;
  the `S` toggle resets the remembered answer. A ticket whose own sprint field
  is already active makes no agile call. A project without a board / active
  sprint is remembered in `cache["sprints"]` for an hour so it is asked once.
- Notifications compare the cache before and after a sync, so a change the
  user made in the dash (already merged by the follow-up GET) never notifies;
  only watched ∪ pinned ∪ current keys are diffed; "both changed" is one
  notification titled with the new status. Delivery is fire-and-forget
  (`subprocess.Popen` for terminal-notifier).
- `S → Jira: notify…` flips the stored pref; with `SB_AGENTS_JIRA_NOTIFY=0`
  the effective value stays off and the flash says so.
- `agents-cli unlink` always records the key in `jiraUnlinks` (the CLI cannot
  know whether a name / branch auto link exists); `link` clears it.
- Doctor treats any non-200/404 answer to the validation GET as "skipped"
  rather than "dead" (a 429 must never prune links). The ghost TTL comes from
  the dash prefs file / `SB_AGENTS_JIRA_GHOST_TTL_MINS` like the dash.
- `tests/sb-agents/test_cli_devin.py` `CliTestCase` now sets
  `SB_AGENTS_JIRA_CACHE` to a temp path so the existing doctor suites never
  read the real Jira cache; `test_dash_jira_change.make()` sets
  `jira_sprint_join = False` so the phase-3 status-menu tests keep their exact
  flash / confirm expectations; `test_draw_at_widths` checks `r=sync` from 300
  columns (the footer grew by `w=watch  W=watch key`).
- No live smoke against the real site, a real terminal, terminal-notifier or
  osascript in this unattended step.

For step 8 (verify and summarise):

- Everything in §6 Phases 1-7 is on `feat/NOTICKET-agents-jira-tab`; nothing is
  pushed and no PR exists. The branch history is many small auto-committer
  commits per phase rather than one `feat(agents):` commit per phase.
- Manual smoke worth doing with a real terminal: `./sb agents`, `3`, `w` on a
  ticket, `W` with a URL, `s` → In Review on a scratch ticket (the sprint-join
  confirm and the `· added to …` flash), and one notification by changing a
  watched ticket in the browser between two syncs. `./sb agents-cli doctor
  --no-fix` against the real cache lists the Jira rows.

## Status — 2026-10-08 — step 8: Verify and summarise

Verification only; no feature work. Branch `feat/NOTICKET-agents-jira-tab`
(already checked out, clean tree on entry). The branch was cut from
`feat/add-devin` (merge-base with `main` is `0a7b692`), so `git log --oneline
main..HEAD` is **355 commits**: 250 inherited `feat/add-devin` commits
(`fe05dd6` … `9665eb1`, the Devin dashboard / chain work, not part of this
plan) followed by the **105 Jira-tab commits** below (`f1426ad` plan …
`3bee56f` this step's fix). Only the Jira range is listed; the inherited range
is recorded by its end SHAs so the PR reviewer knows to diff against
`feat/add-devin` (or land that branch first).

`3bee56f` fix(agents): list the jira command in cb help next to prs
`03e72a6` docs(agents): log phase 7 jira tab work (watch, notifications, sprint join, hygiene)
`e70a292` test: default jira_sprint_join in dash jira change fixture
`65287d7` test: widen jira draw width in watch tests, register CLI doctor Jira suite
`77fc426` test: widen jira draw smoke-test fixtures to realistic terminal width
`7b9d52f` test: cover jira watch, notify, and sprint-join behavior in dash
`7b62725` fix: skip dead-link pruning when Jira API check returns non-200/404
`1de0eee` test: cover jira doctor checks, link/unlink/jira-for, and pure helpers
`3fc9cd0` feat: add jira link/unlink/jira-for commands to sb-agents help text
`4e3caa6` feat: add jira link/unlink commands and doctor checks for stale jira state
`4a927d0` fix: simplify jira notify toggle to a plain boolean flip
`4affa4f` feat: add jira watch tickets, sprint auto-join, and change notifications
`cf1def4` test: add agile/sprint endpoint support to FakeJira (board, sprints, add-to-sprint)
`b590512` feat: add watched-issue notifications, sprint sync, and cache pruning to jira tab
`56bb193` docs: log phase 6 jira tab work (prioritise, colour, presets, board ergonomics)
`dbbf959` test: simplify pin test assertion and register jira board unit tests
`b970328` test: update jira board tests for new dataset fixture and card-height helper
`8cd0be7` test: add jira board unit tests for prioritisation, colour, and presets
`877d7bd` refactor: draw jira card lines as whole-line writes to kill flicker
`7a02db1` feat: add jira tab prioritisation, collapse, and column status editing
`0e9232b` refactor: extract jira column packer for reuse in scroll-clamp logic
`efe34c9` feat: add jira column collapse, sort toggle, open-column, and tier actions
`a8f6868` feat: add jira tab column collapse, sort/stale prefs, and pin pruning
`ca95a29` test: fix flaky jira tab tests for tone and collapsed column assertions
`cd34340` test: cover jira tab sorting, filtering, presets, tones, and pins/columns IO
`15141dc` fix: avoid globals() lookup for ansi function in format_board_plain
`34cdd26` feat: add jira tab filtering, sorting, presets, pin pruning, and ANSI styling
`2811a4f` docs: log phase 5 jira tab work (jobs and PRs bridge, dispatch) in todo
`880622e` fix: recompute jira links after each jira sync so new data reflects in cards
`5904b61` fix: guard _recompute_jira_links call with hasattr check
`2130aed` test: fix PR dedupe assertion and wire jira links suite into vitest
`fcbae92` test: remove dead code from jira modal and mouse tests
`fefba7b` test: add coverage for jira tab jobs/PR link bridge
`84491df` fix: show jira card links row even with no jobs or PRs linked
`bb2a3ec` test: update _launch_job assertions for link_jira_key param
`4a08025` docs: document jira: search filter and ticket job/PR keybindings in help
`60124f5` feat: add PR/job links and quick actions to Jira modal links row
`fe36100` fix: drop stale flash_msg override after jira card jump to jobs tab
`8984031` feat: add Jira card actions for implement, link, open PRs, and jump to jobs
`68e560a` feat: render clickable PR and job links on Jira cards in dashboard
`afb09a9` feat: thread jira_keys lookup into PR and job rendering for card links
`3b244fa` feat: add jira: filter token and card action keys to agents dashboard
`2f413b5` feat: prune Jira link overrides from sidecar when jobs are archived
`762335b` feat: link Jira cards to jobs and PRs by key in board and cards
`49dd92b` docs: log phase 4 jira tab work (ticket detail modal) in todo
`9b569e4` test: use ord("o") instead of magic key code in Jira open-url test
`5d6d5bf` fix: surface editmeta error body on non-200 instead of discarding it
`bd487bc` fix: pad Jira modal field rows after content instead of pre-clearing
`988c6a1` test: cover editmeta field lookup and update_fields body in Jira client
`fb71f08` test: cover editmeta widget mapping, field values, and update body building
`9d1bd13` test: update Jira card click and footer tests for ticket details modal
`7996a94` feat: add Jira ticket details modal for inline field editing
`a69b44c` fix: correct editmeta field lookup fallback in fake Jira server
`9166361` test: support Jira editmeta-driven field updates in fake server
`d0ffb8f` feat: add Jira editmeta support for issue edit modal fields
`706c2e3` test: add Jira editmeta fixture for PAYM project
`84d29d7` docs: log phase 3 jira tab work (status/assignee/hide) in todo
`30ae79c` test: wire up Jira transitions/assignee change unit tests in vitest suite
`09b2b69` test: fix Jira status/assignee test assertions to match actual UI output
`08bd264` test: add unit tests for Jira status menu, assignee picker, hide, and keep-visible rules
`8ad8c9c` refactor: flatten transition status ranking to a single ordered list
`100ff80` test: add unit tests for Jira transitions, assignee, and keep-visible logic
`19efd8f` test: fix ghost-session setup and footer width threshold in jira tests
`5edc424` test: add transition and assignee endpoints to fake Jira test server
`8ceb3dd` fix: avoid showing stale name when reassigned ghost has no new assignee
`5877000` feat(agents): add status transitions, assignee changes, and ghost-hide to Jira tab
`677ecdd` fix: remove unused fetch_result variable in fuzzy picker loop
`db4a33b` feat(agents): add async debounced fetch and styled labels to fuzzy picker
`dd727ee` feat(agents): wire ghost TTL and protected keys into Jira status/assign sync
`068afac` feat: add status transitions and assignee changes to Jira tab backend
`0ccd4b0` test: add jira transitions fixture for status-change dropdown tests
`d2a44b1` feat(agents): record phase 2 of the Jira tab (description expand/edit, comments)
`c095857` fix: show fallback hint when jira auth error has no message
`c86da76` test: cover expand behavior under active search filter and wire into vitest
`feeb941` test: cover Jira description edit, expand, and comments pane behavior
`e56cd61` test: cover wiki rendering, comment/description writes, and Jira error formatting
`b3ae408` test: let make_dash take custom issues/comments and add renderer memo fields
`cf2b75d` feat: add Jira comment viewer and write-guard for ghost tickets on dash cards
`3959770` feat: add inline Jira description expand/edit and comments to dash cards
`5a7e7b6` fix: correct wiki code-block logic and extend fake Jira for comment/description tests
`19c3291` feat: add Jira comments, description edits, and wiki-markup rendering to Jira tab
`d10a3e3` feat(agents): record phase 1 of the Jira tab and fix the ./sb jira CLAUDE.md row
`756bae4` docs: fix markdown table pipe conflict in cb jira help text
`936fe90` test: fix tab switch test to account for new Jira tab
`d0ca585` test: fix sb-agents Jira dash test fixtures and register test file
`a735fc1` fix: guard Jira sync keys behind credential check in dashboard
`6e78677` test: add unit tests for sb-agents Jira dashboard tab
`312a50a` feat: add ./sb jira command to print Jira board from cache
`d72c619` feat: add Jira tab to sb-agents dashboard render loop
`8bc3e67` feat: add Jira tab to sb-agents dashboard UI
`589464b` test: align Jira JQL test expectations with relative minute windows
`fcc65f7` fix: use relative minute window for incremental Jira sync JQL
`c6d8784` test: fix Jira board test expectations and wire new tests into Vitest runner
`da977bb` test: add unit tests for Jira data normalization and board logic
`683416f` test: add Jira client unit tests for sb-agents dashboard
`513c45a` test: add FakeJira helper for sb-agents Jira tests
`baaceaf` refactor: simplify ghost-tracking condition in Jira full-sync merge
`359c893` feat: add Jira data layer for cb agents dashboard Jira tab
`24d26eb` refactor: dedupe env-file helpers into sb-agents-helper, import from dash
`42e8d72` test: add v2 Jira issue fixture with parent epic and sprint fields
`1691403` docs: clarify when chain state file for agents Jira tab appears
`4e292a8` docs: log step 3 status for agents Jira tab implementation chain
`66f51b2` docs: log step 2 status for agents Jira tab implementation chain
`f905d23` docs: clarify render_wiki_lines deferral note in jira tab todo
`f1426ad` docs: plan Jira tab for cb agents dashboard

### Verification results

| Command | Exit | Result |
|---|---|---|
| `python3 -m py_compile scripts/sb-agents-dash.py scripts/sb-agents-helper.py scripts/sb-agents-jira.py` | 0 | no output |
| `npx vitest run --project sb-agents` | 0 | **188 passed / 0 failed / 0 skipped** (3 test files, 32 s). Plan baseline 174; the branch's own pre-chain baseline was 178 (the `feat/add-devin` lineage); +10 `it`s from phases 1-7 (client, board, dash, edit, change ×2, modal, links, board-ergonomics, doctor). Every Jira suite is run by an `it(...)` in `tests/sb-agents/unit.test.ts`: `test_jira_client.py` 38, `test_jira_board.py` 155, `test_jira_change.py` 25, `test_dash_jira.py` 76, `test_dash_jira_edit.py` 33, `test_dash_jira_change.py` 29, `test_dash_jira_modal.py` 30, `test_dash_jira_links.py` 69, `test_dash_jira_board.py` 43, `test_cli_doctor_jira.py` 20 (= 518 Python cases); `test_cli_doctor_prs.py` 19, `test_dash_prs.py` 127, `test_dash_nav.py` 36 also OK standalone |
| `./sb agents --help` | 0 | routes to the dash's argparse: lists `--tab {jobs,prs,jira}`, `--jira-from-cache`, `--hyperlinks`, `--color` with their `With --tab jira:` help. The top-level `./sb help` had **no** `jira` row (only the `COMMANDS` array entry); fixed in `3bee56f`, `./sb help` now shows `jira` under Agents next to `prs` |
| `python3 scripts/sb-agents-dash.py --render --tab jira --jira-from-cache --hyperlinks never` | 0 | no cache existed on this machine before the step → stderr `No Jira cache yet - open ./sb agents and press 3`, empty stdout, no traceback |
| `python3 scripts/sb-agents-dash.py --render --tab jira --render-json --jira-from-cache` | 0 | valid JSON (`{}`) on stdout plus the same stderr hint |
| `./sb jira --hyperlinks never` | 0 | same hint on stderr, empty stdout |
| `./sb chain docs/prompts/agents-jira-tab-impl-2026-10-08-prompt.md --dry-run` | 0 | 8 steps listed, all `backend: devin`, all `dry-run`, no warnings |
| Live smoke `--render --tab jira --hyperlinks never` (no `--jira-from-cache`; GETs only) | 0 | full sync against cloudbeds.atlassian.net with the `.env` credentials; wrote `~/.claude/aiw-agents-jira.json` (187 KB, 70 issues, `synced_at` 2026-10-09T03:13:06Z); printed Ready (17), In Progress (7), In Review (6), Stage (14), Deployed (2), Done (7), Other (17) - Blocked / Deploying auto-hidden as empty; empty stderr |
| Live smoke `--render --tab jira --render-json` | 0 | valid JSON with keys `ready, progress, review, stage, deployed, done, other`; empty stderr |
| `git status --porcelain` | - | empty before and after; no probe scripts, no fixtures outside `tests/sb-agents/fixtures/` (`jira-editmeta-paym.json`, `jira-issue-v2.json`, `jira-transitions-paym.json`), no temp caches in the tree |

Fix committed this step: `3bee56f` `fix(agents): list the jira command in cb
help next to prs` (one `_row jira` line in `cb`'s `show_help`). Nothing else
was broken.

### Per-phase cross-check against §6

| Phase | Files listed in §6 → touched on the branch | Acceptance bullets → covering tests | Not covered |
|---|---|---|---|
| 1 data layer + board + `./sb jira` | all: `sb-agents-jira.py` (new), `sb-agents-dash.py`, `sb-agents-helper.py` (`env_value`), `cb`, `CLAUDE.md`, `fake_jira.py`, `fixtures/jira-issue-v2.json`, `test_jira_client.py`, `test_jira_board.py`, `test_dash_jira.py`, `unit.test.ts` | columns from cache + background refresh (`test_columns_in_default_order_and_flagged_is_blocked`, `test_empty_cache_with_client_plans_full_sync_on_tab_entry`, `test_r_runs_incremental_and_keeps_cursor`); missing token → hint, no call (`test_no_client_makes_no_call_and_shows_hint`); `./sb jira` sections + OSC 8 (`test_text_render_and_hyperlinks`, `test_osc8_wraps_key_and_pads_visible_width`); hidden columns persist (`test_settings_toggle_persists_and_hides_column`); 401 / 429 / offline (`test_auth_error_blocks_until_forced_retry`, `test_rate_limit_shows_countdown_and_blocks_auto_refresh`, `test_backoff_doubles_and_caps`); Jobs / PRs tabs unchanged (`test_dash_prs.py` 127, `test_dash_nav.py` 36 green; one `test_dash_prs` case updated for the 3-tab cycle); counts client 38 ≥ 12, board 155 ≥ 25, dash 76 ≥ 20 | "within 100 ms from cache" (no timing test; manual) |
| 2 description + comments | `sb-agents-jira.py`, `sb-agents-dash.py`, `test_jira_board.py`, split `test_dash_jira_edit.py` | `e` draws the description (`test_e_toggles_and_draws_rendered_description`, `test_vscroll_keeps_cursor_card_visible_below_tall_card`); `D` exact body + 400 reopen (`test_save_puts_exact_body_then_refetches`, `test_error_reopens_editor_and_keeps_local_copy`); `v` newest last + `a` posts (`test_loads_newest_25_newest_last_and_draws_them`, `test_post_appends_without_refetch`); unchanged → no request (`test_unchanged_text_sends_nothing`); conflict reload (`test_stale_copy_is_refetched_and_reloaded`); render cases (19 `render_wiki_lines` tests) | - |
| 3 transitions, assignee, keep-visible | `sb-agents-jira.py`, `sb-agents-dash.py`, `fixtures/jira-transitions-paym.json`, `test_jira_change.py`, `test_dash_jira_change.py` | dedupe on the PAYM list (`test_in_review_keeps_the_exact_name_transition`, `test_in_progress_shows_via_label`); apply + cursor follows (`test_menu_rows_and_apply`); rollback (`test_needs_fields_rolls_back`, `test_transport_error_rolls_back`); `a` live search → ghost → TTL / restart / `H` (`test_live_search_debounced_single_request`, `test_ghost_matrix`, `test_hide_ghost`, `test_hidden_returns_when_ticket_changes`); bulk `s` / `a` confirm once, 3 requests (`test_multi_moves_all_after_one_confirm`, `test_bulk_picker`, `test_to_me_bulk_confirms_once`); `A` (`test_to_me_single`); settings (`test_ghost_ttl`, `test_done_window_starts_full_sync_once`) | - |
| 4 ticket detail modal | `sb-agents-jira.py`, `sb-agents-dash.py`, `fixtures/jira-editmeta-paym.json`, `test_dash_jira_modal.py` (+ `test_jira_board.py`, `test_jira_client.py`) | Enter opens (`test_enter_opens_modal_and_o_opens_browser`); seven editable fields, one PUT with `fields` + `update.labels` (`test_stage_everything_then_one_put`, `test_labels_add_and_remove`); read-only say so (`test_readonly_rows_flash`); Esc asks (`test_escape_with_pending_asks_and_can_stay`); status / assignee from inside (`test_status_menu_inside_modal`, `test_assign_to_me_key`); widget table (`test_widget_for_every_fixture_field`), body builder (`test_each_widget`, `test_no_field_in_both_sections`), paging (`test_brackets_move_between_cards`), click map (`test_click_map`) | - |
| 5 jobs / PRs bridge, dispatch | `sb-agents-jira.py`, `sb-agents-dash.py`, `sb-agents-helper.py`, `test_dash_jira_links.py` | job `[PAYM-2]` + PR title on the card with no manual step (`test_board_shows_badges_without_sidecar`); `L` (`test_link_then_unlink_manual`, `test_unlinking_auto_linked_job_remembers_it`); `n` → editor, `jiraLinks` + category on disk (`test_n_single_opens_prefilled_editor`, `test_launch_job_records_manual_jira_link`); `P` (`test_opens_linked_prs`); `J` (`test_jump_filters_jobs_and_returns`); `jira:none` (`test_tokens`); PRs-tab key filter (`test_build_pr_rows_matches_head_ref_key`); prompt with / without skill (`test_prompt_exact`, `test_prompt_with_skill_and_empty_bits`) | `cmd_archive`'s prune call has no direct CLI test (`prune_jira_links` itself is covered) |
| 6 prioritise, colour, presets, ergonomics | `sb-agents-jira.py`, `sb-agents-dash.py`, `test_jira_board.py`, `test_dash_jira_board.py` | pins hoist + persist (`test_c_t_p_plus_minus_hoist_and_persist`, `test_persistence_across_dashboards`); `F` sets + remembers (`test_pick_accumulates_and_replaces`, `test_preset_reapplied_on_start`); colouring in TUI + ANSI (`test_blocker_major_and_cursor`, `test_stale_and_old_ages`, `test_color_always`, `test_ansi_tones`); `x` re-flows incl. hscroll at 80 (`test_collapse_expand_and_layout`, `test_cursor_always_inside_slots_and_markers`); `S` edits statuses, file round-trips (`test_edit_statuses_round_trip_and_regroup`); every token (`test_type_and_prefix_form` … `test_is_tokens`); settings sub-screens (`test_stale_days_setting`, `test_card_lines_cycle_and_height`, `test_hide_empty_toggle`) | - |
| 7 watching, notifications, sprint, hygiene | `sb-agents-jira.py`, `sb-agents-dash.py`, `sb-agents-helper.py`, `scripts/sb-agents`, `test_cli_doctor_jira.py`, `test_dash_jira.py`, `CLAUDE.md` | `👁` + assignee, unwatch → ghost (`test_w_watches_then_unwatches_with_ghost`); exactly one notification with the URL (`test_status_change_notifies_once`, `test_throttle_per_ticket`); sprint join via agile + failure isolation (`test_sibling_sprint_posts_without_board_lookup`, `test_board_lookup_cached_for_next_ticket`, `test_failure_only_flashes_and_keeps_status`); lookup order (`test_own_active_sprint_skips_agile`); doctor report + `--fix` (`test_dead_links_reported_and_fixed`, `test_stale_ghosts_and_hidden_pruned`, `test_watched_missing_ticket_unwatched`); `link` writes `jiraLinks` (`test_link_is_idempotent_and_clears_unlink`) | - |

Two pre-existing suites, `test_attach_gate.py` and `test_notification_open.py`,
are not wired into `unit.test.ts`; they predate this branch and are outside
the plan's scope (noted, not changed).

### What remains

- **Manual live smoke** the plan asks for and an unattended step cannot do:
  `./sb agents`, `3`, arrow / Tab navigation, `e` on a card, `s` → In Review
  on a scratch ticket (watch for the sprint-join confirm and the `· added to
  <sprint>` flash), `a` with a typed name, `H` on the resulting ghost, `w` /
  `W` with a URL, one desktop notification after changing a watched ticket in
  the browser between two syncs, `./sb agents-cli doctor --no-fix` against the
  now-populated real cache (it should list the Jira rows or stay silent on a
  clean cache). Every real-site write in phases 1-7 was exercised only against
  `tests/sb-agents/fake_jira.py`.
- **Cosmetic in `./sb jira` text output**: the issue-type column is sized for
  short names, so `Improvement` runs into the priority column (seen in the
  live render: `PAYM-15098    Improvement Minor     149d …`). Not an acceptance
  bullet; a one-constant widening in `format_board_plain`.
- **Phase 1 "within 100 ms from cache"** has no automated check.
- **Branch lineage**: the branch sits on `feat/add-devin` (250 commits not on
  `main`). The plan's "one PR against `main`" either waits for `feat/add-devin`
  to land first or targets that branch; otherwise the PR carries the Devin
  dashboard work too.
- **§7 open questions still open** (none were decided during the chain):
  1 `Other` visible by default (built: visible, auto-hidden when empty);
  2 two-line card default (built: 2, pref `jira_card_lines`); 3 `n` prefers
  `/implement-ticket` over `/cb:tandem` (built that way); 4 no in-TUI
  transition screen for required fields (flash + `o`); 5 off-tab incremental
  cadence 600 s (built); 6 description cap for 500-ticket boards (not built;
  70 tickets ≈ 187 KB cache today).
- **Suggested next action**: one PR per the plan - `feat/NOTICKET-agents-jira-tab`
  against `main` once the lineage question above is settled; not opened by
  this chain (no push, no PR, no Jira / Slack writes were made).

## Status — 2026-10-09 — Jira `O` opens the current ticket

- The "open column" action is gone. `O` on the Jira tab now opens the
  ticket(s) marked current 🔥 (`jira-pins.json` → `current`) in the browser
  via `_action_jira_open_current`: URL from the cached issue, falling back to
  `<base>/browse/<KEY>`; no confirm. Flash: `Opened <KEY> in browser`, or
  `Opened N current ticket(s) in browser` when more than one is current, or
  `No current ticket - press c to mark one`. Footer reads `O=open current`;
  the help "Prioritise" row describes it.
- Tests: `OpenColumnTests` → `OpenCurrentTests` in
  `tests/sb-agents/test_dash_jira_board.py` (no current, one, many, fallback
  URL for an uncached key).
- Commits `dfe04bb` (test) and `304e296` (fix) on `feat/add-devin-jira-prs-to-agents`.

## Status — 2026-10-14 — Set Jira credentials from the dashboard

- Enter on the empty Jira tab (no `JiraClient` and no card under the cursor)
  starts `_settings_jira_credentials`: email prompt (prefilled), then a masked
  token prompt (link to id.atlassian.com API tokens; blank keeps the stored
  token). Saves via `_helper.save_jira_credentials` (`write_env_values`, so
  comments / other keys survive), rebuilds the client, forces a full sync.
  An email change replaces the cache (`perform_sync` only fetches `/myself`
  when identity is empty); a token-only change keeps it. When `JIRA_EMAIL` /
  `JIRA_API_TOKEN` are exported in the shell the flash warns they shadow `.env`.
- Settings › Jira › "Credentials (JIRA_EMAIL / JIRA_API_TOKEN in .env)" is the
  first Jira item; its value label shows `email · token set` and never the token.
- Empty-state text now ends with "press Enter to set them now". Exact flash
  strings `jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env` are unchanged.
- Editor: `mask=` on `_input_prompt` / `_edit_text` / `_draw_editor` draws
  `•` per char on the single-line row; Ctrl-Y flashes "Copy is off for secret
  fields".
- Tests: `tests/sb-agents/test_dash_jira_credentials.py` (registered in
  `unit.test.ts`); Down-key counts bumped in the settings-menu tests.
- Commits `f79499a`, `cb78ffd`, `24bd239`, `8e529ab`, `386825f`.

## Status — 2026-10-14 — tabs-row sort clicks; q confirm

- Before the credentials flow above, Enter on the empty-board placeholder
  fell through to the Jobs-tab Enter and launched a Devin job with the
  placeholder text as its prompt (one such stray session was stopped by
  hand); that is the bug the section above fixed.
- After the sort / group / auto options moved to the tabs row (`f323fd4`),
  the Jira sort click targets moved with them, and clicks on the title and
  tabs rows no longer reach the board body handler [419d4b8, 8467266,
  804d002].
- `q` on the Jira tab asks "Quit the dashboard?" like the Jobs tab; Esc
  clears a selection first, then asks [cb178c4, ccea55a].
  Test: `test_dash_jira_board.py` (`test_q_asks_before_quitting`).

## Status — 2026-10-14 — Jira tab redesign (Phase 2): grouped list replaces the kanban

Design and evidence: `docs/investigations/sb-agents-jira-tab-ui-review.md`
(Phase 1 review, Phase 2 proposal with the Shipped table). Branch
`feat/jira-tab-redesign`; the auto-commit loop in the working tree split each
step into several commits, so the ranges below (and
`tmp/sb-agents-jira-redesign/progress.md`) are the step boundaries.

Why: at 24-cell columns the kanban truncated 36–100 % of summaries, dropped
the ticket↔PR↔job badges first (D1/D2), moved columns under the cursor (G3) and
could not show `s`, `n` or `?` in an 80-column footer (D6). The dominant loop
(scan → pick → act) is a list loop, so §3.1 of this spec is superseded: the
status groups now stack vertically, one row per ticket, with fixed cells.

Per step:

1. `de529f8..3301b76` — ht golden-frame harness (`tests/sb-agents/ht_frames.py`,
   `jira_seed.py`, `shims/`, `test_dash_jira_frames.py`,
   `dash-jira-frames.test.ts`; goldens in `fixtures/jira-frames/`,
   `UPDATE_GOLDEN=1` re-pins). Pinned today's board first so every later step
   shows as a frame diff; `PinnedDefects` flips from "defect present" to
   "fixed" as steps land.
2. `88d6643..3c1d8e7` — badge order `↷ PR ⚙ ⚑ ◷ type priority`, skip-not-break
   drop rule, `(no PRs or jobs)` orphan row gone (D1 interim, D2, D3).
3. `1d88c89..d78755f` — `‹ ›` on the rule row (D4); Esc ladder selection →
   filter → expansion → quit (D5); Tab submits single-line prompts (D10);
   prompts blank the whole bottom row (D11); `F` Esc cancels, `c` clears
   (G13); responsive footer `footer_hints_text` with `?=help` always last
   (D6); `.` Actions menu on the Jira tab (`jira_action_entries`); help pages
   with `←/→`, closes only on Esc/q/?, wraps descriptions (D8).
4. `75e1973..a50f38c` — grouped list: `build_groups` / `flatten_rows` /
   `row_layout` / `row_segments` / `header_segments` / `links_cell` /
   `line2_segments` in `sb-agents-jira.py`; `jira_cursor` + `jira_scroll`
   replace the column state; `←/→` fold, `Tab` next group, `x` toggle; mouse
   on headers/rows/PR/⚙; `DEFAULT_COLUMNS` attention-first (progress,
   blocked, review, ready, stage, deploying, deployed, done, other); Stage /
   Deployed / Done / unmapped folded by default (`JIRA_DEFAULT_FOLDED`, pref
   `jira_collapsed_columns` unchanged); unmapped statuses one group each;
   card lines ∈ {1, 2}, default 1; expanded descriptions use the full width
   (G1 G2 G3 G8 G9 G10; D1/D2 final).
5. `61fffe4..e2b5ba1` — semantic tones (`JIRA_TONES`, monochrome mapping,
   `NO_COLOR` honoured dash-wide), `cell_width` = dash `char_width` rule and
   `👁` → `@who` (D13), title `N tickets · n in progress · n blocked` (G7),
   per-row `no PR` → header fact (G6), `!!!/!!/!` priority marks, `◷` only on
   stale rows (G4 G5); review fixes (Esc-then-`e` crash, word wrap on line 2,
   mandatory `@who`).
6. `e5029c4..99a7c47` — modal: Description before the custom fields (D7 G11);
   status menu omits the current status (D14); untouched `n` prompt closes
   without confirm (D15); Settings › Jira show values (D12); `./sb jira`
   renders the same rows (`format_list_plain`, `--width`, PR/job links from
   the on-disk caches) (D9); empty / error states say it once with context
   footers, `[Errno]` stripped, back-off and auth in the title (G12 G15).

Deliberately deferred: detail pane (curses-feasible; nothing in D1–D15 needs
it, `e` expands full-width instead), sticky headers / `g`+digit, the spare
row y = 3 (`MSG_Y` is dashboard-wide), occasional keys stay in `.` and `?`.

Verification: `npx vitest run --project sb-agents` 195/203; the 8 failures
pre-date the branch or come from the concurrent Slack sign-in / model-effort
work in the same tree (`--respect-workspace-trust`, `model=''/effort=''`
launch args, `_tab_focus` on SimpleNamespace shells, `ord("j")` in
`_handle_key`) and one environmental (`~/.claude` tag-icon prefs).
