import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const INTEGRATION = join(__dirname, "integration_queue_park.py");

describe("sb-agents park in a queue (Q), end to end", () => {
  // The real dashboard under ht, the real queue watcher, a fake claude and
  // fake job processes in a temp root. Needs a PTY (not the Bash sandbox).
  it("parks jobs, runs the queue to its end and keeps the queue's name", async () => {
    const { execaSync } = await import("execa");
    const { CLAUDE_JOB_DIR, TMUX, TMUX_PANE, ...env } = process.env;
    const result = execaSync(PYTHON, [INTEGRATION], {
      timeout: 300_000,
      env,
      extendEnv: false,
    });
    expect(result.stdout).toMatch(/ALL PASS|SKIP/);
  }, 310_000);
});
