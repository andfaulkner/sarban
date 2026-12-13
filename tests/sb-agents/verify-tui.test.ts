import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const VERIFY_TUI = join(__dirname, "verify_tui.py");
const VERIFY_TUI_TESTS = join(__dirname, "test_verify_tui.py");

describe("sb-agents verify-tui", () => {
  it("seed, cell diff, region and golden-update unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [VERIFY_TUI_TESTS]);
    expect(result.stderr).toContain("OK");
  }, 30_000);

  // Runs the real dashboard under `ht`, so it needs a PTY (not the Bash sandbox).
  // After an intended visual change, update the goldens with the /verify-tui skill.
  it("the Jobs tab tour matches its golden frames at 80, 120 and 200 columns", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [VERIFY_TUI], { reject: false, timeout: 180_000 });
    if (result.exitCode === 2 && result.stderr.includes("ht not installed")) {
      return;
    }
    expect(result.exitCode, `${result.stdout}\n${result.stderr}`).toBe(0);
  }, 180_000);
});
