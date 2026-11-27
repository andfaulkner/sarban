import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const SCRIPTS_DIR = join(__dirname, "..", "..", "scripts");
const ATTACH = join(SCRIPTS_DIR, "sb-agents-attach.py");
const GATE_TESTS = join(__dirname, "test_attach_gate.py");
const INTEGRATION = join(__dirname, "integration_attach.py");

describe("sb-agents-attach supervisor", () => {
  it("passes py_compile", async () => {
    const { execaSync } = await import("execa");
    execaSync(PYTHON, ["-m", "py_compile", ATTACH]);
  });

  it("gate state machine unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [GATE_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("supervisor integration scenarios pass (PTY + fake claude)", async () => {
    const { execaSync } = await import("execa");
    // Inside tmux the supervisor reads the caller's pane to settle ←, which
    // breaks the direct-Devin scenarios; run them as if outside tmux.
    const { TMUX, TMUX_PANE, ...env } = process.env;
    const result = execaSync(PYTHON, [INTEGRATION], {
      timeout: 120_000,
      env,
      extendEnv: false,
    });
    expect(result.stdout).toContain("ALL PASS");
  }, 130_000);
});
