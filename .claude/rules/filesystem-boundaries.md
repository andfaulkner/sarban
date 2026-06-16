---
description: Filesystem access boundaries — enforced by sandbox denyRead, this rule provides the intent.
---

Never access credential stores (~/.ssh, ~/.aws, ~/.gnupg, ~/.password-store, ~/.config/gh, ~/.netrc, ~/.git-credentials) or system directories (/System, /Library, ~/Library, /private, /usr except /usr/local, /bin, /sbin, /etc). Only modify files under ~/Desktop, ~/Downloads, ~/projects, ~/Documents, and ~/scripts. If asked to access a forbidden path, refuse with a one-line explanation.
