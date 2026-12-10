import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const QUEUE_LAYOUT_TESTS = join(__dirname, "test_dash_queue_layout.py");
const QUEUE_PIN_TESTS = join(__dirname, "test_dash_queue_pin.py");
const BLOCK_TESTS = join(__dirname, "test_dash_blocks.py");

describe("sb-agents Jobs tab queue layout", () => {
  it("queue header and queued-row layout unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [QUEUE_LAYOUT_TESTS]);
    expect(result.stderr).toContain("OK");
  }, 30_000);

  it("queue header pin / current / active unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [QUEUE_PIN_TESTS]);
    expect(result.stderr).toContain("OK");
  }, 30_000);

  it("queue and chain block (line, closing row, shifted rows) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [BLOCK_TESTS]);
    expect(result.stderr).toContain("OK");
  }, 30_000);
});
