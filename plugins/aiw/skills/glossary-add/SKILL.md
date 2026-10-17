---
name: glossary-add
description: >
  Add a missing term, acronym or product name to the workspace glossary
  (docs/GLOSSARY.md), researching the Cloudbeds-internal definition first when
  the user did not supply one, and keeping the file sorted and parseable via the
  bundled script. TRIGGER when: the user says "add X to the glossary", "define X
  in the glossary", "the glossary is missing X", agrees to the offer
  /aiw:glossary-search makes after a miss, or asks to record a term they just
  learned. NOT for looking terms up (use /aiw:glossary-search).
argument-hint: <term> [-- definition]
---

# Glossary add

Add one entry to `docs/GLOSSARY.md` in the ai-workspace root. All file edits go
through the script so the Definitions section stays sorted, headings stay
unique and the Acronyms table keeps valid anchors:

```
python3 plugins/aiw/scripts/glossary.py search --exact <term>
python3 plugins/aiw/scripts/glossary.py add --term "<Heading>" [--acronym ABBR]... (--body "<md>" | --body-file <path> | --wip) [--replace]
python3 plugins/aiw/scripts/glossary.py check
```

## Steps

1. **Check it is really missing.** Run `search --exact <term>` (also try the
   expansion if the user gave an acronym, and vice versa). If an entry exists,
   show it and stop — unless the user asked to improve it, in which case the
   new body replaces the old with `--replace`, keeping anything from the old
   entry that is still true.
2. **Get the definition.** If the user supplied one, use it. Otherwise research
   it and cite the sources in the entry:
   - Unblocked `context_research` (effort `low`, bump to `medium` if the first
     pass is thin) for the Cloudbeds-internal meaning — Confluence pages, Slack
     rollout channels, Jira epics, PRs.
   - `grep` this workspace's `docs/` and the repos under `repos/` for the term:
     LaunchDarkly flag keys, class/hook names, Jira keys, investigation notes.
   - Only when there is no Cloudbeds-specific meaning, fall back to the generic
     industry/engineering meaning and say so in the body.
   If nothing credible turns up, add the entry with `--wip` and tell the user —
   never invent a definition.
3. **Write the entry in the glossary's house style.** Look at two or three
   neighbouring entries first. Heading is `Term (ABBR)` — e.g. `Pay by Link
   (PBL)`, `myfrontdesk (MFD)` — with the casing the team uses. Body:
   - First paragraph: one or two plain sentences saying what it is and, when
     relevant, what Cloudbeds sells/uses it for.
   - Then, only where they apply, short bullets: **Provider/partner**, **How it
     works / guest or user flow**, **Rollout / status** (dates, Jira keys,
     Slack channel), **LD flags**, **Code touchpoints** (repo + identifier),
     **References** (Confluence page, help-center article, local
     `docs/…` notes). Markdown links for every external reference.
   - No markdown headings inside the body (the script rejects them), no
     images, no self-links to the Confluence glossary page.
   Put the body in a temp file and pass `--body-file`, so quoting is not an
   issue.
4. **Add it.** Run `add --term "<Heading>" --body-file <tmp>` plus one
   `--acronym ABBR` per acronym the heading introduces (the script writes the
   Acronyms row linking to the entry; use `--acronym HTS="Hopper Technology
   Solutions"` when the row's label should differ from the heading). Exit code 2 means the heading or one of
   its aliases already exists — go back to step 1 instead of forcing
   `--replace`.
5. **Verify and report.** Run `check` (must print no `!` lines), then show the
   user the new entry (`search --exact <term>`) and mention it is uncommitted
   in `docs/GLOSSARY.md`. Do not commit unless asked.

## Notes

- The glossary was seeded from the Confluence ONBOARD Glossary
  (`https://cloudbeds.atlassian.net/wiki/spaces/ONBOARD/pages/3242000525/Glossary`).
  When the user wants the new term on Confluence too, say that this skill only
  writes the local file and offer to draft the Confluence paragraph.
- Several entries can be added in one go: repeat steps 1–4 per term, then run
  `check` once.
