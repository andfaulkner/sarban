import { describe, it, expect } from "vitest";
import { join } from "path";

const CHAIN = join(__dirname, "..", "..", "scripts", "claude-chain");
const SCENARIOS = join(__dirname, "wait-for-agent.sh");

describe("claude-chain", () => {
  it("parses as valid bash", async () => {
    const { execaSync } = await import("execa");
    execaSync("bash", ["-n", CHAIN]);
  });

  it("wait_for_agent handles every completion and stall shape", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync("bash", [SCENARIOS], { timeout: 120_000 });
    expect(result.stdout).toContain("ALL PASS");
  }, 130_000);
});
