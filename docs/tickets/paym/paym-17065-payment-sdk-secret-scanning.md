# PAYM-17065 — Scheduled deterministic secret scanning for payment-sdk-workspaces

**Ticket:** https://cloudbeds.atlassian.net/browse/PAYM-17065
**Repo:** [cloudbeds/payment-sdk-workspaces](https://github.com/cloudbeds/payment-sdk-workspaces)
**Status:** Ready for Development (planned 2026-07-15, not yet started)

## Goal

A recurring, **deterministic** scan of payment-sdk-workspaces for hardcoded
credentials/secrets. Constraints:

- No AI/LLM involvement — results must be reproducible run-to-run
- Runs in CI (GitHub-hosted runners), not on anyone's local machine
- Findings must actively reach the team (Slack), not sit in a dashboard

## Current state (verified 2026-07-15)

GitHub Advanced Security is **already enabled** on the repo:

| Setting | Status |
|---|---|
| Secret scanning | enabled |
| Push protection | enabled |
| Non-provider (generic) patterns | enabled |
| Validity checks | enabled |
| AI detection | enabled |

Despite that, there are **4 open, untriaged alerts** dating from 2026-06-03:

| Alert | Type | Validity |
|---|---|---|
| [#1](https://github.com/cloudbeds/payment-sdk-workspaces/security/secret-scanning/1) | npm Access Token | inactive |
| [#2](https://github.com/cloudbeds/payment-sdk-workspaces/security/secret-scanning/2) | Stripe Test API Secret Key | **active** |
| [#3](https://github.com/cloudbeds/payment-sdk-workspaces/security/secret-scanning/3) | npm Access Token | inactive |
| [#4](https://github.com/cloudbeds/payment-sdk-workspaces/security/secret-scanning/4) | npm Access Token | inactive |

Two gaps this plan closes:

1. **Nobody sees the alerts.** The four above sat unseen for ~6 weeks. Detection
   without notification is not a control.
2. **Coverage.** GitHub secret scanning matches recognizable token formats. It
   does not catch generic hardcoded passwords, DB connection strings with
   embedded credentials, or high-entropy values assigned to
   credential-suggestive variable names.

## Plan

### Phase 0 — one-time triage (human)

- Rotate/revoke the active Stripe test key (alert #2); confirm the npm tokens
  are dead; resolve all 4 alerts in the GitHub Security tab.
- Record the gitleaks fingerprints of these historical findings for the
  baseline in Phase 1 — they live in git history permanently, so every future
  full-history scan will re-find them unless baselined.

### Phase 1 — scheduled gitleaks workflow

New workflow `.github/workflows/secret-scan.yml` in payment-sdk-workspaces
(the repo already has 13 workflows; this follows the same conventions):

- **Triggers:** daily cron + `workflow_dispatch` for on-demand runs.
- **Scanner:** the [gitleaks](https://github.com/gitleaks/gitleaks) **binary
  directly** — pinned version, checksum-verified download. Deliberately *not*
  `gitleaks-action`, which requires an org license key (`GITLEAKS_LICENSE`);
  the CLI is MIT-licensed and free.
- **Scope:** full git history (`actions/checkout` with `fetch-depth: 0`), so
  secrets buried in old commits are covered, not just the working tree.
- **Config:**
  - `.gitleaks.toml` — extends the default ruleset; allowlists for test
    fixtures and documented-fake values.
  - `.gitleaksignore` — fingerprints of Phase 0 historical findings, so only
    *new* findings fail the scan.
- **On findings:** the job fails (red in Actions + GitHub email notification)
  and a step posts a redacted summary — file, line, rule ID, never the secret
  value — to Slack via an incoming-webhook URL stored as a repo Actions secret.

### Phase 2 — surface native GHAS alerts on the same schedule

Second job in the same workflow:

- Queries `GET /repos/cloudbeds/payment-sdk-workspaces/secret-scanning/alerts?state=open`
  and posts a summary to Slack if any are open.
- **Auth caveat:** the default Actions `GITHUB_TOKEN` cannot read
  secret-scanning alerts. Needs a fine-grained PAT (or org GitHub App token)
  with *Secret scanning alerts: read*, stored as a repo Actions secret.

This makes the native GitHub detection actionable — alerts can no longer sit
unseen.

### Phase 3 — PR gate (optional hardening)

- Add a `pull_request` trigger running gitleaks against the PR diff, blocking
  merge on new findings.
- Push protection already blocks known provider tokens at push time; this adds
  the generic password/entropy coverage on top.
- Recommend enabling only after the Phase 1 allowlist settles, to avoid
  false-positive merge friction.

## Acceptance criteria

- Daily scheduled workflow runs gitleaks against full history on GitHub-hosted
  runners; green when clean, red on new findings.
- Findings notifications reach Slack with secret values redacted.
- The 4 existing GHAS alerts are triaged/resolved and baselined.
- Open GHAS alerts are surfaced to Slack on the same schedule.
- No AI/LLM components; scan results are reproducible run-to-run.

## Open decisions

- Which Slack channel/webhook receives notifications (e.g. #payments_devs vs a
  dedicated private alerts channel).
- Who owns triage of new findings.
- When to enable the Phase 3 PR gate.

## Out of scope / rejected approaches

- **Claude cloud routine (AI-driven scan)** — built first, rejected: not
  deterministic, and blocked on GitHub repo access for the cloud environment
  anyway. The routine (`trig_01B9L5D6xhuMAY81UFThzeqK`) is disabled.
- **Local cron/scripts** — explicitly excluded; must not depend on any
  developer's machine.
