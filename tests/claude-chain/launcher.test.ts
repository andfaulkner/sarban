import { describe, it, expect, afterEach } from "vitest";
import { join } from "path";
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  writeFileSync,
} from "fs";
import { tmpdir } from "os";
import { PYTHON } from "../python-bin";

// The runner records the background job it was started from (CLAUDE_JOB_DIR)
// as `launchedBy` on every step job, so ./sb agents can nest the chain under
// it. See docs/todos/todo-agents-nested-chains.md, step 1.
//
// Every run gets a temp HOME (the runner polls $HOME/.claude/jobs/<id>), a
// temp sidecar and jobs dir, and a fake `claude` first on PATH. The caller's
// CLAUDE_JOB_DIR is always dropped: a test that kept it would link fake ids to
// the real job running the suite.

const REPO_ROOT = join(__dirname, "..", "..");
const CHAIN = join(REPO_ROOT, "scripts", "claude-chain");
const WATCH = join(REPO_ROOT, "scripts", "chain-watch.py");
const FAKE_DEVIN = join(__dirname, "fake-devin-p.py");

const LAUNCHER = "aaaa1111";
const WARNING =
  "  (could not record the launching job - the chain will not nest in ./sb agents)";

// Stand-in for `claude`: `--bg` takes the next id from FAKE_CLAUDE_IDS, writes
// its state.json (done with output, or failed when listed in
// FAKE_CLAUDE_FAIL_IDS) and prints the real `claude --bg` block; `stop` and
// `agents` do nothing useful.
const FAKE_CLAUDE = `#!/usr/bin/env bash
dir="$FAKE_CLAUDE_DIR"
case "\${1:-}" in
  --bg)
    n=$(( $(cat "$dir/count" 2>/dev/null || echo 0) + 1 ))
    echo "$n" > "$dir/count"
    read -r -a ids <<< "$FAKE_CLAUDE_IDS"
    id="\${ids[$((n - 1))]}"
    name="" prev=""
    for a in "$@"; do
      [[ "$prev" == "--name" ]] && name="$a"
      prev="$a"
    done
    mkdir -p "$HOME/.claude/jobs/$id"
    if [[ " \${FAKE_CLAUDE_FAIL_IDS:-} " == *" $id "* ]]; then
      echo '{"state":"failed"}' > "$HOME/.claude/jobs/$id/state.json"
    else
      echo '{"state":"done","output":{"result":"did it"}}' > "$HOME/.claude/jobs/$id/state.json"
    fi
    printf 'backgrounded · %s · %s\\n' "$id" "$name"
    printf '  claude agents             list sessions\\n'
    printf '  claude attach %s    open in this terminal\\n' "$id"
    ;;
  stop) echo "\${2:-}" >> "$dir/stops" ;;
  agents) echo "[]" ;;
esac
exit 0
`;

const TWO_STEPS = `# Test Chain

## First

Do the first thing.

-----[NEXT_PROMPT]-----

## Second

Do the second thing.
`;

type Ctx = {
  root: string;
  home: string;
  jobs: string;
  sidecar: string;
  chain: string;
  env: Record<string, string | undefined>;
};

function tmp(prefix: string): string {
  return realpathSync(mkdtempSync(join(tmpdir(), prefix)));
}

function setup(ids: string[], content = TWO_STEPS, extra: Record<string, string> = {}): Ctx {
  const root = tmp("chain-launcher-");
  const home = join(root, "home");
  const jobs = join(home, ".claude", "jobs");
  const bin = join(root, "bin");
  const fake = join(root, "fake");
  for (const d of [jobs, bin, fake, join(root, "docs")]) mkdirSync(d, { recursive: true });
  writeFileSync(join(bin, "claude"), FAKE_CLAUDE);
  chmodSync(join(bin, "claude"), 0o755);
  const chain = join(root, "docs", "test-chain-prompt.md");
  writeFileSync(chain, content);
  const sidecar = join(root, "meta.json");

  const env: Record<string, string | undefined> = { ...process.env };
  for (const key of [
    "CLAUDE_JOB_DIR",
    "CHAIN_ROOT",
    "CHAIN_CMD",
    "CHAIN_STATE_DIR",
    "CHAIN_PROMPTS_DIR",
    "SB_CHAIN_WATCH_ROOT",
    "SB_CHAIN_WATCH_RUNNER",
  ]) {
    delete env[key];
  }
  Object.assign(env, {
    HOME: home,
    PATH: `${bin}:${process.env.PATH}`,
    CHAIN_ROOT: root,
    CHAIN_STATE_DIR: join(root, "tmp", "chain-runs"),
    SB_AGENTS_SIDECAR: sidecar,
    SB_AGENTS_JOBS_DIR: jobs,
    SB_AGENTS_ARCHIVE_DIR: join(root, "archive"),
    SB_AGENTS_ARCHIVE_LOG: join(root, "archive.log"),
    SB_AGENTS_DEVIN_BIN: FAKE_DEVIN,
    SB_AGENTS_DEVIN_DATA_DIR: join(root, "devin"),
    FAKE_DEVIN_OUT: join(root, "devin-out"),
    FAKE_CLAUDE_DIR: fake,
    FAKE_CLAUDE_IDS: ids.join(" "),
    ...extra,
  });
  return { root, home, jobs, sidecar, chain, env };
}

/** Points CLAUDE_JOB_DIR at a temp job dir named after the launching job. */
function asJob(ctx: Ctx, id = LAUNCHER): Ctx {
  ctx.env.CLAUDE_JOB_DIR = join(ctx.root, "jobs", id);
  return ctx;
}

async function runChain(ctx: Ctx, args: string[] = []) {
  const { execa } = await import("execa");
  return execa("bash", [CHAIN, ctx.chain, "--poll-interval", "1", "--fresh", ...args], {
    cwd: ctx.root,
    env: ctx.env,
    extendEnv: false,
    reject: false,
    timeout: 60_000,
  });
}

function sidecar(ctx: Ctx): Record<string, any> {
  return existsSync(ctx.sidecar) ? JSON.parse(readFileSync(ctx.sidecar, "utf8")) : {};
}

function links(ctx: Ctx): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [id, meta] of Object.entries(sidecar(ctx))) {
    if (meta && typeof meta === "object" && "launchedBy" in meta) out[id] = meta.launchedBy;
  }
  return out;
}

function summary(stdout: string): string {
  return stdout.split("=== Chain Summary ===")[1] ?? "";
}

describe("claude-chain records the launching job", () => {
  it("links every Claude step job to CLAUDE_JOB_DIR's job, printing nothing new", async () => {
    const ctx = asJob(setup(["c0000001", "c0000002"]));
    const r = await runChain(ctx);
    expect(r.exitCode).toBe(0);
    expect(summary(r.stdout)).toMatch(/First\s+done/);
    expect(summary(r.stdout)).toMatch(/Second\s+done/);
    expect(links(ctx)).toEqual({ c0000001: LAUNCHER, c0000002: LAUNCHER });
    expect(r.stdout).not.toContain(LAUNCHER);
    expect(r.stdout).not.toContain("could not record");
  }, 60_000);

  it("writes nothing without CLAUDE_JOB_DIR", async () => {
    const ctx = setup(["c0000001", "c0000002"]);
    const r = await runChain(ctx);
    expect(r.exitCode).toBe(0);
    expect(summary(r.stdout)).toMatch(/Second\s+done/);
    expect(existsSync(ctx.sidecar)).toBe(false);
  }, 60_000);

  it("records a failed attempt and its retry", async () => {
    const ctx = asJob(
      setup(["c0000001", "c0000002", "c0000003"], TWO_STEPS, { FAKE_CLAUDE_FAIL_IDS: "c0000001" }),
    );
    const r = await runChain(ctx, ["--retries", "1"]);
    expect(r.exitCode).toBe(0);
    expect(r.stdout).toContain("attempt 2/2");
    expect(summary(r.stdout)).toMatch(/First\s+done/);
    expect(links(ctx)).toEqual({
      c0000001: LAUNCHER,
      c0000002: LAUNCHER,
      c0000003: LAUNCHER,
    });
  }, 60_000);

  it("records nothing on --dry-run", async () => {
    const ctx = asJob(setup(["c0000001", "c0000002"]));
    const r = await runChain(ctx, ["--dry-run"]);
    expect(r.exitCode).toBe(0);
    expect(r.stdout).toContain("agent name: Test Chain [2/2] Second");
    expect(existsSync(ctx.sidecar)).toBe(false);
    expect(existsSync(join(ctx.root, "fake", "count"))).toBe(false);
  }, 60_000);

  it("warns and carries on when the helper fails", async () => {
    const ctx = asJob(setup(["c0000001", "c0000002"]));
    // A directory where the sidecar file should be: the helper cannot read it.
    mkdirSync(ctx.sidecar);
    const r = await runChain(ctx);
    expect(r.exitCode).toBe(0);
    expect(summary(r.stdout)).toMatch(/First\s+done/);
    expect(summary(r.stdout)).toMatch(/Second\s+done/);
    const warnings = r.stdout.split("\n").filter((l) => l === WARNING);
    expect(warnings).toHaveLength(2);
    expect(r.stdout).not.toContain("Traceback");
  }, 60_000);

  it("links a Devin step on its session id", async () => {
    const ctx = asJob(
      setup([], "# Test Chain\n\nbackend: devin\n\n## Only step\n\nDo the thing now.\n"),
    );
    const r = await runChain(ctx, ["--retries", "0"]);
    expect(r.exitCode).toBe(0);
    expect(summary(r.stdout)).toMatch(/Only step\s+done/);
    const meta = sidecar(ctx)["fake-session"];
    expect(meta.launchedBy).toBe(LAUNCHER);
    // The rename the runner does first is kept.
    expect(meta.displayName).toBe("Test Chain [1/1] Only step");
  }, 60_000);
});

describe("chain-watch still reads the step job ids", () => {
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

  async function watch(ctx: Ctx, args: string[]) {
    const { execa } = await import("execa");
    return execa(PYTHON, [WATCH, ...args], {
      cwd: ctx.root,
      env: ctx.env,
      extendEnv: false,
      reject: false,
      timeout: 60_000,
    });
  }

  for (const broken of [false, true]) {
    it(`lists every attempt's job id${broken ? " when recording fails" : ""}`, async () => {
      const ctx = asJob(
        setup(["c0000001", "c0000002", "c0000003"], TWO_STEPS, {
          FAKE_CLAUDE_FAIL_IDS: "c0000001",
          SB_CHAIN_WATCH_ROOT: "",
          SB_CHAIN_WATCH_RUNNER: CHAIN,
        }),
      );
      ctx.env.SB_CHAIN_WATCH_ROOT = ctx.root;
      if (broken) mkdirSync(ctx.sidecar);

      const s = await watch(ctx, ["start", ctx.chain, "--", "--poll-interval", "1"]);
      expect(s.exitCode).toBe(0);
      const record = s.stdout.match(/^run record: (.*)$/m)?.[1] ?? "";
      const pid = JSON.parse(readFileSync(record, "utf8")).pid;
      if (pid) started.push(pid);

      const w = await watch(ctx, ["wait", ctx.chain, "--timeout", "45", "--poll", "0.5"]);
      expect(w.exitCode).toBe(0);

      const st = await watch(ctx, ["status", ctx.chain, "--json"]);
      const snap = JSON.parse(st.stdout);
      expect(snap.phase).toBe("finished");
      expect(snap.steps.map((x: any) => x.jobs)).toEqual([
        ["c0000001", "c0000002"],
        ["c0000003"],
      ]);
      if (broken) {
        expect(readFileSync(JSON.parse(readFileSync(record, "utf8")).log, "utf8")).toContain(
          WARNING,
        );
      } else {
        expect(links(ctx)).toEqual({
          c0000001: LAUNCHER,
          c0000002: LAUNCHER,
          c0000003: LAUNCHER,
        });
      }
    }, 60_000);
  }
});
