import { describe, it, expect } from "vitest";
import { join } from "path";
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync } from "fs";
import { tmpdir } from "os";

const REPO_ROOT = join(__dirname, "..", "..");
const CHAIN = join(REPO_ROOT, "scripts", "claude-chain");
const SCENARIOS = join(__dirname, "wait-for-agent.sh");
const FAKE_DEVIN = join(__dirname, "fake-devin-p.py");

const STEP_TEXT = "Do the thing now.";

function tmpChain(content: string): { dir: string; file: string } {
  const dir = mkdtempSync(join(tmpdir(), "chain-test-"));
  const file = join(dir, "test-chain.md");
  writeFileSync(file, content);
  return { dir, file };
}

const TWO_STEPS = `# Test Chain

## First

${STEP_TEXT}

-----[NEXT_PROMPT]-----

## Second

Second step text.
`;

async function dryRun(
  content: string,
  args: string[] = [],
  env: Record<string, string> = {},
) {
  const { execa } = await import("execa");
  const { file } = tmpChain(content);
  return execa("bash", [CHAIN, file, "--dry-run", ...args], {
    env: { ...process.env, CB_AGENTS_DEVIN_BIN: "devin-test-bin", ...env },
    reject: false,
  });
}

function stepBlock(stdout: string, n: number): string {
  const parts = stdout.split(/^\[\d+\/\d+\] /m);
  return parts[n] ?? "";
}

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

describe("claude-chain devin backend (dry run)", () => {
  it("--devin forces the devin command line on every step", async () => {
    const r = await dryRun(TWO_STEPS.replace("# Test Chain", "# Test Chain\n\ncategory: C"), ["--devin"]);
    expect(r.exitCode).toBe(0);
    expect(r.stdout).toContain("backend: devin");
    expect(r.stdout).toContain('devin-test-bin --permission-mode dangerous -p "## Task');
    expect(r.stdout).toContain("Backend: devin (forced by --devin)");
    expect(r.stdout).toContain("[C] Test Chain [1/2] First");
    expect(r.stdout).not.toContain("backend: claude");
  });

  it("empty CB_AGENTS_DEVIN_ARGS drops --permission-mode", async () => {
    const r = await dryRun(TWO_STEPS, ["--devin"], { CB_AGENTS_DEVIN_ARGS: "" });
    expect(r.stdout).toContain('command: devin-test-bin -p "## Task');
    expect(r.stdout).not.toContain("--permission-mode");
  });

  it("file backends are per-step and --backend overrides them", async () => {
    const content = `# Test Chain

backend: devin

## First

${STEP_TEXT}

-----[NEXT_PROMPT]-----

## Second

backend: claude

Second step text.
`;
    const r = await dryRun(content);
    expect(stepBlock(r.stdout, 1)).toContain("backend: devin");
    expect(stepBlock(r.stdout, 2)).toContain("backend: claude");

    const forced = await dryRun(content, ["--backend", "claude"]);
    expect(stepBlock(forced.stdout, 1)).toContain("backend: claude");
    expect(stepBlock(forced.stdout, 2)).toContain("backend: claude");
    expect(forced.stdout).not.toContain("backend: devin");
  });

  it("devin_model applies per step, falling back to the chain-level value", async () => {
    const content = `# Test Chain

devin_model: swe-2-high

## First

devin_model: claude-opus-5-5-medium

${STEP_TEXT}

-----[NEXT_PROMPT]-----

## Second

Second step text.
`;
    const r = await dryRun(content, ["--devin"]);
    expect(stepBlock(r.stdout, 1)).toContain("--model claude-opus-5-5-medium");
    expect(stepBlock(r.stdout, 1)).not.toContain("swe-2-high");
    expect(stepBlock(r.stdout, 2)).toContain("--model swe-2-high");
  });

  it("cwd becomes a prompt note on devin steps", async () => {
    const r = await dryRun(`# Test Chain

cwd: scripts

## First

${STEP_TEXT}
`, ["--devin"]);
    expect(r.stdout).toContain(
      `cwd note: Working directory for this task: ${join(REPO_ROOT, "scripts")}`,
    );
  });

  it("rejects an unknown backend", async () => {
    const r = await dryRun(`# Test Chain

backend: bogus

## First

${STEP_TEXT}
`);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("backend");

    const step = await dryRun(`# Test Chain

## First

backend: bogus

${STEP_TEXT}
`);
    expect(step.exitCode).toBe(1);
    expect(step.stderr).toContain("First");

    const cli = await dryRun(TWO_STEPS, ["--backend", "bogus"]);
    expect(cli.exitCode).toBe(1);
    expect(cli.stderr).toContain("backend");
  });

  it("lists Claude-only keys ignored on devin steps, only when set", async () => {
    const withKeys = await dryRun(`# Test Chain

## First

model: haiku
effort: low
permissions: auto

${STEP_TEXT}
`, ["--devin"]);
    expect(withKeys.stdout).toContain(
      "ignored on devin: model=haiku, effort=low, permissions=auto",
    );
    const without = await dryRun(TWO_STEPS, ["--devin"]);
    expect(without.stdout).not.toContain("ignored on devin:");
  });
});

describe("claude-chain devin backend (fake devin)", () => {
  async function runFake(env: Record<string, string> = {}, extraArgs: string[] = []) {
    const { execa } = await import("execa");
    const { dir, file } = tmpChain(`# Test Chain

backend: devin

## Only step

${STEP_TEXT}
`);
    mkdirSync(join(dir, "jobs"));
    const sidecar = join(dir, "sidecar.json");
    const out = join(dir, "out");
    const result = await execa(
      "bash",
      [CHAIN, file, "--poll-interval", "1", "--retries", "0", "--fresh", ...extraArgs],
      {
        cwd: REPO_ROOT,
        reject: false,
        timeout: 60_000,
        env: {
          ...process.env,
          CB_AGENTS_DEVIN_BIN: FAKE_DEVIN,
          CB_AGENTS_DEVIN_DATA_DIR: join(dir, "devin"),
          CB_AGENTS_SIDECAR: sidecar,
          CB_AGENTS_JOBS_DIR: join(dir, "jobs"),
          CB_AGENTS_ARCHIVE_DIR: join(dir, "archive"),
          CB_AGENTS_ARCHIVE_LOG: join(dir, "archive.log"),
          FAKE_DEVIN_OUT: out,
          ...env,
        },
      },
    );
    return { result, sidecar, out };
  }

  it("runs a step to completion and renames the session", async () => {
    const { result, sidecar, out } = await runFake();
    expect(result.exitCode).toBe(0);
    const summary = result.stdout.split("=== Chain Summary ===")[1];
    expect(summary).toMatch(/Only step\s+done/);
    expect(summary).toContain("devin fake-session");
    expect(result.stdout).toContain("0.42 ACU");

    const prompt = readFileSync(join(out, "prompt.txt"), "utf8");
    expect(prompt.startsWith("## Task")).toBe(true);
    expect(prompt).toContain(STEP_TEXT);
    expect(readFileSync(join(out, "argv.txt"), "utf8")).toContain(
      "--permission-mode\ndangerous",
    );

    const meta = JSON.parse(readFileSync(sidecar, "utf8"))["fake-session"];
    expect(meta.displayName).toBe("Test Chain [1/1] Only step");
    expect(meta.backend).toBe("devin");
  }, 30_000);

  it("fails the step when devin exits non-zero", async () => {
    const { result } = await runFake({ FAKE_DEVIN_EXIT: "3" });
    expect(result.exitCode).toBe(1);
    expect(result.stdout).toContain("devin exited 3");
    expect(result.stdout).toMatch(/Only step\s+failed/);
  }, 30_000);

  it("fails the step when devin greets instead of starting the prompt", async () => {
    const { result } = await runFake({ FAKE_DEVIN_GREET: "1" });
    expect(result.exitCode).toBe(1);
    expect(result.stdout).toContain("greeted instead of starting");
    expect(result.stdout).toMatch(/Only step\s+failed/);
  }, 30_000);

  it("reads ACU written only at exit", async () => {
    const { result } = await runFake({ FAKE_DEVIN_LATE_META: "1", FAKE_DEVIN_SLEEP: "3" });
    expect(result.exitCode).toBe(0);
    expect(result.stdout).toContain("0.42 ACU");
  }, 30_000);

  it("catches a greeting written only at exit", async () => {
    const { result } = await runFake({
      FAKE_DEVIN_LATE_META: "1",
      FAKE_DEVIN_GREET: "1",
      FAKE_DEVIN_SLEEP: "3",
    });
    expect(result.exitCode).toBe(1);
    expect(result.stdout).toContain("greeted instead of starting");
  }, 30_000);

  function alive(pid: number): boolean {
    try {
      process.kill(pid, 0);
      return true;
    } catch {
      return false;
    }
  }

  it("stops a session blocked past --blocked-timeout before retrying", async () => {
    const { result, out } = await runFake(
      { FAKE_DEVIN_ASK: "1", FAKE_DEVIN_SLEEP: "40" },
      ["--blocked-timeout", "2", "--retries", "1"],
    );
    expect(result.exitCode).toBe(1);
    expect(result.stdout).toContain("BLOCKED for over 2s");
    expect(result.stdout).toContain("stopping the process");
    expect(result.stdout).toContain("attempt 2/2");
    expect(result.stdout).toMatch(/Only step\s+failed/);

    // Both attempts were reaped: the chain never leaves a blocked session
    // running alongside its retry or the steps after it.
    const pids = readFileSync(join(out, "pids.txt"), "utf8")
      .trim()
      .split("\n")
      .map(Number);
    expect(pids).toHaveLength(2);
    for (const pid of pids) expect(alive(pid)).toBe(false);
  }, 45_000);
});
