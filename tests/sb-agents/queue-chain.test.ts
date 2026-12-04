import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const INTEGRATION = join(__dirname, "integration_queue_chain.py");

describe("sb-agents chain queued as a queue step, end to end", () => {
  // The real dashboard under ht, the real queue watcher, chain-watch.py and
  // the real chain runner, with a fake claude, in a temp root. Needs a PTY
  // (not the Bash sandbox).
  it("queues a chain, runs it as a step of the queue, and resumes a failed one", async () => {
    const { execaSync } = await import("execa");
    const { CLAUDE_JOB_DIR, TMUX, TMUX_PANE, ...env } = process.env;
    const result = execaSync(PYTHON, [INTEGRATION], {
      timeout: 420_000,
      env,
      extendEnv: false,
    });
    expect(result.stdout).toMatch(/ALL PASS|SKIP/);
  }, 430_000);
});
