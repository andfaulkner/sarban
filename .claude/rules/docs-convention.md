# Documentation Conventions

Never create directories under docs/ outside the established structure: `docs/tickets/{project}/`, `docs/reference/`, `docs/investigations/`, `docs/todos/`, `docs/prompts/`. In particular, do not create plugin-specific directories like `docs/superpowers/` or `docs/plans/`. Prompt chain files go in `docs/prompts/` using the format `{ticket-id}-{yyyy-mm-dd}-prompt.md` (omit ticket ID if none applies).

Implementation plans and documents about a Jira ticket (or set of tickets) go in `docs/tickets/` under a subdirectory matching the lowercase Jira project code, using the filename format:

```
docs/tickets/[project]/[project]-[ticket-number]-[short-description-in-dash-case].md
```

- **Project code**: lowercase (e.g., `proj`, `web`, `common`)
- **Ticket number**: numeric only, no prefix repetition
- **Description**: short, dash-case summary of the work

Examples:
- `docs/tickets/proj/proj-1234-add-authorization-drawer.md`
- `docs/tickets/web/web-8901-fix-method-selector.md`
- `docs/tickets/common/common-4567-migrate-query-cache-to-v2.md`

For documents covering multiple tickets from the same project, use the primary ticket ID or a descriptive name following the same format.
