---
name: glossary-search
description: >
  Look up a Cloudbeds / MFD term, acronym or product name in the workspace
  glossary (docs/GLOSSARY.md, seeded from the Confluence ONBOARD Glossary) and
  answer from it. Falls back to the workspace docs, the repos and Unblocked when
  the glossary has no entry, and then offers /aiw:glossary-add so the gap gets
  filled. TRIGGER when: the user asks "what is X", "what does X stand for",
  "what's X", "define X", "X meaning", or uses an unfamiliar Cloudbeds acronym
  (CFAR, ARI, MMPA, PBL, BET, GX, …) and wants it explained.
argument-hint: <term or acronym>
---

# Glossary search

Answer "what is X?" from the workspace glossary first, so the answer is the one
the team already agreed on. The glossary lives at `docs/GLOSSARY.md` in the
ai-workspace root; the deterministic part is the bundled script:

```
python3 plugins/aiw/scripts/glossary.py search <term…> [--exact] [--json]
python3 plugins/aiw/scripts/glossary.py list [--acronyms]
```

`search` prints every entry whose heading or alias matches (e.g. `3ds`, `3d
secure` and `3D Secure (3DS)` all hit the same entry), then entries that only
mention the term in their body, then matching Acronyms-table rows. Exit code 1
means nothing matched.

## Steps

1. Run `search` with the user's term (all of it; the script normalizes case and
   whitespace). Run it from the ai-workspace root. If the user gave several
   terms, run one search per term.
2. **Hit on heading/alias:** answer with the entry — quote or tightly paraphrase
   its body, keep its links, and name the heading so the user can find it in
   the file. Do not pad the answer with things the entry does not say. If the
   body is `[WIP on the Confluence page — no definition yet.]`, say so and go to
   step 4.
3. **Body-only or acronym-only hits:** the term appears inside other entries.
   Show those entries' headings and the sentence(s) that mention the term, and
   say there is no dedicated entry. Continue with step 4.
4. **No usable entry:** find the answer elsewhere, in this order, and say which
   source it came from:
   - `grep` the workspace `docs/` folder and the repos under `repos/` for the
     term (code identifiers, lang keys, PR/investigation notes).
   - Unblocked `context_research` (effort `low`) for the Cloudbeds-internal
     meaning — Confluence, Slack, Jira. Prefer internal meaning over the generic
     industry one when they differ; give both if the generic one matters.
   Then end with: "The glossary has no entry for X — want me to add this with
   `/aiw:glossary-add`?" If the user already asked to add missing terms, invoke
   `/aiw:glossary-add` directly with the term and the definition you found.
5. If the term is ambiguous in Cloudbeds (e.g. `CI` = CodeIgniter or continuous
   integration, `BE` = backend or Booking Engine, `GA` = general availability or
   Google Analytics) give every meaning the glossary lists and say which one
   fits the user's context.

## Notes

- Never answer from memory when the glossary has an entry; the entry wins.
- Don't edit `docs/GLOSSARY.md` here — that is `/aiw:glossary-add`'s job, and it
  keeps the file sorted and parseable.
- `search --json` is for other skills or scripts that want structured output.
