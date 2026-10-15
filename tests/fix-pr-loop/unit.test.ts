import { describe, it, expect } from "vitest";
import { join } from "path";

const SCRIPT = join(
  __dirname,
  "..",
  "..",
  ".devin",
  "skills",
  "fix-pr-loop",
  "scripts",
  "pr_state.py",
);
const UNIT_TESTS = join(__dirname, "test_pr_state.py");

describe("fix-pr-loop", () => {
  it("passes py_compile", async () => {
    const { execaSync } = await import("execa");
    execaSync("python3", ["-m", "py_compile", SCRIPT]);
  });

  it("unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync("python3", [UNIT_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });
});
