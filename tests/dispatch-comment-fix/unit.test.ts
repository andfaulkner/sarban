import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const SCRIPT = join(
  __dirname,
  "..",
  "..",
  ".devin",
  "skills",
  "dispatch-comment-fix",
  "scripts",
  "dispatch_comment_fix.py",
);
const UNIT_TESTS = join(__dirname, "test_dispatch_comment_fix.py");

describe("dispatch-comment-fix", () => {
  it("passes py_compile", async () => {
    const { execaSync } = await import("execa");
    execaSync(PYTHON, ["-m", "py_compile", SCRIPT]);
  });

  it("unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [UNIT_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });
});
