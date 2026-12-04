import { describe, it, expect, afterEach } from "vitest";
import { createHash } from "crypto";
import { join } from "path";
import { mkdtempSync, mkdirSync, readFileSync, utimesSync, writeFileSync } from "fs";
import { tmpdir } from "os";
import { PYTHON } from "../python-bin";

const REPO_ROOT = join(__dirname, "..", "..");
const WATCH = join(REPO_ROOT, "scripts", "chain-watch.py");
const FAKE_RUNNER = join(__dirname, "fake-runner.sh");

type Ctx = { root: string; jobs: string; chain: string; env: Record<string, string> };

const started: number[] = [];

afterEach(() => {
  for (const pid of started.splice(0)) {
    try {
      process.kill(-pid, "SIGKILL");
    } catch {
      // already gone
    }
  }
});

function setup(mode = "ok"): Ctx {
  const root = mkdtempSync(join(tmpdir(), "chain-watch-"));
  const jobs = join(root, "jobs");
  mkdirSync(jobs);
  mkdirSync(join(root, "docs"));
  const chain = join(root, "docs", "demo-2026-01-01-prompt.md");
  writeFileSync(chain, "# Test Chain\n\n## First\n\nDo it.\n");
  return {
    root,
    jobs,
    chain,
    env: {
      SB_CHAIN_WATCH_ROOT: root,
      SB_CHAIN_WATCH_RUNNER: FAKE_RUNNER,
      SB_AGENTS_JOBS_DIR: jobs,
      FAKE_MODE: mode,
    },
  };
}

async function watch(ctx: Ctx, args: string[]) {
  const { execa } = await import("execa");
  return execa(PYTHON, [WATCH, ...args], {
    env: { ...process.env, ...ctx.env },
    reject: false,
  });
}

async function start(ctx: Ctx, args: string[] = []) {
  const r = await watch(ctx, ["start", ctx.chain, ...args]);
  const run = readRun(ctx);
  if (run?.pid) started.push(run.pid);
  return r;
}

function runFile(ctx: Ctx): string {
  const hash = createHash("sha256").update(ctx.chain).digest("hex").slice(0, 8);
  return join(ctx.root, "tmp", "chain-runs", `demo-2026-01-01-prompt-${hash}.run.json`);
}

function readRun(ctx: Ctx): any {
  try {
    return JSON.parse(readFileSync(runFile(ctx), "utf8"));
  } catch {
    return null;
  }
}

/** A run that is mid-step: a launch log with one step launched, no exit code. */
function cannedRun(ctx: Ctx, logAgeSecs = 0): string {
  const logs = join(ctx.root, "tmp", "chain-runs", "logs");
  mkdirSync(logs, { recursive: true });
  const log = join(logs, "demo-launch.log");
  writeFileSync(
    log,
    [
      "Chain: Test Chain (2 steps)",
      "",
      "[1/2] First",
      "  launching...",
      "backgrounded · aaaaaaaa · [C] Test Chain [1/2] First",
      "\r  status: working     ",
    ].join("\n"),
  );
  const when = Date.now() / 1000 - logAgeSecs;
  utimesSync(log, when, when);
  writeFileSync(
    runFile(ctx),
    JSON.stringify({
      chain_file: ctx.chain,
      log,
      exit_file: join(logs, "demo-launch.exit"),
      pid: 0,
      started_at: Math.floor(Date.now() / 1000) - 60,
      launches: 1,
    }),
  );
  return log;
}

function writeJob(ctx: Ctx, id: string, state: Record<string, unknown>, ageSecs = 0) {
  const dir = join(ctx.jobs, id);
  mkdirSync(dir, { recursive: true });
  const file = join(dir, "state.json");
  const when = Date.now() / 1000 - ageSecs;
  writeFileSync(
    file,
    JSON.stringify({
      state: "working",
      tempo: "active",
      inFlight: { tasks: 0, queued: 0, kinds: [] },
      updatedAt: new Date(when * 1000).toISOString(),
      ...state,
    }),
  );
  utimesSync(file, when, when);
}

describe("chain-watch start + wait", () => {
  it("runs the chain with --stop-on-fail and reports finished", async () => {
    const ctx = setup("ok");
    const s = await start(ctx);
    expect(s.exitCode).toBe(0);
    expect(s.stdout).toContain("--stop-on-fail");

    const w = await watch(ctx, ["wait", ctx.chain, "--timeout", "20", "--poll", "0.2", "--json"]);
    expect(w.exitCode).toBe(0);
    const snap = JSON.parse(w.stdout);
    expect(snap.phase).toBe("finished");
    expect(snap.name).toBe("Test Chain");
    expect(snap.steps.map((x: any) => x.status)).toEqual(["done", "done"]);
    expect(snap.steps.map((x: any) => x.jobs)).toEqual([["aaaaaaaa"], ["bbbbbbbb"]]);
    // A step name ending in a status word must not be read as that status.
    expect(snap.steps[0].name).toBe("First step is done");
  });

  it("reports the failed step, its retry job and a resume command", async () => {
    const ctx = setup("fail");
    writeJob(ctx, "aaaaaaaa", { state: "done", output: { result: "built the thing" } });
    await start(ctx);
    const w = await watch(ctx, ["wait", ctx.chain, "--timeout", "20", "--poll", "0.2", "--json"]);
    expect(w.exitCode).toBe(1);
    const snap = JSON.parse(w.stdout);
    expect(snap.phase).toBe("failed");
    expect(snap.failed_step).toBe(2);
    expect(snap.steps[1]).toMatchObject({ status: "failed", jobs: ["bbbbbbbb", "cccccccc"] });
    expect(snap.current.id).toBe("cccccccc");

    const text = await watch(ctx, ["status", ctx.chain]);
    expect(text.stdout).toContain("start " + ctx.chain + " -- --start-from 2");
    expect(text.stdout).toContain("result: built the thing");
  });

  it("treats a stopped step as failed even though the runner exits 0", async () => {
    const ctx = setup("stop");
    await start(ctx);
    const w = await watch(ctx, ["wait", ctx.chain, "--timeout", "20", "--poll", "0.2", "--json"]);
    expect(w.exitCode).toBe(1);
    const snap = JSON.parse(w.stdout);
    expect(snap.steps.map((x: any) => x.status)).toEqual(["stopped", "not-run"]);
    expect(snap.reason).toContain("stopped");
  });

  it("passes --resume and arguments after -- to the runner", async () => {
    const ctx = setup("ok");
    await start(ctx, ["--resume", "--", "--retries", "2"]);
    await watch(ctx, ["wait", ctx.chain, "--timeout", "20", "--poll", "0.2"]);
    const log = readFileSync(readRun(ctx).log, "utf8");
    expect(log).toContain(`ARGS: ${ctx.chain} --stop-on-fail --resume --retries 2`);
  });

  it("gives every start its own log and exit file, even within one second", async () => {
    const ctx = setup("fail");
    const runs: any[] = [];
    for (let i = 0; i < 4; i++) {
      await start(ctx);
      await watch(ctx, ["wait", ctx.chain, "--timeout", "20", "--poll", "0.05"]);
      runs.push(readRun(ctx));
    }
    expect(new Set(runs.map((r) => r.log)).size).toBe(4);
    expect(new Set(runs.map((r) => r.exit_file)).size).toBe(4);

    // A run started right after a failed one is not read as failed already.
    ctx.env.FAKE_MODE = "hang";
    await start(ctx);
    const s = await watch(ctx, ["status", ctx.chain, "--json"]);
    expect(JSON.parse(s.stdout).phase).toBe("running");
  });

  it("refuses a second start while a run is alive, and times out as still running", async () => {
    const ctx = setup("hang");
    await start(ctx);
    const again = await watch(ctx, ["start", ctx.chain]);
    expect(again.exitCode).toBe(4);
    expect(again.stderr).toContain("still going");

    const w = await watch(ctx, ["wait", ctx.chain, "--timeout", "1", "--poll", "0.2", "--json"]);
    expect(w.exitCode).toBe(3);
    const snap = JSON.parse(w.stdout);
    expect(snap.phase).toBe("running");
    expect(snap.steps.map((x: any) => x.status)).toEqual(["running", "pending"]);
  });
});

describe("chain-watch stall detection", () => {
  it("flags a step job that has been blocked past --blocked-after", async () => {
    const ctx = setup();
    cannedRun(ctx);
    writeJob(ctx, "aaaaaaaa", { state: "blocked", tempo: "idle", needs: "Which branch?" }, 300);
    const w = await watch(ctx, ["wait", ctx.chain, "--timeout", "5", "--poll", "0.1", "--json"]);
    expect(w.exitCode).toBe(2);
    const snap = JSON.parse(w.stdout);
    expect(snap.phase).toBe("blocked");
    expect(snap.reason).toContain("Which branch?");
    expect(snap.current).toMatchObject({ id: "aaaaaaaa", step: 1 });
  });

  it("does not flag a block younger than --blocked-after", async () => {
    const ctx = setup();
    cannedRun(ctx);
    writeJob(ctx, "aaaaaaaa", { state: "blocked", tempo: "idle" }, 5);
    const w = await watch(ctx, ["wait", ctx.chain, "--timeout", "0.5", "--poll", "0.1"]);
    expect(w.exitCode).toBe(3);
  });

  it("flags a quiet step job and says when it has tasks in flight", async () => {
    const ctx = setup();
    cannedRun(ctx);
    writeJob(
      ctx,
      "aaaaaaaa",
      { tempo: "idle", inFlight: { tasks: 1, queued: 0, kinds: ["local_bash"] } },
      2000,
    );
    const w = await watch(ctx, ["wait", ctx.chain, "--timeout", "5", "--poll", "0.1", "--json"]);
    expect(w.exitCode).toBe(2);
    const snap = JSON.parse(w.stdout);
    expect(snap.phase).toBe("quiet");
    expect(snap.reason).toContain("1 background task(s) in flight");

    // Raising --stall-after past the quiet time is how the caller keeps waiting.
    const patient = await watch(ctx, [
      "wait", ctx.chain, "--timeout", "0.5", "--poll", "0.1", "--stall-after", "3600",
    ]);
    expect(patient.exitCode).toBe(3);
  });

  it("counts a fresh transcript write as activity", async () => {
    const ctx = setup();
    cannedRun(ctx);
    const transcript = join(ctx.root, "session.jsonl");
    writeFileSync(transcript, "{}\n");
    writeJob(ctx, "aaaaaaaa", { tempo: "idle", linkScanPath: transcript }, 2000);
    const w = await watch(ctx, ["status", ctx.chain, "--json"]);
    expect(w.exitCode).toBe(3);
    expect(JSON.parse(w.stdout).current.quiet_for).toBeLessThan(60);
  });

  it("reports a dead runner when the log stops and no exit code was written", async () => {
    const ctx = setup();
    cannedRun(ctx, 600);
    writeJob(ctx, "aaaaaaaa", { state: "done", tempo: "idle", output: { result: "did it" } }, 500);
    const w = await watch(ctx, ["wait", ctx.chain, "--timeout", "5", "--poll", "0.1"]);
    expect(w.exitCode).toBe(2);
    expect(w.stdout).toContain("phase: runner-dead");
    expect(w.stdout).toContain("result: did it");
    // The orphaned job finished its step, so the restart skips it.
    expect(w.stdout).toContain("-- --start-from 2");
  });

  it("waits for an orphaned step job before reporting a dead runner", async () => {
    const ctx = setup();
    cannedRun(ctx, 600);
    writeJob(ctx, "aaaaaaaa", { tempo: "active" }, 0);
    const busy = await watch(ctx, ["wait", ctx.chain, "--timeout", "0.5", "--poll", "0.1", "--json"]);
    expect(busy.exitCode).toBe(3);
    const snap = JSON.parse(busy.stdout);
    expect(snap.runner_dead).toBe(true);
    expect(snap.reason).toContain("still working");

    // Idle with nothing in flight for longer than the settle time: it has stopped.
    writeJob(ctx, "aaaaaaaa", { tempo: "idle" }, 400);
    const stopped = await watch(ctx, ["wait", ctx.chain, "--timeout", "5", "--poll", "0.1", "--json"]);
    expect(stopped.exitCode).toBe(2);
    expect(JSON.parse(stopped.stdout)).toMatchObject({ phase: "runner-dead", restart_from: 1 });
  });

  it("exits 4 when the chain has no run record", async () => {
    const ctx = setup();
    const w = await watch(ctx, ["wait", ctx.chain, "--timeout", "1"]);
    expect(w.exitCode).toBe(4);
    expect(w.stdout).toContain("no-run");
  });
});
