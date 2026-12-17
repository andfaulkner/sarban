import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

process.env.SB_DEVIN = "1";

const INTEGRATION = join(__dirname, "integration_setup.py");

describe("sb-agents setup from the dashboard, end to end", () => {
  // The real dashboard under ht in temp folders: the Setup button runs a stub
  // setup in a git repo, then the real setup-project.sh makes an empty folder
  // a polyrepo workspace through its repo selector. Needs a PTY (not the Bash
  // sandbox).
  it("runs setup from the empty job area and comes back set up", async () => {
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
