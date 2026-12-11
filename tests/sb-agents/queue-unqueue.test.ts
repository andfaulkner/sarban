import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const INTEGRATION = join(__dirname, "integration_queue_unqueue.py");

describe("sb-agents x and X on queue rows, end to end", () => {
  // The real dashboard under ht, the real queue watcher, a fake claude and
  // fake job processes in a temp root. Needs a PTY (not the Bash sandbox).
  it("deletes with x and takes a row out as a paused job with X", async () => {
    const { execaSync } = await import("execa");
    const { CLAUDE_JOB_DIR, TMUX, TMUX_PANE, ...env } = process.env;
    const result = execaSync(PYTHON, [INTEGRATION], {
      timeout: 180_000,
      env,
      extendEnv: false,
    });
    expect(result.stdout).toMatch(/ALL PASS|SKIP/);
  }, 190_000);
});
