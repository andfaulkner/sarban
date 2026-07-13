---
name: launch-frontend
description: >
  Start the MFE Docker development environment (mfd-docker-frontend).
  TRIGGER when: user wants to start frontend containers, launch the local dev environment,
  start MFEs locally, or bring up the Docker frontend services.
when_to_use: >
  start frontend, launch frontend, start docker frontend, start MFEs,
  bring up containers, start dev environment, run frontend locally
allowed-tools: ['Bash']
tools:
  - Bash
---

# Launch Frontend Dev Environment

Start the MFE Docker development environment using `mfd-docker-frontend`.

## What to Do

Run the workspace CLI launch command:

```bash
cd /Users/andrew.faulkner/projects/cloudbeds && ./cb launch-frontend
```

This script handles everything automatically:
1. Checks if `repos/mfd-docker-frontend` exists
2. If missing, clones it from `cloudbeds/mfd-docker-frontend` via `gh`
3. If freshly cloned or no `docker-compose.yml` exists, runs `./mfe setup` (interactive app selector — pass control to the user)
4. If already set up, runs `./mfe start` to bring up containers in detached mode

## Important Notes

- The `./mfe setup` flow is interactive — the user must select which MFEs to run. Do NOT try to automate this; let the script hand off to the user's terminal.
- `./mfe start` runs `docker compose up -d` (detached). Use `docker compose logs -f` to view output.
- After launch, verify containers are running with: `docker ps --format '{{.Names}} {{.Status}}' | grep mfd`
- If the user wants to reconfigure which MFEs run, tell them to run `./mfe setup` directly inside `repos/mfd-docker-frontend/`.
