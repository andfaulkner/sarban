import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

process.env.SB_DEVIN = "1";

const SCRIPTS_DIR = join(__dirname, "..", "..", "scripts");
const PANEL = join(SCRIPTS_DIR, "sb-agents-panel.py");
const UNIT = join(__dirname, "test_panel.py");
const INTEGRATION = join(__dirname, "integration_panel.py");
const DASH_UNIT = join(__dirname, "test_dash_panel.py");

describe("sb-agents side panel host", () => {
  it("passes py_compile", async () => {
    const { execaSync } = await import("execa");
    execaSync(PYTHON, ["-m", "py_compile", PANEL]);
  });

  it("backend unit tests pass (fake tmux runner)", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [UNIT]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("dashboard panel behaviour unit tests pass (fake backend)", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_UNIT]);
    expect(result.stderr).toContain("OK");
  });

  it("host integration scenarios pass (private tmux socket + PTY client)", async () => {
    const { execaSync } = await import("execa");
    // Run as if outside tmux, so nothing reads or targets the caller's server.
    const { TMUX, TMUX_PANE, ...env } = process.env;
    const result = execaSync(PYTHON, [INTEGRATION], {
      timeout: 300_000,
      env,
      extendEnv: false,
    });
    expect(result.stdout).toMatch(/ALL PASS|SKIP/);
  }, 310_000);
});
