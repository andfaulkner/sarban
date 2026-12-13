import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const UNIT = join(__dirname, "test_dash_setup.py");

// Sarban setup in the dashboard (docs/todos/todo-sarban-project-setup.md,
// Part 6): the Setup / Rerun setup button, its menu entries and _choice_dialog.
describe("sb-agents dashboard setup", () => {
  it("button, menus, colour and choice dialog unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [UNIT], { timeout: 120_000 });
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  }, 130_000);
});
