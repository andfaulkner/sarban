# Payments Monthly Shareout Prep

permissions: auto

## 1 — Gather my commits across all workspace repos

model: haiku
effort: low

You are step 1 of a chain preparing material for the payments monthly shareout (last one was 2026-06-17). Your working directory is the ai-workspace root. Data window: **2026-06-17 through today**.

Create the file `docs/investigations/payments-shareout-2026-07-prep.md` (overwrite it if it already exists) with:

- An H1: `Payments Monthly Shareout Prep — activity since 2026-06-17`
- An intro paragraph stating the data window (2026-06-17 → today's date), that the author under review is Andrew Faulkner (andrew.faulkner@cloudbeds.com), and that later chain steps append sections to this file.

Then read `.claude/selected-repos.txt`. Each line is a repo name N whose checkout lives at `repos/N`. For each repo, plus the top-level ai-workspace repo itself (the current directory):

1. Run `git -C repos/N fetch --all --quiet` first so remote branches are current. If a fetch fails (auth/network), continue with local data and note the failure in the doc.
2. Run: `git -C repos/N log --all --no-merges --author="andrew.faulkner@cloudbeds.com" --since=2026-06-17 --date=short --pretty='%h %ad %s'`
3. Deduplicate commits that appear on multiple branches (same hash counts once).

Append an H2 section titled `Commits by repo` containing one H3 subsection per repo that has commits, listing each commit as `hash date subject` verbatim (do not rewrite or summarize subjects). After the subsections, add a single line listing repos checked that had zero commits, so coverage is auditable.

Do not analyze or filter anything in this step — raw collection only. Finish by reporting the doc path and total commit count.

-----[NEXT_PROMPT]-----

## 2 — Gather my PRs across the cloudbeds org

model: haiku
effort: low

You are step 2 of a chain preparing material for the payments monthly shareout. Working directory is the ai-workspace root. Data window: **2026-06-17 through today**.

The doc `docs/investigations/payments-shareout-2026-07-prep.md` was created by step 1. If it does not exist, create it with an H1 `Payments Monthly Shareout Prep — activity since 2026-06-17` and a note that the commit-gathering step did not run.

Gather all pull requests authored by me across the cloudbeds GitHub org that are relevant to the window. Run both searches and union the results (dedupe by URL):

1. `gh search prs --author=@me --owner=cloudbeds --created=">=2026-06-17" --limit 200 --json repository,number,title,state,url,createdAt,closedAt`
2. `gh search prs --author=@me --owner=cloudbeds --merged-at=">=2026-06-17" --limit 200 --json repository,number,title,state,url,createdAt,closedAt`

The second search catches PRs created before the window but merged during it. If `--json` fields are rejected, fall back to the default output plus `gh pr view` for details.

Append an H2 section titled `Pull requests` to the doc: group PRs by repo, and for each PR list title, number, state (open / merged / closed), created date, merged date if any, and URL. Keep titles verbatim. Do not filter by importance — raw collection only.

Finish by reporting the total PR count and how many are merged vs open.

-----[NEXT_PROMPT]-----

## 3 — Extract current shareout deck contents

model: sonnet
effort: low

You are step 3 of a chain preparing material for the payments monthly shareout. Working directory is the ai-workspace root.

The current WIP shareout deck is a Google Slides presentation:
- URL: https://docs.google.com/presentation/d/1bNT9CIp3RRD0zb9hj0id1EB7US2U4-3w3_Ir-2YX-NM/edit
- Drive file ID: `1bNT9CIp3RRD0zb9hj0id1EB7US2U4-3w3_Ir-2YX-NM`

Read the deck's current contents. Preferred path: use ToolSearch to load `mcp__claude_ai_Google_Drive__read_file_content` (and `mcp__claude_ai_Google_Drive__get_file_metadata`) and read the file by ID — Slides exports as plain text with one block per slide. Fallback if the Google Drive MCP is unavailable in this session: use the claude-in-chrome browser tools (load via ToolSearch, call tabs_context_mcp first, open the URL in a new tab) and read each slide. If both paths fail, append the section anyway stating the deck could not be read and why, then finish — do not fail the chain.

Append an H2 section titled `Current deck contents` to `docs/investigations/payments-shareout-2026-07-prep.md` containing a slide-by-slide summary: slide number, slide title, and the bullets/content already present. Be faithful — later steps use this to avoid proposing duplicates. Note explicitly which slides (if any) already cover work done after 2026-06-17.

Read-only with respect to the deck: do not edit the presentation.

-----[NEXT_PROMPT]-----

## 4 — Curate changes worth reporting to upper management

model: opus
effort: medium

You are step 4 of a chain preparing material for the payments monthly shareout. Working directory is the ai-workspace root.

Read `docs/investigations/payments-shareout-2026-07-prep.md` in full. It contains raw commits by repo, raw PRs, and a summary of the current shareout deck. Work only from what is in the doc — do not invent items, and do not re-run the gathering.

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

## 5 — Propose final deck changes

model: opus
effort: high

You are step 5 (final) of a chain preparing material for the payments monthly shareout. Working directory is the ai-workspace root.

Read `docs/investigations/payments-shareout-2026-07-prep.md` in full — especially the deck-contents summary and the shortlist section. Work only from the doc.

Append a final H2 section titled `Proposed deck changes` — a concrete, actionable proposal for edits the user should make to the shareout deck (https://docs.google.com/presentation/d/1bNT9CIp3RRD0zb9hj0id1EB7US2U4-3w3_Ir-2YX-NM/edit). Do NOT edit the deck itself; this is a proposal for a human to apply.

Produce a numbered list of proposed edits. For each:

1. **Where**: the target slide (reference existing slides by number/title from the deck summary), or "new slide, after slide X"
2. **Proposed content**: a suggested slide title and 2-4 bullet points, written final-draft quality for a non-technical executive audience — outcomes and impact, not implementation. No repo names, ticket numbers, or engineering jargon in the slide copy itself.
3. **Why it earns the spot**: one line
4. **Sources**: PR/commit links (these go in the proposal for the user's reference, not on the slide)

Also include, where applicable:

- An `Update or remove` subsection for existing deck content that is stale or superseded
- A `Left out` subsection restating what was deliberately excluded (from the shortlist's Excluded list, plus anything you'd cut further) with reasons

End your final message with the doc path and a 3-5 line executive summary of the month so the user gets the headline without opening the file.
