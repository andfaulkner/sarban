---
paths:
  - "**/*.sh"
  - "scripts/**"
---

# Shell Scripts

- Use POSIX-compatible tools by default (no `grep -P` on macOS); prefer `grep -E` or `perl`
- Watch for `set -euo pipefail` interactions with pipes (e.g., `sed`) — test failure paths explicitly
- Always test regex patterns against the actual target file before committing
