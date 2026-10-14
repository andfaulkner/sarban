import { describe, it, expect } from "vitest";
import { join } from "path";

const DASH_JIRA_FRAMES_TESTS = join(__dirname, "test_dash_jira_frames.py");

describe("cb-agents Jira frame goldens", () => {
  it("every pinned frame matches its golden", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync("python3", [DASH_JIRA_FRAMES_TESTS], { timeout: 180_000 });
    expect(result.stderr).toContain("OK");
  }, 180_000);
});
