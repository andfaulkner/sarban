import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const INTEGRATION = join(__dirname, "integration_saved_views.py");

describe("sb-agents saved views (save ^S / load ^L), end to end", () => {
  // The real dashboard started through scripts/sb-agents inside the side panel
  // host (real tmux, private socket), keys and mouse clicks typed into the tmux
  // client. Needs a PTY (not the Bash sandbox); prints SKIP without tmux 3.2+.
  it("saves a second view by keys and by mouse, and both boxes list and count it", async () => {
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
