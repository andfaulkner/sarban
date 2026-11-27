import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const HOOKS = join(__dirname, "..", "..", "scripts", "hooks");
const OPENER = join(HOOKS, "notification-open-job.sh");
const REDIRECT = join(HOOKS, "notification-redirect.sh");
const OPENER_TEST = join(__dirname, "test_notification_open.py");

describe("notification click → open job in a tab", () => {
  it("notification-open-job.sh passes bash -n", async () => {
    const { execaSync } = await import("execa");
    execaSync("bash", ["-n", OPENER]);
  });

  it("notification-redirect.sh passes bash -n", async () => {
    const { execaSync } = await import("execa");
    execaSync("bash", ["-n", REDIRECT]);
  });

  it("opener control flow (fake osascript): tab vs window, close, run-in-place", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [OPENER_TEST], { timeout: 60_000 });
    expect(result.stdout).toContain("ALL PASS");
  }, 70_000);
});
