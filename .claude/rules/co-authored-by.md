Every git commit must include a `Co-Authored-By` trailer. Use two `-m` flags to add it as a separate paragraph:

```bash
git commit -m "type: description" -m "Co-Authored-By: Claude <noreply@anthropic.com>"
```

This applies to all commits — direct, from skills, from subagents, from any commit path. Never omit it.
