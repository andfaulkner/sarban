import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const INTEGRATION = join(__dirname, "integration_trust.py");

describe("sb-agents: Claude Code's trust prompt from the dashboard, end to end", () => {
  // The real dashboard under ht in an untrusted temp folder, with a stand-in
  // claude: starting a job opens Claude Code's trust question on the
  // dashboard's terminal; no cancels the launch, yes starts the job, and a
  // trusted folder is not asked about again. Needs a PTY (not the Bash
  // sandbox).
  it("asks before a job starts, and starts it after a yes", async () => {
    const { execaSync } = await import("execa");
    const { CLAUDE_JOB_DIR, TMUX, TMUX_PANE, ...env } = process.env;
    const result = execaSync(PYTHON, [INTEGRATION], {
      timeout: 150_000,
      env,
      extendEnv: false,
    });
    expect(result.stdout).toMatch(/ALL PASS|SKIP/);
  }, 160_000);
});
