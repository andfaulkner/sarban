import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const SCRIPTS_DIR = join(__dirname, "..", "..", "scripts");
const UNIT = join(__dirname, "test_anywhere.py");
const SCRIPTS = [
  "sb-agents-helper.py",
  "sb-agents-dash.py",
  "sb-agents-chains.py",
  "sb-agents-attach.py",
].map((f) => join(SCRIPTS_DIR, f));

// The dashboard code run from a folder that is not the Sarban workspace
// (docs/todos/todo-sbagents-global-executable.md, step 1).
describe("sb-agents from any folder", () => {
  it("passes py_compile", async () => {
    const { execaSync } = await import("execa");
    execaSync(PYTHON, ["-m", "py_compile", ...SCRIPTS]);
  });

  it("bundle mode, project temp folder, scope and real runs pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [UNIT], { timeout: 120_000 });
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  }, 130_000);
});
