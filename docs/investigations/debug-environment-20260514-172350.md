# Debug-environment investigation — 20260514-172350

**Invoked:** `./cb fix-environment --url https://hotels.cloudbeds-stage.com/connect/177070#/vcc-import`
**Failing URL:** https://hotels.cloudbeds-stage.com/connect/177070#/vcc-import
**Timestamp:** 2026-05-14T21:23:50Z

## Phase 1 report (deterministic checks)

```
PASS: Docker daemon is running
PASS: 10 mfd-* containers running
SKIP: URL does not map to an mfd-* container; skipping
PASS: Docker network 'traefik' exists
PASS: Traefik container 'traefik' is running
PASS: Traefik is attached to the 'traefik' network
PASS: All running mfd-* containers are on the traefik network
PASS: No rspack build errors detected in running containers
PASS: URL responds with HTTP 301 — environment is healthy
```

## Phase 2 findings

_Populated by Claude below._

