import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const UNIT = join(__dirname, "test_dash_setup.py");

// Sarban setup in the dashboard (docs/todos/todo-sarban-project-setup.md,
// Part 6): the Setup / Rerun setup button, its menu entries, _choice_dialog,
// the block in the empty job area and the setup flow.
describe("sb-agents dashboard setup", () => {
  it("button, menus, colour, choice dialog and setup flow unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [UNIT], { timeout: 120_000 });
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  }, 130_000);
});
