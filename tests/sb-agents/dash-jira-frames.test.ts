import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

process.env.SB_DEVIN = "1";

const DASH_JIRA_FRAMES_TESTS = join(__dirname, "test_dash_jira_frames.py");

describe("sb-agents Jira frame goldens", () => {
  it("every pinned frame matches its golden", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JIRA_FRAMES_TESTS], { timeout: 180_000 });
    expect(result.stderr).toContain("OK");
  }, 180_000);
});
