import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const INTEGRATION = join(__dirname, "integration_stuck.py");

describe("sb-agents stuck jobs (W), end to end", () => {
  // The real dashboard under ht and two fake jobs, each a real process tree
  // with a hung background shell, in a temp root. Needs a PTY (not the Bash
  // sandbox).
  it("shows stuck jobs, takes each answer and stops a hung command by the setting", async () => {
    const { execaSync } = await import("execa");
    const { CLAUDE_JOB_DIR, TMUX, TMUX_PANE, ...env } = process.env;
    const result = execaSync(PYTHON, [INTEGRATION], {
      timeout: 240_000,
      env,
      extendEnv: false,
    });
    expect(result.stdout).toMatch(/ALL PASS|SKIP/);
  }, 250_000);
});
