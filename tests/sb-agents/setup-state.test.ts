import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const SCRIPTS_DIR = join(__dirname, "..", "..", "scripts");
const UNIT = join(__dirname, "test_setup_state.py");
const KIT = join(__dirname, "test_setup_kit.py");
const SCRIPTS = ["sb-agents-setup.py", "sb-agents-helper.py"].map((f) =>
  join(SCRIPTS_DIR, f),
);

// Sarban setup in any folder: the data layer, the folder's own settings
// file and the kit (docs/todos/todo-sarban-project-setup.md, Parts 2 and 3).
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

  it("kit groups, install, status and the git exclude block pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [KIT], { timeout: 120_000 });
    expect(result.stderr).toContain("OK");
  }, 130_000);
});
