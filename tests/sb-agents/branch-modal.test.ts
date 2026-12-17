import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const INTEGRATION = join(__dirname, "integration_branch_modal.py");

describe("sb-agents branch name and branch modal, end to end", () => {
  // The real dashboard under ht, started in a temp git repo (main, a feature
  // branch, a remote branch, two tags) on a temp root. Needs a PTY (not the
  // Bash sandbox).
  it("opens the modal from the branch name, sorts, lists tags, switches and merges", async () => {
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
