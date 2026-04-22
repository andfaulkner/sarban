---
name: update-translations
description: >
  Add new translation keys to mfd-translations via the Crowdin sync workflow.
  TRIGGER PROACTIVELY when: (1) you add or modify code that introduces new lang() calls
  with keys that may not exist in mfd-translations yet, (2) a CI translation check fails
  with missing keys, (3) a PR has missing translation key errors, or (4) the user asks
  to add translations. Never commit directly to mfd-translations — always use this workflow.
argument-hint: "[repo-name] [--pr] [--keys key1,key2]"
---

# Update Translations

Add new translation keys to `mfd-translations` by triggering the Crowdin sync workflow in `cloudbeds/mfd-lang`. This is the proper way to add translations — never commit directly to `mfd-translations` as Crowdin syncs will overwrite manual changes.

## How It Works

1. **Extract** — Find `lang('...')` calls in source code that reference keys missing from the current translations
2. **Confirm** — Show the user the keys and English values to be added
3. **Trigger** — Dispatch the `sync-translations.yaml` workflow in `cloudbeds/mfd-lang`
4. **Monitor** — Watch the workflow run until completion

## Arguments

- `[repo-name]` — Repo to scan for missing keys (e.g. `mfd-folio`, `mfd-payments`). Defaults to scanning all selected repos.
- `--pr` — Create a PR in mfd-translations instead of pushing directly to dev
- `--keys key1,key2` — Manually specify keys instead of auto-extracting from code
- `--commit-message "..."` — Custom commit message (default: auto-generated)

## Step 1: Determine Which Keys to Add

### If `--keys` was provided:
Use the explicitly provided keys. You still need English values — check if they exist in the source code as comments next to `lang()` calls, or ask the user.

### If scanning a repo:
1. Download the current en_US.json from the devbox CDN:
   ```bash
   curl -s -o "$TMPDIR/en_US.json" https://cb-front-devbox.cloudbeds-dev.com/mfd-translations/branches/dev/en_US.json
   ```

2. Find all `lang('...')` calls in the target repo's source code:
   ```bash
   grep -roh "lang('[^']*')" repos/<repo>/src/ | sort -u
   ```

3. Extract just the keys and check which are missing from en_US.json:
   ```bash
   # Extract keys
   grep -roh "lang('[^']*')" repos/<repo>/src/ | sed "s/lang('//;s/')//" | sort -u > "$TMPDIR/used_keys.txt"

   # Find missing keys
   while IFS= read -r key; do
     if ! jq -e --arg k "$key" '.[$k]' "$TMPDIR/en_US.json" > /dev/null 2>&1; then
       echo "$key"
     fi
   done < "$TMPDIR/used_keys.txt"
   ```

4. For each missing key, try to find an English value:
   - Check if there's a comment next to the `lang()` call: `lang('key') // English value`
   - Check if the key name is descriptive enough to derive a value (e.g., `payments/pending` → `Pending`)
   - Ask the user for any keys where the English value isn't clear

## Step 2: Confirm with User

Show a table of keys and English values. Ask the user to confirm before proceeding.

Example:
```
Found 3 missing translation keys:

| Key                              | English Value                                    |
|----------------------------------|--------------------------------------------------|
| payments/authorization_captured  | Authorization captured                           |
| payments/authorization_voided    | Authorization voided                             |
| payments/pending                 | Pending                                          |

Commit message: "feat(translations): add authorization widget translation keys"

Shall I trigger the Crowdin sync workflow?
```

## Step 3: Trigger the Workflow

The workflow is at `cloudbeds/mfd-lang`, file `sync-translations.yaml`.

```bash
# Build the english_strings_json input
ENGLISH_JSON='{"key1":"Value 1","key2":"Value 2"}'

# Trigger the workflow
gh workflow run sync-translations.yaml \
  --repo cloudbeds/mfd-lang \
  --ref main \
  -f target=frontend \
  -f commit_message="feat(translations): <description>" \
  -f create_pr=<true|false> \
  -f english_strings_json="$ENGLISH_JSON"
```

### Input reference:
| Input | Type | Description |
|-------|------|-------------|
| `target` | `frontend` or `backend` | Use `frontend` for mfd-translations, `backend` for mfd |
| `commit_message` | string | Commit message for the translation update |
| `create_pr` | boolean | `true` to create PR, `false` to push directly to dev |
| `english_strings_json` | JSON string | `{"key": "English value"}` pairs |

## Step 4: Monitor the Workflow

```bash
# Get the latest run
sleep 3
RUN_ID=$(gh run list --repo cloudbeds/mfd-lang --workflow sync-translations.yaml --limit 1 --json databaseId --jq '.[0].databaseId')

# Watch it
gh run watch "$RUN_ID" --repo cloudbeds/mfd-lang
```

Report the result to the user. If it succeeded, the keys are now on the `dev` branch of `mfd-translations` and will be available in the devbox CDN shortly (the `on-push-to-dev` workflow builds and uploads automatically).

## Important Notes

- **Never manually edit `mfd-translations/lang/en_US.json`** — Crowdin syncs will overwrite your changes. Always use this workflow.
- The workflow pushes new keys to Crowdin first, then pulls all translations back. This ensures the keys persist across future Crowdin syncs.
- The devbox CDN (`cb-front-devbox.cloudbeds-dev.com/mfd-translations/branches/dev/en_US.json`) is updated by the `on-push-to-dev` workflow that triggers when the sync workflow pushes to dev.
- For the keys to reach production, mfd-translations needs a release (version bump + deploy to main).
