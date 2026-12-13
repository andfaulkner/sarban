import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const SCRIPTS_DIR = join(__dirname, "..", "..", "scripts");
const UNIT = join(__dirname, "test_setup_state.py");
const SCRIPTS = ["sb-agents-setup.py", "sb-agents-helper.py"].map((f) =>
  join(SCRIPTS_DIR, f),
);

// Sarban setup in any folder: the data layer and the folder's own settings
// file (docs/todos/todo-sarban-project-setup.md, Part 2).
describe("sb-agents setup state", () => {
  it("passes py_compile", async () => {
    const { execaSync } = await import("execa");
    execaSync(PYTHON, ["-m", "py_compile", ...SCRIPTS]);
  });

  it("state, records, signs, rerun text and settings pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [UNIT], { timeout: 120_000 });
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  }, 130_000);
});
